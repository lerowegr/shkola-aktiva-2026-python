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
from sqlalchemy import exists, func, select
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
from app.domain.assessment.groups import load_tasks
from app.domain.assessment.rules import (
    assessment_booking_issue,
    missed_assessment,
    slot_starts_at,
    value_of,
)
from app.domain.assessment.sessions import (
    assessment_experts,
    load_overview,
    load_session_staff_page,
)
from app.domain.assessment.sheet import load_sheet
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
    AssessmentInvites,
    AssessmentSessions,
    Criteria,
    FormQuestions,
    FormSections,
    InterviewBookings,
    InterviewNotes,
    InterviewSlots,
    Markers,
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
    Userstatus,
    t_assessment_experts,
)
from app.services.dashboards import dashboard_payload
from app.services.exports.quiz import test_overview as quiz_test_overview
from app.services.reporting.timefmt import msk_day_key as report_msk_day_key
from app.services.reporting.timefmt import now_utc
from app.web.staff import STAFF_PAGES, create_staff_environment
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
    return admin_access.staff_nav(session, user)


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
        "scoreComments": {s.criterionId: s.comment for s in score_rows if s.comment},
        "markers": {m.markerId: m.note for m in marker_rows},
        "comment": review.comment or "",
        "summary": summary,
        "updatedAt": review.updatedAt,
        "updatedBy": display_name(updater) if updater else None,
        "touched": review.updatedById is not None,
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


def _neighbours(
    session: Session,
    actor: CurrentUser,
    season_id: str,
    application_id: str,
    stage: str,
    scope: str,
) -> tuple[str | None, str | None]:
    query = select(Applications.id).where(
        Applications.seasonId == season_id,
        Applications.status == "SUBMITTED",
    )
    if stage == "HOMEWORK":
        query = query.where(
            exists().where(
                Submissions.applicationId == Applications.id,
                Submissions.stageKind == "HOMEWORK",
                Submissions.replacedAt.is_(None),
            )
        )
    elif stage == "INTERVIEW":
        query = query.where(
            exists().where(
                Reviews.applicationId == Applications.id,
                Reviews.stageKind == "INTERVIEW",
            )
        )
    if scope == "mine":
        query = query.where(
            exists().where(
                Reviews.applicationId == Applications.id,
                Reviews.stageKind == stage,
                Reviews.reviewerId == actor.id,
                Reviews.releasedAt.is_(None),
            )
        )
    ids = list(session.execute(query.order_by(Applications.submittedAt, Applications.id)).scalars().all())
    try:
        index = ids.index(application_id)
    except ValueError:
        return None, None
    previous = ids[index - 1] if index > 0 else None
    following = ids[index + 1] if index + 1 < len(ids) else None
    return previous, following


def _reviewers_with_load(session: Session, season_id: str) -> list[dict[str, Any]]:
    people = (
        session.execute(
            select(Users).where(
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
    counts = dict(
        session.execute(
            select(Reviews.reviewerId, func.count())
            .join(Applications, Applications.id == Reviews.applicationId)
            .where(Reviews.stageKind == "APPLICATION", Applications.seasonId == season_id)
            .group_by(Reviews.reviewerId)
        ).all()
    )
    rows = [{"id": person.id, "name": display_name(person), "load": int(counts.get(person.id, 0))} for person in people]
    rows.sort(key=lambda row: str(row["name"]).casefold())
    return rows


def _card_missed(session: Session, season_id: str, invite: AssessmentInvites | None) -> bool:
    if invite is None:
        return False
    now = utcnow()
    slots = (
        session.execute(
            select(AssessmentSessions)
            .where(AssessmentSessions.seasonId == season_id)
            .order_by(AssessmentSessions.startsAt, AssessmentSessions.id)
        )
        .scalars()
        .all()
    )
    starts = [slot_starts_at(slot.startsAt, slot.invited) for slot in slots]
    last_session_at = max(starts) if starts else None
    reserve = next((slot for slot in slots if slot.reserve), None)
    reserve_starts = slot_starts_at(reserve.startsAt, reserve.invited) if reserve is not None else None
    if assessment_booking_issue(invite, last_session_at, now) is not None:
        return True
    invite_session = session.get(AssessmentSessions, invite.sessionId)
    invite_starts = (
        slot_starts_at(invite_session.startsAt, invite_session.invited) if invite_session is not None else None
    )
    return missed_assessment(
        {
            "attended": invite.attended,
            "answer": value_of(invite.answer) if invite.answer is not None else None,
            "reserveQueued": invite.reserveQueued,
            "sessionStartsAt": invite_starts,
        },
        reserve_starts,
        now,
    )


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
    submissions_stage = "APPLICATION" if stage == "APPLICATION" else "HOMEWORK"
    submission_rows = list(
        session.execute(
            select(Submissions)
            .where(Submissions.applicationId == app.id, Submissions.stageKind == submissions_stage)
            .order_by(Submissions.submittedAt.desc(), Submissions.id.desc())
        )
        .scalars()
        .all()
    )
    if stage == "HOMEWORK" and not submission_rows:
        return _error(request, session, actor, 404, "Домашнее задание ещё не сдано.")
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
    assigned_to_me = any(review.reviewerId == actor.id and review.releasedAt is None for review in review_rows)
    may_review = assigned_to_me and can(actor, "applications.review")
    if not may_review and not can(actor, "applications.view_all"):
        return _error(request, session, actor, 403, "Эта анкета вам недоступна.")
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
    homework_sections = {s.title for s in sections if s.homework} if stage != "APPLICATION" else set()
    homework_tasks = [
        {"label": q.label, "help": q.help}
        for q in questions_rows
        if q.section in homework_sections and q.help and q.help.strip()
    ]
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
                "current": sub.replacedAt is None,
            }
        )
    invite = session.execute(
        select(AssessmentInvites).where(AssessmentInvites.applicationId == app.id)
    ).scalar_one_or_none()
    missed = _card_missed(session, season_id, invite)
    interview_info = None
    if stage == "INTERVIEW":
        booking_row = session.execute(
            select(InterviewBookings, InterviewSlots)
            .join(InterviewSlots, InterviewSlots.id == InterviewBookings.slotId)
            .where(InterviewBookings.applicationId == app.id, InterviewBookings.cancelledAt.is_(None))
            .limit(1)
        ).first()
        if booking_row is not None:
            _booking, slot = booking_row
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
            location = (
                f"{slot.location}, аудитория {slot.room}"
                if slot.room
                else f"{slot.location} — аудиторию сообщим дополнительно"
            )
            interview_info = {
                "startsAt": slot.startsAt,
                "endsAt": slot.endsAt,
                "location": location,
                "interviewers": interviewers,
            }
    season_data = current_season(session)
    task_kind = "APPLICATION" if stage == "APPLICATION" else "HOMEWORK"
    task_text = None
    if season_data is not None:
        for stage_row in cast(list[dict[str, Any]], season_data.get("stages") or []):
            if _val(stage_row.get("kind")) == task_kind:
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
        "task": task_text,
        "homeworkTasks": homework_tasks,
        "submissions": submissions_out,
        "interview": interview_info,
        "profile": {
            "lastName": app.lastName,
            "firstName": app.firstName,
            "middleName": app.middleName,
            "studentId": app.studentId,
        },
        "questions": questions,
        "criteria": criteria,
        "markers": markers,
        "reviews": reviews_out,
    }
    guide = interview_guide.load_guide(session, season_id, app.id, actor.id) if stage == "INTERVIEW" else None
    history = load_review_history(session, app.id, season_id, actor)
    history_data = history if isinstance(history, dict) else {"stages": []}
    can_review = can(actor, "applications.review")
    can_assign = can(actor, "applications.assign")
    colleagues = admin_access.colleagues(session, season_id) if can_review else []
    reviewers = _reviewers_with_load(session, season_id) if can_assign else []
    raw_from = request.query_params.get("from", "mine")
    if raw_from == "mine" and assigned_to_me:
        scope = "mine"
    elif can(actor, "applications.view_all"):
        scope = "all"
    else:
        scope = "mine"
    prev_id, next_id = _neighbours(session, actor, season_id, app.id, stage, scope)
    data = {
        "card": card,
        "stage": stage,
        "canEdit": may_review,
        "canAssign": can_assign,
        "scope": scope,
        "guide": guide,
        "prev": prev_id,
        "next": next_id,
    }
    return _render(
        "staff/applications/[id].html.j2",
        {
            **base,
            "data": data,
            "history": history_data,
            "colleagues": colleagues,
            "reviewers": reviewers,
            "can_message": can(actor, "messages.reply"),
            "can_manage_interviews": can(actor, "interviews.manage"),
            "can_review": can_review,
            "current_path": request.url.path,
        },
    )


# ---------------------------------------------------------------------------
# Центр оценки
# ---------------------------------------------------------------------------


def _assessment_overview(session: Session, actor: CurrentUser, season_id: str) -> dict[str, Any]:
    manage = can(actor, "applications.assign")
    view_all = manage or can(actor, "applications.view_all")
    overview = load_overview(session, season_id, None if view_all else actor.id)
    season = current_season(session)
    stage_info: dict[str, Any] | None = None
    if season is not None:
        for stage in cast(list[dict[str, Any]], season.get("stages") or []):
            if _val(stage.get("kind")) == "ASSESSMENT":
                stage_info = {
                    "title": stage.get("title"),
                    "state": stage.get("state"),
                    "opensAt": stage.get("opensAt"),
                    "closesAt": stage.get("closesAt"),
                }
                break
    criteria_count = session.execute(
        select(func.count())
        .select_from(Criteria)
        .where(Criteria.seasonId == season_id, Criteria.stageKind == "ASSESSMENT")
    ).scalar_one()
    overview.update(
        {
            "manage": manage,
            "viewAll": view_all,
            "me": actor.id,
            "year": _season_year(session),
            "stage": stage_info,
            "criteria": int(criteria_count),
            "experts": assessment_experts(session) if manage else [],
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
    if not can(actor, "applications.assign") and not can(actor, "applications.review"):
        return _error(request, session, actor, 403, "Центр оценки — для мастеров отбора и распределяющих.")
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
    manage = can(actor, "applications.assign")
    if not manage and not can(actor, "applications.view_all"):
        return _error(
            request,
            session,
            actor,
            403,
            "Страница сбора — для распределяющих. Ваши подгруппы — в «Центре оценки».",
        )
    data = load_session_staff_page(session, season_id, session_id, manage)
    if data is None:
        return _error(request, session, actor, 404, "Сбор не найден.")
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
    is_expert = (
        session.execute(
            select(t_assessment_experts.c.userId).where(
                t_assessment_experts.c.groupId == group_id,
                t_assessment_experts.c.userId == actor.id,
            )
        ).scalar_one_or_none()
        is not None
    )
    manage = can(actor, "applications.assign")
    viewer = manage or can(actor, "applications.view_all")
    if not ((is_expert and can(actor, "applications.review")) or viewer):
        return _error(request, session, actor, 403, "Эта подгруппа не ваша — её оценивают другие эксперты.")
    sheet = load_sheet(session, season_id, group_id, actor.id)
    if sheet is None:
        return _error(request, session, actor, 404, "Подгруппа не найдена.")
    members = sheet.get("members") or []
    selected = request.query_params.get("m") or (members[0]["applicationId"] if members else "")
    data = {"sheet": sheet, "isExpert": is_expert, "manage": manage, "me": actor.id}
    return _render(
        "staff/assessment/[id].html.j2",
        {**base, "data": data, "selected": selected},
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
    listing = messages_service.list_threads(session, season_id, q)
    thread_data = messages_service.staff_thread(session, thread_id, actor.id) if thread_id else None
    return _render(
        "staff/messages.html.j2",
        {
            **base,
            "list": listing,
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
    data = admin_access.staff_me(session, actor)
    if data is None:
        return _error(request, session, actor, 404, "Человек не найден.")
    data.update({"id": actor.id, "name": actor.name, "avatar": actor.avatar})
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
    raw = admin_access.search_people(session, q, scope if scope in ("staff", "all") else "staff")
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
    data = admin_access.list_audit(session, group=group)
    rows = []
    for row in data["rows"]:
        meta = row.get("meta") if isinstance(row.get("meta"), dict) else {}
        rows.append(
            {
                **row,
                "label": admin_access.audit_label(str(row.get("action"))),
                "subject": row.get("subject"),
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
