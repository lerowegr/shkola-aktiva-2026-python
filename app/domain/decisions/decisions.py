"""Решения отбора: рейтинг этапа и итоговый, установка, публикация, резерв."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.applications.review import review_summary
from app.domain.notifications.notify import NotifyInput, notify
from app.models import (
    Applications,
    AssessmentInvites,
    Criteria,
    FinalDecisionComments,
    Markers,
    Participation,
    ReviewMarkers,
    Reviews,
    ReviewScores,
    StageDecisions,
    Submissions,
    Users,
)

FINAL_STAGE = "INTERVIEW"
FINAL_PARTS = ("APPLICATION", "HOMEWORK", "ASSESSMENT", "INTERVIEW")
EVALUATED = ("APPLICATION", "HOMEWORK", "INTERVIEW")
DECISION_MESSAGES: dict[str, dict[str, tuple[str, str]]] = {
    "APPLICATION": {
        "PASSED": (
            "Анкета и домашнее задание приняты!",
            "Вы проходите дальше — следующий этап отбора. Подробности — в кабинете.",
        ),
        "REJECTED": (
            "Результаты анкеты",
            "В этот раз дальше пройти не получилось. Спасибо, что подали анкету, — приходите на следующий набор!",
        ),
    },
    "HOMEWORK": {
        "PASSED": ("Вы прошли на собеседование!", "Выберите удобное время в кабинете — слоты разбирают быстро."),
        "REJECTED": (
            "Результаты домашнего задания",
            "В этот раз дальше пройти не получилось. Спасибо за работу — приходите на следующий набор!",
        ),
    },
    "INTERVIEW": {
        "PASSED": (
            "Вы в Школе Актива!",
            "Поздравляем — вы прошли отбор. Подробности о старте пришлём в ближайшие дни.",
        ),
        "REJECTED": (
            "Итоги отбора",
            "Спасибо, что прошли весь отбор — анкету, центр оценки и собеседование 💛 "
            "В этот раз места в Школе Актива не хватило, и нам правда жаль 😔 "
            "Это не про то, что вы чего-то не умеете: мест мало, а сильных ребят много. "
            "Будем очень рады видеть вас в следующем наборе!",
        ),
    },
}


def _val(item: Any) -> Any:
    return item.value if hasattr(item, "value") else item


def _round1(value: float) -> float:
    return round(value * 10) / 10


def _rank_key(row: dict[str, Any]) -> tuple[float, str]:
    average = row.get("average")
    return (-(float(average) if isinstance(average, (int, float)) else -1.0), str(row.get("name", "")).casefold())


def _full_name(app: Applications) -> str:
    return " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part) or "Без имени"


def _criteria(session: Session, season_id: str, stages: tuple[str, ...]) -> list[Criteria]:
    return list(
        session.execute(
            select(Criteria)
            .where(Criteria.seasonId == season_id, Criteria.stageKind.in_(stages))
            .order_by(Criteria.order)
        )
        .scalars()
        .all()
    )


def _scores_by_review(session: Session, review_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    if not review_ids:
        return {}
    result: dict[str, list[dict[str, Any]]] = {}
    for row in session.execute(select(ReviewScores).where(ReviewScores.reviewId.in_(review_ids))).scalars().all():
        result.setdefault(row.reviewId, []).append({"criterionId": row.criterionId, "score": row.score})
    return result


def _markers_by_review(session: Session, review_ids: list[str]) -> dict[str, list[str]]:
    if not review_ids:
        return {}
    result: dict[str, list[str]] = {}
    rows = session.execute(
        select(ReviewMarkers.reviewId, Markers.title)
        .join(Markers, Markers.id == ReviewMarkers.markerId)
        .where(ReviewMarkers.reviewId.in_(review_ids), ReviewMarkers.note != "")
    ).all()
    for review_id, title in rows:
        result.setdefault(review_id, []).append(title)
    return result


def rank_for_stage(session: Session, season_id: str, stage: str) -> list[dict[str, Any]]:
    criteria = [{"id": c.id, "maxScore": c.maxScore} for c in _criteria(session, season_id, (stage,))]
    query = (
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .where(Applications.seasonId == season_id, Applications.status == "SUBMITTED")
    )
    if stage == "HOMEWORK":
        query = query.where(
            Applications.id.in_(
                select(Submissions.applicationId).where(
                    Submissions.stageKind == "HOMEWORK", Submissions.replacedAt.is_(None)
                )
            )
        )
    elif stage == "INTERVIEW":
        query = query.where(Applications.id.in_(select(Reviews.applicationId).where(Reviews.stageKind == "INTERVIEW")))
    applications = session.execute(query).all()
    app_ids = [app.id for app, _ in applications]
    reviews = (
        session.execute(select(Reviews).where(Reviews.applicationId.in_(app_ids or [""]), Reviews.stageKind == stage))
        .scalars()
        .all()
        if app_ids
        else []
    )
    scores = _scores_by_review(session, [r.id for r in reviews])
    markers = _markers_by_review(session, [r.id for r in reviews])
    decisions = (
        {
            d.applicationId: d
            for d in session.execute(
                select(StageDecisions).where(
                    StageDecisions.applicationId.in_(app_ids or [""]), StageDecisions.stageKind == stage
                )
            )
            .scalars()
            .all()
        }
        if app_ids
        else {}
    )

    max_total = sum(int(c["maxScore"]) for c in criteria if isinstance(c["maxScore"], int))
    rows = []
    for app, user in applications:
        own = [r for r in reviews if r.applicationId == app.id]
        summaries = [review_summary(criteria, scores.get(r.id, [])) for r in own]
        totals = [s["total"] for s in summaries if s["total"] is not None]
        decision = decisions.get(app.id)
        rows.append(
            {
                "id": app.id,
                "name": _full_name(app),
                "initials": ((app.lastName or "")[:1] + (app.firstName or "")[:1]).upper() or "?",
                "telegramUsername": user.telegramUsername,
                "average": _round1(sum(totals) / len(totals)) if totals else None,
                "max": max_total,
                "reviewed": len([s for s in summaries if s["status"] == "done"]),
                "reviewers": len(summaries),
                "markers": sorted({title for r in own for title in markers.get(r.id, [])}),
                "decision": _val(decision.outcome) if decision else None,
                "published": bool(decision and decision.publishedAt),
            }
        )
    rows.sort(key=_rank_key)
    return rows


def rank_final(session: Session, season_id: str) -> list[dict[str, Any]]:
    criteria = _criteria(session, season_id, FINAL_PARTS)
    criteria_of = {stage: [c for c in criteria if c.stageKind == stage] for stage in FINAL_PARTS}
    max_of = {stage: sum(c.maxScore for c in criteria_of[stage]) for stage in FINAL_PARTS}
    applications = session.execute(
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .where(Applications.seasonId == season_id, Applications.status == "SUBMITTED")
    ).all()
    app_ids = [app.id for app, _ in applications]
    reviews = (
        list(
            session.execute(
                select(Reviews).where(Reviews.applicationId.in_(app_ids or [""]), Reviews.stageKind.in_(FINAL_PARTS))
            )
            .scalars()
            .all()
        )
        if app_ids
        else []
    )
    scores = _scores_by_review(session, [r.id for r in reviews])
    markers = _markers_by_review(session, [r.id for r in reviews])
    decisions = (
        {
            d.applicationId: d
            for d in session.execute(
                select(StageDecisions).where(
                    StageDecisions.applicationId.in_(app_ids or [""]), StageDecisions.stageKind == FINAL_STAGE
                )
            )
            .scalars()
            .all()
        }
        if app_ids
        else {}
    )
    invites = (
        {
            i.applicationId: i
            for i in session.execute(
                select(AssessmentInvites).where(AssessmentInvites.applicationId.in_(app_ids or [""]))
            )
            .scalars()
            .all()
        }
        if app_ids
        else {}
    )
    participations = (
        {
            p.applicationId: p
            for p in session.execute(select(Participation).where(Participation.applicationId.in_(app_ids or [""])))
            .scalars()
            .all()
        }
        if app_ids
        else {}
    )
    comment_counts = (
        dict(
            session.execute(
                select(FinalDecisionComments.applicationId, func.count())
                .where(FinalDecisionComments.applicationId.in_(app_ids or [""]))
                .group_by(FinalDecisionComments.applicationId)
            ).all()
        )
        if app_ids
        else {}
    )

    rows = []
    for app, user in applications:
        own_reviews = [r for r in reviews if r.applicationId == app.id]
        parts: list[dict[str, Any]] = []
        reviewed = reviewers = 0
        for stage in FINAL_PARTS:
            if max_of[stage] <= 0:
                continue
            stage_reviews = [r for r in own_reviews if r.stageKind == stage]
            summaries = [
                review_summary([{"id": c.id, "maxScore": c.maxScore} for c in criteria_of[stage]], scores.get(r.id, []))
                for r in stage_reviews
            ]
            reviewers += len(summaries)
            reviewed += sum(1 for s in summaries if s["status"] == "done")
            totals = [s["total"] for s in summaries if s["total"] is not None]
            parts.append(
                {
                    "stage": stage,
                    "max": max_of[stage],
                    "average": _round1(sum(totals) / len(totals)) if totals else None,
                }
            )
        scored: list[float] = [float(p["average"]) for p in parts if p["average"] is not None]
        decision = decisions.get(app.id)
        participation = participations.get(app.id)
        p_state = None
        if participation is not None:
            p_state = {
                "state": "pending"
                if participation.submittedAt is None
                else ("confirmed" if participation.attending else "declined"),
                "hasScan": bool(participation.submittedAt and participation.scanMime),
            }
        invite = invites.get(app.id)
        rows.append(
            {
                "id": app.id,
                "name": _full_name(app),
                "initials": ((app.lastName or "")[:1] + (app.firstName or "")[:1]).upper() or "?",
                "telegramUsername": user.telegramUsername,
                "faculty": user.faculty,
                "assessmentPassed": bool(invite and invite.attended),
                "participation": p_state,
                "average": _round1(sum(scored)) if scored else None,
                "max": sum(max_of.values()),
                "reviewed": reviewed,
                "reviewers": reviewers,
                "markers": sorted({title for r in own_reviews for title in markers.get(r.id, [])}),
                "decision": _val(decision.outcome) if decision else None,
                "published": bool(decision and decision.publishedAt),
                "commentCount": int(comment_counts.get(app.id, 0)),
                "latestComment": None,
                "parts": parts,
            }
        )
    for row in rows:
        if row["commentCount"]:
            latest = session.execute(
                select(FinalDecisionComments)
                .where(FinalDecisionComments.applicationId == row["id"])
                .order_by(FinalDecisionComments.createdAt.desc())
                .limit(1)
            ).scalar_one_or_none()
            row["latestComment"] = latest.body if latest else None
    rows.sort(key=_rank_key)
    return rows


def set_decision(
    session: Session, application_id: str, stage: str, outcome: str | None, actor_id: str
) -> dict[str, Any]:
    if outcome == "RESERVE" and stage != FINAL_STAGE:
        return {"ok": False, "message": "Резерв доступен только для итогов отбора."}
    existing = session.execute(
        select(StageDecisions).where(StageDecisions.applicationId == application_id, StageDecisions.stageKind == stage)
    ).scalar_one_or_none()
    if existing is not None and existing.publishedAt is not None:
        return {"ok": False, "message": "Решение уже опубликовано — кандидат его видел. Изменить его нельзя."}
    if outcome is None:
        if existing is not None:
            session.delete(existing)
    elif existing is None:
        session.add(
            StageDecisions(
                id=new_cuid(),
                applicationId=application_id,
                stageKind=stage,
                outcome=outcome,
                decidedById=actor_id,
                decidedAt=utcnow(),
            )
        )
    else:
        existing.outcome = existing.outcome.__class__(outcome)
        existing.decidedById = actor_id
        existing.decidedAt = utcnow()
    session.commit()
    return {"ok": True}


def publish_decisions(session: Session, season_id: str, stage: str) -> dict[str, int]:
    now = utcnow()
    pending = session.execute(
        select(StageDecisions, Applications)
        .join(Applications, Applications.id == StageDecisions.applicationId)
        .where(
            StageDecisions.stageKind == stage, StageDecisions.publishedAt.is_(None), Applications.seasonId == season_id
        )
    ).all()
    result = {"passed": 0, "reserve": 0, "rejected": 0}
    if not pending:
        return result
    ids = [d.id for d, _ in pending]
    changed = session.execute(
        update(StageDecisions)
        .where(StageDecisions.id.in_(ids), StageDecisions.publishedAt.is_(None))
        .values(publishedAt=now)
    )
    if not getattr(changed, "rowcount", 0):
        return result
    session.commit()
    inputs: list[NotifyInput] = []
    for decision, app in pending:
        outcome = _val(decision.outcome)
        result[outcome.lower()] += 1
        if outcome in ("PASSED", "REJECTED"):
            title, body = DECISION_MESSAGES[stage][outcome]
            inputs.append(
                NotifyInput(
                    user_id=app.userId,
                    category="SELECTION",
                    title=title,
                    body=body,
                    url="/cabinet",
                    key=f"decision:{decision.id}",
                )
            )
    notify(session, inputs)
    return result


def promote_reserve(session: Session, application_id: str, season_id: str, actor_id: str) -> dict[str, Any]:
    decision = session.execute(
        select(StageDecisions, Applications)
        .join(Applications, Applications.id == StageDecisions.applicationId)
        .where(StageDecisions.applicationId == application_id, StageDecisions.stageKind == FINAL_STAGE)
    ).first()
    if (
        decision is None
        or decision[1].seasonId != season_id
        or _val(decision[0].outcome) != "RESERVE"
        or decision[0].publishedAt is None
    ):
        return {"ok": False, "message": "Перевести можно только кандидата с опубликованным решением «Резерв»."}
    row, app = decision
    changed = session.execute(
        update(StageDecisions)
        .where(
            StageDecisions.id == row.id, StageDecisions.outcome == "RESERVE", StageDecisions.publishedAt.is_not(None)
        )
        .values(outcome="PASSED", decidedById=actor_id, decidedAt=utcnow())
    )
    if not getattr(changed, "rowcount", 0):
        session.commit()
        return {"ok": False, "message": "Кандидата уже перевели из резерва. Обновите список."}
    session.commit()
    return {"ok": True, "userId": app.userId, "decisionId": row.id}


def candidate_decision(session: Session, user_id: str, season_id: str, stage: str) -> str | None:
    decision = session.execute(
        select(StageDecisions.outcome)
        .join(Applications, Applications.id == StageDecisions.applicationId)
        .where(
            StageDecisions.stageKind == stage,
            StageDecisions.outcome != "RESERVE",
            StageDecisions.publishedAt.is_not(None),
            Applications.seasonId == season_id,
            Applications.userId == user_id,
        )
        .limit(1)
    ).scalar_one_or_none()
    value = _val(decision) if decision is not None else None
    return value if value in ("PASSED", "REJECTED") else None
