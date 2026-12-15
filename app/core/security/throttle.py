"""Защита входа по паролю от перебора.

Считаем промахи по адресу почты, а не по IP: у организаторов общий Wi-Fi, а
перебирают конкретный адрес. Пять попыток на пятнадцать минут; вход через
Telegram при этом остаётся доступен.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.models import LoginAttempts

MAX_ATTEMPTS = 5
WINDOW_MINUTES = 15


@dataclass(frozen=True)
class ThrottleState:
    blocked: bool
    left: int
    minutes: int


def _window_start(now: datetime) -> datetime:
    return now - timedelta(minutes=WINDOW_MINUTES)


def check_throttle(session: Session, email: str, now: datetime | None = None) -> ThrottleState:
    now = now or utcnow()
    attempts = (
        session.execute(
            select(LoginAttempts.createdAt)
            .where(LoginAttempts.email == email, LoginAttempts.createdAt >= _window_start(now))
            .order_by(LoginAttempts.createdAt)
        )
        .scalars()
        .all()
    )
    if len(attempts) < MAX_ATTEMPTS:
        return ThrottleState(False, MAX_ATTEMPTS - len(attempts), 0)
    free_at = attempts[0] + timedelta(minutes=WINDOW_MINUTES)
    minutes = max(1, math.ceil((free_at - now).total_seconds() / 60))
    return ThrottleState(True, 0, minutes)


def record_miss(session: Session, email: str, ip: str | None) -> None:
    session.add(LoginAttempts(id=new_cuid(), email=email, ip=ip))


def clear_misses(session: Session, email: str) -> None:
    session.execute(delete(LoginAttempts).where(LoginAttempts.email == email))


def forget_old_attempts(session: Session, now: datetime | None = None) -> None:
    now = now or utcnow()
    session.execute(delete(LoginAttempts).where(LoginAttempts.createdAt < now - timedelta(days=1)))
