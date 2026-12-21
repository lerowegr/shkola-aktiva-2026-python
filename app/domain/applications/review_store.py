"""Сохранение оценки: баллы, маркеры, комментарий; биржа и история."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.applications.review import allowed_scores, review_summary, valid_score
from app.domain.users.actor import CurrentUser, display_name, load_user
from app.models import (
    Applications,
    AuditLogs,
    Criteria,
    Markers,
    ReviewMarkers,
    Reviews,
    ReviewScores,
    Users,
)

TEXT_MAX = 2000
SCORE_COMMENT_MAX = 1000
TEXT_AUDIT_EVERY = timedelta(minutes=5)


class SaveFailed(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _own_review(session: Session, review_id: str, actor_id: str) -> tuple[Reviews, str]:
    review = session.get(Reviews, review_id)
    if review is None:
        raise SaveFailed("Оценка не найдена — обновите страницу.")
    if review.releasedAt is not None:
        raise SaveFailed("Оценка возвращена на биржу — только чтение.")
    if review.reviewerId != actor_id:
        raise SaveFailed("Эта анкета назначена другому мастеру — её можно только смотреть.")
    application = session.get(Applications, review.applicationId)
    if application is None:
        raise SaveFailed("Анкета не найдена.")
    return review, application.seasonId


def _context(context: dict[str, Any] | None) -> dict[str, Any]:
    context = context or {}
    return {"ip": context.get("ip"), "user_agent": context.get("userAgent")}


def save_score(
    session: Session,
    *,
    review_id: str,
    actor_id: str,
    criterion_id: str,
    score: int | None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        review, season_id = _own_review(session, review_id, actor_id)
    except SaveFailed as error:
        return {"ok": False, "message": error.message}

    criterion = session.execute(
        select(Criteria).where(
            Criteria.id == criterion_id,
            Criteria.seasonId == season_id,
            Criteria.stageKind == review.stageKind,
        )
    ).scalar_one_or_none()
    if criterion is None:
        return {"ok": False, "message": "Критерий не найден — обновите страницу."}
    shape = {"maxScore": criterion.maxScore, "levels": criterion.levels or []}
    if score is not None and not valid_score(shape, score):
        return {
            "ok": False,
            "message": f"По «{criterion.title}» можно поставить только {', '.join(map(str, allowed_scores(shape)))}.",
        }

    existing = session.execute(
        select(ReviewScores).where(ReviewScores.reviewId == review_id, ReviewScores.criterionId == criterion.id)
    ).scalar_one_or_none()
    before = existing.score if existing else None
    if before == score:
        return {"ok": True, "updatedAt": review.updatedAt}

    if score is None:
        if existing is not None:
            session.delete(existing)
    elif existing is None:
        session.add(ReviewScores(id=new_cuid(), reviewId=review_id, criterionId=criterion.id, score=score))
    else:
        existing.score = score
    review.updatedById = actor_id
    review.updatedAt = utcnow()
    write_audit(
        session,
        actor_id=actor_id,
        action="review.score",
        entity_type="review",
        entity_id=review_id,
        meta={"criterion": criterion.title, "from": before, "to": score},
        **_context(context),
    )
    session.commit()
    return {"ok": True, "updatedAt": review.updatedAt}


def save_text(
    session: Session,
    *,
    review_id: str,
    actor_id: str,
    field: str,
    value: str,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        review, season_id = _own_review(session, review_id, actor_id)
    except SaveFailed as error:
        return {"ok": False, "message": error.message}
    if len(value) > TEXT_MAX:
        return {"ok": False, "message": f"Не длиннее {TEXT_MAX} знаков — сократите текст."}
    if field.startswith("score:") and len(value) > SCORE_COMMENT_MAX:
        return {"ok": False, "message": f"Комментарий к баллу — до {SCORE_COMMENT_MAX} знаков."}

    label = "Комментарий"
    now = utcnow()
    if field == "comment":
        review.comment = value
    elif field.startswith("score:"):
        criterion_id = field[6:]
        criterion = session.execute(
            select(Criteria).where(
                Criteria.id == criterion_id, Criteria.seasonId == season_id, Criteria.stageKind == review.stageKind
            )
        ).scalar_one_or_none()
        if criterion is None:
            return {"ok": False, "message": "Маркер или критерий не найден — обновите страницу."}
        score_row = session.execute(
            select(ReviewScores).where(ReviewScores.reviewId == review_id, ReviewScores.criterionId == criterion.id)
        ).scalar_one_or_none()
        if score_row is None:
            return {"ok": False, "message": "Сначала поставьте балл — комментарий пишется к нему."}
        label = f"Комментарий к баллу: {criterion.title}"
        score_row.comment = value if value.strip() != "" else None
    else:
        marker = session.execute(
            select(Markers).where(
                Markers.id == field, Markers.seasonId == season_id, Markers.stageKind == review.stageKind
            )
        ).scalar_one_or_none()
        if marker is None:
            return {"ok": False, "message": "Маркер или критерий не найден — обновите страницу."}
        label = marker.title
        row = session.execute(
            select(ReviewMarkers).where(ReviewMarkers.reviewId == review_id, ReviewMarkers.markerId == marker.id)
        ).scalar_one_or_none()
        if value.strip() == "":
            if row is not None:
                session.delete(row)
        elif row is None:
            session.add(ReviewMarkers(id=new_cuid(), reviewId=review_id, markerId=marker.id, note=value))
        else:
            row.note = value

    review.updatedById = actor_id
    review.updatedAt = now

    recent = session.execute(
        select(func.count())
        .select_from(AuditLogs)
        .where(
            AuditLogs.actorId == actor_id,
            AuditLogs.action == "review.text",
            AuditLogs.entityId == review_id,
            AuditLogs.createdAt > now - TEXT_AUDIT_EVERY,
            AuditLogs.meta["field"].astext == field,
        )
    ).scalar_one()
    if not recent:
        write_audit(
            session,
            actor_id=actor_id,
            action="review.text",
            entity_type="review",
            entity_id=review_id,
            meta={"field": field, "label": label},
            **_context(context),
        )
    session.commit()
    return {"ok": True, "updatedAt": review.updatedAt}


def take_review(
    session: Session, *, application_id: str, stage_kind: str, actor_id: str, context: dict[str, Any] | None = None
) -> dict[str, Any]:
    application = session.execute(select(Applications).where(Applications.id == application_id)).scalar_one_or_none()
    if application is None or str(getattr(application.status, "value", application.status)) != "SUBMITTED":
        return {"ok": False, "message": "Брать на проверку можно только отправленную анкету."}
    existing = session.execute(
        select(Reviews).where(
            Reviews.applicationId == application_id, Reviews.stageKind == stage_kind, Reviews.reviewerId == actor_id
        )
    ).scalar_one_or_none()
    if existing is not None and existing.releasedAt is None:
        return {"ok": True, "reviewId": existing.id}
    if existing is not None and existing.releasedAt is not None:
        return {"ok": False, "message": "Не получилось взять — обновите страницу."}
    review = Reviews(
        id=new_cuid(),
        applicationId=application_id,
        stageKind=stage_kind,
        reviewerId=actor_id,
        assignedById=actor_id,
        updatedAt=utcnow(),
    )
    session.add(review)
    try:
        session.flush()
    except Exception:
        session.rollback()
        return {"ok": False, "message": "Не получилось взять — обновите страницу."}
    write_audit(
        session,
        actor_id=actor_id,
        action="review.take",
        entity_type="review",
        entity_id=review.id,
        meta={"applicationId": application_id, "stageKind": stage_kind},
        **_context(context),
    )
    session.commit()
    return {"ok": True, "reviewId": review.id}


def transfer_review(
    session: Session, *, review_id: str, actor_id: str, to_user_id: str, context: dict[str, Any] | None = None
) -> dict[str, Any]:
    try:
        review, _season = _own_review(session, review_id, actor_id)
    except SaveFailed as error:
        return {"ok": False, "message": error.message}
    if to_user_id == actor_id:
        return {"ok": False, "message": "Оценка уже ваша — передавать некому."}
    target = load_user(session, to_user_id)
    if target is None or not target.is_active or not (target.is_owner or "applications.review" in target.permissions):
        return {"ok": False, "message": "Передать можно только активному мастеру отбора."}
    clash = session.execute(
        select(Reviews).where(
            Reviews.applicationId == review.applicationId,
            Reviews.stageKind == review.stageKind,
            Reviews.reviewerId == to_user_id,
        )
    ).scalar_one_or_none()
    if clash is not None and clash.releasedAt is None:
        return {"ok": False, "message": "У этого мастера уже есть оценка этой анкеты."}
    if clash is not None and clash.releasedAt is not None:
        session.delete(clash)
        session.flush()
    review.reviewerId = to_user_id
    review.assignedById = actor_id
    review.updatedById = actor_id
    review.updatedAt = utcnow()
    write_audit(
        session,
        actor_id=actor_id,
        action="review.transfer",
        entity_type="review",
        entity_id=review_id,
        meta={"toUserId": to_user_id, "toName": target.name},
        **_context(context),
    )
    session.commit()
    return {"ok": True, "reviewId": review_id}


def release_review(
    session: Session, *, review_id: str, actor_id: str, keep: bool, context: dict[str, Any] | None = None
) -> dict[str, Any]:
    try:
        review, _season = _own_review(session, review_id, actor_id)
    except SaveFailed as error:
        return {"ok": False, "message": error.message}
    if keep:
        review.releasedAt = utcnow()
        review.updatedById = actor_id
        review.updatedAt = utcnow()
    else:
        session.delete(review)
    write_audit(
        session,
        actor_id=actor_id,
        action="review.release",
        entity_type="review",
        entity_id=review_id,
        meta={"kept": keep},
        **_context(context),
    )
    session.commit()
    return {"ok": True}


STAGE_LABELS = [
    ("APPLICATION", "Анкета"),
    ("HOMEWORK", "Домашнее задание"),
    ("ASSESSMENT", "Центр оценки"),
    ("INTERVIEW", "Собеседование"),
]


def load_review_history(
    session: Session, application_id: str, season_id: str, actor: CurrentUser
) -> dict[str, Any] | None | bool:
    if actor.status != "ACTIVE":
        return False
    application = session.execute(
        select(Applications).where(
            Applications.id == application_id, Applications.seasonId == season_id, Applications.status == "SUBMITTED"
        )
    ).scalar_one_or_none()
    if application is None:
        return None
    own_active = session.execute(
        select(func.count())
        .select_from(Reviews)
        .where(Reviews.applicationId == application_id, Reviews.reviewerId == actor.id, Reviews.releasedAt.is_(None))
    ).scalar_one()
    if (
        "applications.view_all" not in actor.permissions
        and not actor.is_owner
        and not ("applications.review" in actor.permissions and own_active)
    ):
        return False

    stage_kinds = [kind for kind, _ in STAGE_LABELS]
    criteria = (
        session.execute(
            select(Criteria)
            .where(Criteria.seasonId == season_id, Criteria.stageKind.in_(stage_kinds))
            .order_by(Criteria.order)
        )
        .scalars()
        .all()
    )
    reviews = (
        session.execute(
            select(Reviews)
            .where(Reviews.applicationId == application_id, Reviews.stageKind.in_(stage_kinds))
            .order_by(Reviews.assignedAt)
        )
        .scalars()
        .all()
    )
    stages = []
    for kind, label in STAGE_LABELS:
        fields = [c for c in criteria if c.stageKind == kind]
        entries = []
        for review in [r for r in reviews if r.stageKind == kind]:
            reviewer = session.get(Users, review.reviewerId)
            score_rows = session.execute(select(ReviewScores).where(ReviewScores.reviewId == review.id)).scalars().all()
            marker_rows = (
                session.execute(select(ReviewMarkers).where(ReviewMarkers.reviewId == review.id)).scalars().all()
            )
            summaries = review_summary(
                [{"id": c.id, "maxScore": c.maxScore} for c in fields],
                [{"criterionId": s.criterionId, "score": s.score} for s in score_rows],
            )
            percent = (
                round((summaries["total"] or 0) / summaries["max"] * 100)
                if summaries["status"] == "done" and summaries["max"] > 0
                else None
            )
            entries.append(
                {
                    "reviewer": display_name(reviewer) if reviewer else "Без имени",
                    **summaries,
                    "percent": percent,
                    "comment": review.comment or "",
                    "criteria": [
                        {
                            "title": c.title,
                            "max": c.maxScore,
                            "score": next((s.score for s in score_rows if s.criterionId == c.id), None),
                            "comment": next((s.comment for s in score_rows if s.criterionId == c.id), None),
                        }
                        for c in fields
                    ],
                    "markers": [
                        {"title": getattr(session.get(Markers, m.markerId), "title", ""), "note": m.note}
                        for m in marker_rows
                        if m.note
                    ],
                }
            )
        stages.append({"label": label, "reviews": entries})
    return {"stages": stages}
