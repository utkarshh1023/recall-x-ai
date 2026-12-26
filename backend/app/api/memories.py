from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import or_, select

from app.api.deps import DB, CurrentUser, owned
from app.memory import engine
from app.models import Document, DocumentChunk, Memory, MemoryLink
from app.schemas.api import MemoryIn, MemoryOut, MemoryUpdate, MergeIn, SupersedeIn

router = APIRouter(prefix="/memories", tags=["memories"])


def _out(db, memories: list[Memory], duplicates: list[str] | None = None) -> list[MemoryOut]:
    ids = [m.id for m in memories]
    titles = dict(db.execute(select(Document.id, Document.title).where(
        Document.id.in_({s.document_id for m in memories for s in m.sources}))).all())
    links: dict[str, list] = {i: [] for i in ids}
    rows = list(db.scalars(select(MemoryLink).where(or_(MemoryLink.a_id.in_(ids), MemoryLink.b_id.in_(ids)))))
    contents = dict(db.execute(select(Memory.id, Memory.content).where(
        Memory.id.in_({i for r in rows for i in (r.a_id, r.b_id)}))).all())
    for r in rows:
        for here, there in ((r.a_id, r.b_id), (r.b_id, r.a_id)):
            if here in links:
                links[here].append({"id": there, "content": contents[there], "similarity": round(r.similarity, 3)})
    return [MemoryOut(**{k: getattr(m, k) for k in MemoryOut.model_fields if k not in {"sources", "links", "duplicates"}},
                      sources=[{"document_id": s.document_id, "title": titles.get(s.document_id, ""), "quote": s.quote}
                               for s in m.sources],
                      links=sorted(links[m.id], key=lambda x: -x["similarity"])[:5], duplicates=duplicates or [])
            for m in memories]


@router.get("")
def list_memories(user: CurrentUser, db: DB, status: str = "", kind: str = "", q: str = Query("", max_length=200)) -> list[MemoryOut]:
    query = select(Memory).where(Memory.user_id == user.id)
    if status:
        query = query.where(Memory.status == status)
    if kind:
        query = query.where(Memory.kind == kind)
    if q:
        query = query.where(Memory.content.icontains(q, autoescape=True))
    return _out(db, list(db.scalars(query.order_by(Memory.updated_at.desc()).limit(500))))


@router.post("", status_code=201)
def create(body: MemoryIn, user: CurrentUser, db: DB) -> MemoryOut:
    sources = []
    if body.chunk_id:
        chunk = owned(db, DocumentChunk, body.chunk_id, user)
        sources = [{"document_id": chunk.document_id, "chunk_id": chunk.id, "quote": chunk.text[:500]}]
    memory, duplicates = engine.create(db, user.id, body.kind, body.content, project=body.project, sources=sources)
    db.commit()
    return _out(db, [memory], duplicates)[0]


@router.get("/duplicates")
def duplicates(user: CurrentUser, db: DB) -> list[list[MemoryOut]]:
    return [_out(db, group) for group in engine.duplicate_groups(db, user.id)]


@router.post("/merge")
def merge(body: MergeIn, user: CurrentUser, db: DB) -> MemoryOut:
    keep = owned(db, Memory, body.keep_id, user)
    others = [owned(db, Memory, i, user) for i in dict.fromkeys(body.other_ids) if i != keep.id]
    if not others:
        raise HTTPException(400, "Choose at least two different memories")
    engine.merge(db, keep, others, body.content)
    db.commit()
    return _out(db, [keep])[0]


@router.patch("/{memory_id}")
def update(memory_id: str, body: MemoryUpdate, user: CurrentUser, db: DB) -> MemoryOut:
    memory = owned(db, Memory, memory_id, user)
    found = engine.update(db, memory, body.model_dump(exclude_unset=True, exclude_none=True))
    db.commit()
    return _out(db, [memory], found)[0]


@router.post("/{memory_id}/approve")
def approve(memory_id: str, user: CurrentUser, db: DB) -> MemoryOut:
    memory = owned(db, Memory, memory_id, user)
    found = engine.approve(db, memory)
    db.commit()
    return _out(db, [memory], found)[0]


@router.post("/{memory_id}/supersede", status_code=201)
def supersede(memory_id: str, body: SupersedeIn, user: CurrentUser, db: DB) -> MemoryOut:
    new = engine.supersede(db, owned(db, Memory, memory_id, user), body.content)
    db.commit()
    return _out(db, [new])[0]


@router.delete("/{memory_id}", status_code=204)
def delete(memory_id: str, user: CurrentUser, db: DB):
    engine.remove(db, owned(db, Memory, memory_id, user))
    db.commit()
