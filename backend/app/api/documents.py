from typing import Annotated, Literal

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select

from app.api.deps import DB, CurrentUser, owned
from app.core import storage
from app.core.config import get_settings
from app.core.security import audit, client_ip
from app.embeddings import store
from app.ingestion import web
from app.ingestion.types import IngestionError
from app.ingestion.validation import validate
from app.models import Document, DocumentChunk, Interaction, ProcessingJob
from app.schemas.api import ChunkOut, DocumentOut, DocumentUpdate, NoteIn, UrlIn
from app.services import documents as service
from app.services import insights
from app.services.classifier import CATEGORIES

router = APIRouter(prefix="/documents", tags=["documents"])


def _out(document: Document, job: ProcessingJob | None = None, duplicate: bool = False) -> DocumentOut:
    out = DocumentOut.model_validate(document)
    out.meta = {k: v for k, v in document.meta.items() if k not in {"title_locked", "segments", "pipeline"}}
    out.duplicate = duplicate
    if job and document.status in {"queued", "processing"}:
        out.stage, out.progress = job.stage, job.progress
    return out


@router.post("/upload", status_code=202)
def upload(user: CurrentUser, db: DB, files: Annotated[list[UploadFile], File()]) -> list[dict]:
    """Queue files. One bad file does not reject the others; each gets its own result."""
    limit, results = get_settings().max_upload_mb, []
    if len(files) > 50:
        raise HTTPException(413, "Upload at most 50 files at a time")
    for f in files:
        data = f.file.read(limit * 1024 * 1024 + 1)
        try:
            name, ext, kind = validate(f.filename or "", data, limit)
            document, duplicate = service.import_bytes(db, user.id, name=name, data=data, extension=ext, kind=kind)
            results.append({"file_name": name, "document": _out(document, duplicate=duplicate), "error": None})
        except IngestionError as e:
            results.append({"file_name": f.filename, "document": None, "error": str(e)})
    return results


@router.post("/note", status_code=202)
def note(body: NoteIn, user: CurrentUser, db: DB) -> DocumentOut:
    document, duplicate = service.import_bytes(db, user.id, name=f"{body.title}.md", data=body.content.encode(),
                                               extension=".md", kind="note", title=body.title)
    return _out(document, duplicate=duplicate)


@router.post("/url", status_code=202)
def url(body: UrlIn, user: CurrentUser, db: DB) -> DocumentOut:
    try:
        data, final = web.fetch(str(body.url))
    except IngestionError as e:
        raise HTTPException(422, str(e)) from None
    document, duplicate = service.import_bytes(db, user.id, name=body.url.host or "article", data=data,
                                               extension=".html", kind="url", source_ref=final)
    return _out(document, duplicate=duplicate)


@router.post("/samples", status_code=202)
def samples(user: CurrentUser, db: DB) -> dict:
    return {"added": service.import_samples(db, user.id)}


@router.get("")
def list_documents(
    user: CurrentUser, db: DB, q: str = Query("", max_length=200), category: str = "", source_type: str = "",
    status: str = "", sort: Literal["newest", "oldest", "title"] = "newest", limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict:
    query = select(Document).where(Document.user_id == user.id)
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(or_(Document.title.ilike(like, escape="\\"), Document.file_name.ilike(like, escape="\\")))
    for column, value in ((Document.category, category), (Document.source_type, source_type), (Document.status, status)):
        if value:
            query = query.where(column == value)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    order = {"newest": Document.created_at.desc(), "oldest": Document.created_at, "title": func.lower(Document.title)}[sort]
    rows = list(db.scalars(query.order_by(order, Document.id).limit(limit).offset(offset)))
    jobs = {j.document_id: j for j in db.scalars(select(ProcessingJob).where(
        ProcessingJob.document_id.in_([d.id for d in rows])))}
    first = dict(db.execute(select(DocumentChunk.document_id, func.substr(DocumentChunk.text, 1, 260)).where(
        DocumentChunk.document_id.in_([d.id for d in rows]), DocumentChunk.position == 0)).all())
    items = [_out(d, jobs.get(d.id)) for d in rows]
    for item in items:
        item.excerpt = first.get(item.id, "")
    return {"total": total, "items": items}


@router.get("/categories")
def categories(user: CurrentUser, db: DB) -> list[str]:
    own = db.scalars(select(Document.category).where(Document.user_id == user.id, Document.category != "").distinct())
    return sorted({*CATEGORIES, *own})


@router.get("/{document_id}")
def get_document(document_id: str, user: CurrentUser, db: DB) -> dict:
    document = owned(db, Document, document_id, user)
    chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == document.id)
                        .order_by(DocumentChunk.position).limit(500))
    db.add(Interaction(user_id=user.id, document_id=document.id, kind="open"))
    db.commit()
    return {"document": _out(document), "chunks": [ChunkOut.model_validate(c) for c in chunks]}


@router.get("/{document_id}/related")
def related(document_id: str, user: CurrentUser, db: DB) -> list[dict]:
    return insights.related(db, owned(db, Document, document_id, user))


@router.get("/{document_id}/file")
def download(document_id: str, user: CurrentUser, db: DB) -> FileResponse:
    document = owned(db, Document, document_id, user)
    path = storage.resolve(document.storage_path)
    if not path.exists():
        raise HTTPException(404, "Not found")
    # Always an attachment of an opaque type: an uploaded HTML file must never run on our origin.
    return FileResponse(path, media_type="application/octet-stream", filename=document.file_name,
                        headers={"X-Content-Type-Options": "nosniff"})


@router.patch("/{document_id}")
def update(document_id: str, body: DocumentUpdate, user: CurrentUser, db: DB) -> DocumentOut:
    document = owned(db, Document, document_id, user)
    if body.title:
        document.title, document.meta = body.title, document.meta | {"title_locked": True}
    if body.tags is not None:
        document.tags = list(dict.fromkeys(t.lower() for t in body.tags))
    if body.category:
        document.category, document.category_source, document.category_confidence = body.category, "user", 1.0
        store.set_payload(user.id, document.id, {"category": body.category})
    db.commit()
    return _out(document)


@router.post("/{document_id}/reprocess", status_code=202)
def reprocess(document_id: str, user: CurrentUser, db: DB) -> DocumentOut:
    document = owned(db, Document, document_id, user)
    if document.status in {"queued", "processing"}:
        raise HTTPException(409, "The document is already being processed")
    service.requeue(db, document)
    return _out(document)


@router.delete("/{document_id}", status_code=204)
def delete(document_id: str, request: Request, user: CurrentUser, db: DB):
    document = owned(db, Document, document_id, user)
    audit(db, "document_deleted", user.id, target=document.id, ip=client_ip(request))
    service.delete_document(db, document)
