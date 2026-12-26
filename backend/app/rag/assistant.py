"""One chat turn, as a stream of events: status -> sources -> delta... -> done."""
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.embeddings.engine import get_embedder
from app.llm.providers import ChatProvider, LLMError, Usage
from app.memory import engine as memory_engine
from app.models import Document, now
from app.rag import generation as g
from app.rag.retrieval import Filters, retrieve
from app.rag.understanding import QueryPlan, understand

MEMORY_THRESHOLD = 0.55
FOLLOW_UP = re.compile(r"\b(it|its|that|this|they|them|their|those|these|he|she|his|her|the same|the (?:first|second|other) one)\b"
                       r"|^(and|also|what about|how about|why|more|explain)\b", re.I)


@dataclass
class TurnResult:
    answer: str = ""
    sources: list[g.Source] = field(default_factory=list)
    validation: dict = field(default_factory=dict)
    usage: Usage = field(default_factory=Usage)
    stages: dict = field(default_factory=dict)
    top_score: float | None = None
    answered: bool = True
    mode: str = "extractive"
    notice: str = ""
    closest: list[dict] = field(default_factory=list)
    retrieval_ms: float = 0
    total_ms: float = 0


def standalone_question(question: str, history: list[dict], llm: ChatProvider | None) -> str:
    """Resolve 'what about its security?' against the conversation before searching."""
    previous = next((m["content"] for m in reversed(history) if m["role"] == "user"), None)
    if not previous or not (FOLLOW_UP.search(question) and len(question.split()) <= 14):
        return question
    if llm:
        transcript = "\n".join(f"{m['role']}: {m['content'][:500]}" for m in history[-4:])
        rewritten = llm.complete([
            {"role": "system", "content": "Rewrite the last question so it can be understood without the conversation. "
                                          "Return only the question."},
            {"role": "user", "content": f"{transcript}\n\nLast question: {question}"}]).strip().strip('"')
        if 0 < len(rewritten) < 400:
            return rewritten
    return f"{previous.rstrip(' ?.')} - {question}"


def empty_reason(db: Session, user_id: str) -> str | None:
    """'Not found' is misleading when there is nothing to search yet."""
    states = dict(db.execute(select(Document.status, func.count()).where(Document.user_id == user_id).group_by(Document.status)).all())
    if states.get("ready"):
        return None
    if states.get("queued") or states.get("processing"):
        return "Your files are still being read. Ask again in a few seconds."
    return "Your library is empty. Add a file first, then ask about it."


def expand_with_llm(question: str, llm: ChatProvider) -> list[str]:
    raw = llm.complete([
        {"role": "system", "content": "Write 2 alternative search queries for the question, using different words. "
                                      "One per line, nothing else."},
        {"role": "user", "content": question}])
    return [re.sub(r"^[\d.)*\s-]+", "", q).strip()[:200] for q in raw.splitlines() if q.strip()][:2]


def answer(db: Session, user_id: str, question: str, history: list[dict], llm: ChatProvider | None, *,
           use_memories: bool = True, filters: Filters | None = None, plan: QueryPlan | None = None,
           result: TurnResult | None = None) -> Iterator[dict]:
    """Yields events; the finished turn is in `result`."""
    result = result if result is not None else TurnResult()
    started = time.perf_counter()
    result.mode = llm.model if llm else "extractive"
    yield {"type": "status", "text": "Searching your knowledge"}
    query = standalone_question(question, history, llm)
    plan = plan or understand(query, now())
    extra = expand_with_llm(plan.topic, llm) if llm and plan.topic and plan.intent == "answer" else []
    found = retrieve(db, user_id, plan, filters, extra_queries=extra)
    memories = []
    if use_memories and plan.topic and not (filters and filters.document_ids):
        vector = found.query_vector if found.query_vector is not None else get_embedder().query(plan.topic)
        memories = [(m, s) for m, s in memory_engine.recall(db, user_id, vector, 4) if s >= MEMORY_THRESHOLD]
        if memories:  # the embedding score only shortlists; the reranker applies the same bar as for documents
            from app.core.config import get_settings
            from app.embeddings.engine import get_reranker
            scores = get_reranker().score(plan.topic, [m.content for m, _ in memories])
            memories = [(m, s) for (m, _), s in zip(memories, scores, strict=True) if s >= get_settings().min_relevance]
    source_budget, history_budget = g.budgets()
    result.sources = g.build_sources(found.hits, memories, plan.topic, source_budget, found.query_vector)
    result.stages, result.top_score = found.stages, max((s.score for s in result.sources), default=None)
    result.retrieval_ms = (time.perf_counter() - started) * 1000
    if found.unsure:
        result.notice = "Not a sure match. These are the closest passages, so check them."
    if plan.intent == "compare" and len({s.document_id for s in result.sources}) == 1:
        result.notice = "Only one matching document was found, so there is nothing to compare it with."
    if found.relaxed_time:
        result.notice = "Nothing relevant was saved in that period, so older items are included."
    if not result.sources:
        result.closest = [{"document_id": h.document.id, "title": h.document.title}
                          for h in {h.document.id: h for h in found.closest}.values()]
        result.answered, result.answer = False, empty_reason(db, user_id) or g.NOT_FOUND
        result.validation = g.Validation(g.NOT_FOUND).public()
        yield {"type": "delta", "text": result.answer}
    else:
        yield {"type": "sources", "sources": [s.public() for s in result.sources], "notice": result.notice}
        yield {"type": "status", "text": "Writing the answer"}
        if llm:
            messages = g.build_messages(query, plan.intent, result.sources, g.trim_history(history, history_budget))
            pieces = []
            for piece in llm.stream(messages):
                pieces.append(piece)
                yield {"type": "delta", "text": piece}
            raw = re.sub(r"<think>.*?</think>", "", "".join(pieces), flags=re.S).strip()
            result.usage = llm.usage
        else:
            raw = g.extractive_answer(plan.topic, plan.intent, result.sources)
            yield {"type": "delta", "text": raw}
        yield {"type": "status", "text": "Checking citations"}
        validated = g.validate_citations(raw, result.sources)
        result.answer, result.validation = validated.text, validated.public()
        result.answered = not validated.text.strip().startswith(g.NOT_FOUND[:40])
    result.total_ms = (time.perf_counter() - started) * 1000


__all__ = ["LLMError", "TurnResult", "answer"]
