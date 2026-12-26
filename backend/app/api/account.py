import shutil

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, select

from app.api.auth import COOKIE
from app.api.deps import DB, CurrentUser, preferences
from app.core.config import get_settings
from app.core.security import admin_user, audit, client_ip, verify_password
from app.embeddings import store
from app.embeddings.engine import get_embedder, get_reranker
from app.llm.providers import available_providers
from app.models import (
    AuditLog,
    Conversation,
    Document,
    DocumentChunk,
    Memory,
    Message,
    ModelConfiguration,
    SearchHistory,
    User,
)
from app.schemas.api import ModelIn, PasswordConfirm, PreferencesIn, ProfileUpdate, UserOut
from app.services.documents import queue_depth

router = APIRouter()
PREFERENCES = ("use_memories_in_chat", "save_search_history", "history_retention_days")


@router.get("/account", tags=["account"])
def me(user: CurrentUser) -> UserOut:
    return user


@router.patch("/account", tags=["account"])
def update_profile(body: ProfileUpdate, user: CurrentUser, db: DB) -> UserOut:
    user.name = body.name
    db.commit()
    return user


@router.get("/account/export", tags=["account"])
def export(user: CurrentUser, db: DB, request: Request) -> JSONResponse:
    """Everything stored about the user, as JSON. Original files download from the library."""
    def rows(model, *fields):
        return [{f: getattr(r, f) for f in fields} for r in db.scalars(select(model).where(model.user_id == user.id))]
    payload = {
        "account": UserOut.model_validate(user), "preferences": {k: getattr(preferences(db, user), k) for k in PREFERENCES},
        "documents": rows(Document, "id", "title", "file_name", "source_type", "source_ref", "category", "tags", "keywords", "created_at"),
        "passages": rows(DocumentChunk, "document_id", "position", "heading", "page", "text"),
        "memories": rows(Memory, "id", "kind", "content", "project", "status", "confidence", "origin", "created_at"),
        "conversations": rows(Conversation, "id", "title", "created_at"),
        "messages": rows(Message, "conversation_id", "role", "content", "created_at"),
        "search_history": rows(SearchHistory, "query", "origin", "created_at")}
    audit(db, "data_exported", user.id, ip=client_ip(request))
    db.commit()
    return JSONResponse(jsonable_encoder(payload), headers={"Content-Disposition": 'attachment; filename="recallx-export.json"'})


@router.post("/account/delete", status_code=204, tags=["account"])
def delete_account(body: PasswordConfirm, request: Request, response: Response, user: CurrentUser, db: DB):
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(400, "The password is wrong")
    for kind in ("chunks", "memories"):
        store.delete(kind, user.id)
    audit(db, "account_deleted", user.id, ip=client_ip(request))
    db.execute(delete(User).where(User.id == user.id))
    db.commit()
    shutil.rmtree(get_settings().upload_dir / user.id, ignore_errors=True)
    response.delete_cookie(COOKIE, path="/api/auth")


@router.get("/settings", tags=["settings"])
def settings(user: CurrentUser, db: DB) -> dict:
    s, p = get_settings(), preferences(db, user)
    chosen = db.get(ModelConfiguration, p.model_config_id) if p.model_config_id else None
    return {"preferences": {k: getattr(p, k) for k in PREFERENCES},
            "model": {"provider": chosen.provider if chosen else s.llm_provider,
                      "model": chosen.model if chosen else s.llm_model, "is_default": chosen is None},
            "providers": available_providers(), "embedding_model": get_embedder().version,
            "reranker_model": get_reranker().version, "max_upload_mb": s.max_upload_mb}


@router.patch("/settings", tags=["settings"])
def update_settings(body: PreferencesIn, user: CurrentUser, db: DB) -> dict:
    p = preferences(db, user)
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(p, key, value)
    db.commit()
    return settings(user, db)


@router.put("/settings/model", tags=["settings"])
def set_model(body: ModelIn, user: CurrentUser, db: DB) -> dict:
    if body.provider not in available_providers():
        raise HTTPException(400, "That provider is not configured on this server")
    if body.provider != "extractive" and not body.model:
        raise HTTPException(422, "Enter a model name")
    p = preferences(db, user)
    db.execute(delete(ModelConfiguration).where(ModelConfiguration.user_id == user.id))
    config = ModelConfiguration(user_id=user.id, provider=body.provider, model=body.model)
    db.add(config)
    db.flush()
    p.model_config_id = config.id
    db.commit()
    return settings(user, db)


@router.get("/admin/overview", tags=["admin"], dependencies=[Depends(admin_user)])
def admin_overview(db: DB) -> dict:
    """Operational numbers and security events only. Administrators cannot read users' content."""
    logs = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(100))
    return {"users": db.scalar(select(func.count()).select_from(User)),
            "documents": db.scalar(select(func.count()).select_from(Document)), "queue_depth": queue_depth(db),
            "audit": [{"action": a.action, "user_id": a.user_id, "target": a.target, "ip": a.ip, "at": a.created_at} for a in logs]}
