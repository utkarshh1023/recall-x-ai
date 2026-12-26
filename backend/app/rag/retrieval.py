"""Hybrid retrieval: dense + keyword candidates -> reciprocal rank fusion -> cross-encoder."""
import json
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
from sqlalchemy import bindparam, func, select, text
from sqlalchemy.orm import Session

from app.core.config import ROOT, get_settings
from app.embeddings import store
from app.embeddings.engine import get_embedder, get_reranker
from app.ingestion.chunking import contextual_text
from app.knowledge_graph.service import related_terms
from app.models import Document, DocumentChunk, now
from app.rag.understanding import CONTACT, CONTACT_VALUE, QueryPlan, asks_for_section, labelled_line, subject_of, understand

RRF_K = 60
SURE, UNSURE = 0.65, 0.35  # between the two, the passages are shown with a warning instead of a refusal


@dataclass
class Hit:
    chunk: DocumentChunk
    document: Document
    dense: float = 0.0
    keyword: float = 0.0
    fused: float = 0.0
    rerank: float = 0.0  # cross-encoder logit
    score: float = 0.0  # final ranking score


@dataclass
class Retrieval:
    hits: list[Hit] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    stages: dict[str, float] = field(default_factory=dict)  # milliseconds
    relaxed_time: bool = False
    unsure: bool = False  # answered, but the user is told to check
    closest: list[Hit] = field(default_factory=list)  # near misses, shown when there is no answer
    query_vector: np.ndarray | None = None


@dataclass
class Filters:
    source_types: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    document_ids: list[str] = field(default_factory=list)
    since: float | None = None
    until: float | None = None

    @property
    def equals(self) -> dict:
        return {"source_type": self.source_types, "category": self.categories, "document_id": self.document_ids}


STOP = frozenset((
    "a about all an and any are as at be been but by can could did do does for from had has have how i if in into is it "
    "its me my of on or our should so some tell than that the their them then there these they this to us was we were "
    "what when where which who why will with would you your explain").split())


def terms(query: str) -> list[str]:
    return [t for t in dict.fromkeys(re.findall(r"\w+", query.lower())) if t not in STOP and len(t) > 1][:24]


def keyword_search(db: Session, user_id: str, query: str, limit: int, filters: Filters) -> list[tuple[str, float]]:
    """PostgreSQL full-text search, or SQLite FTS5 (BM25) in lite mode. Any term may match; ranking
    rewards chunks that contain more of them."""
    words = terms(query)
    if not words:
        return []
    params: dict = {"u": user_id, "n": limit}
    where, binds = "", []
    for column, values in (("source_type", filters.source_types), ("category", filters.categories),
                           ("id", filters.document_ids)):
        if values:
            where += f" AND d.{column} IN :{column}"
            params[column] = values
            binds.append(bindparam(column, expanding=True))
    if db.bind.dialect.name == "postgresql":
        params["q"] = " | ".join(words)
        vector = "to_tsvector('english', c.heading || ' ' || c.text)"
        sql = f"""SELECT c.id, ts_rank_cd({vector}, query, 1) AS score
            FROM document_chunks c JOIN documents d ON d.id = c.document_id, to_tsquery('english', :q) query
            WHERE c.user_id = :u AND {vector} @@ query {where}
              AND (CAST(:since AS float8) IS NULL OR d.created_at >= to_timestamp(:since))
              AND (CAST(:until AS float8) IS NULL OR d.created_at < to_timestamp(:until))
            ORDER BY score DESC LIMIT :n"""
    else:
        params["q"] = " OR ".join(f'"{w}"' for w in words)
        sql = f"""SELECT f.chunk_id, -bm25(chunk_fts) AS score
            FROM chunk_fts f JOIN document_chunks c ON c.id = f.chunk_id JOIN documents d ON d.id = c.document_id
            WHERE chunk_fts MATCH :q AND f.user_id = :u {where}
              AND (:since IS NULL OR d.created_at >= datetime(:since, 'unixepoch'))
              AND (:until IS NULL OR d.created_at < datetime(:until, 'unixepoch'))
            ORDER BY score DESC LIMIT :n"""
    params |= {"since": filters.since, "until": filters.until}
    return [(r[0], float(r[1])) for r in db.execute(text(sql).bindparams(*binds), params)]


def load(db: Session, user_id: str, ids) -> dict[str, tuple[DocumentChunk, Document]]:
    """Every id from any index passes through here: the database has the last word on ownership."""
    rows = db.execute(select(DocumentChunk, Document).join(Document, Document.id == DocumentChunk.document_id)
                      .where(DocumentChunk.id.in_(list(ids)), DocumentChunk.user_id == user_id,
                             Document.user_id == user_id, Document.status == "ready"))
    return {c.id: (c, d) for c, d in rows}


def candidates(db: Session, user_id: str, queries: list[str], vectors: list[np.ndarray], filters: Filters,
               limit: int, mode: str = "hybrid") -> tuple[list[Hit], dict[str, float]]:
    """mode is 'hybrid', 'semantic' or 'keyword'; the last two exist for benchmarking and the search page."""
    stages = {"dense_ms": 0.0, "keyword_ms": 0.0}
    fused: dict[str, float] = defaultdict(float)
    dense: dict[str, float] = {}
    sparse: dict[str, float] = {}
    for n, (query, vector) in enumerate(zip(queries, vectors, strict=True)):
        weight = 1.0 if n == 0 else 0.5  # expansions may add candidates but not outvote the question
        if mode != "keyword":
            t = time.perf_counter()
            for rank, (i, s) in enumerate(store.search("chunks", user_id, vector, limit, filters.equals,
                                                       filters.since, filters.until)):
                fused[i] += weight / (RRF_K + rank + 1)
                dense[i] = max(s, dense.get(i, -1))
            stages["dense_ms"] += (time.perf_counter() - t) * 1000
        if mode != "semantic":
            t = time.perf_counter()
            for rank, (i, s) in enumerate(keyword_search(db, user_id, query, limit, filters)):
                fused[i] += weight / (RRF_K + rank + 1)
                sparse[i] = max(s, sparse.get(i, 0))
            stages["keyword_ms"] += (time.perf_counter() - t) * 1000
    best = sorted(fused, key=fused.get, reverse=True)[:limit]
    rows = load(db, user_id, best)
    return [Hit(*rows[i], dense.get(i, 0.0), sparse.get(i, 0.0), fused[i]) for i in best if i in rows], stages


def rank_features(hits: list[Hit]) -> np.ndarray:
    """Scores from different scales, made comparable. Order matches FEATURES in ml/reranking/train.py."""
    top_keyword = max((h.keyword for h in hits), default=0) or 1
    return np.array([[h.dense * 10, h.keyword / top_keyword, h.fused * 100, h.rerank / 4] for h in hits]).reshape(-1, 4)


def gate_features(hits: list[Hit]) -> list[float]:
    """Is the best evidence good enough? Paraphrased questions score low with the cross-encoder but still
    stand out in the dense scores, so both are used."""
    if not hits:
        return [-3.0, 0.0, 0.0, 0.0]
    dense = sorted((h.dense for h in hits), reverse=True)
    # "Stands out from the rest" means nothing when there is no rest: a library with one short file has
    # five passages, all about the same thing. The margin fades in as the pool grows.
    weight = min(1.0, max(0.0, (len(hits) - 5) / 20))
    margin = (dense[0] - dense[len(dense) // 2]) * 10
    return [max(h.rerank for h in hits) / 4, dense[0] * 10, margin * weight, weight]


@lru_cache
def ranking_model() -> dict:
    path = ROOT / "ml" / "artifacts" / f"ranker__{get_embedder().version}.json"
    if path.exists():
        return json.loads(path.read_text())
    return {"weights": [0, 0, 0, 1]}


def confidence(hits: list[Hit]) -> float:
    """Probability that the best passages answer the question."""
    model = ranking_model()
    if not hits:
        return 0.0
    if "gate_weights" not in model:  # no calibration for this embedding model: cross-encoder threshold only
        return float(any(h.rerank >= get_settings().min_relevance for h in hits))
    return float(1 / (1 + np.exp(-(np.dot(gate_features(hits), model["gate_weights"]) + model["gate_bias"]))))


def answerable(hits: list[Hit]) -> bool:
    return confidence(hits) >= SURE


def relevant(ranked: list[Hit], gap: float = 3) -> list[Hit]:
    """Drop the tail: keep what passes on its own, or is nearly as good as the best passage."""
    top = max((h.rerank for h in ranked), default=0)
    return [h for h in ranked if h.rerank >= min(get_settings().min_relevance, top - gap)]


def rerank(query: str, hits: list[Hit]) -> list[Hit]:
    scores = get_reranker().score(query, [contextual_text(h.document.title, h.chunk.heading, h.chunk.text) for h in hits])
    for hit, score in zip(hits, scores, strict=True):
        hit.rerank = score
    for hit, value in zip(hits, rank_features(hits) @ np.array(ranking_model()["weights"]), strict=True):
        hit.score = float(value)
    return sorted(hits, key=lambda h: -h.score)


def retrieve(db: Session, user_id: str, plan: QueryPlan, filters: Filters | None = None, *,
             extra_queries: list[str] | None = None, limit: int | None = None) -> Retrieval:
    s = get_settings()
    filters = filters or Filters()
    filters.source_types = filters.source_types or plan.source_types
    if plan.since and not filters.since:
        filters.since = plan.since.timestamp()
        filters.until = plan.until.timestamp() if plan.until else None
    limit = limit or s.context_chunks
    out = Retrieval()
    if not filters.document_ids and (named := named_documents(db, user_id, plan.original)):
        # "What does <title> say about skills?": search that document for the rest of the question.
        filters.document_ids = [d.id for d in named]
        if len(named) == 1:
            plan.topic = understand(re.sub(re.escape(named[0].title), " ", plan.original, flags=re.I), now()).topic
        plan.topic = re.sub(r"^(?:what )?does\s+say about\s+|^say about\s+", "", plan.topic, flags=re.I)
        plan.count = len(named)
    if not plan.topic:
        t = time.perf_counter()
        out.hits = overview(db, user_id, plan, filters, limit)
        out.stages = {"overview_ms": (time.perf_counter() - t) * 1000}
        return out

    subject = None
    if plan.multi_document and not filters.categories:
        own = list(db.scalars(select(Document.category).where(Document.user_id == user_id).distinct()))
        subject = subject_of(plan.topic, own)
    if subject:
        t = time.perf_counter()
        scoped = Filters(filters.source_types, [subject], filters.document_ids, filters.since, filters.until)
        out.hits = overview(db, user_id, plan, scoped, limit, wanted=8)
        out.stages = {"overview_ms": (time.perf_counter() - t) * 1000}
        if out.hits:
            return out

    t = time.perf_counter()
    related = related_terms(db, user_id, plan.topic)
    out.queries = [plan.topic, *(extra_queries or [])[:3]]
    if related:
        out.queries.append(f"{plan.topic} {' '.join(related)}")
    out.stages["expand_ms"] = (time.perf_counter() - t) * 1000
    t = time.perf_counter()
    vectors = [get_embedder().query(q) for q in out.queries]
    out.query_vector = vectors[0]
    out.stages["embed_ms"] = (time.perf_counter() - t) * 1000

    def run(active: Filters):
        found, stages = candidates(db, user_id, out.queries, vectors, active, s.retrieval_candidates)
        start = time.perf_counter()
        ranked = rerank(plan.topic, found)
        for k, v in (stages | {"rerank_ms": (time.perf_counter() - start) * 1000}).items():
            out.stages[k] = out.stages.get(k, 0) + v
        out.closest = ranked[:3]
        exact = [h for h in ranked if asks_for_section(plan.topic, h.chunk.heading, h.document.title)
                 or labelled_line(plan.topic, h.chunk.text, h.document.title) or (CONTACT.search(plan.topic) and CONTACT_VALUE.search(h.chunk.text))]
        sure = confidence(ranked)
        # A section named in the question is structural evidence that the scoring models do not see. It is
        # only trusted without a warning when one document has it.
        if exact:
            sure = max(sure, SURE if len({h.document.id for h in exact}) == 1 else UNSURE)
            ranked = exact + [h for h in ranked if h not in exact]
        out.unsure = UNSURE <= sure < SURE
        if sure < UNSURE:
            return []
        if exact:
            return exact if not plan.multi_document else [*exact, *(h for h in relevant(ranked, gap=5) if h not in exact)]
        if not plan.multi_document and (out.unsure or ranked[0].rerank < s.min_relevance):
            return relevant(ranked, gap=1)[:2]  # weak evidence: a short answer, not everything that is a bit close
        return relevant(ranked, gap=5 if plan.multi_document else 2)

    hits = run(filters)
    if not hits and plan.since:
        hits = run(Filters(filters.source_types, filters.categories, filters.document_ids))
        out.relaxed_time = bool(hits)
    out.hits = spread(hits, limit) if plan.multi_document else hits[:limit]
    return out


def named_documents(db: Session, user_id: str, question: str) -> list[Document]:
    """Documents whose full title appears in the question. Longest first, so 'Pricing plan final' is not
    also taken for a document called 'Pricing plan'."""
    asked, found = question.lower(), []
    rows = db.scalars(select(Document).where(Document.user_id == user_id, Document.status == "ready", func.length(Document.title) > 4)
                      .order_by(func.length(Document.title).desc()))
    for d in rows:
        pattern = rf"(?<!\w){re.escape(d.title.lower())}(?!\w)"
        if re.search(pattern, asked):
            found.append(d)
            asked = re.sub(pattern, " ", asked)
    return found


def spread(hits: list[Hit], limit: int) -> list[Hit]:
    """Round-robin over documents so 'summarise' and 'compare' are not answered from one file."""
    groups: dict[str, list[Hit]] = {}
    for h in hits:
        groups.setdefault(h.document.id, []).append(h)
    out: list[Hit] = []
    depth = 0
    while len(out) < limit and any(len(g) > depth for g in groups.values()):
        out += [g[depth] for g in groups.values() if len(g) > depth]
        depth += 1
    return out[:limit]


def overview(db: Session, user_id: str, plan: QueryPlan, filters: Filters, limit: int, wanted: int = 5) -> list[Hit]:
    """No topic ('summarise my meeting transcript'): take the newest matching documents, then the
    chunks closest to each document's centre."""
    query = select(Document).where(Document.user_id == user_id, Document.status == "ready")
    if filters.source_types:
        query = query.where(Document.source_type.in_(filters.source_types))
    if filters.categories:
        query = query.where(Document.category.in_(filters.categories))
    if filters.document_ids:
        query = query.where(Document.id.in_(filters.document_ids))
    if plan.since:
        query = query.where(Document.created_at >= plan.since)
    if plan.until:
        query = query.where(Document.created_at < plan.until)
    wanted = plan.count or (2 if plan.intent == "compare" else 1 if plan.source_types else wanted)
    documents = list(db.scalars(query.order_by(Document.created_at.desc()).limit(wanted)))
    per_document = max(1, -(-limit // max(1, len(documents))))
    return [h for d in documents for h in central_chunks(db, d, per_document)][:max(limit, len(documents))]


def central_chunks(db: Session, document: Document, count: int) -> list[Hit]:
    ids, vectors, _ = store.vectors("chunks", document.user_id, {"document_id": document.id})
    if not ids:
        return []
    centrality = vectors @ vectors.mean(0)
    chosen = [ids[i] for i in np.argsort(-centrality)[:count]]
    rows = load(db, document.user_id, chosen)
    return sorted((Hit(*rows[i], score=float(c)) for i, c in zip(chosen, sorted(centrality, reverse=True), strict=False)
                   if i in rows), key=lambda h: h.chunk.position)
