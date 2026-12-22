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
from app.core.time import as_utc, msk_format, utcnow
from app.domain.assessment.rules import place_line, read_place
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.stages import stage_state
from app.models import (
    Applications,
    AssessmentGroups,
    AssessmentMembers,
    Notifications,
    Seasons,
    Stagekind,
    Stages,
    UserRoles,
    Users,
    Userstatus,
)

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


def materialize_assessment_reminders(session: Session, now: datetime | None = None) -> int:
    """Напоминание о центре оценки за сутки по опубликованному снимку места."""
    now = as_utc(now or utcnow()).replace(tzinfo=None)
    rows = session.execute(
        select(AssessmentGroups, AssessmentMembers, Applications)
        .join(Seasons, Seasons.id == AssessmentGroups.seasonId)
        .join(AssessmentMembers, AssessmentMembers.groupId == AssessmentGroups.id)
        .join(Applications, Applications.id == AssessmentMembers.applicationId)
        .join(Users, Users.id == Applications.userId)
        .where(
            Seasons.isCurrent.is_(True),
            AssessmentGroups.notifiedAt.is_not(None),
            Applications.status == "SUBMITTED",
            Users.status == Userstatus.ACTIVE,
        )
    ).all()
    inputs: list[NotifyInput] = []
    for group, _member, application in rows:
        place = read_place(group.notified)
        raw_starts = place.get("startsAt") if place else None
        if not place or not isinstance(raw_starts, str) or not raw_starts:
            continue
        try:
            starts_at = as_utc(raw_starts).replace(tzinfo=None)
        except (TypeError, ValueError):
            continue
        if not within_day(starts_at, now):
            continue
        when = f"{msk_format(starts_at, 'd MMMM')} в {msk_format(starts_at, 'HH:mm')}"
        body = " ".join(
            part for part in (f"Центр оценки — {when} по Москве.", place_line(place), place.get("note") or "") if part
        )
        inputs.append(
            NotifyInput(
                user_id=application.userId,
                category="SELECTION",
                title="Напоминание о центре оценки",
                body=body,
                url="/cabinet",
                key=f"assessment:{group.id}:{js_iso(starts_at)}:24h",
            )
        )
    return notify(session, inputs, NotifyOptions(now=now))
