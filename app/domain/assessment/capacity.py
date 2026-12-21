"""Вместимость центра оценки: один замок на сезон для рассылки и переходов."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import AssessmentInvites, AssessmentSessions


def lock_assessment_capacity(session: Session, season_id: str) -> None:
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"assessment-capacity:{season_id}"})


def _count(session: Session, *conditions: Any) -> int:
    return int(session.execute(select(func.count()).select_from(AssessmentInvites).where(*conditions)).scalar_one())


def used_assessment_places(session: Session, slot: AssessmentSessions) -> int:
    """Подтверждённые записи; в первом резервном сборе учитываются и перешедшие в резерв."""
    total = _count(
        session,
        AssessmentInvites.sessionId == slot.id,
        AssessmentInvites.answer == "GOING",
        AssessmentInvites.reserveQueued.is_(False),
    )
    if slot.reserve:
        first_id = session.execute(
            select(AssessmentSessions.id)
            .where(AssessmentSessions.seasonId == slot.seasonId, AssessmentSessions.reserve.is_(True))
            .order_by(AssessmentSessions.startsAt, AssessmentSessions.id)
            .limit(1)
        ).scalar_one_or_none()
        if first_id == slot.id:
            total += _count(
                session,
                AssessmentInvites.answer == "RESERVE",
                AssessmentInvites.reserveQueued.is_(False),
                AssessmentInvites.sessionId.in_(
                    select(AssessmentSessions.id).where(AssessmentSessions.seasonId == slot.seasonId)
                ),
            )
    return total
