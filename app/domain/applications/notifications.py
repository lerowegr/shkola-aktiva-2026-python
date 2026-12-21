"""Уведомления вокруг анкеты: кандидату — отправлена, мастеру — назначена."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.notifications.notify import NotifyInput, notify
from app.models import Applications, Reviews

ASSIGNED_TITLES = {
    "APPLICATION": "Вам назначена анкета",
    "HOMEWORK": "Вам назначено домашнее задание",
    "ASSESSMENT": "Вам назначена группа центра оценки",
    "INTERVIEW": "Вам назначено собеседование",
    "RESULTS": "Вам назначена работа",
}


def _full_name(application: Applications) -> str:
    return (
        " ".join(value for value in (application.lastName, application.firstName, application.middleName) if value)
        or "Без имени"
    )


def notify_submitted(session: Session, application_id: str, user_id: str) -> int:
    return notify(
        session,
        [
            NotifyInput(
                user_id=user_id,
                category="SELECTION",
                title="Анкета отправлена",
                body=(
                    "Её уже читает мастер отбора. Приглашение на центр оценки ищите "
                    "в уведомлениях и в разделе «Центр оценки» личного кабинета."
                ),
                url="/cabinet",
                key=f"application:{application_id}:submitted",
            )
        ],
    )


def notify_assigned(session: Session, review_ids: list[str], stage: str = "APPLICATION") -> int:
    if not review_ids:
        return 0
    rows = session.execute(
        select(Reviews, Applications)
        .join(Applications, Applications.id == Reviews.applicationId)
        .where(Reviews.id.in_(review_ids))
    ).all()
    if not rows:
        return 0
    inputs = [
        NotifyInput(
            user_id=review.reviewerId,
            category="REVIEW",
            title=ASSIGNED_TITLES.get(stage, "Вам назначена работа"),
            body=_full_name(application),
            url=f"/staff/applications/{review.applicationId}" + ("" if stage == "APPLICATION" else f"?stage={stage}"),
            key=f"review:{review.id}:{review.reviewerId}",
        )
        for review, application in rows
    ]
    return notify(session, inputs)
