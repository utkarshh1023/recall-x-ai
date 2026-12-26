import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.models import AuditLog, AuthToken, User

ALGORITHM = "HS256"
bearer = HTTPBearer(auto_error=False)


def _prehash(password: str) -> bytes:
    # bcrypt only reads 72 bytes; hashing first keeps the whole password significant.
    return hashlib.sha256(password.encode()).hexdigest().encode()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_prehash(password), bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(_prehash(password), hashed.encode())


# Compared against when the e-mail is unknown, so login timing does not reveal who has an account.
DUMMY_HASH = hash_password(secrets.token_hex(8))


def create_access_token(user: User) -> str:
    s = get_settings()
    issued = datetime.now(UTC)
    payload = {"sub": user.id, "ver": user.token_version, "type": "access", "iat": issued,
               "exp": issued + timedelta(minutes=s.access_token_minutes)}
    return jwt.encode(payload, s.secret_key, algorithm=ALGORITHM)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, user_id: str, kind: str, lifetime: timedelta) -> str:
    token = secrets.token_urlsafe(48)
    db.add(AuthToken(user_id=user_id, kind=kind, token_hash=token_digest(token),
                     expires_at=datetime.now(UTC) + lifetime))
    return token


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)
) -> User:
    error = HTTPException(401, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    if not credentials:
        raise error
    try:
        claims = jwt.decode(credentials.credentials, get_settings().secret_key, algorithms=[ALGORITHM],
                            options={"require": ["exp", "sub"]})
    except jwt.PyJWTError:
        raise error from None
    user = db.get(User, claims["sub"])
    if not user or not user.is_active or claims.get("type") != "access" or claims.get("ver") != user.token_version:
        raise error
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required")
    return user


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def audit(db: Session, action: str, user_id: str | None = None, target: str = "", ip: str = "") -> None:
    db.add(AuditLog(user_id=user_id, action=action, target=target, ip=ip))
