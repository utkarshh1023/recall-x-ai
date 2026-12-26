"""ML over a user's whole library: related, duplicates, topics, recommendations, inconsistencies."""
import re
from collections import Counter, defaultdict
from datetime import timedelta

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.embeddings import store
from app.embeddings.engine import get_embedder
from app.models import Document, DocumentChunk, Interaction, now
from app.nlp.text import sentences

DUPLICATE_THRESHOLD = 0.92  # chosen from the sweep in ml/evaluation/insights.py
HALF_LIFE_DAYS = 14


def library(db: Session, user_id: str) -> tuple[list[Document], np.ndarray]:
    """Ready documents and one unit vector each (mean of chunk vectors)."""
    documents = {d.id: d for d in db.scalars(select(Document).where(Document.user_id == user_id,
                                                                    Document.status == "ready"))}
    ids, vectors, payloads = store.vectors("chunks", user_id)
    groups: dict[str, list[int]] = defaultdict(list)
    for n, p in enumerate(payloads):
        if p["document_id"] in documents:
            groups[p["document_id"]].append(n)
    if not groups:
        return [], np.zeros((0, get_embedder().dimension), dtype=np.float32)
    # Oldest first: k-means depends on row order, and random ids would give new topics on every visit.
    order = sorted(groups, key=lambda i: (documents[i].created_at, documents[i].title))
    matrix = np.array([vectors[groups[i]].mean(0) for i in order])
    return [documents[i] for i in order], matrix / np.linalg.norm(matrix, axis=1, keepdims=True)


def related(db: Session, document: Document, limit: int = 5) -> list[dict]:
    documents, matrix = library(db, document.user_id)
    index = next((i for i, d in enumerate(documents) if d.id == document.id), None)
    if index is None:
        return []
    scores = matrix @ matrix[index]
    return [{"id": documents[i].id, "title": documents[i].title, "category": documents[i].category,
             "similarity": round(float(scores[i]), 3)} for i in np.argsort(-scores) if i != index][:limit]


def duplicates(db: Session, user_id: str, threshold: float = DUPLICATE_THRESHOLD) -> list[dict]:
    """Semantic duplicates. Exact copies never get this far: the content hash rejects them at import."""
    documents, matrix = library(db, user_id)
    similarity = matrix @ matrix.T
    return [{"a": {"id": documents[i].id, "title": documents[i].title},
             "b": {"id": documents[j].id, "title": documents[j].title}, "similarity": round(float(similarity[i, j]), 3)}
            for i, j in zip(*np.where(np.triu(similarity, 1) >= threshold), strict=True)]


# ---------- topics ----------
def cluster(matrix: np.ndarray) -> np.ndarray:
    """K-means with k chosen by silhouette. HDBSCAN (BERTopic's default) marks most points as noise
    when a library holds tens, not thousands, of documents."""
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score
    best, best_score = np.zeros(len(matrix), int), -1.0
    for k in range(2, min(16, len(matrix) // 2 + 1)):
        labels = KMeans(k, n_init=5, random_state=0).fit_predict(matrix)
        score = silhouette_score(matrix, labels)
        if score > best_score:
            best, best_score = labels, score
    return best


def topic_words(texts: list[str], labels: np.ndarray, count: int = 5) -> dict[int, list[str]]:
    """Class-based TF-IDF, the labelling step of BERTopic (Grootendorst, 2022)."""
    from sklearn.feature_extraction.text import CountVectorizer
    groups = sorted(set(labels.tolist()))
    joined = [" ".join(t for t, label in zip(texts, labels, strict=True) if label == g) for g in groups]
    vectorizer = CountVectorizer(stop_words="english", ngram_range=(1, 2), token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z+#-]{2,}\b")  # noqa: S106
    counts = vectorizer.fit_transform(joined).toarray().astype(float)
    tf = counts / counts.sum(1, keepdims=True).clip(1)
    weights = tf * np.log(1 + counts.sum() / len(groups) / counts.sum(0))
    names = vectorizer.get_feature_names_out()
    out = {}
    for g, row in zip(groups, weights, strict=True):
        picked: list[str] = []
        for i in np.argsort(-row)[:40]:
            if not any(w in p.split() or w == p for p in picked for w in names[i].split()):
                picked.append(names[i])
        out[g] = picked[:count]
    return out


def topics(db: Session, user_id: str) -> list[dict]:
    documents, matrix = library(db, user_id)
    if len(documents) < 6:
        return []
    texts: dict[str, list[str]] = defaultdict(list)
    for doc_id, text in db.execute(select(DocumentChunk.document_id, DocumentChunk.text)
                                   .where(DocumentChunk.user_id == user_id)):
        texts[doc_id].append(text)
    labels = cluster(matrix)
    words = topic_words([" ".join(texts[d.id]) for d in documents], labels)
    groups: dict[int, list[Document]] = defaultdict(list)
    for d, label in zip(documents, labels.tolist(), strict=True):
        groups[label].append(d)
    return sorted(({"label": ", ".join(words[k][:3]), "keywords": words[k], "size": len(v),
                    "documents": [{"id": d.id, "title": d.title} for d in v]} for k, v in groups.items()),
                  key=lambda t: -t["size"])


# ---------- recommendations ----------
def rank_recommendations(matrix: np.ndarray, weights: np.ndarray, limit: int, diversity: float = 0.3) -> list[tuple[int, float]]:
    """Content-based profile + maximal marginal relevance. weights[i] > 0 marks seen documents."""
    profile = (matrix * weights[:, None]).sum(0)
    profile /= np.linalg.norm(profile) + 1e-9
    relevance = matrix @ profile
    pool, chosen = [i for i in range(len(matrix)) if weights[i] == 0], []
    while pool and len(chosen) < limit:
        def value(i):
            redundancy = max((float(matrix[i] @ matrix[j]) for j, _ in chosen), default=0.0)
            return (1 - diversity) * float(relevance[i]) - diversity * redundancy
        best = max(pool, key=value)
        pool.remove(best)
        chosen.append((best, float(relevance[best])))
    return chosen


def recommendations(db: Session, user_id: str, limit: int = 5) -> list[dict]:
    documents, matrix = library(db, user_id)
    if len(documents) < 3:
        return []
    index = {d.id: i for i, d in enumerate(documents)}
    weights = np.zeros(len(documents), dtype=np.float32)
    for event in db.scalars(select(Interaction).where(Interaction.user_id == user_id,
                                                      Interaction.created_at > now() - timedelta(days=60))):
        if event.document_id in index:
            age = (now() - event.created_at).total_seconds() / 86400
            weights[index[event.document_id]] += (1.0 if event.kind == "open" else 1.5) * 0.5 ** (age / HALF_LIFE_DAYS)
    if not weights.any():
        return []
    out = []
    for i, score in rank_recommendations(matrix, weights, limit):
        seen = [j for j in range(len(documents)) if weights[j] > 0]
        because = max(seen, key=lambda j: float(matrix[i] @ matrix[j]))
        d = documents[i]
        out.append({"id": d.id, "title": d.title, "category": d.category, "score": round(score, 3),
                    "because": documents[because].title})
    return out


# ---------- inconsistencies ----------
FIGURE = re.compile(r"[$€£₹]?\d[\d,]*(?:\.\d+)?%?")


def _facts(sentence: str) -> set[str]:
    return {f.replace(",", "") for f in FIGURE.findall(sentence)}


def conflicting(a: str, b: str) -> bool:
    """Same wording, different figures. Deliberately strict: a false alarm costs trust."""
    fa, fb = _facts(a), _facts(b)
    if not fa or not fb or fa == fb or len(fa) != len(fb):
        return False
    wa, wb = (set(re.findall(r"[a-z]{3,}", FIGURE.sub(" ", s).lower())) for s in (a, b))
    return len(wa) >= 3 and len(wa & wb) / max(1, len(wa | wb)) >= 0.6


def inconsistencies(db: Session, user_id: str, limit: int = 20) -> list[dict]:
    """Statements in different documents that say the same thing with different numbers."""
    ids, vectors, payloads = store.vectors("chunks", user_id)
    if len(ids) < 2:
        return []
    rows = {c.id: (c, d) for c, d in db.execute(select(DocumentChunk, Document).join(
        Document, Document.id == DocumentChunk.document_id).where(DocumentChunk.user_id == user_id))}
    found, seen = [], set()
    for start in range(0, len(ids), 512):
        similarity = vectors[start:start + 512] @ vectors.T
        for i, j in zip(*np.where(similarity >= 0.78), strict=True):
            i = int(i) + start
            if i >= j or payloads[i]["document_id"] == payloads[j]["document_id"] or ids[i] not in rows or ids[j] not in rows:
                continue
            (ca, da), (cb, dbb) = rows[ids[i]], rows[ids[j]]
            right = [s for s in sentences(cb.text) if FIGURE.search(s)]
            for sa in sentences(ca.text):
                for sb in right:
                    if (sa, sb) not in seen and conflicting(sa, sb):
                        seen.add((sa, sb))
                        found.append({"a": {"document_id": da.id, "title": da.title, "text": sa, "saved": da.created_at.isoformat()},
                                      "b": {"document_id": dbb.id, "title": dbb.title, "text": sb, "saved": dbb.created_at.isoformat()}})
                        if len(found) >= limit:
                            return found
    return found


def keyword_counts(documents: list[Document], limit: int = 20) -> list[tuple[str, int]]:
    return Counter(k for d in documents for k in d.keywords).most_common(limit)
