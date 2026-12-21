"""Рассылки по сегментам: кому, предпросмотр и отправка.

Уходят уведомлением категории «Важное»: в колокольчик и во все каналы,
которые человек не выключил. Заблокированным — никогда.
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from typing import Literal

from sqlalchemy import ColumnElement, exists, or_, select
from sqlalchemy.orm import Session

from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.participation import DEFAULT_ARRIVAL_OPTIONS
from app.models import (
    Applications,
    Applicationstatus,
    Assessmentanswer,
    AssessmentInvites,
    Decisionoutcome,
    InterviewBookings,
    Participation,
    StageDecisions,
    Stagekind,
    Submissions,
    UserRoles,
    Users,
    Userstatus,
)

SEGMENTS: dict[str, str] = {
    "candidates": "Все кандидаты",
    "drafts": "Начали анкету, но не отправили",
    "submitted": "Отправили анкету",
    "homework_submitted": "Сдали домашнее задание",
    "in_assessment": "Придут на центр оценки (ответили «буду» или «резервный день»)",
    "no_assessment": "Отправили анкету, но не ответили на приглашение на ЦО",
    "not_booked": "Отправили анкету, но не записались на собеседование",
    "booked": "Записаны на собеседование",
    "sha_arrival": "Прошли на ША — подтвердить приезд",
    "sha_message": "Прошли на ША — отправить сообщение",
    "sha_test": "Прошли на ША — отправить тест",
    "sha_participation": "Прошли на ША — отправить анкету участника",
    "accepted": "Прошли отбор (итоги опубликованы)",
    "rejected": "Не прошли отбор",
    "staff": "Организаторы",
}

Segment = Literal[
    "candidates",
    "drafts",
    "submitted",
    "homework_submitted",
    "in_assessment",
    "no_assessment",
    "not_booked",
    "booked",
    "sha_arrival",
    "sha_message",
    "sha_test",
    "sha_participation",
    "accepted",
    "rejected",
    "staff",
]

SEGMENT_KEYS: tuple[str, ...] = tuple(SEGMENTS)
ARRIVAL_KEY_PREFIX = "sha-arrival:"


def arrival_poll_key_prefix(season_id: str) -> str:
    return f"{ARRIVAL_KEY_PREFIX}{season_id}:"


def _published(outcome: Decisionoutcome) -> ColumnElement[bool]:
    return exists().where(
        StageDecisions.applicationId == Applications.id,
        StageDecisions.stageKind == Stagekind.INTERVIEW,
        StageDecisions.outcome == outcome,
        StageDecisions.publishedAt.is_not(None),
    )


def _sha_accepted() -> ColumnElement[bool]:
    return (Applications.status == Applicationstatus.SUBMITTED) & exists().where(
        StageDecisions.applicationId == Applications.id,
        StageDecisions.stageKind == Stagekind.INTERVIEW,
        StageDecisions.outcome == Decisionoutcome.PASSED,
    )


def _application_condition(season_id: str, segment: str) -> ColumnElement[bool]:
    if segment == "drafts":
        return Applications.status == Applicationstatus.DRAFT
    if segment == "submitted":
        return Applications.status == Applicationstatus.SUBMITTED
    if segment == "homework_submitted":
        return exists().where(
            Submissions.applicationId == Applications.id,
            Submissions.stageKind == Stagekind.HOMEWORK,
            Submissions.replacedAt.is_(None),
        )
    if segment == "in_assessment":
        return exists().where(
            AssessmentInvites.applicationId == Applications.id,
            AssessmentInvites.answer.in_([Assessmentanswer.GOING, Assessmentanswer.RESERVE]),
            AssessmentInvites.reserveQueued.is_(False),
        )
    if segment == "no_assessment":
        return (Applications.status == Applicationstatus.SUBMITTED) & ~exists().where(
            AssessmentInvites.applicationId == Applications.id,
            AssessmentInvites.answer.is_not(None),
        )
    if segment == "not_booked":
        return (Applications.status == Applicationstatus.SUBMITTED) & ~exists().where(
            InterviewBookings.applicationId == Applications.id,
            InterviewBookings.cancelledAt.is_(None),
        )
    if segment == "booked":
        return exists().where(
            InterviewBookings.applicationId == Applications.id,
            InterviewBookings.cancelledAt.is_(None),
        )
    if segment in {"sha_arrival", "sha_message", "sha_test"}:
        return _sha_accepted()
    if segment == "sha_participation":
        return _sha_accepted() & ~exists().where(Participation.applicationId == Applications.id)
    if segment == "accepted":
        return _published(Decisionoutcome.PASSED)
    if segment == "rejected":
        return _published(Decisionoutcome.REJECTED)
    return Applications.id.is_not(None)


def segment_user_ids(session: Session, season_id: str, segment: str) -> list[str]:
    if segment not in SEGMENTS:
        raise ValueError(f"Неизвестный сегмент: {segment}")

    if segment == "staff":
        rows = session.execute(
            select(Users.id)
            .where(
                Users.status == Userstatus.ACTIVE,
                or_(
                    Users.isOwner.is_(True),
                    exists().where(UserRoles.userId == Users.id),
                ),
            )
            .order_by(Users.id)
        ).scalars()
        return list(rows)

    if segment == "candidates":
        rows = session.execute(
            select(Users.id)
            .where(
                Users.status == Userstatus.ACTIVE,
                Users.isOwner.is_(False),
                ~exists().where(UserRoles.userId == Users.id),
            )
            .order_by(Users.id)
        ).scalars()
        return list(rows)

    condition = _application_condition(season_id, segment)
    rows = session.execute(
        select(Applications.userId)
        .join(Users, Users.id == Applications.userId)
        .where(
            Applications.seasonId == season_id,
            Users.status == Userstatus.ACTIVE,
            condition,
        )
        .distinct()
        .order_by(Applications.userId)
    ).scalars()
    return list(rows)


def send_broadcast(
    session: Session,
    season_id: str,
    segment: str,
    title: str,
    body: str | None,
    url: str | None,
    arrival_options: Sequence[str] | None = None,
) -> int:
    user_ids = segment_user_ids(session, season_id, segment)
    # Свой ключ на каждую рассылку: повторная отправка того же текста — новое
    # событие, а двойной клик по кнопке — нет (кнопка ждёт ответа).
    arrival = segment == "sha_arrival"
    prefix = arrival_poll_key_prefix(season_id) if arrival else "broadcast:"
    key = prefix + secrets.token_hex(6)
    target_url = None if arrival else "/test" if segment == "sha_test" else url
    options = tuple(arrival_options) if arrival_options is not None else DEFAULT_ARRIVAL_OPTIONS
    inputs = [
        NotifyInput(
            user_id=user_id,
            category="SYSTEM",
            title=title,
            body=body,
            url=target_url,
            key=key,
            arrival_options=options if arrival else None,
        )
        for user_id in user_ids
    ]
    notify_options = NotifyOptions(urgent=True, force_telegram=True) if arrival else None
    return notify(session, inputs, notify_options)
