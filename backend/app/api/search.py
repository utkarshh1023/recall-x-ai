import time

from fastapi import APIRouter
from sqlalchemy import delete, select

from app.api.deps import DB, CurrentUser, preferences
from app.core.config import get_settings
from app.embeddings.engine import get_embedder
from app.models import SearchHistory, now
from app.rag.retrieval import Filters, answerable, candidates, relevant, rerank
from app.rag.understanding import time_window
from app.schemas.api import SearchIn

router = APIRouter(prefix="/search", tags=["search"])


@router.post("")
def search(body: SearchIn, user: CurrentUser, db: DB) -> dict:
    started = time.perf_counter()
    since, until, query = time_window(body.query, now())
    query = query or body.query
    since, until = body.since or since, body.until or until
    filters = Filters(body.source_types, body.categories, since=since.timestamp() if since else None,
                      until=until.timestamp() if until else None)
    vector = get_embedder().query(query)
    hits, stages = candidates(db, user.id, [query], [vector], filters, get_settings().retrieval_candidates, body.mode)
    confident = bool(hits)
    if body.mode == "hybrid":
        t = time.perf_counter()
        hits = rerank(query, hits)
        confident = answerable(hits)
        hits = relevant(hits, gap=9)  # a person skims a list; an answer needs a stricter cut
        stages["rerank_ms"] = (time.perf_counter() - t) * 1000
    hits = hits[:body.limit]
    elapsed = (time.perf_counter() - started) * 1000
    if preferences(db, user).save_search_history:
        db.add(SearchHistory(user_id=user.id, query=body.query, origin="search", result_count=len(hits),
                             top_score=hits[0].score if hits else None, answered=confident, retrieval_ms=elapsed,
                             total_ms=elapsed, stages={k: round(v, 1) for k, v in stages.items()}))
        db.commit()
    return {"query": query, "took_ms": round(elapsed, 1), "mode": body.mode, "confident": confident, "since": since, "until": until, "results": [{
        "chunk_id": h.chunk.id, "document_id": h.document.id, "title": h.document.title, "heading": h.chunk.heading,
        "page": h.chunk.page, "start_seconds": h.chunk.start_seconds, "source_type": h.document.source_type,
        "category": h.document.category, "created_at": h.document.created_at, "text": h.chunk.text,
        "flagged": h.chunk.injection_flag,
        "scores": {"semantic": round(h.dense, 3), "keyword": round(h.keyword, 3), "rerank": round(h.rerank, 3)}} for h in hits]}


@router.get("/history")
def history(user: CurrentUser, db: DB) -> list[dict]:
    rows = db.scalars(select(SearchHistory).where(SearchHistory.user_id == user.id, SearchHistory.origin == "search")
                      .order_by(SearchHistory.created_at.desc()).limit(60))
    seen = {}
    for r in rows:
        seen.setdefault(r.query.lower(), {"query": r.query, "result_count": r.result_count, "created_at": r.created_at})
    return list(seen.values())[:12]


@router.delete("/history", status_code=204)
def clear_history(user: CurrentUser, db: DB):
    db.execute(delete(SearchHistory).where(SearchHistory.user_id == user.id))
    db.commit()
