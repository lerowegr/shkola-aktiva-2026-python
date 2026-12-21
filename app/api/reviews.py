"""Анкеты и оценки мастеров: списки, карточка, история, биржа оценок."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission, require_signed_in
from app.core.config import get_settings
from app.core.errors import ForbiddenError
from app.core.request import request_meta
from app.core.season import require_current_season_id
from app.core.serialization import js_iso, json_ready
from app.db.session import get_db
from app.domain.applications.review import review_summary
from app.domain.applications.review_store import (
    load_review_history,
    release_review,
    save_score,
    save_text,
    take_review,
    transfer_review,
)
from app.domain.permissions import can
from app.domain.users.actor import CurrentUser
from app.models import (
    Applications,
    Criteria,
    Markers,
    ReviewMarkers,
    Reviews,
    ReviewScores,
    StageDecisions,
    Submissions,
    Users,
)

router = APIRouter()

STAGES = ("APPLICATION", "HOMEWORK", "INTERVIEW")


class ScoreBody(BaseModel):
    reviewId: str = Field(min_length=1)
    criterionId: str = Field(min_length=1)
    score: int | None


class TextBody(BaseModel):
    reviewId: str = Field(min_length=1)
    field: str = Field(min_length=1)
    value: str = Field(max_length=2000)


class TakeBody(BaseModel):
    applicationId: str = Field(min_length=1)
    stage: str = "APPLICATION"


class TransferBody(BaseModel):
    reviewId: str = Field(min_length=1)
    toUserId: str = Field(min_length=1)


class ReleaseBody(BaseModel):
    reviewId: str = Field(min_length=1)
    keep: bool


def _ensure_review_access(actor: CurrentUser) -> None:
    if not (actor.is_owner or can(actor, "applications.review") or can(actor, "applications.view_all")):
        raise ForbiddenError()


def _review_context(request: Any) -> dict[str, Any]:
    meta = request_meta(request, get_settings().trusted_proxy_list)
    return {"ip": meta.ip, "userAgent": meta.user_agent}


@router.get("/api/staff/applications")
def staff_applications(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_signed_in)],
    stage: Annotated[str, Query()] = "APPLICATION",
    scope: Annotated[str, Query()] = "all",
    q: Annotated[str, Query()] = "",
) -> JSONResponse:
    _ensure_review_access(actor)
    if stage not in STAGES:
        stage = "APPLICATION"
    if scope not in ("mine", "all"):
        scope = "all"
    view_all = actor.is_owner or can(actor, "applications.view_all")
    season_id = require_current_season_id(session)

    query = (
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .where(Applications.seasonId == season_id, Applications.status == "SUBMITTED")
        .order_by(Applications.submittedAt, Applications.id)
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
    rows = session.execute(query).all()
    criteria = [
        {"id": c.id, "maxScore": c.maxScore}
        for c in session.execute(
            select(Criteria).where(Criteria.seasonId == season_id, Criteria.stageKind == stage).order_by(Criteria.order)
        )
        .scalars()
        .all()
    ]
    reviews = list(session.execute(select(Reviews).where(Reviews.stageKind == stage)).scalars().all())
    scores_all = list(session.execute(select(ReviewScores)).scalars().all()) if reviews else []
    scores_by_review: dict[str, list[dict[str, Any]]] = {}
    for s in scores_all:
        scores_by_review.setdefault(s.reviewId, []).append({"criterionId": s.criterionId, "score": s.score})
    decisions = {
        d.applicationId: d
        for d in session.execute(select(StageDecisions).where(StageDecisions.stageKind == stage)).scalars().all()
    }

    needle = q.strip().casefold()
    result = []
    for app, user in rows:
        own = [r for r in reviews if r.applicationId == app.id]
        mine = [r for r in own if r.reviewerId == actor.id and r.releasedAt is None]
        if not view_all and not mine:
            continue
        if scope == "mine" and not mine:
            continue
        name = " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part) or "Без имени"
        if needle and needle not in name.casefold() and needle not in (user.faculty or "").casefold():
            continue
        summaries = [review_summary(criteria, scores_by_review.get(r.id, [])) for r in own]
        totals = [s["total"] for s in summaries if s["total"] is not None]
        decision = decisions.get(app.id)
        result.append(
            {
                "id": app.id,
                "name": name,
                "faculty": user.faculty,
                "submittedAt": app.submittedAt,
                "average": round(sum(totals) / len(totals) * 10) / 10 if totals else None,
                "reviewed": sum(1 for s in summaries if s["status"] == "done"),
                "reviewers": len(summaries),
                "myReviewId": mine[0].id if mine else None,
                "canEdit": bool(mine),
                "decision": getattr(decision.outcome, "value", decision.outcome) if decision else None,
                "published": bool(decision and decision.publishedAt),
            }
        )
    result.sort(
        key=lambda row: (
            -(float(row["average"]) if isinstance(row["average"], (int, float)) else -1.0),
            str(row["name"]).casefold(),
        )
    )
    return JSONResponse(json_ready({"rows": result, "total": len(result), "stage": stage, "scope": scope}))


@router.get("/api/staff/applications/{application_id}")
def staff_application_card(
    application_id: str,
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_signed_in)],
    stage: Annotated[str, Query()] = "APPLICATION",
) -> JSONResponse:
    _ensure_review_access(actor)
    if stage not in STAGES:
        stage = "APPLICATION"
    season_id = require_current_season_id(session)
    row = session.execute(
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .where(
            Applications.id == application_id, Applications.seasonId == season_id, Applications.status == "SUBMITTED"
        )
    ).first()
    if row is None:
        return JSONResponse({"statusCode": 404, "statusMessage": "Анкета не найдена."}, status_code=404)
    app, user = row
    view_all = actor.is_owner or can(actor, "applications.view_all")
    own_reviews = list(
        session.execute(
            select(Reviews)
            .where(Reviews.applicationId == application_id, Reviews.stageKind == stage)
            .order_by(Reviews.assignedAt)
        )
        .scalars()
        .all()
    )
    mine = next((r for r in own_reviews if r.reviewerId == actor.id and r.releasedAt is None), None)
    if not view_all and mine is None:
        raise ForbiddenError()
    criteria = list(
        session.execute(
            select(Criteria).where(Criteria.seasonId == season_id, Criteria.stageKind == stage).order_by(Criteria.order)
        )
        .scalars()
        .all()
    )
    crit_dicts = [
        {
            "id": c.id,
            "title": c.title,
            "badge": c.badge,
            "description": c.description,
            "indicators": c.indicators,
            "examples": c.examples,
            "maxScore": c.maxScore,
            "levels": c.levels or [],
        }
        for c in criteria
    ]
    markers = list(
        session.execute(
            select(Markers).where(Markers.seasonId == season_id, Markers.stageKind == stage).order_by(Markers.order)
        )
        .scalars()
        .all()
    )
    reviews_out = []
    for review in own_reviews:
        reviewer = session.get(Users, review.reviewerId)
        score_rows = list(
            session.execute(select(ReviewScores).where(ReviewScores.reviewId == review.id)).scalars().all()
        )
        marker_rows = list(
            session.execute(select(ReviewMarkers).where(ReviewMarkers.reviewId == review.id)).scalars().all()
        )
        summary = review_summary(
            [{"id": c["id"], "maxScore": c["maxScore"]} for c in crit_dicts],
            [{"criterionId": s.criterionId, "score": s.score} for s in score_rows],
        )
        reviews_out.append(
            {
                "id": review.id,
                "reviewerId": review.reviewerId,
                "reviewer": f"{reviewer.firstName or ''} {reviewer.lastName or ''}".strip() if reviewer else "",
                "mine": review.reviewerId == actor.id,
                "released": review.releasedAt is not None,
                "comment": review.comment or "",
                "summary": summary,
                "scores": {s.criterionId: {"score": s.score, "comment": s.comment} for s in score_rows},
                "markers": {m.markerId: m.note for m in marker_rows},
            }
        )
    decision = session.execute(
        select(StageDecisions).where(StageDecisions.applicationId == application_id, StageDecisions.stageKind == stage)
    ).scalar_one_or_none()
    return JSONResponse(
        json_ready(
            {
                "application": {
                    "id": app.id,
                    "name": " ".join(p for p in (app.lastName, app.firstName, app.middleName) if p) or "Без имени",
                    "lastName": app.lastName,
                    "firstName": app.firstName,
                    "middleName": app.middleName,
                    "faculty": user.faculty,
                    "course": user.course,
                    "phone": user.phone,
                    "email": user.email,
                    "telegramUsername": user.telegramUsername,
                    "submittedAt": app.submittedAt,
                },
                "stage": stage,
                "criteria": crit_dicts,
                "markers": [{"id": m.id, "title": m.title, "example": m.example} for m in markers],
                "reviews": reviews_out,
                "myReviewId": mine.id if mine else None,
                "canEdit": mine is not None,
                "canAssign": actor.is_owner or can(actor, "applications.assign"),
                "decision": getattr(decision.outcome, "value", decision.outcome) if decision else None,
                "published": bool(decision and decision.publishedAt),
                "history": load_review_history(session, application_id, season_id, actor),
            }
        )
    )


@router.get("/api/staff/applications/{application_id}/history")
def staff_application_history(
    application_id: str,
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_signed_in)],
) -> JSONResponse:
    _ensure_review_access(actor)
    history = load_review_history(session, application_id, require_current_season_id(session), actor)
    if history is False:
        raise ForbiddenError()
    if history is None:
        return JSONResponse({"statusCode": 404, "statusMessage": "Анкета не найдена."}, status_code=404)
    return JSONResponse(json_ready(history))


@router.post("/api/staff/reviews/score")
def reviews_score(
    payload: Annotated[ActionPayload[ScoreBody], Depends(action(ScoreBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.review"))],
) -> dict[str, object]:
    result = save_score(
        payload.session,
        review_id=payload.body.reviewId,
        actor_id=actor.id,
        criterion_id=payload.body.criterionId,
        score=payload.body.score,
        context=_review_context(payload.request),
    )
    if result["ok"]:
        return {"ok": True, "updatedAt": js_iso(result["updatedAt"])}
    return {"ok": False, "message": result["message"]}


@router.post("/api/staff/reviews/text")
def reviews_text(
    payload: Annotated[ActionPayload[TextBody], Depends(action(TextBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.review"))],
) -> dict[str, object]:
    result = save_text(
        payload.session,
        review_id=payload.body.reviewId,
        actor_id=actor.id,
        field=payload.body.field,
        value=payload.body.value,
        context=_review_context(payload.request),
    )
    if result["ok"]:
        return {"ok": True, "updatedAt": js_iso(result["updatedAt"])}
    return {"ok": False, "message": result["message"]}


@router.post("/api/staff/reviews/take")
def reviews_take(
    payload: Annotated[ActionPayload[TakeBody], Depends(action(TakeBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.review"))],
) -> dict[str, object]:
    result = take_review(
        payload.session,
        application_id=payload.body.applicationId,
        stage_kind=payload.body.stage,
        actor_id=actor.id,
        context=_review_context(payload.request),
    )
    return {"ok": True, "reviewId": result["reviewId"]} if result["ok"] else {"ok": False, "message": result["message"]}


@router.post("/api/staff/reviews/transfer")
def reviews_transfer(
    payload: Annotated[ActionPayload[TransferBody], Depends(action(TransferBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.review"))],
) -> dict[str, object]:
    result = transfer_review(
        payload.session,
        review_id=payload.body.reviewId,
        actor_id=actor.id,
        to_user_id=payload.body.toUserId,
        context=_review_context(payload.request),
    )
    return {"ok": True, "reviewId": result["reviewId"]} if result["ok"] else {"ok": False, "message": result["message"]}


@router.post("/api/staff/reviews/release")
def reviews_release(
    payload: Annotated[ActionPayload[ReleaseBody], Depends(action(ReleaseBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.review"))],
) -> dict[str, object]:
    result = release_review(
        payload.session,
        review_id=payload.body.reviewId,
        actor_id=actor.id,
        keep=payload.body.keep,
        context=_review_context(payload.request),
    )
    return result
