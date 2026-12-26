from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import DB, CurrentUser, owned
from app.knowledge_graph import service
from app.models import Document, DocumentChunk, Entity, EntityMention

router = APIRouter(prefix="/graph", tags=["knowledge graph"])


@router.get("")
def graph(user: CurrentUser, db: DB, focus: str | None = None, depth: int = Query(1, ge=1, le=3),
          kinds: Annotated[list[str] | None, Query()] = None, limit: int = Query(50, ge=5, le=200),
          cooccurrence: bool = True) -> dict:
    if focus:
        owned(db, Entity, focus, user)
    return service.graph(db, user.id, focus=focus, depth=depth, kinds=kinds, limit=limit, include_cooccurrence=cooccurrence)


@router.get("/entities")
def entities(user: CurrentUser, db: DB, q: str = Query(min_length=1, max_length=100)) -> list[dict]:
    rows = db.scalars(select(Entity).where(Entity.user_id == user.id, Entity.name.icontains(q, autoescape=True))
                      .order_by(Entity.name).limit(15))
    return [{"id": e.id, "name": e.name, "kind": e.kind} for e in rows]


@router.get("/entities/{entity_id}")
def entity(entity_id: str, user: CurrentUser, db: DB) -> dict:
    e = owned(db, Entity, entity_id, user)
    rows = db.execute(select(Document, DocumentChunk.text).join(DocumentChunk, DocumentChunk.document_id == Document.id)
                      .join(EntityMention, EntityMention.chunk_id == DocumentChunk.id)
                      .where(EntityMention.entity_id == e.id).order_by(Document.created_at.desc()).limit(30))
    documents: dict[str, dict] = {}
    for d, text in rows:
        documents.setdefault(d.id, {"id": d.id, "title": d.title, "snippet": text[:240]})
    return {"id": e.id, "name": e.name, "kind": e.kind, "aliases": e.aliases, "documents": list(documents.values())[:10]}


@router.get("/path")
def path(user: CurrentUser, db: DB, a: str, b: str) -> list[dict]:
    owned(db, Entity, a, user)
    owned(db, Entity, b, user)
    ids = service.shortest_path(db, user.id, a, b)
    rows = {e.id: e for e in db.scalars(select(Entity).where(Entity.id.in_(ids)))}
    return [{"id": i, "name": rows[i].name, "kind": rows[i].kind} for i in ids]
