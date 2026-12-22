"""Экран подгруппы центра оценки: кандидаты, оценки экспертов и заметки."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.applications.review import review_summary
from app.domain.assessment.groups import load_notes
from app.domain.users.actor import display_name
from app.models import (
    Applications,
    AssessmentGroups,
    AssessmentMembers,
    AssessmentSessions,
    Criteria,
    Markers,
    ReviewMarkers,
    Reviews,
    ReviewScores,
    Users,
    t_assessment_experts,
)


def _criteria(session: Session, season_id: str) -> list[dict[str, Any]]:
    rows = (
        session.execute(
            select(Criteria)
            .where(Criteria.seasonId == season_id, Criteria.stageKind == "ASSESSMENT")
            .order_by(Criteria.order)
        )
        .scalars()
        .all()
    )
    return [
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
        for c in rows
    ]


def _markers(session: Session, season_id: str) -> list[dict[str, Any]]:
    rows = (
        session.execute(
            select(Markers)
            .where(Markers.seasonId == season_id, Markers.stageKind == "ASSESSMENT")
            .order_by(Markers.order)
        )
        .scalars()
        .all()
    )
    return [{"id": m.id, "title": m.title, "example": m.example} for m in rows]


def load_sheet(session: Session, season_id: str, group_id: str, viewer_id: str) -> dict[str, Any] | None:
    group = session.execute(
        select(AssessmentGroups).where(AssessmentGroups.id == group_id, AssessmentGroups.seasonId == season_id)
    ).scalar_one_or_none()
    if group is None:
        return None
    slot = session.get(AssessmentSessions, group.sessionId) if group.sessionId else None
    experts_users = list(
        session.execute(
            select(Users)
            .join(t_assessment_experts, t_assessment_experts.c.userId == Users.id)
            .where(t_assessment_experts.c.groupId == group.id)
        )
        .scalars()
        .all()
    )
    criteria = _criteria(session, season_id)
    markers = _markers(session, season_id)
    try:
        notes_raw = load_notes(session, season_id, group.id)
    except Exception:
        notes_raw = {"tasks": [], "experts": [], "taskNotes": [], "groupNotes": []}
    members_rows = session.execute(
        select(AssessmentMembers, Applications)
        .join(Applications, Applications.id == AssessmentMembers.applicationId)
        .where(AssessmentMembers.groupId == group.id)
        .order_by(Applications.lastName, Applications.firstName)
    ).all()
    member_ids = [app.id for _member, app in members_rows]
    review_rows = (
        list(
            session.execute(
                select(Reviews)
                .where(
                    Reviews.applicationId.in_(member_ids or [""]),
                    Reviews.stageKind == "ASSESSMENT",
                )
                .order_by(Reviews.assignedAt)
            )
            .scalars()
            .all()
        )
        if member_ids
        else []
    )
    updater_ids = {review.updatedById for review in review_rows if review.updatedById}
    updater_names: dict[str, str] = {}
    if updater_ids:
        for user in session.execute(select(Users).where(Users.id.in_(updater_ids))).scalars().all():
            updater_names[user.id] = display_name(user)
    reviewer_ids = {review.reviewerId for review in review_rows}
    reviewer_names: dict[str, str] = {}
    if reviewer_ids:
        for user in session.execute(select(Users).where(Users.id.in_(reviewer_ids))).scalars().all():
            reviewer_names[user.id] = display_name(user)
    score_map: dict[str, list[ReviewScores]] = {}
    marker_map: dict[str, list[ReviewMarkers]] = {}
    if review_rows:
        review_ids = [review.id for review in review_rows]
        for score in session.execute(select(ReviewScores).where(ReviewScores.reviewId.in_(review_ids))).scalars().all():
            score_map.setdefault(score.reviewId, []).append(score)
        for marker in (
            session.execute(select(ReviewMarkers).where(ReviewMarkers.reviewId.in_(review_ids))).scalars().all()
        ):
            marker_map.setdefault(marker.reviewId, []).append(marker)

    def review_dict(review: Reviews) -> dict[str, Any]:
        score_rows = score_map.get(review.id, [])
        marker_rows = marker_map.get(review.id, [])
        summary = review_summary(
            [{"id": c["id"], "maxScore": c["maxScore"]} for c in criteria],
            [{"criterionId": s.criterionId, "score": s.score} for s in score_rows],
        )
        return {
            "id": review.id,
            "reviewer": {
                "id": review.reviewerId,
                "name": reviewer_names.get(review.reviewerId, "Без имени"),
            },
            "isMine": review.reviewerId == viewer_id,
            "released": review.releasedAt is not None,
            "scores": {s.criterionId: s.score for s in score_rows},
            "scoreComments": {s.criterionId: s.comment for s in score_rows if s.comment},
            "markers": {m.markerId: m.note for m in marker_rows},
            "comment": review.comment or "",
            "summary": summary,
            "updatedAt": review.updatedAt,
            "updatedBy": updater_names.get(review.updatedById or ""),
            "touched": review.updatedById is not None,
        }

    members = []
    for _member, app in members_rows:
        reviews_out = [review_dict(review) for review in review_rows if review.applicationId == app.id]
        reviews_out.sort(key=lambda item: (not item["isMine"],))
        members.append(
            {
                "applicationId": app.id,
                "name": " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part) or "Без имени",
                "reviews": reviews_out,
            }
        )
    columns = [
        {
            "id": user.id,
            "name": display_name(user),
            "isMine": user.id == viewer_id,
            "expert": True,
        }
        for user in experts_users
    ]
    columns.sort(key=lambda col: str(col["name"]).casefold())
    known = {col["id"] for col in columns}
    other_ids = {
        row["authorId"]
        for row in notes_raw.get("taskNotes", []) + notes_raw.get("groupNotes", [])
        if row.get("authorId") and row["authorId"] not in known
    }
    others = []
    for author_id in other_ids:
        author = session.get(Users, author_id)
        others.append(
            {
                "id": author_id,
                "name": display_name(author) if author else "Без имени",
                "isMine": author_id == viewer_id,
                "expert": False,
            }
        )
    others.sort(key=lambda col: str(col["name"]).casefold())
    notes = {
        "columns": columns + others,
        "tasks": [{"id": t["id"], "title": t["title"]} for t in notes_raw.get("tasks", [])],
        "taskNotes": [
            {
                "taskId": row["taskId"],
                "applicationId": row["applicationId"],
                "authorId": row["authorId"],
                "text": row["text"],
            }
            for row in notes_raw.get("taskNotes", [])
        ],
        "groupNotes": [{"authorId": row["authorId"], "text": row["text"]} for row in notes_raw.get("groupNotes", [])],
    }
    return {
        "id": group.id,
        "title": group.title,
        "session": {"id": slot.id, "title": slot.title} if slot is not None else None,
        "building": slot.building if slot is not None else group.building,
        "room": slot.room if slot is not None else group.room,
        "startsAt": slot.startsAt if slot is not None else group.startsAt,
        "note": slot.note if slot is not None else group.note,
        "experts": [{"id": user.id, "name": display_name(user)} for user in experts_users],
        "criteria": criteria,
        "markers": markers,
        "members": members,
        "notes": notes,
    }
