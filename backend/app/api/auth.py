from datetime import timedelta

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser, account_limit, auth_limit
from app.core.config import get_settings
from app.core.security import (
    DUMMY_HASH,
    audit,
    client_ip,
    create_access_token,
    hash_password,
    issue_token,
    token_digest,
    verify_password,
)
from app.models import AuthToken, User, UserPreference, now
from app.schemas.api import Login, PasswordChange, Register, ResetConfirm, ResetRequest, TokenOut, UserOut
from app.services.mail import send_reset

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE = "recallx_refresh"


def _session(db, response: Response, user: User) -> TokenOut:
    s = get_settings()
    lifetime = timedelta(days=s.refresh_token_days)
    token = issue_token(db, user.id, "refresh", lifetime)
    db.commit()
    # httpOnly: page scripts cannot read it. SameSite=strict: other sites cannot make the browser send it.
    response.set_cookie(COOKIE, token, max_age=int(lifetime.total_seconds()), httponly=True, samesite="strict",
                        secure=s.environment == "production", path="/api/auth")
    return TokenOut(access_token=create_access_token(user), user=UserOut.model_validate(user))


@router.post("/register", status_code=201, dependencies=[Depends(auth_limit)])
def register(body: Register, request: Request, response: Response, db: DB) -> TokenOut:
    if not get_settings().allow_registration:
        raise HTTPException(403, "New accounts are closed on this site. Ask its owner for access.")
    user = User(email=body.email.lower(), name=body.name, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An account with this e-mail already exists") from None
    db.add(UserPreference(user_id=user.id))
    audit(db, "register", user.id, ip=client_ip(request))
    return _session(db, response, user)


@router.post("/login", dependencies=[Depends(auth_limit)])
def login(body: Login, request: Request, response: Response, db: DB) -> TokenOut:
    account_limit(body.email)
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    valid = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if not user or not valid or not user.is_active:
        audit(db, "login_failed", user.id if user else None, ip=client_ip(request))
        db.commit()
        raise HTTPException(401, "Wrong e-mail or password")
    audit(db, "login", user.id, ip=client_ip(request))
    return _session(db, response, user)


def _nobody() -> Response:
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path="/api/auth")
    return response


@router.post("/refresh", response_model=TokenOut, responses={204: {"description": "Nobody is signed in"}})
def refresh(response: Response, db: DB, recallx_refresh: str | None = Cookie(None)):
    """Every page load asks "is someone signed in?". "No" is a normal answer (204), not an error. Rotating refresh tokens: each works once. Reuse means a copy leaked, so every session ends."""
    row = db.scalar(select(AuthToken).where(AuthToken.token_hash == token_digest(recallx_refresh or ""),
                                            AuthToken.kind == "refresh"))
    if not row or row.expires_at < now():
        return _nobody()
    claimed = db.execute(update(AuthToken).where(AuthToken.id == row.id, AuthToken.used_at.is_(None))
                         .values(used_at=now())).rowcount
    # Two tabs refreshing together is normal; only treat reuse after a grace period as theft.
    if not claimed and (now() - row.used_at).total_seconds() > 30:
        db.execute(delete(AuthToken).where(AuthToken.user_id == row.user_id))
        audit(db, "refresh_reuse", row.user_id)
        db.commit()
        return _nobody()
    user = db.get(User, row.user_id)
    if not user or not user.is_active:
        return _nobody()
    return _session(db, response, user)


@router.post("/logout", status_code=204)
def logout(response: Response, db: DB, recallx_refresh: str | None = Cookie(None)):
    if recallx_refresh:
        db.execute(delete(AuthToken).where(AuthToken.token_hash == token_digest(recallx_refresh)))
        db.commit()
    response.delete_cookie(COOKIE, path="/api/auth")


@router.post("/password/forgot", status_code=202, dependencies=[Depends(auth_limit)])
def forgot(body: ResetRequest, request: Request, db: DB) -> dict:
    account_limit(body.email)
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user:
        token = issue_token(db, user.id, "reset", timedelta(minutes=30))
        audit(db, "password_reset_requested", user.id, ip=client_ip(request))
        db.commit()
        send_reset(user.email, f"{get_settings().public_url}/reset-password#token={token}")
    return {"detail": "If the address has an account, a reset link is on its way."}


@router.post("/password/reset", status_code=204, dependencies=[Depends(auth_limit)])
def reset(body: ResetConfirm, request: Request, db: DB):
    row = db.scalar(select(AuthToken).where(AuthToken.token_hash == token_digest(body.token),
                                            AuthToken.kind == "reset", AuthToken.used_at.is_(None)))
    if not row or row.expires_at < now():
        raise HTTPException(400, "This reset link is invalid or has expired")
    _set_password(db, db.get(User, row.user_id), body.password)
    audit(db, "password_reset", row.user_id, ip=client_ip(request))
    db.commit()


@router.post("/password/change")
def change(body: PasswordChange, request: Request, response: Response, user: CurrentUser, db: DB) -> TokenOut:
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "The current password is wrong")
    _set_password(db, user, body.new_password)
    audit(db, "password_changed", user.id, ip=client_ip(request))
    return _session(db, response, user)


def _set_password(db, user: User, password: str) -> None:
    user.password_hash = hash_password(password)
    user.token_version += 1
    db.execute(delete(AuthToken).where(AuthToken.user_id == user.id))
