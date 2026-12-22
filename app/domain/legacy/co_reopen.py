"""Центр оценки: снова спросить ответивших «не смогу».

Порт scripts/co-reopen-cant.ts. Без apply только показывает, кого затронет;
с apply в одной транзакции сбрасывает ответы «не смогу», ставит уведомления
и пишет аудит на каждое изменённое приглашение.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.time import utcnow
from app.domain.notifications.notify import NotifyInput, NotifyOptions, enqueue_notifications
from app.models import (
    Applications,
    AssessmentInvites,
    AssessmentSessions,
    Seasons,
)

TITLE_CHOOSE = "Центр оценки: выберите время"
BODY_CHOOSE = (
    "Для вашего факультета есть несколько времён на выбор, а если ни одно не подходит — "
    "резервный день. Места ограничены: кто раньше выбрал, за тем и место. "
    "Откройте кабинет и выберите, что подходит. «Не получится» — только если не подходит ничего."
)
TITLE_QUEUE = "Центр оценки: можно выбрать время"
BODY_QUEUE = (
    "Вы в очереди на резервный день. Если вам подходит одно из времён для вашего факультета — "
    "выберите его в кабинете, места ограничены. Если не подходит — ничего делать не нужно, "
    "вы остаётесь в очереди."
)


def _answer_value(answer: object) -> str | None:
    if answer is None:
        return None
    return str(answer.value) if hasattr(answer, "value") else str(answer)


def reopen_cant(
    session: Session,
    *,
    apply: bool = False,
    silent: bool = False,
    queued: bool = False,
    urgent: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Показать или сбросить приглашения с ответом «не смогу». Коммит делает вызывающий."""
    now = now or utcnow()
    conditions = [AssessmentInvites.answer == "CANT"]
    if silent:
        conditions.append((AssessmentInvites.answer.is_(None)) & (AssessmentInvites.reserveQueued.is_(False)))
    if queued:
        conditions.append((AssessmentInvites.answer == "RESERVE") & (AssessmentInvites.reserveQueued.is_(True)))

    rows = session.execute(
        select(AssessmentInvites, AssessmentSessions, Applications)
        .join(AssessmentSessions, AssessmentSessions.id == AssessmentInvites.sessionId)
        .join(Applications, Applications.id == AssessmentInvites.applicationId)
        .join(Seasons, Seasons.id == AssessmentSessions.seasonId)
        .where(
            Seasons.isCurrent.is_(True),
            AssessmentSessions.reserve.is_(False),
            AssessmentSessions.startsAt > now,
            Applications.status == "SUBMITTED",
            or_(*conditions),
        )
        .order_by(AssessmentSessions.startsAt.asc(), AssessmentInvites.id.asc())
        .with_for_update(of=AssessmentInvites)
    ).all()

    selected: list[dict[str, Any]] = []
    cant_count = 0
    queued_count = 0
    for invite_row, slot, application in rows:
        answer = _answer_value(invite_row.answer)
        if answer == "CANT":
            cant_count += 1
        if invite_row.reserveQueued:
            queued_count += 1
        name = " ".join(part for part in (application.lastName, application.firstName) if part) or "без имени"
        selected.append(
            {
                "id": invite_row.id,
                "answer": answer,
                "reserveQueued": bool(invite_row.reserveQueued),
                "title": slot.title,
                "startsAt": slot.startsAt,
                "name": name,
                "userId": application.userId,
            }
        )

    result: dict[str, Any] = {
        "selected": selected,
        "cant": cant_count,
        "in_queue": queued_count,
        "silent": len(selected) - cant_count - queued_count,
        "reset": 0,
        "notifications": 0,
        "changed_ids": [],
        "applied": False,
    }
    if not apply:
        return result

    changed_ids: list[str] = []
    notification_inputs: list[NotifyInput] = []
    for item in selected:
        if item["answer"] == "CANT":
            current = session.get(AssessmentInvites, item["id"])
            if current is not None and _answer_value(current.answer) == "CANT":
                current.answer = None
                current.answeredAt = None
                current.reserveQueued = False
                write_audit(
                    session,
                    actor_id=None,
                    action="assessment.reopen_cant",
                    entity_type="assessment_invite",
                    entity_id=current.id,
                    meta={
                        "from": "CANT",
                        "to": None,
                        "reserveQueued": False,
                        "via": "script",
                    },
                )
                changed_ids.append(current.id)
        queued_here = bool(item["reserveQueued"])
        notification_inputs.append(
            NotifyInput(
                user_id=str(item["userId"]),
                category="SELECTION",
                title=TITLE_QUEUE if queued_here else TITLE_CHOOSE,
                body=BODY_QUEUE if queued_here else BODY_CHOOSE,
                url="/cabinet/assessment",
                key=f"assessment-reopen:{item['id']}",
            )
        )
    session.flush()
    sent = enqueue_notifications(session, notification_inputs, NotifyOptions(urgent=urgent, now=now))
    result.update(
        {
            "reset": len(changed_ids),
            "notifications": sent,
            "changed_ids": changed_ids,
            "applied": True,
        }
    )
    return result
