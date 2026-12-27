"""Users, sign-in with a password, and sessions. Only the SHA-256 of a session token is stored."""

import hashlib
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import DateTime, FetchedValue, case, delete, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from ...config import settings
from ...db import Base, session_scope
from ..audit import service as audit

COOKIE = "tradeflow_session"
SESSION_LENGTH = timedelta(hours=12)
MAX_WRONG, LOCKED_FOR = 5, timedelta(minutes=15)
MIN_PASSWORD, MAX_PASSWORD = 12, 200
ROLES = ("operator", "admin")

_hasher = PasswordHasher()  # Argon2id with 64 MB of memory; routes.py limits how many run at once


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=FetchedValue())
    company_id: Mapped[uuid.UUID]
    email: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[str]
    failed_logins: Mapped[int] = mapped_column(server_default=FetchedValue())
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserSession(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    company_id: uuid.UUID
    email: str
    role: str


class UserRefused(Exception):  # noqa: N818
    """No user was made; the text is for the person who asked."""


def sign_in(email: str, password: str) -> tuple[CurrentUser, str] | None:
    """The user and a new session token. None for a wrong password, an unknown e-mail and a locked account alike."""
    # The attempt is counted before the password is looked at. So parallel guesses cannot get past the limit, and no
    # connection or lock is held during the slow hash.
    attempts = case((User.locked_until.is_not(None), 1), else_=User.failed_logins + 1)  # an old lock has ended
    with session_scope() as session:
        user = session.scalars(
            update(User)
            .where(func.lower(User.email) == func.lower(email.strip()),
                   or_(User.locked_until.is_(None), User.locked_until <= func.now()))
            .values(failed_logins=attempts, locked_until=case((attempts >= MAX_WRONG, func.now() + LOCKED_FOR)))
            .returning(User), execution_options={"synchronize_session": False},
        ).one_or_none()
    if not _matches(user.password_hash if user else _hash_of_nothing(), password) or user is None:
        if user:
            with session_scope() as session:
                audit.record(
                    session, action="sign_in.locked" if user.locked_until else "sign_in.failed", actor="unknown person",
                    company_id=user.company_id, after={"email": user.email, "wrong_attempts": user.failed_logins})
        return None
    with session_scope() as session:
        session.execute(update(User).where(User.id == user.id).values(failed_logins=0, locked_until=None))
        session.execute(delete(UserSession).where(UserSession.expires_at <= func.now()))
        return CurrentUser(user.id, user.company_id, user.email, user.role), start_session(session, user.id)


def start_session(session: Session, user_id: uuid.UUID) -> str:
    token = secrets.token_urlsafe(32)
    session.add(UserSession(token_hash=_token_hash(token), user_id=user_id, expires_at=func.now() + SESSION_LENGTH))
    return token


def start_demo() -> tuple[CurrentUser, str]:
    """A new visitor of the public demo: a user in an empty company, so that visitors never see each other's files."""
    with session_scope() as session:
        company = session.scalar(text("INSERT INTO companies (name) VALUES ('Demo visitor') RETURNING id"))
        user = create_user(session, company, f"visitor-{secrets.token_hex(8)}@demo.example.test",
                           secrets.token_urlsafe(32), "operator")  # nobody knows the password: the visit is the session
        return user, start_session(session, user.id)


def sign_out(token: str) -> None:
    with session_scope() as session:
        session.execute(delete(UserSession).where(UserSession.token_hash == _token_hash(token)))


def current_user(request: Request) -> CurrentUser:
    # its own short session: the one of the route would stay busy while a slow upload arrives
    with session_scope() as session:
        row = session.execute(
            select(User.id, User.company_id, User.email, User.role)
            .join(UserSession, UserSession.user_id == User.id)
            .where(UserSession.token_hash == _token_hash(request.cookies.get(COOKIE, "")),
                   UserSession.expires_at > func.now())
        ).one_or_none()
    if row is None:
        raise HTTPException(401, "Sign in first.")
    return CurrentUser(*row)


def current_admin(user: Annotated[CurrentUser, Depends(current_user)]) -> CurrentUser:
    if user.role != "admin":
        raise HTTPException(403, "Only an admin can do this.")
    return user


def check_origin(request: Request) -> None:
    """Another website can make a browser send a request with our cookie, but not hide where it comes from."""
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("origin") not in settings.web_origins:
        raise HTTPException(403, "This request did not come from the TradeFlow web app.")


def create_user(session: Session, company_id: uuid.UUID, email: str, password: str, role: str,
                actor: CurrentUser | None = None) -> CurrentUser:
    """actor None: made from the command line."""
    email = email.strip().lower()
    if len(email) > 254 or not email.isprintable() or not re.fullmatch(r"[^@\s]+@[^@\s]+", email):
        raise UserRefused("Give a complete e-mail address.")
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise UserRefused(f"The password must have {MIN_PASSWORD} to {MAX_PASSWORD} characters.")
    user = User(company_id=company_id, email=email, password_hash=_hasher.hash(password), role=role)
    try:
        with session.begin_nested():
            session.add(user)
    except IntegrityError as error:
        raise UserRefused("This e-mail address cannot be used.") from error
    audit.record(session, action="user.created", actor=actor.email if actor else "command line", company_id=company_id,
                 user_id=actor and actor.id, after={"email": email, "role": role})
    return CurrentUser(user.id, company_id, email, role)


def email_of(session: Session, user_id: uuid.UUID) -> str:
    return session.get_one(User, user_id).email


def _matches(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


@lru_cache
def _hash_of_nothing() -> str:
    """Compared when there is no account, so that this takes as long as a wrong password."""
    return _hasher.hash(secrets.token_urlsafe(32))


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "surrogateescape")).hexdigest()
