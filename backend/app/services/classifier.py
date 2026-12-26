"""Document categories: logistic regression on frozen embeddings, trained in ml/classification.

The weights are a plain .npz (no pickle, so loading a model file can never run code) named after
the embedding version. With no matching file it falls back to zero-shot prototypes. A user's own
corrections win over both through a nearest-neighbour check.
"""
from functools import lru_cache

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import ROOT
from app.embeddings import store
from app.embeddings.engine import get_embedder
from app.models import Document

CATEGORIES = {
    "Programming": "software engineering, programming languages, frameworks, APIs, databases, code",
    "AI & ML": "machine learning, neural networks, language models, data science, training and evaluation",
    "Cybersecurity": "security, vulnerabilities, attacks, encryption, access control, incident response",
    "Business": "startups, strategy, marketing, customers, products, revenue, competition",
    "Career": "resume, interviews, job search, skills, salary negotiation, professional growth",
    "Finance": "personal finance, budgeting, investing, savings, loans, invoices, expenses",
    "Meetings": "meeting notes, attendees, decisions, action items, agenda, minutes",
    "Personal": "travel, recipes, hobbies, journal, home, family plans, books, fitness",
}
ARTIFACTS = ROOT / "ml" / "artifacts"


@lru_cache
def _model() -> tuple[np.ndarray, np.ndarray, list[str], str]:
    embedder = get_embedder()
    path = ARTIFACTS / f"classifier__{embedder.version}.npz"
    if path.exists():
        with np.load(path, allow_pickle=False) as data:
            return data["coef"], data["intercept"], [str(x) for x in data["labels"]], path.stem
    prototypes = embedder.documents([f"{k}: {v}" for k, v in CATEGORIES.items()])
    return prototypes * 20, np.zeros(len(CATEGORIES)), list(CATEGORIES), "zero-shot"


def predict(vector: np.ndarray) -> tuple[str, float]:
    coef, intercept, labels, _ = _model()
    logits = coef @ vector + intercept
    p = np.exp(logits - logits.max())
    p /= p.sum()
    return labels[int(p.argmax())], float(p.max())


def document_vector(document: Document) -> np.ndarray | None:
    _, vectors, _ = store.vectors("chunks", document.user_id, {"document_id": document.id})
    if not len(vectors):
        return None
    mean = vectors.mean(0)
    return mean / (np.linalg.norm(mean) + 1e-9)


def classify(db: Session, document: Document) -> tuple[str, float]:
    vector = document_vector(document)
    if vector is None:
        return document.category, document.category_confidence
    label, confidence = predict(vector)
    corrected = {d.id: d.category for d in db.scalars(select(Document).where(
        Document.user_id == document.user_id, Document.category_source == "user", Document.id != document.id))}
    if corrected:
        ids, vectors, payloads = store.vectors("chunks", document.user_id, {"document_id": list(corrected)})
        if len(ids):
            scores = vectors @ vector
            best = int(scores.argmax())
            if scores[best] > 0.85:
                return corrected[payloads[best]["document_id"]], float(scores[best])
    return label, confidence
