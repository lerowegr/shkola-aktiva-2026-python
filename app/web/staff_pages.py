"""Серверные страницы кабинета организатора, админки и Mini App.

Маршруты строятся по реестру `app.web.staff.STAFF_PAGES`: проверяют сессию,
`mustChangePassword`, `isStaff` и право из реестра, собирают контекст из тех же
сервисов, что и JSON API, и рендерят Jinja-шаблоны в общем окружении тикета 27.
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from typing import Annotated, Any, cast
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.core.serialization import json_ready
from app.core.time import utcnow
from app.db.session import get_db
from app.domain import admin_access, interview_admin, interview_guide, interviews
from app.domain import messages as messages_service
from app.domain.admin import forms as forms_service
from app.domain.admin.broadcast import SEGMENTS, segment_user_ids
from app.domain.applications.review import review_summary
from app.domain.applications.review_store import load_review_history
from app.domain.assessment.groups import GroupError, load_notes, load_tasks
from app.domain.assessment.sessions import load_overview
from app.domain.decisions.decisions import rank_final
from app.domain.permissions import PERMISSION_GROUPS, can, can_grant_role
from app.domain.profile.faculty import parse_faculty_filter
from app.domain.quiz.store import load_quiz
from app.domain.site.content import DEFAULT_CONTENT, content_dict
from app.domain.site.store import images_meta, load_site_content
from app.domain.stages import current_season
from app.domain.users.actor import CurrentUser, display_name
from app.models import (
    Answers,
    Applications,
    AssessmentGroups,
    AssessmentInvites,
    AssessmentMembers,
    AssessmentSessions,
    Criteria,
    FormQuestions,
    FormSections,
    InterviewBookings,
    InterviewNotes,
    InterviewSlots,
    Markers,
    Messages,
    ReviewMarkers,
    Reviews,
    ReviewScores,
    Roles,
    SlotInterviewers,
    StageDecisions,
    Submissions,
    Uploads,
    UserRoles,
    Users,
    t_assessment_experts,
)
from app.services.dashboards import dashboard_payload
from app.services.exports.quiz import test_overview as quiz_test_overview
from app.services.reporting.timefmt import msk_day_key as report_msk_day_key
from app.services.reporting.timefmt import now_utc
from app.web.staff import STAFF_PAGES, create_staff_environment, homework_links, place_line
from app.web.templating import DEFAULT_TEMPLATES_DIR

logger = logging.getLogger("sha.web.staff")

router = APIRouter(include_in_schema=False)

STAGES = ("APPLICATION", "HOMEWORK", "INTERVIEW")
FINAL_STAGE = "INTERVIEW"
COMMON_HEADERS = {"X-Robots-Tag": "noindex", "Cache-Control": "private, no-store"}

_PAGE_PATTERNS: list[tuple[re.Pattern[str], dict[str, Any]]] = []
for _page in STAFF_PAGES:
    _pattern = re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(_page["url"]))
    _PAGE_PATTERNS.append((re.compile(f"^{_pattern}$"), _page))


@lru_cache(maxsize=1)
def _environment() -> Any:
    return create_staff_environment(str(DEFAULT_TEMPLATES_DIR))


def _render(template: str, context: dict[str, Any], status_code: int = 200) -> HTMLResponse:
    html = _environment().get_template(template).render(**json_ready(context))
    return HTMLResponse(html, status_code=status_code, headers=COMMON_HEADERS)


def _val(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


def _full_path(request: Request) -> str:
    query = request.url.query
    return f"{request.url.path}?{query}" if query else request.url.path


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303, headers={"Cache-Control": "private, no-store"})


def _login_redirect(request: Request) -> RedirectResponse:
    encoded = quote(_full_path(request), safe="-_.!~*'()")
    return _redirect(f"/login?from={encoded}")


def _resolve_page(path: str) -> dict[str, Any] | None:
    for pattern, page in _PAGE_PATTERNS:
        if pattern.match(path):
            return page
    return None


def _has_permission(user: CurrentUser, expression: str | None) -> bool:
    if not expression:
        return True
    return any(can(user, key) for key in expression.split("|") if key)


def _nav(session: Session, user: CurrentUser) -> dict[str, Any]:
    counts = admin_access.nav_counts(session, user)
    season = current_season(session)
    stage_states: dict[str, str] = {}
    if season is not None:
        for stage in cast(list[dict[str, Any]], season.get("stages") or []):
            kind = str(_val(stage.get("kind")))
            stage_states[kind] = str(stage.get("state") or "upcoming")
    can_map = {
        "review": can(user, "applications.review"),
        "viewAll": can(user, "applications.view_all"),
        "assign": can(user, "applications.assign"),
        "stages": can(user, "stages.manage"),
        "messages": can(user, "messages.reply"),
        "decide": can(user, "applications.decide"),
        "interviews": can(user, "interviews.manage"),
        "dashboards": can(user, "dashboards.view"),
        "roles": can(user, "roles.manage"),
        "forms": can(user, "forms.manage"),
        "broadcast": can(user, "notifications.broadcast"),
        "audit": can(user, "audit.view"),
        "team": can(user, "users.manage"),
        "content": can(user, "content.manage"),
    }
    return {
        "todo": int(counts.get("review") or 0),
        "homeworkTodo": 0,
        "assessmentTodo": 0,
        "messages": int(counts.get("messages") or 0),
        "stages": stage_states,
        "can": can_map,
    }


def _base_context(request: Request, session: Session, user: CurrentUser) -> dict[str, Any]:
    return {
        "user": user.to_dict(),
        "nav": _nav(session, user),
        "current_path": request.url.path,
    }


def _error(
    request: Request,
    session: Session,
    user: CurrentUser,
    status_code: int,
    message: str | None = None,
    *,
    template: str = "staff/error.html.j2",
) -> HTMLResponse:
    context = {**_base_context(request, session, user), "error_status": status_code}
    if message:
        context["error_message"] = message
    return _render(template, context, status_code=status_code)


def _guard(
    request: Request,
    session: Session,
    user: CurrentUser | None,
) -> tuple[Response | None, CurrentUser | None, dict[str, Any]]:
    if user is None:
        return _login_redirect(request), None, {}
    if user.must_change_password:
        return _redirect("/password"), None, {}
    if not user.is_staff:
        return _redirect("/cabinet"), None, {}
    page = _resolve_page(request.url.path)
    if page is not None and not _has_permission(user, page.get("permission")):
        if page["url"] == "/staff":
            if can(user, "applications.view_all"):
                return _redirect("/staff/all"), None, {}
            if can(user, "stages.manage"):
                return _redirect("/staff/stages"), None, {}
            if any(
                can(user, key)
                for key in (
                    "users.manage",
                    "roles.manage",
                    "forms.manage",
                    "notifications.broadcast",
                    "content.manage",
                    "audit.view",
                )
            ):
                return _redirect("/staff/admin"), None, {}
            return _redirect("/cabinet"), None, {}
        return _error(request, session, user, 403), None, {}
    if request.url.path == "/staff/admin":
        admin_keys = (
            "stages.manage",
            "users.manage",
            "roles.manage",
            "forms.manage",
            "notifications.broadcast",
            "content.manage",
            "audit.view",
        )
        if not any(can(user, key) for key in admin_keys):
            return _error(request, session, user, 403), None, {}
    return None, user, _base_context(request, session, user)


def _season_id(session: Session) -> str | None:
    season = current_season(session)
    if season is None:
        return None
    return str(season["id"])


def _season_year(session: Session) -> int:
    season = current_season(session)
    return int(str(season["year"])) if season else 2026


def _criteria_dicts(session: Session, season_id: str, stage: str) -> list[dict[str, Any]]:
    rows = (
        session.execute(
            select(Criteria).where(Criteria.seasonId == season_id, Criteria.stageKind == stage).order_by(Criteria.order)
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


def _markers_dicts(session: Session, season_id: str, stage: str) -> list[dict[str, Any]]:
    rows = (
        session.execute(
            select(Markers).where(Markers.seasonId == season_id, Markers.stageKind == stage).order_by(Markers.order)
        )
        .scalars()
        .all()
    )
    return [{"id": m.id, "title": m.title, "example": m.example} for m in rows]


def _old_review(session: Session, review: Reviews, criteria: list[dict[str, Any]], actor_id: str) -> dict[str, Any]:
    reviewer = session.get(Users, review.reviewerId)
    updater = session.get(Users, review.updatedById) if review.updatedById else None
    score_rows = list(session.execute(select(ReviewScores).where(ReviewScores.reviewId == review.id)).scalars().all())
    marker_rows = list(
        session.execute(select(ReviewMarkers).where(ReviewMarkers.reviewId == review.id)).scalars().all()
    )
    min_criteria = [{"id": c["id"], "maxScore": c["maxScore"]} for c in criteria]
    summary = review_summary(min_criteria, [{"criterionId": s.criterionId, "score": s.score} for s in score_rows])
    return {
        "id": review.id,
        "reviewer": {"id": review.reviewerId, "name": display_name(reviewer) if reviewer else "Без имени"},
        "isMine": review.reviewerId == actor_id,
        "released": review.releasedAt is not None,
        "scores": {s.criterionId: s.score for s in score_rows},
        "scoreComments": {s.criterionId: s.comment or "" for s in score_rows},
        "markers": {m.markerId: m.note for m in marker_rows},
        "comment": review.comment or "",
        "summary": summary,
        "updatedAt": review.updatedAt,
        "updatedBy": display_name(updater) if updater else "",
        "touched": bool(review.updatedById or review.comment or score_rows or marker_rows),
    }


def _application_rows(
    session: Session,
    actor: CurrentUser,
    season_id: str,
    *,
    stage: str = "APPLICATION",
    scope: str = "all",
    q: str = "",
    faculty: str = "",
    filter_value: str = "all",
) -> dict[str, Any]:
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
    criteria = _criteria_dicts(session, season_id, stage)
    min_criteria = [{"id": c["id"], "maxScore": c["maxScore"]} for c in criteria]
    reviews = list(session.execute(select(Reviews).where(Reviews.stageKind == stage)).scalars().all())
    review_ids = [r.id for r in reviews]
    scores_by_review: dict[str, list[dict[str, Any]]] = {}
    if review_ids:
        for score in session.execute(select(ReviewScores).where(ReviewScores.reviewId.in_(review_ids))).scalars().all():
            scores_by_review.setdefault(score.reviewId, []).append(
                {"criterionId": score.criterionId, "score": score.score}
            )
    marker_rows = (
        session.execute(
            select(ReviewMarkers.reviewId, Markers.title)
            .join(Markers, Markers.id == ReviewMarkers.markerId)
            .where(ReviewMarkers.reviewId.in_(review_ids or [""]), ReviewMarkers.note != "")
        ).all()
        if review_ids
        else []
    )
    markers_by_review: dict[str, list[str]] = {}
    for review_id, title in marker_rows:
        markers_by_review.setdefault(review_id, []).append(title)
    decisions = {
        d.applicationId: d
        for d in session.execute(select(StageDecisions).where(StageDecisions.stageKind == stage)).scalars().all()
    }
    invites = {i.applicationId: i for i in session.execute(select(AssessmentInvites)).scalars().all()}
    reviewer_users: dict[str, Users] = {
        u.id: u
        for u in session.execute(select(Users).where(Users.id.in_({r.reviewerId for r in reviews} or {""})))
        .scalars()
        .all()
    }
    view_all = actor.is_owner or can(actor, "applications.view_all")
    max_total = sum(int(c["maxScore"]) for c in criteria)
    all_rows: list[dict[str, Any]] = []
    for app, user in rows:
        own = [r for r in reviews if r.applicationId == app.id]
        mine = [r for r in own if r.reviewerId == actor.id and r.releasedAt is None]
        if not view_all and not mine:
            continue
        if scope == "mine" and not mine:
            continue
        summary_review = mine[0] if mine else (own[0] if own else None)
        summary = (
            review_summary(min_criteria, scores_by_review.get(summary_review.id, []))
            if summary_review
            else {"total": None, "max": max_total, "status": "new"}
        )
        invite = invites.get(app.id)
        missed = bool(invite is not None and not invite.attended and stage == "INTERVIEW")
        row = {
            "id": app.id,
            "name": " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part) or "Без имени",
            "initials": ((app.lastName or "")[:1] + (app.firstName or "")[:1]).upper() or "?",
            "telegramUsername": user.telegramUsername,
            "faculty": user.faculty,
            "submittedAt": app.submittedAt,
            "mine": bool(mine),
            "reviewers": [
                {
                    "id": r.reviewerId,
                    "name": display_name(reviewer_users.get(r.reviewerId))
                    if r.reviewerId in reviewer_users
                    else "Мастер",
                    "isMe": r.reviewerId == actor.id,
                    "released": r.releasedAt is not None,
                }
                for r in own
            ],
            "summary": summary,
            "missedAssessment": missed,
            "markers": sorted({t for r in own for t in markers_by_review.get(r.id, [])}),
            "decision": _val(decision.outcome) if (decision := decisions.get(app.id)) is not None else None,
            "published": bool(decision is not None and decision.publishedAt),
        }
        all_rows.append(row)
    counts = {
        "all": len(all_rows),
        "todo": sum(1 for row in all_rows if row["summary"]["status"] != "done"),
        "done": sum(1 for row in all_rows if row["summary"]["status"] == "done"),
        "missed": sum(1 for row in all_rows if row["missedAssessment"]),
    }
    faculties: dict[str, int] = {}
    for row in all_rows:
        key = row["faculty"] or "none"
        faculties[key] = faculties.get(key, 0) + 1
    unassigned = sum(1 for row in all_rows if not row["reviewers"])
    needle = q.strip().casefold()
    displayed: list[dict[str, Any]] = []
    for row in all_rows:
        if (
            needle
            and needle not in str(row["name"]).casefold()
            and needle not in str(row["telegramUsername"] or "").casefold()
        ):
            continue
        if faculty and (row["faculty"] or "none") != faculty:
            continue
        status = row["summary"]["status"]
        if filter_value == "todo" and status == "done":
            continue
        if filter_value == "done" and status != "done":
            continue
        if filter_value == "missed" and not row["missedAssessment"]:
            continue
        displayed.append(row)
    return {
        "rows": displayed,
        "counts": counts,
        "unassigned": unassigned,
        "faculties": faculties,
    }


def _staff_people(session: Session, permission: str | None = None) -> list[dict[str, str]]:
    rows = session.execute(select(Users).order_by(Users.lastName, Users.firstName)).scalars().all()
    result: list[dict[str, str]] = []
    for person in rows:
        if _val(person.status) != "ACTIVE":
            continue
        roles = list(
            session.execute(
                select(Roles).join(UserRoles, UserRoles.roleId == Roles.id).where(UserRoles.userId == person.id)
            )
            .scalars()
            .all()
        )
        if not person.isOwner:
            if permission is None and not roles:
                continue
            if permission is not None:
                perms: set[str] = set()
                for role in roles:
                    perms.update(role.permissions or [])
                if permission not in perms:
                    continue
        result.append({"id": person.id, "name": display_name(person)})
    return result


def _initials(app: Applications) -> str:
    return ((app.lastName or "")[:1] + (app.firstName or "")[:1]).upper() or "?"


# ---------------------------------------------------------------------------
# /staff, /staff/all, /staff/homework
# ---------------------------------------------------------------------------


@router.get("/staff", response_class=HTMLResponse)
def staff_home(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    list_data = _application_rows(
        session,
        actor,
        season_id,
        stage="APPLICATION",
        scope="mine",
        q=request.query_params.get("q", ""),
        faculty=parse_faculty_filter(request.query_params.get("faculty", "")),
        filter_value=request.query_params.get("filter", "all"),
    )
    return _render(
        "staff/index.html.j2",
        {
            **base,
            "summary": {"counts": list_data["counts"]},
            "list": list_data,
            "filter": request.query_params.get("filter", "all"),
            "q": request.query_params.get("q", ""),
            "faculty": parse_faculty_filter(request.query_params.get("faculty", "")),
        },
    )


@router.get("/staff/all", response_class=HTMLResponse)
def staff_all(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    list_data = _application_rows(
        session,
        actor,
        season_id,
        stage=request.query_params.get("stage", "APPLICATION")
        if request.query_params.get("stage") in STAGES
        else "APPLICATION",
        scope="all",
        q=request.query_params.get("q", ""),
        faculty=parse_faculty_filter(request.query_params.get("faculty", "")),
        filter_value=request.query_params.get("filter", "all"),
    )
    return _render(
        "staff/all.html.j2",
        {
            **base,
            "can_assign": can(actor, "applications.assign"),
            "summary": {"unassigned": list_data["unassigned"]},
            "list": list_data,
            "filter": request.query_params.get("filter", "all"),
            "q": request.query_params.get("q", ""),
            "faculty": parse_faculty_filter(request.query_params.get("faculty", "")),
        },
    )


@router.get("/staff/homework", response_class=HTMLResponse)
def staff_homework(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    can_review = can(actor, "applications.review")
    default_scope = "mine" if can_review else "all"
    scope = request.query_params.get("scope", default_scope)
    if scope not in ("mine", "all"):
        scope = default_scope
    list_data = _application_rows(
        session,
        actor,
        season_id,
        stage="HOMEWORK",
        scope=scope,
        q=request.query_params.get("q", ""),
        faculty=parse_faculty_filter(request.query_params.get("faculty", "")),
        filter_value=request.query_params.get("filter", "all"),
    )
    return _render(
        "staff/homework.html.j2",
        {
            **base,
            "list": list_data,
            "scope": scope,
            "filter": request.query_params.get("filter", "all"),
            "q": request.query_params.get("q", ""),
            "faculty": parse_faculty_filter(request.query_params.get("faculty", "")),
        },
    )


# ---------------------------------------------------------------------------
# Карточка анкеты
# ---------------------------------------------------------------------------


@router.get("/staff/applications/{application_id}", response_class=HTMLResponse)
def staff_application_page(
    application_id: str,
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    stage = request.query_params.get("stage", "APPLICATION")
    if stage not in STAGES:
        stage = "APPLICATION"
    row = session.execute(
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .where(
            Applications.id == application_id,
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
        )
    ).first()
    if row is None:
        return _error(request, session, actor, 404, "Анкета не найдена.")
    app, person = row
    criteria = _criteria_dicts(session, season_id, stage)
    markers = _markers_dicts(session, season_id, stage)
    review_rows = list(
        session.execute(
            select(Reviews)
            .where(Reviews.applicationId == app.id, Reviews.stageKind == stage)
            .order_by(Reviews.assignedAt)
        )
        .scalars()
        .all()
    )
    view_all = actor.is_owner or can(actor, "applications.view_all")
    mine = next((r for r in review_rows if r.reviewerId == actor.id and r.releasedAt is None), None)
    if not view_all and mine is None:
        return _error(request, session, actor, 403, "Эта анкета вам не назначена.")
    reviews_out = [_old_review(session, review, criteria, actor.id) for review in review_rows]
    answers_rows = session.execute(select(Answers).where(Answers.applicationId == app.id)).scalars().all()
    answer_map = {a.questionId: a.value for a in answers_rows}
    questions_rows = (
        session.execute(
            select(FormQuestions)
            .where(FormQuestions.seasonId == season_id, FormQuestions.stageKind == "APPLICATION")
            .order_by(FormQuestions.order)
        )
        .scalars()
        .all()
    )
    questions = [
        {"id": q.id, "section": q.section, "label": q.label, "answer": answer_map.get(q.id)} for q in questions_rows
    ]
    sections = (
        session.execute(
            select(FormSections).where(FormSections.seasonId == season_id, FormSections.stageKind == "APPLICATION")
        )
        .scalars()
        .all()
    )
    homework_sections = {s.title for s in sections if s.homework}
    homework_tasks = [
        {"label": q.label, "help": q.help or q.label} for q in questions_rows if q.section in homework_sections
    ]
    submission_rows = list(
        session.execute(
            select(Submissions)
            .where(Submissions.applicationId == app.id, Submissions.stageKind == "HOMEWORK")
            .order_by(Submissions.submittedAt.desc())
        )
        .scalars()
        .all()
    )
    current_submitted = [s for s in submission_rows if s.replacedAt is None]
    current_id = current_submitted[0].id if current_submitted else (submission_rows[0].id if submission_rows else None)
    submissions_out: list[dict[str, Any]] = []
    for sub in submission_rows:
        upload = session.get(Uploads, sub.uploadId) if sub.uploadId else None
        submissions_out.append(
            {
                "id": sub.id,
                "submittedAt": sub.submittedAt,
                "text": sub.text,
                "via": _val(sub.via),
                "file": {"id": upload.id, "filename": upload.filename, "size": upload.size} if upload else None,
                "current": sub.id == current_id,
            }
        )
    invite = session.execute(
        select(AssessmentInvites).where(AssessmentInvites.applicationId == app.id)
    ).scalar_one_or_none()
    missed = bool(invite is not None and not invite.attended)
    interview_info = None
    booking_row = session.execute(
        select(InterviewBookings, InterviewSlots)
        .join(InterviewSlots, InterviewSlots.id == InterviewBookings.slotId)
        .where(InterviewBookings.applicationId == app.id, InterviewBookings.cancelledAt.is_(None))
    ).first()
    if booking_row is not None:
        booking, slot = booking_row
        interviewers = [
            display_name(u)
            for u in session.execute(
                select(Users)
                .join(SlotInterviewers, SlotInterviewers.userId == Users.id)
                .where(SlotInterviewers.slotId == slot.id)
            )
            .scalars()
            .all()
        ]
        interview_info = {
            "startsAt": slot.startsAt,
            "endsAt": slot.endsAt,
            "location": place_line(slot.location, slot.room) or slot.location,
            "interviewers": interviewers,
        }
    season_data = current_season(session)
    task_text = None
    if season_data is not None:
        for stage_row in cast(list[dict[str, Any]], season_data.get("stages") or []):
            if _val(stage_row.get("kind")) == stage:
                task_text = stage_row.get("description")
                break
    card = {
        "id": app.id,
        "stage": stage,
        "name": " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part) or "Без имени",
        "initials": _initials(app),
        "telegramUsername": person.telegramUsername,
        "hasTelegram": person.telegramId is not None,
        "submittedAt": app.submittedAt,
        "missedAssessment": missed,
        "task": task_text if stage != "APPLICATION" else None,
        "homeworkTasks": homework_tasks if stage != "APPLICATION" else [],
        "submissions": submissions_out if stage != "APPLICATION" else [],
        "interview": interview_info if stage == "INTERVIEW" else None,
        "profile": {
            "lastName": app.lastName or person.lastName,
            "firstName": app.firstName or person.firstName,
            "middleName": app.middleName or person.middleName,
            "studentId": app.studentId or person.studentId,
        },
        "questions": questions,
        "criteria": criteria,
        "markers": markers,
        "reviews": reviews_out,
    }
    guide = None
    if stage == "INTERVIEW" and (can(actor, "applications.review") or actor.is_owner):
        guide = interview_guide.load_guide(session, season_id, app.id, actor.id)
    history = load_review_history(session, app.id, season_id, actor)
    history_data = history if isinstance(history, dict) else {"stages": []}
    colleagues = _staff_people(session, "applications.review")
    for colleague in colleagues:
        assigned = session.execute(
            select(func.count())
            .select_from(Reviews)
            .where(Reviews.reviewerId == colleague["id"], Reviews.releasedAt.is_(None))
        ).scalar_one()
        colleague["load"] = f"{int(assigned)} из 5"
    scope = request.query_params.get("from", "all" if view_all else "mine")
    if scope not in ("mine", "all"):
        scope = "all"
    data = {
        "card": card,
        "stage": stage,
        "canEdit": mine is not None,
        "canAssign": actor.is_owner or can(actor, "applications.assign"),
        "scope": scope,
        "guide": guide,
        "prev": None,
        "next": None,
    }
    return _render(
        "staff/applications/[id].html.j2",
        {
            **base,
            "data": data,
            "history": history_data,
            "colleagues": colleagues,
            "reviewers": colleagues,
            "can_message": can(actor, "messages.reply"),
            "can_manage_interviews": can(actor, "interviews.manage"),
            "current_path": request.url.path,
        },
    )


# ---------------------------------------------------------------------------
# Центр оценки
# ---------------------------------------------------------------------------


def _assessment_overview(session: Session, actor: CurrentUser, season_id: str) -> dict[str, Any]:
    overview = load_overview(session, season_id)
    groups = (
        session.execute(
            select(AssessmentGroups).where(AssessmentGroups.seasonId == season_id).order_by(AssessmentGroups.title)
        )
        .scalars()
        .all()
    )
    group_rows = []
    for group in groups:
        experts_users = list(
            session.execute(
                select(Users)
                .join(t_assessment_experts, t_assessment_experts.c.userId == Users.id)
                .where(t_assessment_experts.c.groupId == group.id)
            )
            .scalars()
            .all()
        )
        members = list(
            session.execute(select(AssessmentMembers.applicationId).where(AssessmentMembers.groupId == group.id))
            .scalars()
            .all()
        )
        done = 0
        if members:
            done_reviews = (
                session.execute(
                    select(Reviews.applicationId).where(
                        Reviews.applicationId.in_(members),
                        Reviews.stageKind == "ASSESSMENT",
                        Reviews.reviewerId.in_([u.id for u in experts_users] or [""]),
                    )
                )
                .scalars()
                .all()
            )
            done = len(set(done_reviews))
        group_rows.append(
            {
                "id": group.id,
                "sessionId": group.sessionId,
                "title": group.title,
                "faculty": group.faculty,
                "experts": [{"id": u.id, "name": display_name(u)} for u in experts_users],
                "members": len(members),
                "done": done,
            }
        )
    for row in cast(list[dict[str, Any]], overview.get("sessions") or []):
        row["groups"] = [g for g in group_rows if g["sessionId"] == row["id"]]
    criteria_count = session.execute(
        select(func.count())
        .select_from(Criteria)
        .where(Criteria.seasonId == season_id, Criteria.stageKind == "ASSESSMENT")
    ).scalar_one()
    overview.update(
        {
            "manage": can(actor, "applications.assign"),
            "viewAll": actor.is_owner or can(actor, "applications.view_all"),
            "me": actor.id,
            "year": _season_year(session),
            "criteria": int(criteria_count),
        }
    )
    return overview


@router.get("/staff/assessment", response_class=HTMLResponse)
def staff_assessment_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    return _render(
        "staff/assessment/index.html.j2",
        {**base, "data": _assessment_overview(session, actor, season_id)},
    )


@router.get("/staff/assessment/non-attendance", response_class=HTMLResponse)
def staff_assessment_non_attendance(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    faculty_filter = parse_faculty_filter(request.query_params.get("faculty", ""))
    day_filter = request.query_params.get("day", "")
    rows = session.execute(
        select(AssessmentInvites, Applications, Users, AssessmentSessions)
        .join(Applications, Applications.id == AssessmentInvites.applicationId)
        .join(Users, Users.id == Applications.userId)
        .join(AssessmentSessions, AssessmentSessions.id == AssessmentInvites.sessionId)
        .where(
            AssessmentSessions.seasonId == season_id,
            AssessmentInvites.attended.is_(False),
            Applications.status == "SUBMITTED",
        )
        .order_by(AssessmentSessions.startsAt, Users.lastName, Users.firstName)
    ).all()
    buckets: dict[str, dict[str, Any]] = {}
    total = 0
    for _invite, app, person, slot in rows:
        if faculty_filter and (person.faculty or "none") != faculty_filter:
            continue
        key = "reserve" if slot.reserve else report_msk_day_key(slot.startsAt)
        bucket = buckets.setdefault(
            key,
            {
                "key": key,
                "day": None if slot.reserve else report_msk_day_key(slot.startsAt),
                "reserve": bool(slot.reserve),
                "people": [],
            },
        )
        bucket["people"].append(
            {
                "id": app.id,
                "name": " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part) or "Без имени",
                "faculty": person.faculty,
            }
        )
        total += 1
    days = sorted(buckets.values(), key=lambda d: (str(d["key"]) == "reserve", str(d["key"])))
    return _render(
        "staff/assessment/non-attendance.html.j2",
        {
            **base,
            "data": {"total": total, "faculty": faculty_filter, "days": days},
            "day": day_filter,
            "faculty": faculty_filter,
        },
    )


@router.get("/staff/assessment/session/{session_id}", response_class=HTMLResponse)
def staff_assessment_session_page(
    session_id: str,
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    slot = session.execute(
        select(AssessmentSessions).where(AssessmentSessions.id == session_id, AssessmentSessions.seasonId == season_id)
    ).scalar_one_or_none()
    if slot is None:
        return _error(request, session, actor, 404, "Сбор не найден.")
    groups_rows = list(
        session.execute(
            select(AssessmentGroups).where(AssessmentGroups.sessionId == slot.id).order_by(AssessmentGroups.title)
        )
        .scalars()
        .all()
    )
    member_map: dict[str, str] = {}
    for member in (
        session.execute(
            select(AssessmentMembers).where(AssessmentMembers.groupId.in_([g.id for g in groups_rows] or [""]))
        )
        .scalars()
        .all()
    ):
        member_map[member.applicationId] = member.groupId
    invite_rows = session.execute(
        select(AssessmentInvites, Applications, Users)
        .join(Applications, Applications.id == AssessmentInvites.applicationId)
        .join(Users, Users.id == Applications.userId)
        .where(AssessmentInvites.sessionId == slot.id)
        .order_by(Users.lastName, Users.firstName)
    ).all()
    submissions_by_app: dict[str, str] = {}
    if invite_rows:
        for sub in (
            session.execute(
                select(Submissions).where(
                    Submissions.applicationId.in_([app.id for _i, app, _u in invite_rows]),
                    Submissions.stageKind == "HOMEWORK",
                    Submissions.replacedAt.is_(None),
                )
            )
            .scalars()
            .all()
        ):
            submissions_by_app[sub.applicationId] = sub.text or ""
    answers: dict[str, list[dict[str, Any]]] = {"going": [], "reserve": [], "cant": [], "silent": []}
    for invite, app, person in invite_rows:
        answer = _val(invite.answer) if invite.answer is not None else None
        bucket = {"GOING": "going", "RESERVE": "reserve", "CANT": "cant"}.get(str(answer), "silent")
        person_row = {
            "applicationId": app.id,
            "name": " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part) or "Без имени",
            "faculty": person.faculty,
            "answer": answer,
            "attended": invite.attended,
            "groupId": member_map.get(app.id),
            "homeworkLinks": homework_links(submissions_by_app.get(app.id)),
        }
        answers[bucket].append(person_row)
    all_people = [p for items in answers.values() for p in items]
    counts = {
        "invited": len(invite_rows),
        "going": len(answers["going"]),
        "reserve": len(answers["reserve"]),
        "cant": len(answers["cant"]),
        "silent": len(answers["silent"]),
    }
    people_by_app = {p["applicationId"]: p for p in all_people}
    groups_out = []
    assigned_ids: set[str] = set()
    for group in groups_rows:
        experts = list(
            session.execute(
                select(Users)
                .join(t_assessment_experts, t_assessment_experts.c.userId == Users.id)
                .where(t_assessment_experts.c.groupId == group.id)
            )
            .scalars()
            .all()
        )
        people = [p for p in all_people if member_map.get(p["applicationId"]) == group.id]
        assigned_ids.update(p["applicationId"] for p in people)
        done_members = 0
        if people:
            done_rows = (
                session.execute(
                    select(Reviews.applicationId).where(
                        Reviews.applicationId.in_([p["applicationId"] for p in people]),
                        Reviews.stageKind == "ASSESSMENT",
                        Reviews.reviewerId.in_([u.id for u in experts] or [""]),
                    )
                )
                .scalars()
                .all()
            )
            done_members = len(set(done_rows))
        groups_out.append(
            {
                "id": group.id,
                "title": group.title,
                "faculty": group.faculty,
                "experts": [{"id": u.id, "name": display_name(u)} for u in experts],
                "people": people,
                "members": len(people),
                "done": done_members,
            }
        )
    unassigned = [p for p in all_people if p["applicationId"] not in assigned_ids]
    no_faculty_rows = session.execute(
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .where(
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
            Users.faculty.is_(None),
        )
    ).all()
    invited_ids = {app.id for _i, app, _u in invite_rows}
    no_faculty = [
        {
            "applicationId": app.id,
            "name": " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part) or "Без имени",
        }
        for app, _person in no_faculty_rows
        if app.id not in invited_ids
    ]
    targets = [
        {"id": s.id, "title": s.title, "startsAt": s.startsAt, "reserve": s.reserve}
        for s in session.execute(
            select(AssessmentSessions)
            .where(AssessmentSessions.seasonId == season_id)
            .order_by(AssessmentSessions.startsAt)
        )
        .scalars()
        .all()
    ]
    from app.domain.assessment.rules import place_changed, place_of

    stale = False
    if slot.invitedAt is not None:
        stale = place_changed(
            slot.invited,
            place_of({"building": slot.building, "room": slot.room, "startsAt": slot.startsAt, "note": slot.note}),
        )
    session_payload = {
        "id": slot.id,
        "title": slot.title,
        "building": slot.building,
        "room": slot.room,
        "startsAt": slot.startsAt,
        "note": slot.note,
        "faculties": slot.faculties or [],
        "reserve": slot.reserve,
        "capacity": slot.capacity,
        "occupied": len(answers["going"]),
        "invitedAt": slot.invitedAt,
        "stale": stale,
        "counts": counts,
    }
    data = {
        "manage": can(actor, "applications.assign"),
        "experts": _staff_people(session, None),
        "targets": targets,
        "page": {
            "session": session_payload,
            "answers": answers,
            "groups": groups_out,
            "unassigned": unassigned,
            "noFaculty": no_faculty,
        },
    }
    del people_by_app
    return _render("staff/assessment/session/[id].html.j2", {**base, "data": data})


@router.get("/staff/assessment/{group_id}", response_class=HTMLResponse)
def staff_assessment_group_page(
    group_id: str,
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    group = session.get(AssessmentGroups, group_id)
    if group is None or group.seasonId != season_id:
        return _error(request, session, actor, 404, "Подгруппа не найдена.")
    experts_users = list(
        session.execute(
            select(Users)
            .join(t_assessment_experts, t_assessment_experts.c.userId == Users.id)
            .where(t_assessment_experts.c.groupId == group.id)
        )
        .scalars()
        .all()
    )
    expert_ids = {u.id for u in experts_users}
    is_expert = actor.id in expert_ids
    manage = can(actor, "applications.assign")
    view_all = actor.is_owner or can(actor, "applications.view_all")
    if not (is_expert or manage or view_all or can(actor, "applications.review")):
        return _error(request, session, actor, 403, "Эта подгруппа вам недоступна.")
    try:
        notes_raw = load_notes(session, season_id, group.id)
    except GroupError:
        notes_raw = {"tasks": [], "members": [], "experts": [], "taskNotes": [], "groupNotes": []}
    members_rows = session.execute(
        select(AssessmentMembers, Applications, Users)
        .join(Applications, Applications.id == AssessmentMembers.applicationId)
        .join(Users, Users.id == Applications.userId)
        .where(AssessmentMembers.groupId == group.id)
        .order_by(Users.lastName, Users.firstName)
    ).all()
    criteria = _criteria_dicts(session, season_id, "ASSESSMENT")
    markers = _markers_dicts(session, season_id, "ASSESSMENT")
    member_ids = [app.id for _m, app, _u in members_rows]
    review_rows = (
        list(
            session.execute(
                select(Reviews)
                .where(Reviews.applicationId.in_(member_ids or [""]), Reviews.stageKind == "ASSESSMENT")
                .order_by(Reviews.assignedAt)
            )
            .scalars()
            .all()
        )
        if member_ids
        else []
    )
    members_out = []
    for _member, app, _person in members_rows:
        own = [_old_review(session, r, criteria, actor.id) for r in review_rows if r.applicationId == app.id]
        members_out.append(
            {
                "applicationId": app.id,
                "name": " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part) or "Без имени",
                "reviews": own,
            }
        )
    author_ids = {row["authorId"] for row in notes_raw.get("groupNotes", [])} | {
        row["authorId"] for row in notes_raw.get("taskNotes", [])
    }
    columns = []
    seen: set[str] = set()
    for person in experts_users:
        columns.append({"id": person.id, "name": display_name(person), "isMine": person.id == actor.id, "expert": True})
        seen.add(person.id)
    for author_id in author_ids | {actor.id}:
        if author_id in seen:
            continue
        author = session.get(Users, author_id)
        columns.append(
            {
                "id": author_id,
                "name": display_name(author) if author else "Мастер",
                "isMine": author_id == actor.id,
                "expert": author_id in expert_ids,
            }
        )
        seen.add(author_id)
    notes = {
        "columns": columns,
        "tasks": notes_raw.get("tasks", []),
        "taskNotes": notes_raw.get("taskNotes", []),
        "groupNotes": notes_raw.get("groupNotes", []),
    }
    session_row = session.get(AssessmentSessions, group.sessionId) if group.sessionId else None
    sheet = {
        "id": group.id,
        "title": group.title,
        "session": {"id": session_row.id, "title": session_row.title} if session_row else None,
        "building": group.building,
        "room": group.room,
        "startsAt": group.startsAt,
        "note": group.note,
        "experts": [{"id": u.id, "name": display_name(u)} for u in experts_users],
        "criteria": criteria,
        "markers": markers,
        "members": members_out,
        "notes": notes,
    }
    data = {"sheet": sheet, "isExpert": is_expert, "manage": manage, "me": actor.id}
    return _render(
        "staff/assessment/[id].html.j2",
        {**base, "data": data, "selected": request.query_params.get("m") or (member_ids[0] if member_ids else "")},
    )


# ---------------------------------------------------------------------------
# Собеседования
# ---------------------------------------------------------------------------


@router.get("/staff/interviews", response_class=HTMLResponse)
def staff_interviews_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    archived = request.query_params.get("show_archived", "") in ("1", "true", "on")
    rows = interviews.schedule(session, season_id, actor.id, archived)
    return _render(
        "staff/interviews.html.j2",
        {
            **base,
            "data": {"slots": rows, "canManage": can(actor, "interviews.manage")},
            "pool": {"people": interview_admin.interviewers_list(session)},
            "faculty": parse_faculty_filter(request.query_params.get("faculty", "")),
            "campus": request.query_params.get("campus", ""),
            "master": request.query_params.get("master", ""),
            "only_mine": request.query_params.get("only_mine", "") in ("1", "true", "on"),
            "show_archived": archived,
            "initial_date": request.query_params.get("date", ""),
        },
    )


# ---------------------------------------------------------------------------
# Итоги отбора
# ---------------------------------------------------------------------------


@router.get("/staff/decisions", response_class=HTMLResponse)
def staff_decisions_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    rows = rank_final(session, season_id)
    return _render(
        "staff/decisions.html.j2",
        {
            **base,
            "data": {"rows": rows},
            "faculty": parse_faculty_filter(request.query_params.get("faculty", "")),
            "participation": request.query_params.get("participation", ""),
            "sort": request.query_params.get("sort", "decision"),
        },
    )


# ---------------------------------------------------------------------------
# Дашборды
# ---------------------------------------------------------------------------


_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def _dashboard_date(raw: str) -> str:
    return raw if _DATE_RE.fullmatch(raw) else ""


def _parse_day_start(value: str) -> Any:
    from datetime import datetime

    return datetime.fromisoformat(f"{value}T00:00:00+03:00").astimezone(__import__("datetime").UTC)


def _parse_day_end(value: str) -> Any:
    from datetime import datetime

    return datetime.fromisoformat(f"{value}T23:59:59+03:00").astimezone(__import__("datetime").UTC)


@router.get("/staff/dashboards", response_class=HTMLResponse)
def staff_dashboards_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    qp = request.query_params
    faculty = parse_faculty_filter(qp.get("faculty", ""))
    course = qp.get("course", "")[:8]
    source = qp.get("source", "")[:80]
    building = qp.get("building", "")[:100]
    master = qp.get("master", "")
    day = _dashboard_date(qp.get("day", ""))
    assessment_day = _dashboard_date(qp.get("assessmentDay", qp.get("assessment_day", "")))
    interview_day = _dashboard_date(qp.get("interviewDay", qp.get("interview_day", "")))
    from_date = _dashboard_date(qp.get("from", ""))
    to_date = _dashboard_date(qp.get("to", ""))
    now = now_utc()
    now_dt = utcnow()
    start = _parse_day_start(from_date) if from_date else None
    end = _parse_day_end(to_date) if to_date else None
    payload = dashboard_payload(
        session,
        season_id,
        faculty=faculty,
        course=course,
        source=source,
        assessment_day=assessment_day,
        interview_day=interview_day,
        day=day,
        building=building,
        master=master,
        from_=start,
        to=end,
        now=now,
    )
    from datetime import timedelta

    tomorrow = (now + timedelta(days=1)).date().isoformat()
    day_after = (now + timedelta(days=2)).date().isoformat()
    return _render(
        "staff/dashboards.html.j2",
        {
            **base,
            "data": payload,
            "faculty": faculty,
            "course": course,
            "source": source,
            "day": day,
            "building": building,
            "master": master,
            "from": from_date,
            "to": to_date,
            "cumulative": qp.get("cumulative", "") in ("1", "true", "on"),
            "updated_at": now_dt,
            "tomorrow": tomorrow,
            "day_after": day_after,
            "assessment_day": assessment_day,
            "interview_day": interview_day,
            "quality_stage": qp.get("quality_stage", "INTERVIEW"),
            "review_stage": qp.get("review_stage", "APPLICATION"),
        },
    )


# ---------------------------------------------------------------------------
# Сообщения и личный кабинет
# ---------------------------------------------------------------------------


@router.get("/staff/messages", response_class=HTMLResponse)
def staff_messages_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    q = request.query_params.get("q", "")
    thread_id = request.query_params.get("thread", "")
    threads = messages_service.staff_threads(session, season_id)
    rows = []
    unread_count = 0
    needle = q.strip().casefold()
    for thread in threads:
        person = session.get(Users, thread.get("candidateId"))
        if person is None:
            continue
        name = thread.get("name", "Без имени")
        if (
            needle
            and needle not in str(name).casefold()
            and needle not in str(person.telegramUsername or "").casefold()
        ):
            continue
        last = session.execute(
            select(Messages).where(Messages.threadId == thread["id"]).order_by(Messages.createdAt.desc()).limit(1)
        ).scalar_one_or_none()
        app = session.execute(
            select(Applications).where(Applications.seasonId == season_id, Applications.userId == person.id).limit(1)
        ).scalar_one_or_none()
        unread = bool(thread.get("unread"))
        if unread:
            unread_count += 1
        rows.append(
            {
                "id": thread["id"],
                "name": name,
                "initials": ((person.firstName or "")[:1] + (person.lastName or "")[:1]).upper() or "?",
                "telegramUsername": person.telegramUsername,
                "applicationStatus": str(_val(app.status)).lower() if app else "none",
                "lastText": last.text if last else str(thread.get("lastMessage") or ""),
                "lastAuthor": _val(last.author) if last else "CANDIDATE",
                "lastMessageAt": thread.get("lastMessageAt"),
                "unread": unread,
            }
        )
    thread_data = None
    if thread_id:
        raw_thread = messages_service.staff_thread(session, season_id, thread_id)
        if raw_thread is not None:
            candidate = raw_thread.get("candidate") or {}
            person = session.get(Users, candidate.get("id")) if candidate.get("id") else None
            app = None
            if person is not None:
                app = session.execute(
                    select(Applications)
                    .where(Applications.seasonId == season_id, Applications.userId == person.id)
                    .limit(1)
                ).scalar_one_or_none()
            author_ids = {
                m.authorId
                for m in session.execute(select(Messages).where(Messages.threadId == thread_id)).scalars().all()
                if m.authorId
            }
            authors = {
                u.id: display_name(u)
                for u in session.execute(select(Users).where(Users.id.in_(author_ids or {""}))).scalars().all()
            }
            raw_messages = (
                session.execute(select(Messages).where(Messages.threadId == thread_id).order_by(Messages.createdAt))
                .scalars()
                .all()
            )
            msgs = []
            for m in raw_messages:
                author = _val(m.author)
                msgs.append(
                    {
                        "id": m.id,
                        "author": author,
                        "authorName": authors.get(
                            m.authorId or "", "Бот" if author == "BOT" else ("Вы" if author == "STAFF" else "")
                        ),
                        "text": m.text,
                        "via": _val(m.via),
                        "createdAt": m.createdAt,
                    }
                )
            thread_data = {
                "id": raw_thread["id"],
                "name": candidate.get("name", "Без имени"),
                "telegramUsername": candidate.get("telegramUsername"),
                "hasTelegram": bool(person is not None and person.telegramId is not None),
                "application": {"id": app.id, "status": str(_val(app.status))} if app else None,
                "messages": msgs,
            }
    return _render(
        "staff/messages.html.j2",
        {
            **base,
            "list": {"rows": rows, "unread": unread_count},
            "thread_id": thread_id,
            "thread": thread_data,
            "q": q,
        },
    )


@router.get("/staff/me", response_class=HTMLResponse)
def staff_me_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    row = session.get(Users, actor.id)
    if row is None:
        return _error(request, session, actor, 404, "Человек не найден.")
    role_rows = (
        session.execute(select(Roles).join(UserRoles, UserRoles.roleId == Roles.id).where(UserRoles.userId == row.id))
        .scalars()
        .all()
    )
    work = []
    for stage in STAGES:
        assigned = list(
            session.execute(
                select(Reviews.id).where(
                    Reviews.reviewerId == row.id, Reviews.stageKind == stage, Reviews.releasedAt.is_(None)
                )
            )
            .scalars()
            .all()
        )
        if not assigned:
            continue
        done = len(
            set(
                session.execute(select(ReviewScores.reviewId).where(ReviewScores.reviewId.in_(assigned)))
                .scalars()
                .all()
            )
        )
        work.append({"stage": stage, "assigned": len(assigned), "done": done})
    upcoming_interviews = session.execute(
        select(func.count())
        .select_from(SlotInterviewers)
        .join(InterviewSlots, InterviewSlots.id == SlotInterviewers.slotId)
        .where(SlotInterviewers.userId == row.id, InterviewSlots.startsAt > utcnow())
    ).scalar_one()
    data = {
        "id": row.id,
        "email": row.email,
        "firstName": row.firstName,
        "lastName": row.lastName,
        "name": actor.name,
        "avatar": actor.avatar,
        "isOwner": row.isOwner,
        "roles": [{"name": r.name, "color": r.color} for r in role_rows],
        "telegram": {"linked": row.telegramId is not None, "username": row.telegramUsername},
        "passwordSetAt": row.passwordSetAt,
        "since": row.createdAt,
        "work": work,
        "interviews": int(upcoming_interviews),
    }
    return _render("staff/me.html.j2", {**base, "data": data})


# ---------------------------------------------------------------------------
# Этапы и админка
# ---------------------------------------------------------------------------


@router.get("/staff/stages", response_class=HTMLResponse)
def staff_stages_page(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season = current_season(session)
    data: dict[str, Any] = {"season": None}
    if season is not None:
        data["season"] = {"title": season["title"], "stages": season["stages"]}
    return _render("staff/stages.html.j2", {**base, "data": data})


@router.get("/staff/admin", response_class=HTMLResponse)
def staff_admin_index(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    return _render("staff/admin/index.html.j2", base)


@router.get("/staff/admin/people", response_class=HTMLResponse)
def staff_admin_people(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    q = request.query_params.get("q", "")
    scope = request.query_params.get("scope", "staff")
    raw = admin_access.search_people(session, q)
    season_id = _season_id(session)
    people = []
    for item in raw:
        person = session.get(Users, item["id"])
        if person is None:
            continue
        roles = item.get("roles") or []
        is_owner = bool(item.get("isOwner"))
        if scope != "all" and not roles and not is_owner:
            continue
        app = None
        if season_id:
            app = session.execute(
                select(Applications)
                .where(Applications.seasonId == season_id, Applications.userId == person.id)
                .limit(1)
            ).scalar_one_or_none()
        people.append(
            {
                **item,
                "avatar": f"/api/avatars/{person.avatarKey}" if person.avatarKey else None,
                "blocked": str(_val(person.status)) == "BLOCKED",
                "hasPassword": person.passwordHash is not None,
                "hasTelegram": person.telegramId is not None,
                "nickname": person.nickname,
                "faculty": person.faculty,
                "application": str(_val(app.status)).lower() if app else "none",
            }
        )
    roles_all = admin_access.list_roles(session)
    role_list = [
        {
            "id": role["id"],
            "name": role["name"],
            "grantable": actor.is_owner or can_grant_role(actor, role["permissions"]),
        }
        for role in roles_all
    ]
    return _render(
        "staff/admin/people.html.j2",
        {
            **base,
            "data": {"people": people},
            "roles": {"roles": role_list},
            "scope": scope,
            "q": q,
        },
    )


@router.get("/staff/admin/roles", response_class=HTMLResponse)
def staff_admin_roles(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    roles_rows = admin_access.list_roles(session)
    roles = [
        {
            "id": role["id"],
            "name": role["name"],
            "description": role["description"],
            "color": role["color"],
            "permissions": role["permissions"],
            "isSystem": role["isSystem"],
            "people": role.get("users", 0),
            "grantable": actor.is_owner or can_grant_role(actor, role["permissions"]),
        }
        for role in roles_rows
    ]
    groups = [
        {
            "key": group.key,
            "label": group.label,
            "permissions": [{"key": p.key, "label": p.label, "description": p.description} for p in group.permissions],
        }
        for group in PERMISSION_GROUPS
    ]
    return _render(
        "staff/admin/roles.html.j2",
        {**base, "data": {"groups": groups, "roles": roles}},
    )


@router.get("/staff/admin/forms", response_class=HTMLResponse)
def staff_admin_forms(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    data = forms_service.load_editor(session, season_id)
    return _render(
        "staff/admin/forms.html.j2",
        {**base, "data": data, "tab": request.query_params.get("tab", "form")},
    )


@router.get("/staff/admin/forms-preview", response_class=HTMLResponse)
def staff_admin_forms_preview(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    return _render(
        "staff/admin/forms-preview.html.j2",
        {**base, "data": forms_service.load_editor(session, season_id)},
    )


@router.get("/staff/admin/guide", response_class=HTMLResponse)
def staff_admin_guide(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    questions = interview_guide.load_guide_questions(session, season_id)
    for question in questions:
        count = session.execute(
            select(func.count()).select_from(InterviewNotes).where(InterviewNotes.questionId == question["id"])
        ).scalar_one()
        question["_count"] = {"notes": int(count)}
    return _render("staff/admin/guide.html.j2", {**base, "data": {"questions": questions}})


@router.get("/staff/admin/broadcast", response_class=HTMLResponse)
def staff_admin_broadcast(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    segment = request.query_params.get("segment", "drafts")
    if segment not in SEGMENTS:
        segment = "drafts"
    count = 0
    season_id = _season_id(session)
    if season_id is not None and segment in SEGMENTS:
        count = len(segment_user_ids(session, season_id, segment))
    return _render(
        "staff/admin/broadcast.html.j2",
        {
            **base,
            "segment": segment,
            "preview": {"count": count},
            "arrival_options": ["Буду", "поменялись планы"],
        },
    )


@router.get("/staff/admin/site", response_class=HTMLResponse)
def staff_admin_site(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    content = load_site_content(session, season_id)
    data = {
        "content": content_dict(content),
        "defaults": content_dict(DEFAULT_CONTENT),
        "images": images_meta(session, season_id),
    }
    return _render("staff/admin/site.html.j2", {**base, "data": data, **data})


@router.get("/staff/admin/quiz", response_class=HTMLResponse)
def staff_admin_quiz(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    results = {
        "stats": quiz_test_overview(session, season_id),
        "canExport": can(actor, "applications.view_all"),
    }
    return _render(
        "staff/admin/quiz.html.j2",
        {
            **base,
            "results": results,
            "quiz": {"questions": load_quiz(session, season_id)},
        },
    )


_ACTION_LABELS: dict[str, str] = {
    "review.score": "Балл по критерию",
    "review.text": "Текст оценки",
    "review.take": "Взял анкету",
    "review.transfer": "Передача анкеты",
    "review.release": "Возврат анкеты",
    "role.save": "Сохранение роли",
    "role.delete": "Удаление роли",
    "role.grant": "Выдача роли",
    "role.revoke": "Отзыв роли",
    "user.block": "Блокировка",
    "user.telegram": "Telegram",
    "invite.create": "Приглашение",
    "form.section": "Раздел анкеты",
    "form.question": "Вопрос анкеты",
    "form.section_delete": "Удаление раздела",
    "form.question_delete": "Удаление вопроса",
    "form.criterion": "Критерий",
    "form.marker": "Маркер",
    "form.move": "Перемещение",
    "stage.update": "Этап",
    "decision.set": "Решение",
    "decision.bulk": "Массовое решение",
    "decision.export": "Выгрузка решений",
    "quiz.question": "Вопрос теста",
    "quiz.delete": "Удаление вопроса теста",
    "quiz.export": "Выгрузка теста",
    "broadcast.send": "Рассылка",
    "content.update": "Текст сайта",
    "content.image_upload": "Фото сайта",
}


@router.get("/staff/admin/audit", response_class=HTMLResponse)
def staff_admin_audit(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    group = request.query_params.get("group", "")
    data = admin_access.list_audit(session, action=group)
    rows = []
    for row in data["rows"]:
        meta = row.get("meta") if isinstance(row.get("meta"), dict) else {}
        rows.append(
            {
                **row,
                "label": _ACTION_LABELS.get(str(row.get("action")), str(row.get("action"))),
                "subject": None,
                "meta": meta,
            }
        )
    payload = {**data, "rows": rows, "more": data.get("nextOffset") is not None}
    return _render(
        "staff/admin/audit.html.j2",
        {**base, "data": payload, "group": group},
    )


@router.get("/staff/admin/assessment-tasks", response_class=HTMLResponse)
def staff_admin_assessment_tasks(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    season_id = _season_id(session)
    if season_id is None:
        return _error(request, session, actor, 404, "Сезон ещё не заведён.")
    return _render(
        "staff/admin/assessment-tasks.html.j2",
        {**base, "data": {"tasks": load_tasks(session, season_id, all_items=True)}},
    )


# ---------------------------------------------------------------------------
# /tg и неизвестные /staff/*
# ---------------------------------------------------------------------------


@router.get("/tg", response_class=HTMLResponse)
def tg_page() -> Response:
    return _render("tg/index.html.j2", {})


@router.get("/staff/{rest:path}", response_class=HTMLResponse)
def staff_unknown(
    rest: str,
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser | None, Depends(current_user)],
) -> Response:
    blocked, actor, base = _guard(request, session, user)
    if blocked is not None or actor is None:
        return cast(Response, blocked)
    return _render("staff/error.html.j2", {**base, "error_status": 404}, status_code=404)
