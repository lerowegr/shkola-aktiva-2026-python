"""Напоминания о дедлайне анкеты.

Раз в минуту досоздаются уведомления; ключ с датой допускает перенос дедлайна.
Напоминания о ЦО, собеседованиях и участии регистрируются в своих доменных
тикетах (13, 15, 18) через реестр заданий worker.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.core.serialization import js_iso
from app.core.time import msk_format, utcnow
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.stages import stage_state
from app.models import Applications, Notifications, Seasons, Stagekind, Stages, UserRoles, Users, Userstatus

DAY = timedelta(days=1)


def within_day(date: datetime, now: datetime) -> bool:
    left = date - now
    return timedelta(0) < left <= DAY


def materialize_application_deadline(session: Session, now: datetime | None = None) -> int:
    now = now or utcnow()
    stage = session.execute(
        select(Stages)
        .join(Seasons, Seasons.id == Stages.seasonId)
        .where(Stages.kind == Stagekind.APPLICATION, Seasons.isCurrent.is_(True))
        .limit(1)
    ).scalar_one_or_none()
    if (
        stage is None
        or stage.closesAt is None
        or stage_state(stage, now) != "open"
        or not within_day(stage.closesAt, now)
    ):
        return 0

    key = f"application-deadline:{stage.id}:{js_iso(stage.closesAt)}:24h"
    deadline = msk_format(stage.closesAt, "d MMMM, HH:mm")
    user_ids = (
        session.execute(
            select(Users.id).where(
                Users.status == Userstatus.ACTIVE,
                Users.isOwner.is_(False),
                ~exists().where(UserRoles.userId == Users.id),
                ~exists().where(
                    Applications.userId == Users.id,
                    Applications.seasonId == stage.seasonId,
                    Applications.status == "SUBMITTED",
                ),
                ~exists().where(Notifications.userId == Users.id, Notifications.key == key),
            )
        )
        .scalars()
        .all()
    )

    return notify(
        session,
        [
            NotifyInput(
                user_id=user_id,
                category="SELECTION",
                title="Не забудь отправить анкету и домашнее задание",
                body=(
                    "До дедлайна осталось не больше суток. Дозаполни анкету, добавь домашнее задание "
                    f"и отправь всё до {deadline} по Москве. "
                    "Сохранённый черновик ещё не считается отправленной анкетой."
                ),
                url="/cabinet/application",
                key=key,
            )
            for user_id in user_ids
        ],
        NotifyOptions(now=now),
    )
