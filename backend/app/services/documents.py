"""Import, process and delete documents."""
import hashlib
import json
import logging
import re
from datetime import timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.core.db import session_factory
from app.embeddings import store
from app.embeddings.engine import get_embedder
from app.ingestion.chunking import chunk_blocks, contextual_text
from app.ingestion.parsers import parse
from app.ingestion.types import IngestionError
from app.knowledge_graph.service import build_for_document, prune_orphans
from app.models import (
    AgentRun,
    Conversation,
    Document,
    DocumentChunk,
    Memory,
    MemorySource,
    ProcessingJob,
    SearchHistory,
    UserPreference,
    new_id,
    now,
)
from app.nlp.text import detect_language, keywords, nlp, normalise
from app.services.classifier import classify

log = logging.getLogger("recallx.worker")
MAX_ATTEMPTS = 3
PIPELINE = 2  # raise it when parsing or chunking improves: older documents are then read again by themselves
STALE_AFTER = timedelta(minutes=60)


def readable(file_name: str) -> str:
    """'standup-meeting_v2.vtt' -> 'Standup meeting v2'"""
    name = " ".join(re.split(r"[\s_-]+", file_name.rsplit(".", 1)[0])).strip() or file_name
    return name[0].upper() + name[1:]


def import_bytes(db: Session, user_id: str, *, name: str, data: bytes, extension: str, kind: str,
                 source_ref: str = "", title: str = "") -> tuple[Document, bool]:
    """Store and queue. Returns (document, is_duplicate): identical bytes are imported once per user."""
    digest = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Document).where(Document.user_id == user_id, Document.content_hash == digest))
    if existing:
        return existing, True
    document = Document(user_id=user_id, title=title or readable(name), file_name=name, source_type=kind,
                        source_ref=source_ref or name, content_hash=digest, size_bytes=len(data),
                        storage_path=storage.save(user_id, data, extension), meta={"title_locked": bool(title)})
    db.add(document)
    db.flush()
    db.add(ProcessingJob(user_id=user_id, document_id=document.id))
    db.commit()
    return document, False


def import_samples(db: Session, user_id: str) -> int:
    """The sample library from datasets/samples. Returns how many were new."""
    from app.core.config import ROOT
    from app.ingestion.validation import validate
    count = 0
    for path in sorted((ROOT / "datasets" / "samples").iterdir()):
        data = path.read_bytes()
        name, ext, kind = validate(path.name, data, 50)
        count += not import_bytes(db, user_id, name=name, data=data, extension=ext, kind=kind)[1]
    return count


def _progress(job_id: str, stage: str, percent: int) -> None:
    with session_factory()() as db:  # its own short transaction, so the UI sees it immediately
        db.execute(update(ProcessingJob).where(ProcessingJob.id == job_id).values(stage=stage, progress=percent))
        db.commit()


def process(db: Session, document: Document, job_id: str) -> None:
    """All slow work happens before the writes, so no transaction stays open during inference."""
    data = storage.resolve(document.storage_path).read_bytes()
    _progress(job_id, "extracting", 5)
    last = [5]

    def report(fraction: float):
        percent = 5 + int(45 * fraction)
        if percent >= last[0] + 5:
            last[0] = percent
            _progress(job_id, "extracting", percent)

    parsed = parse(document.source_type, data, report)
    for block in parsed.blocks:
        block.text = normalise(block.text)
    language = detect_language(parsed.text)
    title = document.title if document.meta.get("title_locked") else (parsed.title or document.title)[:500]
    _progress(job_id, "chunking", 55)
    pieces = chunk_blocks(parsed.blocks, language)
    if not pieces:
        raise IngestionError("No text could be extracted from this file")
    _progress(job_id, "embedding", 65)
    vectors = get_embedder().documents([contextual_text(title, p.heading, p.text) for p in pieces])
    found_keywords = keywords(nlp()(parsed.text[:50000])) if language == "en" else []

    _progress(job_id, "saving", 80)
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    chunks = [DocumentChunk(id=new_id(), user_id=document.user_id, document_id=document.id, position=i, **p.__dict__)
              for i, p in enumerate(pieces)]
    db.add_all(chunks)
    document.title, document.language, document.keywords = title, language, found_keywords
    document.meta = document.meta | parsed.meta | {"words": len(parsed.text.split()), "pipeline": PIPELINE}
    document.embedding_version = get_embedder().version
    db.commit()
    store.delete("chunks", document.user_id, {"document_id": document.id})
    store.upsert("chunks", document.user_id, [c.id for c in chunks], vectors, [
        {"document_id": document.id, "source_type": document.source_type, "category": document.category,
         "created_ts": document.created_at.timestamp()} for _ in chunks])

    _progress(job_id, "linking", 88)
    if language == "en":
        build_for_document(db, document, chunks)
        prune_orphans(db, document.user_id)
        db.commit()
    if document.category_source != "user":
        document.category, document.category_confidence = classify(db, document)
    store.set_payload(document.user_id, document.id, {"category": document.category})
    document.status, document.error, document.processed_at = "ready", "", now()
    db.commit()


def claim(db: Session) -> ProcessingJob | None:
    """Take one job. SKIP LOCKED lets several workers share the queue on PostgreSQL."""
    db.execute(update(ProcessingJob).where(ProcessingJob.status == "running",
                                           ProcessingJob.locked_at < now() - STALE_AFTER).values(status="queued"))
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.status == "queued", ProcessingJob.run_after <= now())
                    .order_by(ProcessingJob.created_at).limit(1).with_for_update(skip_locked=True))
    if job:
        job.status, job.locked_at, job.attempts = "running", now(), job.attempts + 1
        db.execute(update(Document).where(Document.id == job.document_id).values(status="processing"))
    db.commit()
    return job


def run_one() -> bool:
    """Process one queued job; False when the queue is empty."""
    with session_factory()() as db:
        job = claim(db)
        if not job:
            return False
        job_id, document_id, user_id, attempts = job.id, job.document_id, job.user_id, job.attempts
        error, retry = "", False
        try:
            document = db.get(Document, document_id)
            process(db, document, job_id)
        except IngestionError as e:
            error = str(e)
        except Exception:
            log.exception("Processing failed for document %s", document_id)
            error, retry = "Processing failed unexpectedly", attempts < MAX_ATTEMPTS
        db.rollback()
        document = db.get(Document, document_id, populate_existing=True)
        if not document:  # deleted while it was being processed
            store.delete("chunks", user_id, {"document_id": document_id})
            return True
        job = db.get(ProcessingJob, job_id, populate_existing=True)
        if not error:
            job.status, job.stage, job.progress, job.error = "done", "done", 100, ""
        elif retry:
            job.status, job.run_after, job.error = "queued", now() + timedelta(seconds=10 * 4 ** attempts), error
            document.status = "queued"
        else:
            job.status, job.error = "failed", error
            document.status, document.error = "failed", error
        db.commit()
        return True


def requeue(db: Session, document: Document) -> None:
    db.execute(delete(ProcessingJob).where(ProcessingJob.document_id == document.id))
    document.status, document.error = "queued", ""
    db.add(ProcessingJob(user_id=document.user_id, document_id=document.id))
    db.commit()


def requeue_outdated(db: Session) -> int:
    """Read documents again that an older version of the pipeline processed. Titles, tags and categories stay."""
    old = [d for d in db.scalars(select(Document).where(Document.status == "ready")) if d.meta.get("pipeline", 1) < PIPELINE]
    for document in old:
        requeue(db, document)
    return len(old)


def delete_document(db: Session, document: Document) -> None:
    """Hard delete everywhere: vectors, rows (chunks, mentions, edges, jobs cascade), file, and agent
    memories whose only evidence was this document."""
    user_id, path = document.user_id, document.storage_path
    store.delete("chunks", user_id, {"document_id": document.id})
    orphaned = list(db.scalars(select(Memory).join(MemorySource).where(
        MemorySource.document_id == document.id, Memory.status == "suggested")))
    for memory in orphaned:
        db.delete(memory)
    # Answers that quoted the document keep their text, but the stored snippets go.
    from app.models import Message
    for message in db.scalars(select(Message).where(Message.user_id == user_id, Message.role == "assistant")):
        if any(c.get("document_id") == document.id for c in message.citations):
            message.citations = [c | {"snippet": "", "evidence": [], "heading": "", "title": "Deleted document", "document_id": None, "chunk_id": None}
                                 if c.get("document_id") == document.id else c for c in message.citations]
    for run in db.scalars(select(AgentRun).where(AgentRun.user_id == user_id)):
        if document.id in json.dumps([run.input, run.output]):  # its output may quote the document
            db.delete(run)
    db.execute(delete(Document).where(Document.id == document.id))
    prune_orphans(db, user_id)
    db.commit()
    storage.delete(path)


def purge_expired(db: Session) -> int:
    """Apply each user's history retention setting."""
    removed = 0
    for p in db.scalars(select(UserPreference).where(UserPreference.history_retention_days > 0)):
        cutoff = now() - timedelta(days=p.history_retention_days)
        removed += db.execute(delete(SearchHistory).where(SearchHistory.user_id == p.user_id,
                                                          SearchHistory.created_at < cutoff)).rowcount
        removed += db.execute(delete(Conversation).where(Conversation.user_id == p.user_id,
                                                         Conversation.updated_at < cutoff)).rowcount
        removed += db.execute(delete(AgentRun).where(AgentRun.user_id == p.user_id, AgentRun.created_at < cutoff)).rowcount
    db.commit()
    return removed


def queue_depth(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(ProcessingJob).where(ProcessingJob.status.in_(["queued", "running"])))


def upload_limit() -> int:
    return get_settings().max_upload_mb
