import secrets
from datetime import timedelta, timezone

from fastapi import HTTPException, Request, Response, status
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from .models import SessionToken, User, now_utc

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
COOKIE_NAME = "support_session"


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return pwd_context.verify(password, hashed)


def create_session(db: Session, user: User, response: Response) -> None:
    token = secrets.token_urlsafe(48)
    db.add(SessionToken(token=token, user_id=user.id, expires_at=now_utc() + timedelta(hours=12)))
    response.set_cookie(
        COOKIE_NAME,
        token,
        httponly=True,
        secure=False,
        samesite="lax",
        max_age=12 * 60 * 60,
    )


def clear_session(db: Session, request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        db.query(SessionToken).filter(SessionToken.token == token).delete()
    response.delete_cookie(COOKIE_NAME)


def user_from_request(db: Session, request: Request) -> User | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    session = db.get(SessionToken, token)
    expires_at = session.expires_at if session else None
    if expires_at and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if not session or expires_at < now_utc() or not session.user.is_active:
        return None
    return session.user


def require_password_strength(password: str) -> None:
    if len(password) < 10 or password.lower() == password or not any(c.isdigit() for c in password):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Password must be at least 10 characters with uppercase and a number.")
