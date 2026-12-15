"""Приглашения организаторов: одноразовая ссылка на неделю, в базе хеш."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.core.security.passwords import hash_password
from app.core.time import utcnow
from app.domain.auth.password_rules import password_problem
from app.models import StaffInvites, Users

INVITE_TTL_DAYS = 7


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_invite(session: Session, user_id: str, created_by_id: str | None) -> str:
    token = secrets.token_urlsafe(32)
    now = utcnow()
    # Действует только последняя ссылка.
    session.execute(
        update(StaffInvites).where(StaffInvites.userId == user_id, StaffInvites.usedAt.is_(None)).values(usedAt=now)
    )
    session.add(
        StaffInvites(
            tokenHash=hash_token(token),
            userId=user_id,
            createdById=created_by_id,
            expiresAt=now + timedelta(days=INVITE_TTL_DAYS),
        )
    )
    session.flush()
    return token


@dataclass(frozen=True)
class InviteCheck:
    ok: bool
    user_id: str = ""
    email: str | None = None
    name: str | None = None
    reason: Literal["not_found", "used", "expired"] | None = None


def check_invite(session: Session, token: str) -> InviteCheck:
    row = session.execute(
        select(StaffInvites, Users)
        .join(Users, Users.id == StaffInvites.userId)
        .where(StaffInvites.tokenHash == hash_token(token))
    ).first()
    if row is None:
        return InviteCheck(ok=False, reason="not_found")
    invite, user = row
    if user.status.value == "BLOCKED":
        return InviteCheck(ok=False, reason="not_found")
    if invite.usedAt is not None:
        return InviteCheck(ok=False, reason="used")
    if invite.expiresAt <= utcnow():
        return InviteCheck(ok=False, reason="expired")
    name = " ".join(part for part in (user.firstName, user.lastName) if part) or None
    return InviteCheck(ok=True, user_id=invite.userId, email=user.email, name=name)


@dataclass(frozen=True)
class AcceptResult:
    ok: bool
    user_id: str = ""
    reason: Literal["not_found", "used", "expired", "weak"] | None = None
    message: str | None = None


def accept_invite(session: Session, token: str, password: str) -> AcceptResult:
    check = check_invite(session, token)
    if not check.ok:
        return AcceptResult(ok=False, reason=check.reason)

    problem = password_problem(password, {"email": check.email})
    if problem:
        return AcceptResult(ok=False, reason="weak", message=problem)

    password_hash = hash_password(password)
    # Гасим приглашение условием usedAt is null: второе принятие не перезапишет пароль.
    result = session.execute(
        update(StaffInvites)
        .where(StaffInvites.tokenHash == hash_token(token), StaffInvites.usedAt.is_(None))
        .values(usedAt=utcnow())
    )
    changed = result.rowcount if isinstance(result, CursorResult) else 0
    if changed == 0:
        return AcceptResult(ok=False, reason="used")

    session.execute(
        update(Users).where(Users.id == check.user_id).values(passwordHash=password_hash, passwordSetAt=utcnow())
    )
    return AcceptResult(ok=True, user_id=check.user_id)
