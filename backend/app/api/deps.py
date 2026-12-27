from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import client_ip, current_user
from app.llm.providers import ChatProvider, LLMError, get_llm
from app.models import ModelConfiguration, User, UserPreference

DB = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(current_user)]


def owned[T](db: Session, model: type[T], item_id: str, user: User) -> T:
    """The only way routes load a row by id. Another user's row looks exactly like a missing one."""
    row = db.get(model, item_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Not found")
    return row


def preferences(db: Session, user: User) -> UserPreference:
    row = db.get(UserPreference, user.id)
    if not row:
        row = UserPreference(user_id=user.id)
        db.add(row)
        db.commit()
    return row


def user_llm(db: Session, user: User) -> ChatProvider | None:
    config_id = preferences(db, user).model_config_id
    config = db.get(ModelConfiguration, config_id) if config_id else None
    try:
        return get_llm(config.provider, config.model) if config else get_llm()
    except LLMError as e:
        raise HTTPException(503, str(e)) from None


def _attempt(key: str) -> None:
    if not ratelimit.allowed(key, get_settings().auth_rate_limit_per_minute):
        raise HTTPException(429, "Too many attempts. Wait a minute and try again.", headers={"Retry-After": "60"})


def auth_limit(request: Request) -> None:
    _attempt(f"auth:{client_ip(request)}")


def account_limit(email: str) -> None:
    """Per account as well: an attacker can use many addresses, or invent them where a proxy passes the header on."""
    _attempt(f"account:{email.lower()}")
