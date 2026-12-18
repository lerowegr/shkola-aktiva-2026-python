"""Свой ник: проверка, уникальность без учёта регистра, пауза между сменами."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.domain.profile.display import nickname_error, normalize_nickname
from app.models import Users

CHANGE_PAUSE = timedelta(days=7)


@dataclass(frozen=True)
class NicknameResult:
    ok: bool
    message: str | None = None


def set_nickname(session: Session, user_id: str, nickname: str, now: datetime | None = None) -> NicknameResult:
    now = now or utcnow()
    problem = nickname_error(nickname)
    if problem:
        return NicknameResult(ok=False, message=problem)

    trimmed = nickname.strip()
    norm = normalize_nickname(trimmed)

    user = session.execute(select(Users.nicknameNorm, Users.nicknameChangedAt).where(Users.id == user_id)).first()
    if user is None:
        return NicknameResult(ok=False, message="Войдите заново.")
    if user.nicknameNorm == norm:
        return NicknameResult(ok=True)
    if user.nicknameChangedAt and now - user.nicknameChangedAt < CHANGE_PAUSE:
        return NicknameResult(ok=False, message="Ник можно менять раз в 7 дней.")

    taken = session.execute(select(Users.id).where(Users.nicknameNorm == norm)).scalar_one_or_none()
    if taken and taken != user_id:
        return NicknameResult(ok=False, message="Этот ник уже занят.")

    person = session.get(Users, user_id)
    assert person is not None
    person.nickname = trimmed
    person.nicknameNorm = norm
    person.nicknameChangedAt = now
    session.flush()
    return NicknameResult(ok=True)


def reset_nickname(session: Session, user_id: str) -> NicknameResult:
    user = session.get(Users, user_id)
    if user is None:
        return NicknameResult(ok=False, message="Человек не найден.")
    if not user.nickname:
        return NicknameResult(ok=False, message="Ника и так нет.")
    user.nickname = None
    user.nicknameNorm = None
    user.nicknameChangedAt = None
    session.flush()
    return NicknameResult(ok=True)
