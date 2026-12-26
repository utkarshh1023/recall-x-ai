"""Persistent memories: small, user-approved statements with provenance.

Nothing here is written on the user's behalf without a decision by the user: agents can only
create rows with status 'suggested', and suggestions are never used in answers.
"""
import re

import numpy as np
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.embeddings import store
from app.embeddings.engine import get_embedder
from app.models import Memory, MemoryLink, MemorySource, now

KINDS = ("episodic", "semantic", "procedural", "project", "preference")
LINK_THRESHOLD, DUPLICATE_THRESHOLD = 0.72, 0.93

# Statements touching these subjects are never *suggested*. A user may still type one in by hand.
SENSITIVE = re.compile(
    r"\b(diagnos\w+|disease|illness|medicat\w+|therap(y|ist)|depress\w+|anxiety|disabilit\w+|pregnan\w+|hiv|cancer|"
    r"diabet\w+|patient|religio\w*|church|mosque|temple|hindu|muslim|christian|jewish|sikh|atheis\w+|caste|ethnic\w*|"
    r"race|racial|sexual\w*|gay|lesbian|bisexual|transgender|gender identity|political\w*|vot(ed?|ing) for|"
    r"union member\w*|criminal|convict\w+|arrest\w+|immigration status|passport|aadhaar|social security|ssn|"
    r"password|pin code|cvv|credit card|bank account|salary)\b", re.I)


def is_sensitive(text: str) -> bool:
    return bool(SENSITIVE.search(text))


def _similar(user_id: str, vector: np.ndarray, exclude: str, limit: int = 8) -> list[tuple[str, float]]:
    return [(i, s) for i, s in store.search("memories", user_id, vector, limit + 1) if i != exclude]


def index(db: Session, memory: Memory) -> list[str]:
    """(Re)embed an active memory and refresh its links. Returns ids of likely duplicates."""
    vector = get_embedder().documents([memory.content])[0]
    store.upsert("memories", memory.user_id, [memory.id], np.array([vector]), [{"kind": memory.kind}])
    db.execute(delete(MemoryLink).where(or_(MemoryLink.a_id == memory.id, MemoryLink.b_id == memory.id)))
    duplicates = []
    valid = set(db.scalars(select(Memory.id).where(Memory.user_id == memory.user_id, Memory.status == "active")))
    for other, score in _similar(memory.user_id, vector, memory.id):
        if other in valid and score >= LINK_THRESHOLD:
            a, b = sorted((memory.id, other))
            db.add(MemoryLink(a_id=a, b_id=b, similarity=score))
            if score >= DUPLICATE_THRESHOLD:
                duplicates.append(other)
    db.flush()
    return duplicates


def create(db: Session, user_id: str, kind: str, content: str, *, project: str = "", status: str = "active",
           origin: str = "user", confidence: float = 1.0, sources: list[dict] | None = None) -> tuple[Memory, list[str]]:
    memory = Memory(user_id=user_id, kind=kind, content=content.strip(), project=project, status=status,
                    origin=origin, confidence=confidence, sources=[MemorySource(**s) for s in sources or []])
    db.add(memory)
    db.flush()
    return memory, index(db, memory) if status == "active" else []


def update(db: Session, memory: Memory, changes: dict) -> list[str]:
    for key, value in changes.items():
        setattr(memory, key, value)
    memory.updated_at = now()
    db.flush()
    if memory.status == "active":
        return index(db, memory)
    store.delete("memories", memory.user_id, ids=[memory.id])
    return []


def approve(db: Session, memory: Memory) -> list[str]:
    return update(db, memory, {"status": "active"})


def supersede(db: Session, old: Memory, new_content: str) -> Memory:
    """The old statement is kept as 'outdated' so the history of a fact stays visible."""
    new, _ = create(db, old.user_id, old.kind, new_content, project=old.project)
    update(db, old, {"status": "outdated", "superseded_by": new.id})
    return new


def merge(db: Session, keep: Memory, others: list[Memory], content: str | None = None) -> Memory:
    """Fold duplicates into one memory. Provenance is united; independent sources raise confidence."""
    for other in others:
        existing = {(s.document_id, s.quote) for s in keep.sources}
        for s in list(other.sources):
            if (s.document_id, s.quote) not in existing:
                keep.sources.append(MemorySource(document_id=s.document_id, chunk_id=s.chunk_id, quote=s.quote))
        keep.confidence = round(1 - (1 - keep.confidence) * (1 - other.confidence), 3)
        remove(db, other)
    update(db, keep, {"content": content or keep.content})
    return keep


def remove(db: Session, memory: Memory) -> None:
    store.delete("memories", memory.user_id, ids=[memory.id])
    db.delete(memory)
    db.flush()


def recall(db: Session, user_id: str, vector: np.ndarray, limit: int = 5) -> list[tuple[Memory, float]]:
    hits = dict(store.search("memories", user_id, vector, limit * 2))
    rows = db.scalars(select(Memory).where(Memory.id.in_(hits), Memory.user_id == user_id, Memory.status == "active"))
    return sorted(((m, hits[m.id]) for m in rows), key=lambda x: -x[1])[:limit]


def duplicate_groups(db: Session, user_id: str) -> list[list[Memory]]:
    """Connected components over near-duplicate links."""
    memories = {m.id: m for m in db.scalars(
        select(Memory).where(Memory.user_id == user_id, Memory.status == "active"))}
    links = db.scalars(select(MemoryLink).where(MemoryLink.a_id.in_(memories), MemoryLink.b_id.in_(memories),
                                                MemoryLink.similarity >= DUPLICATE_THRESHOLD))
    group = {i: {i} for i in memories}
    for link in links:
        joined = group[link.a_id] | group[link.b_id]
        for i in joined:
            group[i] = joined
    return [[memories[i] for i in g] for g in {frozenset(g) for g in group.values()} if len(g) > 1]


# ---------- candidate extraction, used by the memory agent ----------
STEP = re.compile(r"^(\d+[.)]|[-*]|step \d+[:.]?)?\s*(run|install|open|create|configure|add|set|deploy|build|click|start|"
                  r"copy|push|enable|restart|check|test|use|write|review|open)\b", re.I)
PREFERENCE = re.compile(r"\bI (?:really |always |usually |generally )?(?:prefer|like to|always use|never use|want to use)\b", re.I)
EVENT = re.compile(r"\b(met|decided|agreed|launched|completed|finished|attended|presented|signed|started|shipped|"
                   r"scheduled|visited)\b", re.I)
WHEN = re.compile(r"\b(\d{4}|january|february|march|april|may|june|july|august|september|october|november|december|"
                  r"monday|tuesday|wednesday|thursday|friday|today|yesterday)\b", re.I)
DEFINITION = re.compile(r"^(?!it|this|that|there|he|she|they|we|you|i\b)[A-Z][\w\s/+#.-]{1,50}?\b(is|are|means|refers to|"
                        r"stands for|provides|allows|stores)\b", re.I)
PROJECT = re.compile(r"\b(project|milestone|deadline|sprint|roadmap|release|launch|budget)\b", re.I)
TASK = re.compile(r"^[A-Z]\w+(?: [A-Z]\w+)? will \w+.*\bby\b", re.S)
DECISION = re.compile(r"\b(decided|agreed|approved|chose|rejected)\b", re.I)
SPEAKER = re.compile(r"^[A-Z][\w .]{0,30}: ")


def classify_statement(sentence: str) -> tuple[str, float] | None:
    """(memory type, confidence) or None when the sentence is not worth remembering."""
    sentence = SPEAKER.sub("", sentence)
    words = len(sentence.split())
    if not 5 <= words <= 45 or sentence.endswith("?") or is_sensitive(sentence):
        return None
    if PREFERENCE.search(sentence):
        return "preference", 0.7
    if EVENT.search(sentence) and WHEN.search(sentence):
        return "episodic", 0.7
    if DECISION.search(sentence):
        return "episodic", 0.6
    if TASK.search(sentence) or (PROJECT.search(sentence) and WHEN.search(sentence)):
        return "project", 0.6
    if STEP.match(sentence):
        return "procedural", 0.55
    if DEFINITION.match(sentence):
        return "semantic", 0.6
    return None
