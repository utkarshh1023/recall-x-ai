import json
import statistics
from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from app.agents import runtime
from app.api.deps import DB, CurrentUser, user_llm
from app.core.config import ROOT
from app.llm.providers import LLMError
from app.models import AgentRun, Document, Entity, Feedback, Memory, ProcessingJob, Relationship, SearchHistory, now
from app.schemas.api import AgentIn
from app.services import insights as service

router = APIRouter()


def _count(db, model, user_id: str, *where) -> int:
    return db.scalar(select(func.count()).select_from(model).where(model.user_id == user_id, *where))


@router.get("/dashboard", tags=["dashboard"])
def dashboard(user: CurrentUser, db: DB) -> dict:
    documents = list(db.scalars(select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc())))
    jobs = {j.document_id: j for j in db.scalars(select(ProcessingJob).where(
        ProcessingJob.user_id == user.id, ProcessingJob.status.in_(["queued", "running", "failed"])))}
    activity = [{"kind": "document", "text": d.title, "id": d.id, "at": d.created_at} for d in documents[:8]]
    activity += [{"kind": "memory", "text": m.content[:120], "id": m.id, "at": m.updated_at} for m in db.scalars(
        select(Memory).where(Memory.user_id == user.id, Memory.status == "active").order_by(Memory.updated_at.desc()).limit(5))]
    activity += [{"kind": s.origin, "text": s.query, "id": s.id, "at": s.created_at} for s in db.scalars(
        select(SearchHistory).where(SearchHistory.user_id == user.id).order_by(SearchHistory.created_at.desc()).limit(6))]
    return {
        "totals": {"documents": len(documents), "memories": _count(db, Memory, user.id, Memory.status == "active"),
                   "suggestions": _count(db, Memory, user.id, Memory.status == "suggested"),
                   "entities": _count(db, Entity, user.id), "relationships": _count(db, Relationship, user.id)},
        "categories": [{"name": k, "count": v} for k, v in Counter(d.category for d in documents if d.category).most_common()],
        "status": Counter(d.status for d in documents),
        "processing": [{"id": d.id, "title": d.title, "status": d.status, "error": d.error,
                        "stage": jobs[d.id].stage if d.id in jobs else "", "progress": jobs[d.id].progress if d.id in jobs else 0}
                       for d in documents if d.status != "ready"][:10],
        "activity": sorted(activity, key=lambda a: a["at"], reverse=True)[:10],
        "recommendations": service.recommendations(db, user.id, 4)}


@router.get("/insights/topics", tags=["insights"])
def topics(user: CurrentUser, db: DB) -> list[dict]:
    return service.topics(db, user.id)


@router.get("/insights/duplicates", tags=["insights"])
def duplicates(user: CurrentUser, db: DB) -> list[dict]:
    return service.duplicates(db, user.id)


@router.get("/insights/recommendations", tags=["insights"])
def recommendations(user: CurrentUser, db: DB) -> list[dict]:
    return service.recommendations(db, user.id, 8)


@router.get("/insights/inconsistencies", tags=["insights"])
def inconsistencies(user: CurrentUser, db: DB) -> list[dict]:
    return service.inconsistencies(db, user.id)


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    return round(values[0] if len(values) == 1 else statistics.quantiles(values, n=100, method="inclusive")[int(q) - 1], 1)


@router.get("/analytics", tags=["analytics"])
def analytics(user: CurrentUser, db: DB, days: int = Query(30, ge=7, le=365)) -> dict:
    start = (now() - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    axis = [(start + timedelta(days=i)).date().isoformat() for i in range(days)]
    documents = list(db.scalars(select(Document).where(Document.user_id == user.id)))
    memories = list(db.scalars(select(Memory.created_at).where(Memory.user_id == user.id, Memory.status != "suggested")))
    queries = list(db.scalars(select(SearchHistory).where(SearchHistory.user_id == user.id, SearchHistory.created_at >= start)))
    added = Counter(d.created_at.date().isoformat() for d in documents)
    remembered = Counter(m.date().isoformat() for m in memories)
    asked = Counter((q.created_at.date().isoformat(), q.origin) for q in queries)
    total_docs = sum(d.created_at < start for d in documents)
    total_memories = sum(m < start for m in memories)
    series = []
    for day in axis:
        total_docs += added[day]
        total_memories += remembered[day]
        series.append({"day": day, "added": added[day], "documents": total_docs, "memories": total_memories,
                       "searches": asked[day, "search"], "chats": asked[day, "chat"]})
    stage_names = sorted({k for q in queries for k in q.stages})
    ratings = Counter(db.scalars(select(Feedback.rating).where(Feedback.user_id == user.id)))
    return {
        "series": series,
        "sources": [{"name": k, "count": v} for k, v in Counter(d.source_type for d in documents).most_common()],
        "keywords": [{"name": k, "count": v} for k, v in service.keyword_counts(documents, 15)],
        "search": {
            "queries": len(queries),
            "answered_rate": round(sum(q.answered for q in queries) / len(queries), 3) if queries else None,
            "retrieval_p50_ms": _percentile([q.retrieval_ms for q in queries], 50),
            "retrieval_p95_ms": _percentile([q.retrieval_ms for q in queries], 95),
            "chat_p50_ms": _percentile([q.total_ms for q in queries if q.origin == "chat"], 50),
            "stages": [{"name": s.removesuffix("_ms"), "ms": round(statistics.median(q.stages[s] for q in queries if s in q.stages), 1)}
                       for s in stage_names],
            "tokens": sum(q.input_tokens + q.output_tokens for q in queries), "cost_usd": round(sum(q.cost_usd for q in queries), 6),
            "unanswered": [q.query for q in sorted(queries, key=lambda q: q.created_at, reverse=True) if not q.answered][:8]},
        "feedback": {"positive": ratings[1], "negative": ratings[-1]}}


@router.get("/analytics/evaluation", tags=["analytics"])
def evaluation(user: CurrentUser) -> dict:
    """The last offline benchmark, exactly as ml/evaluation wrote it. Empty until it has been run."""
    path = ROOT / "experiments" / "results" / "latest.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


@router.post("/agents/{agent}", tags=["agents"])
def run_agent(agent: str, body: AgentIn, user: CurrentUser, db: DB) -> dict:
    if agent not in runtime.AGENTS:
        raise HTTPException(404, "Unknown agent")
    if agent == "research" and not body.question:
        raise HTTPException(422, "Ask a question for the research agent")
    if agent in {"summarise", "memory"} and not body.document_id:
        raise HTTPException(422, "Choose a document")
    arguments = body.model_dump(exclude_none=True)
    try:
        run = runtime.run(db, user.id, agent, arguments, user_llm(db, user))
    except runtime.AgentError as e:
        raise HTTPException(404, str(e)) from None
    except LLMError as e:
        raise HTTPException(503, str(e)) from None
    return {"id": run.id, "agent": agent, "steps": run.steps, "output": run.output, "created_at": run.created_at}


@router.get("/agents/runs", tags=["agents"])
def agent_runs(user: CurrentUser, db: DB) -> list[dict]:
    return [{"id": r.id, "agent": r.agent, "input": r.input, "steps": r.steps, "output": r.output, "created_at": r.created_at}
            for r in db.scalars(select(AgentRun).where(AgentRun.user_id == user.id).order_by(AgentRun.created_at.desc()).limit(20))]
