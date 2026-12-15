"""Временный пароль из бота («Забыли пароль?»): 24 часа, в базе только хеш."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.security.passwords import hash_password, verify_password
from app.core.time import utcnow
from app.models import Users

TEMP_PASSWORD_HOURS = 24
# Без похожих знаков (0/o, 1/l/i): пароль переписывают руками с телефона.
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


@dataclass(frozen=True)
class IssueResult:
    ok: bool
    password: str = ""
    sign_in: str = ""
    staff: bool = False
    expires_at: datetime | None = None
    reason: str = ""


def issue_temp_password(session: Session, telegram_id: str, now: datetime | None = None) -> IssueResult:
    now = now or utcnow()
    user = session.execute(select(Users).where(Users.telegramId == telegram_id)).scalar_one_or_none()
    if user is None:
        return IssueResult(ok=False, reason="no_account")
    if user.status.value == "BLOCKED":
        return IssueResult(ok=False, reason="blocked")
    sign_in = user.login or user.email
    if not sign_in:
        return IssueResult(ok=False, reason="no_credentials")

    password = "".join(secrets.choice(ALPHABET) for _ in range(10))
    expires_at = now + timedelta(hours=TEMP_PASSWORD_HOURS)
    user.tempPasswordHash = hash_password(password)
    user.tempPasswordExpiresAt = expires_at
    write_audit(
        session,
        actor_id=user.id,
        action="auth.temp_password",
        entity_type="user",
        entity_id=user.id,
        meta={"via": "telegram"},
    )
    return IssueResult(
        ok=True,
        password=password,
        sign_in=sign_in,
        staff=user.isOwner or bool(user.user_roles),
        expires_at=expires_at,
    )


def temp_password_matches(user: Users, plain: str, now: datetime | None = None) -> bool:
    now = now or utcnow()
    if not user.tempPasswordHash or not user.tempPasswordExpiresAt:
        return False
    if user.tempPasswordExpiresAt <= now:
        return False
    return verify_password(plain, user.tempPasswordHash)
