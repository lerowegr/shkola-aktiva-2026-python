"""Распределение анкет между мастерами.

Отбор единый: все с правом applications.review — один пул. Новая анкета
уходит мастеру с наименьшим числом назначений на этом этапе. Владелец сам
в пул не попадает: он проверяет, только если ему выдали роль с правом.
Назначение идёт под общим advisory-замком 918273.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import exists, func, select, text, update
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.models import Applications, Reviews, Roles, UserRoles, Users, Userstatus

ASSIGN_LOCK = 918273


@dataclass(frozen=True)
class ReviewerLoad:
    id: str
    load: int


def pick_reviewer(loads: list[ReviewerLoad]) -> str | None:
    """Наименее загруженный; при равенстве — по id."""
    if not loads:
        return None
    return sorted(loads, key=lambda item: (item.load, item.id))[0].id


def _acquire(session: Session) -> None:
    session.execute(text(f"SELECT pg_advisory_xact_lock({ASSIGN_LOCK})"))


def _loads(session: Session, season_id: str, stage_kind: str) -> list[ReviewerLoad]:
    pool = (
        session.execute(
            select(Users.id).where(
                Users.status == Userstatus.ACTIVE,
                exists().where(
                    UserRoles.userId == Users.id,
                    Roles.id == UserRoles.roleId,
                    Roles.permissions.contains(["applications.review"]),
                ),
            )
        )
        .scalars()
        .all()
    )
    if not pool:
        return []
    counts = dict(
        session.execute(
            select(Reviews.reviewerId, func.count())
            .join(Applications, Applications.id == Reviews.applicationId)
            .where(
                Reviews.stageKind == stage_kind,
                Reviews.reviewerId.in_(pool),
                Applications.seasonId == season_id,
            )
            .group_by(Reviews.reviewerId)
        ).all()
    )
    return [ReviewerLoad(user_id, int(counts.get(user_id, 0))) for user_id in pool]


def _assign_inside(
    session: Session,
    application_id: str,
    stage_kind: str,
    assigned_by_id: str | None,
    preferred_reviewer_id: str | None = None,
) -> Reviews | None:
    existing = session.execute(
        select(Reviews)
        .where(Reviews.applicationId == application_id, Reviews.stageKind == stage_kind)
        .order_by(Reviews.assignedAt)
        .limit(1)
    ).scalar_one_or_none()
    if existing:
        return existing

    season_id = session.execute(
        select(Applications.seasonId).where(Applications.id == application_id)
    ).scalar_one_or_none()
    if not season_id:
        return None

    pool = _loads(session, season_id, stage_kind)
    reviewer_id = (
        preferred_reviewer_id
        if preferred_reviewer_id and any(item.id == preferred_reviewer_id for item in pool)
        else pick_reviewer(pool)
    )
    if not reviewer_id:
        return None

    review = Reviews(
        id=new_cuid(),
        applicationId=application_id,
        stageKind=stage_kind,
        reviewerId=reviewer_id,
        assignedById=assigned_by_id,
        updatedAt=utcnow(),
    )
    session.add(review)
    session.flush()
    return review


def assign_application(
    session: Session, application_id: str, stage_kind: str, assigned_by_id: str | None
) -> Reviews | None:
    """Назначить анкету, если ещё никому не назначена. None — мастеров нет."""
    _acquire(session)
    review = _assign_inside(session, application_id, stage_kind, assigned_by_id)
    session.commit()
    return review


def assign_follow_up(session: Session, application_id: str, stage_kind: str) -> Reviews | None:
    """Домашку — тому же мастеру, что проверял анкету, если он ещё в пуле."""
    _acquire(session)
    previous = session.execute(
        select(Reviews.reviewerId)
        .where(Reviews.applicationId == application_id, Reviews.stageKind == "APPLICATION")
        .order_by(Reviews.assignedAt)
        .limit(1)
    ).scalar_one_or_none()
    review = _assign_inside(session, application_id, stage_kind, None, previous)
    session.commit()
    return review


def assign_unassigned(session: Session, season_id: str, stage_kind: str, assigned_by_id: str | None) -> list[str]:
    """Раздать все отправленные анкеты без мастера на этапе; вернуть id новых назначений."""
    _acquire(session)
    waiting = (
        session.execute(
            select(Applications.id)
            .where(
                Applications.seasonId == season_id,
                Applications.status == "SUBMITTED",
                ~exists().where(Reviews.applicationId == Applications.id, Reviews.stageKind == stage_kind),
            )
            .order_by(Applications.submittedAt)
        )
        .scalars()
        .all()
    )
    created: list[str] = []
    for application_id in waiting:
        review = _assign_inside(session, application_id, stage_kind, assigned_by_id)
        if review:
            created.append(review.id)
    session.commit()
    return created


def reassign_application(session: Session, application_id: str, stage_kind: str, reviewer_id: str) -> Reviews:
    """Передать запись оценки другому мастеру вместе с баллами; если уже есть — не менять."""
    _acquire(session)
    already = session.execute(
        select(Reviews).where(
            Reviews.applicationId == application_id,
            Reviews.stageKind == stage_kind,
            Reviews.reviewerId == reviewer_id,
        )
    ).scalar_one_or_none()
    if already:
        session.commit()
        return already

    current = session.execute(
        select(Reviews)
        .where(Reviews.applicationId == application_id, Reviews.stageKind == stage_kind)
        .order_by(Reviews.assignedAt)
        .limit(1)
    ).scalar_one_or_none()
    if current is None:
        current = Reviews(
            id=new_cuid(),
            applicationId=application_id,
            stageKind=stage_kind,
            reviewerId=reviewer_id,
            updatedAt=utcnow(),
        )
        session.add(current)
    else:
        session.execute(
            update(Reviews)
            .where(Reviews.id == current.id)
            .values(reviewerId=reviewer_id, assignedAt=utcnow(), updatedAt=utcnow())
        )
        session.refresh(current)
    session.commit()
    return current


def full_name(parts: dict[str, Any]) -> str:
    return (
        " ".join(
            str(value) for value in (parts.get("lastName"), parts.get("firstName"), parts.get("middleName")) if value
        )
        or "Без имени"
    )
