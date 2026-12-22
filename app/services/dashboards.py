"""Аналитические отчёты дашбордов (порт ``lib/dashboards.ts``).

Только чтение. Все дни считаются по Москве независимо от пояса процесса;
время в БД хранится как naive UTC (как и в Prisma-версии).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import exists, func, select, text
from sqlalchemy.orm import Session

from app.core.time import as_utc
from app.domain.applications.review import review_summary
from app.domain.assessment.rules import slot_starts_at
from app.domain.decisions.decisions import FINAL_PARTS
from app.domain.profile.faculty import NO_FACULTY, faculty_matches
from app.models import (
    Answers,
    Applications,
    AssessmentInvites,
    AssessmentSessions,
    Criteria,
    DailySolutions,
    FormQuestions,
    GameResults,
    InterviewBookings,
    InterviewSlots,
    Messages,
    MessageThreads,
    NotificationDeliveries,
    PushSubscriptions,
    QuizAttempts,
    Reviews,
    ReviewScores,
    SlotInterviewers,
    StageDecisions,
    Submissions,
    UserRoles,
    Users,
)
from app.services.reporting.timefmt import (
    mean1,
    median,
    msk_day_key,
    msk_day_range,
    msk_time,
    naive_utc,
    now_utc,
    pct_round,
    round1,
    round_js,
    ru_sort_key,
)

HOUR = 3600.0
FINAL_PARTS_LIST: tuple[str, ...] = tuple(FINAL_PARTS)
EVALUATED_STAGES: tuple[str, ...] = ("APPLICATION", "HOMEWORK", "INTERVIEW")


def _val(item: Any) -> Any:
    return item.value if hasattr(item, "value") else item


def _display(first: str | None, last: str | None, username: str | None, email: str | None) -> str:
    full = " ".join(part for part in (first, last) if part).strip()
    if full:
        return full
    if username:
        return f"@{username}"
    return email or "Без имени"


def _person_name(last: str | None, first: str | None) -> str:
    return " ".join(part for part in (last, first) if part) or "Без имени"


def _candidate_conditions() -> list[Any]:
    return [
        Users.isOwner.is_(False),
        ~exists(select(UserRoles.id).where(UserRoles.userId == Users.id)),
    ]


def _user_slice_conditions(faculty: str = "", course: str = "") -> list[Any]:
    conditions: list[Any] = []
    if faculty:
        conditions.append(Users.faculty.is_(None) if faculty == NO_FACULTY else Users.faculty == faculty)
    if course:
        conditions.append(Users.course == course)
    return conditions


def _as_filters(filters: Any, now: datetime | None) -> tuple[dict[str, Any], datetime | None]:
    """Поддержка и dict-фильтров (как в JS), и keyword-аргументов."""
    if isinstance(filters, datetime):
        return {}, filters if now is None else now
    if isinstance(filters, Mapping):
        return dict(filters), now
    return {}, now


def _pick(
    filters: Mapping[str, Any],
    key: str,
    camel: str,
    explicit: str | None,
    default: str = "",
) -> str:
    if explicit is not None:
        return explicit
    for name in (camel, key):
        value = filters.get(name)
        if value is not None:
            return str(value)
    return default


# ---------------------------------------------------------------------------
# Воронка и динамика
# ---------------------------------------------------------------------------


def funnel(
    session: Session,
    season_id: str,
    filters: Any = None,
    *,
    faculty: str | None = None,
    course: str | None = None,
    source: str | None = None,
) -> list[dict[str, Any]]:
    mapping, _ = _as_filters(filters, None)
    faculty = _pick(mapping, "faculty", "faculty", faculty)
    course = _pick(mapping, "course", "course", course)
    source = _pick(mapping, "source", "source", source)
    source_ids: set[str] | None = None
    if source:
        question_id = session.execute(
            select(FormQuestions.id)
            .where(
                FormQuestions.seasonId == season_id,
                FormQuestions.stageKind == "APPLICATION",
                FormQuestions.label.ilike("%узнал%"),
            )
            .limit(1)
        ).scalar_one_or_none()
        source_ids = set()
        if question_id:
            rows = session.execute(
                select(Answers.applicationId, Answers.value)
                .join(Applications, Applications.id == Answers.applicationId)
                .where(
                    Answers.questionId == question_id,
                    Applications.seasonId == season_id,
                    Applications.status == "SUBMITTED",
                )
            ).all()
            for application_id, value in rows:
                values = value if isinstance(value, list) else [value]
                if source in values:
                    source_ids.add(application_id)

    user_conditions = _user_slice_conditions(faculty, course)
    registered = int(
        session.execute(
            select(func.count()).select_from(Users).where(*_candidate_conditions(), *user_conditions)
        ).scalar_one()
    )

    applications = session.execute(
        select(Applications.id, Applications.status)
        .join(Users, Users.id == Applications.userId)
        .where(Applications.seasonId == season_id, *user_conditions)
    ).all()
    application_ids = [row.id for row in applications]
    submissions: set[str] = set()
    invites: dict[str, tuple[Any, bool]] = {}
    bookings: set[str] = set()
    decisions: set[str] = set()
    if application_ids:
        submissions = set(
            session.execute(
                select(Submissions.applicationId).where(
                    Submissions.applicationId.in_(application_ids),
                    Submissions.stageKind == "HOMEWORK",
                    Submissions.replacedAt.is_(None),
                )
            )
            .scalars()
            .all()
        )
        for app_id, answer, queued in session.execute(
            select(AssessmentInvites.applicationId, AssessmentInvites.answer, AssessmentInvites.reserveQueued).where(
                AssessmentInvites.applicationId.in_(application_ids)
            )
        ).all():
            invites[app_id] = (answer, bool(queued))
        bookings = set(
            session.execute(
                select(InterviewBookings.applicationId).where(
                    InterviewBookings.applicationId.in_(application_ids),
                    InterviewBookings.cancelledAt.is_(None),
                )
            )
            .scalars()
            .all()
        )
        decisions = set(
            session.execute(
                select(StageDecisions.applicationId).where(
                    StageDecisions.applicationId.in_(application_ids),
                    StageDecisions.stageKind == "INTERVIEW",
                    StageDecisions.outcome == "PASSED",
                    StageDecisions.publishedAt.is_not(None),
                )
            )
            .scalars()
            .all()
        )

    def in_slice(application_id: str) -> bool:
        return source_ids is None or application_id in source_ids

    sliced = [row for row in applications if in_slice(row.id)]

    def count(predicate: Any) -> int:
        return sum(1 for row in sliced if predicate(row))

    return [
        {"key": "registered", "label": "Вошли на сайт", "count": registered},
        {"key": "started", "label": "Начали анкету", "count": len(sliced)},
        {
            "key": "submitted",
            "label": "Отправили анкету",
            "count": count(lambda row: _val(row.status) == "SUBMITTED"),
        },
        {"key": "homework", "label": "Сдали ДЗ", "count": count(lambda row: row.id in submissions)},
        {
            "key": "assessment",
            "label": "Придут на ЦО",
            "count": count(
                lambda row: (
                    row.id in invites and _val(invites[row.id][0]) in ("GOING", "RESERVE") and not invites[row.id][1]
                )
            ),
        },
        {"key": "booked", "label": "Записались на собеседование", "count": count(lambda row: row.id in bookings)},
        {"key": "accepted", "label": "Прошли отбор", "count": count(lambda row: row.id in decisions)},
    ]


def daily(
    session: Session,
    season_id: str,
    days: int = 30,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    now_aware = now_utc(now)
    from_dt = naive_utc(now_aware - timedelta(days=days))
    registered = session.execute(
        text(
            """
            SELECT to_char(("createdAt" AT TIME ZONE 'UTC') AT TIME ZONE 'Europe/Moscow', 'YYYY-MM-DD') AS day,
                   count(*) AS n
            FROM users u
            WHERE u."createdAt" >= :from_dt AND u."isOwner" = false
              AND NOT EXISTS (SELECT 1 FROM user_roles r WHERE r."userId" = u.id)
            GROUP BY 1
            """
        ),
        {"from_dt": from_dt},
    ).mappings()
    submitted = session.execute(
        text(
            """
            SELECT to_char(("submittedAt" AT TIME ZONE 'UTC') AT TIME ZONE 'Europe/Moscow', 'YYYY-MM-DD') AS day,
                   count(*) AS n
            FROM applications
            WHERE "seasonId" = :season_id AND status = 'SUBMITTED' AND "submittedAt" >= :from_dt
            GROUP BY 1
            """
        ),
        {"from_dt": from_dt, "season_id": season_id},
    ).mappings()
    reg = {str(row["day"]): int(row["n"]) for row in registered}
    sub = {str(row["day"]): int(row["n"]) for row in submitted}

    points: list[dict[str, Any]] = []
    for index in range(days - 1, -1, -1):
        day = msk_day_key(now_aware - timedelta(days=index))
        points.append({"day": day, "registered": reg.get(day, 0), "submitted": sub.get(day, 0)})
    return points


# ---------------------------------------------------------------------------
# Центр оценки и собеседования
# ---------------------------------------------------------------------------


def _attendance_day(
    session_starts_at: datetime,
    answer: str | None,
    reserve_queued: bool,
    attended: bool,
    reserve_starts_at: datetime | None,
) -> datetime | None:
    if reserve_queued:
        return session_starts_at if attended else None
    if answer is None or answer == "CANT":
        return session_starts_at if attended else None
    if answer == "RESERVE":
        if reserve_starts_at is not None:
            return reserve_starts_at
        return session_starts_at if attended else None
    return session_starts_at


def _missed_assessment(
    attended: bool,
    answer: str | None,
    reserve_queued: bool,
    session_starts_at: datetime,
    reserve_starts_at: datetime | None,
    now: datetime,
) -> bool:
    if attended:
        return False
    day = _attendance_day(session_starts_at, answer, reserve_queued, attended, reserve_starts_at)
    return day is not None and msk_day_key(day) < msk_day_key(now)


def _review_done_map(
    session: Session,
    application_ids: list[str],
    criteria: list[dict[str, Any]],
) -> dict[str, bool]:
    """Для каждой заявки: есть ли полностью проверенный отзыв этапа INTERVIEW."""
    if not application_ids:
        return {}
    reviews = session.execute(
        select(Reviews.id, Reviews.applicationId).where(
            Reviews.applicationId.in_(application_ids),
            Reviews.stageKind == "INTERVIEW",
        )
    ).all()
    scores_by_review: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if reviews:
        for review_id, criterion_id, score in session.execute(
            select(ReviewScores.reviewId, ReviewScores.criterionId, ReviewScores.score).where(
                ReviewScores.reviewId.in_([row.id for row in reviews])
            )
        ).all():
            scores_by_review[review_id].append({"criterionId": criterion_id, "score": score})
    result: dict[str, bool] = {}
    for review in reviews:
        if review_summary(criteria, scores_by_review.get(review.id, []))["status"] == "done":
            result[review.applicationId] = True
        else:
            result.setdefault(review.applicationId, False)
    return result


def assessment_report(
    session: Session,
    season_id: str,
    filters: Any = None,
    now: datetime | None = None,
    *,
    faculty: str | None = None,
    assessment_day: str | None = None,
    interview_day: str | None = None,
) -> dict[str, Any]:
    mapping, now = _as_filters(filters, now)
    faculty = _pick(mapping, "faculty", "faculty", faculty)
    assessment_day = _pick(mapping, "assessment_day", "assessmentDay", assessment_day)
    interview_day = _pick(mapping, "interview_day", "interviewDay", interview_day)
    now_aware = now_utc(now)
    day_filter = assessment_day or None
    sessions = session.execute(
        select(
            AssessmentSessions.startsAt,
            AssessmentSessions.reserve,
            AssessmentSessions.invited,
        )
        .where(AssessmentSessions.seasonId == season_id)
        .order_by(AssessmentSessions.startsAt.asc())
    ).all()
    reserve_row = session.execute(
        select(
            AssessmentSessions.startsAt,
            AssessmentSessions.invited,
        )
        .where(AssessmentSessions.seasonId == season_id, AssessmentSessions.reserve.is_(True))
        .order_by(AssessmentSessions.startsAt.asc(), AssessmentSessions.id.asc())
        .limit(1)
    ).first()
    criteria_rows = session.execute(
        select(Criteria.id, Criteria.maxScore).where(Criteria.seasonId == season_id, Criteria.stageKind == "INTERVIEW")
    ).all()
    criteria = [{"id": row.id, "maxScore": row.maxScore} for row in criteria_rows]

    option_map: dict[str, bool] = {}
    for starts_at, reserve, invited in sessions:
        option_day = msk_day_key(slot_starts_at(starts_at, invited))
        option_map[option_day] = option_map.get(option_day, False) or bool(reserve)
    options: list[dict[str, Any]] = [
        {"day": option_day, "reserve": option_map[option_day]} for option_day in sorted(option_map)
    ]

    points: dict[str, dict[str, Any]] = {}
    for option in options:
        if day_filter and option["day"] != day_filter:
            continue
        points[option["day"]] = {
            "day": option["day"],
            "reserve": option["reserve"],
            "attended": 0,
            "missed": 0,
            "pending": 0,
        }

    reserve_starts_at = slot_starts_at(reserve_row.startsAt, reserve_row.invited) if reserve_row else None

    applications = session.execute(
        select(
            Applications.id,
            Users.faculty,
            AssessmentInvites.attended,
            AssessmentInvites.answer,
            AssessmentInvites.reserveQueued,
            AssessmentSessions.startsAt,
            AssessmentSessions.invited,
        )
        .join(Users, Users.id == Applications.userId)
        .join(AssessmentInvites, AssessmentInvites.applicationId == Applications.id)
        .join(AssessmentSessions, AssessmentSessions.id == AssessmentInvites.sessionId)
        .where(Applications.seasonId == season_id, Applications.status == "SUBMITTED")
    ).all()
    app_ids = [row.id for row in applications]

    bookings: dict[str, list[datetime]] = defaultdict(list)
    if app_ids:
        for app_id, starts_at in session.execute(
            select(InterviewBookings.applicationId, InterviewSlots.startsAt)
            .join(InterviewSlots, InterviewSlots.id == InterviewBookings.slotId)
            .where(
                InterviewBookings.applicationId.in_(app_ids),
                InterviewBookings.cancelledAt.is_(None),
            )
        ).all():
            bookings[app_id].append(starts_at)

    scored_map = _review_done_map(session, app_ids, criteria)

    decisions: dict[str, list[tuple[Any, Any]]] = defaultdict(list)
    if app_ids:
        for app_id, outcome, published_at in session.execute(
            select(StageDecisions.applicationId, StageDecisions.outcome, StageDecisions.publishedAt).where(
                StageDecisions.applicationId.in_(app_ids),
                StageDecisions.stageKind == "INTERVIEW",
            )
        ).all():
            decisions[app_id].append((outcome, published_at))

    cohort: list[Any] = []
    for application in applications:
        if not faculty_matches(application.faculty, faculty):
            continue
        session_starts = slot_starts_at(application.startsAt, application.invited)
        answer = _val(application.answer)
        attended_day = _attendance_day(
            session_starts,
            answer,
            bool(application.reserveQueued),
            bool(application.attended),
            reserve_starts_at,
        )
        day_key = msk_day_key(attended_day) if attended_day is not None else None
        if day_key and day_key in points:
            point = points[day_key]
            if application.attended:
                point["attended"] += 1
            elif _missed_assessment(
                bool(application.attended),
                answer,
                bool(application.reserveQueued),
                session_starts,
                reserve_starts_at,
                now_aware,
            ):
                point["missed"] += 1
            else:
                point["pending"] += 1
        if application.attended and (not day_filter or day_key == day_filter):
            cohort.append(application.id)

    interview_day_filter = interview_day or None
    booked = [
        app_id
        for app_id in cohort
        if any(
            not interview_day_filter or msk_day_key(slot_start) == interview_day_filter
            for slot_start in bookings.get(app_id, [])
        )
    ]
    scored = [app_id for app_id in booked if scored_map.get(app_id)]
    accepted = [
        app_id
        for app_id in scored
        if any(
            _val(outcome) == "PASSED" and published_at is not None
            for outcome, published_at in decisions.get(app_id, [])
        )
    ]

    return {
        "days": sorted(points.values(), key=lambda point: point["day"]),
        "options": options,
        "conversion": [
            {"key": "attended", "label": "Пришли на ЦО", "count": len(cohort)},
            {"key": "booked", "label": "Записались на собеседование", "count": len(booked)},
            {"key": "scored", "label": "Получили оценки собеседования", "count": len(scored)},
            {"key": "accepted", "label": "Приняты в Школу", "count": len(accepted)},
        ],
    }


def interviews_report(
    session: Session,
    season_id: str,
    filters: Any = None,
    *,
    faculty: str | None = None,
    interview_day: str | None = None,
) -> dict[str, Any]:
    mapping, _ = _as_filters(filters, None)
    faculty = _pick(mapping, "faculty", "faculty", faculty)
    interview_day = _pick(mapping, "interview_day", "interviewDay", interview_day)
    day_filter = interview_day or None
    criteria_rows = session.execute(
        select(Criteria.id, Criteria.maxScore).where(Criteria.seasonId == season_id, Criteria.stageKind == "INTERVIEW")
    ).all()
    criteria = [{"id": row.id, "maxScore": row.maxScore} for row in criteria_rows]
    slots = session.execute(
        select(InterviewSlots.id, InterviewSlots.startsAt)
        .where(InterviewSlots.seasonId == season_id, InterviewSlots.archivedAt.is_(None))
        .order_by(InterviewSlots.startsAt.asc())
    ).all()
    slot_ids = [row.id for row in slots]
    options = [{"day": day} for day in sorted({msk_day_key(row.startsAt) for row in slots})]
    points: dict[str, dict[str, Any]] = {}
    for option in options:
        if day_filter and option["day"] != day_filter:
            continue
        points[option["day"]] = {"day": option["day"], "slots": 0, "booked": 0, "scored": 0}
    if not slots:
        return {"days": [], "options": []}

    bookings = session.execute(
        select(InterviewBookings.slotId, Applications.id, Users.faculty)
        .join(Applications, Applications.id == InterviewBookings.applicationId)
        .join(Users, Users.id == Applications.userId)
        .where(InterviewBookings.slotId.in_(slot_ids), InterviewBookings.cancelledAt.is_(None))
    ).all()
    booked_by_slot: dict[str, list[Any]] = defaultdict(list)
    for row in bookings:
        booked_by_slot[row.slotId].append(row)
    app_ids = sorted({row.id for row in bookings})
    scored_map = _review_done_map(session, app_ids, criteria)

    for slot in slots:
        day = msk_day_key(slot.startsAt)
        point = points.get(day)
        if point is None:
            continue
        point["slots"] += 1
        for booking in booked_by_slot.get(slot.id, []):
            if not faculty_matches(booking.faculty, faculty):
                continue
            point["booked"] += 1
            if scored_map.get(booking.id):
                point["scored"] += 1
    return {
        "days": sorted(points.values(), key=lambda point: point["day"]),
        "options": options,
    }


# ---------------------------------------------------------------------------
# Оценки: мастера, разрезы, каналы
# ---------------------------------------------------------------------------


def stage_stats(session: Session, season_id: str, stage: str) -> dict[str, Any]:
    criteria_rows = session.execute(
        select(Criteria.id, Criteria.maxScore).where(Criteria.seasonId == season_id, Criteria.stageKind == stage)
    ).all()
    criteria = [{"id": row.id, "maxScore": row.maxScore} for row in criteria_rows]
    max_score = sum(int(row.maxScore) for row in criteria_rows)
    histogram = [0] * (max_score + 1)

    reviews = session.execute(
        select(
            Reviews.id,
            Reviews.reviewerId,
            Users.firstName,
            Users.lastName,
            Users.telegramUsername,
            Users.email,
            Users.avatarKey,
        )
        .join(Users, Users.id == Reviews.reviewerId)
        .join(Applications, Applications.id == Reviews.applicationId)
        .where(
            Reviews.stageKind == stage,
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
        )
    ).all()
    scores_by_review: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if reviews:
        for review_id, criterion_id, score in session.execute(
            select(ReviewScores.reviewId, ReviewScores.criterionId, ReviewScores.score).where(
                ReviewScores.reviewId.in_([row.id for row in reviews])
            )
        ).all():
            scores_by_review[review_id].append({"criterionId": criterion_id, "score": score})

    by_reviewer: dict[str, dict[str, Any]] = {}
    all_totals: list[float] = []
    for review in reviews:
        row = by_reviewer.get(review.reviewerId)
        if row is None:
            row = {
                "id": review.reviewerId,
                "name": _display(review.firstName, review.lastName, review.telegramUsername, review.email),
                "avatar": f"/api/avatars/{review.avatarKey}" if review.avatarKey else None,
                "assigned": 0,
                "done": 0,
                "totals": [],
            }
            by_reviewer[review.reviewerId] = row
        row["assigned"] += 1
        summary = review_summary(criteria, scores_by_review.get(review.id, []))
        if summary["status"] == "done" and summary["total"] is not None:
            total = int(summary["total"])
            row["done"] += 1
            row["totals"].append(total)
            all_totals.append(total)
            if 0 <= total < len(histogram):
                histogram[total] += 1
            else:
                histogram[total] = histogram[total] + 1 if total < len(histogram) else 1
    reviewers = []
    for row in by_reviewer.values():
        totals = row.pop("totals")
        row["average"] = mean1(totals)
        reviewers.append(row)
    reviewers.sort(key=lambda item: ru_sort_key(str(item["name"])))
    return {
        "max": max_score,
        "histogram": histogram,
        "overall": mean1(all_totals),
        "reviewers": reviewers,
    }


def breakdowns(session: Session, season_id: str) -> list[dict[str, Any]]:
    questions = session.execute(
        select(FormQuestions.id, FormQuestions.label, FormQuestions.options)
        .where(
            FormQuestions.seasonId == season_id,
            FormQuestions.stageKind == "APPLICATION",
            FormQuestions.type.in_(("SINGLE_CHOICE", "MULTI_CHOICE")),
        )
        .order_by(FormQuestions.order.asc(), FormQuestions.id.asc())
    ).all()
    question_ids = [row.id for row in questions]
    answers_by_question: dict[str, list[Any]] = defaultdict(list)
    if question_ids:
        for question_id, value in session.execute(
            select(Answers.questionId, Answers.value)
            .join(Applications, Applications.id == Answers.applicationId)
            .where(Answers.questionId.in_(question_ids), Applications.status == "SUBMITTED")
        ).all():
            answers_by_question[question_id].append(value)

    result: list[dict[str, Any]] = []
    for question in questions:
        counts: dict[str, int] = {}
        for option in question.options or []:
            counts[option] = 0
        for value in answers_by_question.get(question.id, []):
            values = value if isinstance(value, list) else [value]
            for item in values:
                if isinstance(item, str) and item in counts:
                    counts[item] += 1
        result.append(
            {
                "question": question.label,
                "rows": [{"label": label, "count": count} for label, count in counts.items()],
            }
        )
    return result


def channels(session: Session) -> dict[str, Any]:
    candidate = _candidate_conditions()
    candidates = int(session.execute(select(func.count()).select_from(Users).where(*candidate)).scalar_one())
    telegram = int(
        session.execute(
            select(func.count()).select_from(Users).where(*candidate, Users.telegramId.is_not(None))
        ).scalar_one()
    )
    push = int(
        session.execute(
            select(func.count(func.distinct(PushSubscriptions.userId)))
            .select_from(PushSubscriptions)
            .join(Users, Users.id == PushSubscriptions.userId)
            .where(*candidate)
        ).scalar_one()
    )
    grouped: dict[tuple[str, str], int] = {}
    for channel_value, status_value, count in session.execute(
        select(NotificationDeliveries.channel, NotificationDeliveries.status, func.count()).group_by(
            NotificationDeliveries.channel, NotificationDeliveries.status
        )
    ).all():
        grouped[(str(_val(channel_value)), str(_val(status_value)))] = int(count)
    deliveries = []
    for channel in ("TELEGRAM", "PUSH"):
        deliveries.append(
            {
                "channel": channel,
                "sent": grouped.get((channel, "SENT"), 0),
                "skipped": grouped.get((channel, "SKIPPED"), 0),
                "failed": grouped.get((channel, "FAILED"), 0),
                "pending": grouped.get((channel, "PENDING"), 0),
            }
        )
    return {"candidates": candidates, "telegram": telegram, "push": push, "deliveries": deliveries}


def games_activity(session: Session) -> dict[str, int]:
    candidate = _candidate_conditions()
    players = int(
        session.execute(
            select(func.count())
            .select_from(Users)
            .where(*candidate, exists(select(GameResults.id).where(GameResults.userId == Users.id)))
        ).scalar_one()
    )
    plays = int(
        session.execute(
            select(func.count()).select_from(GameResults).join(Users, Users.id == GameResults.userId).where(*candidate)
        ).scalar_one()
    )
    return {"players": players, "plays": plays}


# ---------------------------------------------------------------------------
# Оперативные отчёты: «сейчас», места, переписка
# ---------------------------------------------------------------------------


def load_threads(
    session: Session,
    season_id: str,
    faculty: str = "",
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    now_aware = now_utc(now)
    conditions = [
        MessageThreads.seasonId == season_id,
        Users.isOwner.is_(False),
        ~exists(select(UserRoles.id).where(UserRoles.userId == Users.id)),
        *_user_slice_conditions(faculty),
    ]
    thread_rows = session.execute(
        select(
            MessageThreads.id,
            MessageThreads.lastMessageAt,
            Users.firstName,
            Users.lastName,
            Users.faculty,
        )
        .join(Users, Users.id == MessageThreads.candidateId)
        .where(*conditions)
    ).all()
    thread_ids = [row.id for row in thread_rows]
    messages_by_thread: dict[str, list[Any]] = defaultdict(list)
    if thread_ids:
        message_rows = session.execute(
            select(
                Messages.threadId,
                Messages.author,
                Messages.createdAt,
                Messages.authorId,
                Users.id.label("ref_id"),
                Users.firstName,
                Users.lastName,
            )
            .outerjoin(Users, Users.id == Messages.authorId)
            .where(Messages.threadId.in_(thread_ids))
            .order_by(Messages.createdAt.desc())
        ).all()
        for message in message_rows:
            bucket = messages_by_thread[message.threadId]
            if len(bucket) < 30:
                bucket.append(message)

    rows: list[dict[str, Any]] = []
    for thread in thread_rows:
        messages = messages_by_thread.get(thread.id, [])
        if not messages:
            continue
        last = messages[0]
        if _val(last.author) != "CANDIDATE":
            continue
        last_staff = next(
            (message for message in messages if _val(message.author) == "STAFF" and message.ref_id is not None),
            None,
        )
        waiting = (now_aware - as_utc(thread.lastMessageAt)).total_seconds() / HOUR
        rows.append(
            {
                "threadId": thread.id,
                "name": _person_name(thread.lastName, thread.firstName),
                "faculty": thread.faculty,
                "waitingHours": round1(waiting),
                "lastByStaff": _person_name(last_staff.lastName, last_staff.firstName) if last_staff else None,
            }
        )
    rows.sort(key=lambda row: float(row["waitingHours"]), reverse=True)
    return rows


def message_backlog(
    session: Session,
    season_id: str,
    filters: Any = None,
    now: datetime | None = None,
    *,
    faculty: str | None = None,
) -> dict[str, Any]:
    mapping, now = _as_filters(filters, now)
    faculty = _pick(mapping, "faculty", "faculty", faculty)
    rows = load_threads(session, season_id, faculty, now)
    labels = ["Ждут меньше 6 часов", "От 6 до 24 часов", "Дольше суток"]

    def bucket(hours: float) -> int:
        return 0 if hours < 6 else (1 if hours < 24 else 2)

    buckets = [
        {"label": label, "count": sum(1 for row in rows if bucket(float(row["waitingHours"])) == index)}
        for index, label in enumerate(labels)
    ]
    return {
        "open": len(rows),
        "buckets": buckets,
        "rows": [
            {
                "threadId": row["threadId"],
                "name": row["name"],
                "faculty": row["faculty"],
                "waitingHours": row["waitingHours"],
                "lastByStaff": row["lastByStaff"],
            }
            for row in rows[:100]
        ],
    }


def today_board(
    session: Session,
    season_id: str,
    filters: Any = None,
    now: datetime | None = None,
    *,
    faculty: str | None = None,
    day: str | None = None,
) -> dict[str, Any]:
    mapping, now = _as_filters(filters, now)
    faculty = _pick(mapping, "faculty", "faculty", faculty)
    day = _pick(mapping, "day", "day", day)
    now_aware = now_utc(now)
    target_day = day or msk_day_key(now_aware)
    start, end = msk_day_range(target_day)
    from_dt, to_dt = naive_utc(start), naive_utc(end)

    slots = session.execute(
        select(
            InterviewSlots.id,
            InterviewSlots.startsAt,
            InterviewSlots.location,
            InterviewSlots.room,
        )
        .where(
            InterviewSlots.seasonId == season_id,
            InterviewSlots.archivedAt.is_(None),
            InterviewSlots.startsAt >= from_dt,
            InterviewSlots.startsAt < to_dt,
        )
        .order_by(InterviewSlots.startsAt.asc())
    ).all()
    slot_ids = [row.id for row in slots]
    bookings_by_slot: dict[str, list[Any]] = defaultdict(list)
    if slot_ids:
        for booking in session.execute(
            select(
                InterviewBookings.slotId,
                Applications.lastName,
                Applications.firstName,
                Users.faculty,
            )
            .join(Applications, Applications.id == InterviewBookings.applicationId)
            .join(Users, Users.id == Applications.userId)
            .where(
                InterviewBookings.slotId.in_(slot_ids),
                InterviewBookings.cancelledAt.is_(None),
            )
        ).all():
            bookings_by_slot[booking.slotId].append(booking)

    cancelled_conditions = [
        InterviewBookings.cancelledAt >= from_dt,
        InterviewBookings.cancelledAt < to_dt,
        InterviewSlots.seasonId == season_id,
        *_user_slice_conditions(faculty),
    ]
    reschedules = int(
        session.execute(
            select(func.count())
            .select_from(InterviewBookings)
            .join(InterviewSlots, InterviewSlots.id == InterviewBookings.slotId)
            .join(Applications, Applications.id == InterviewBookings.applicationId)
            .join(Users, Users.id == Applications.userId)
            .where(*cancelled_conditions)
        ).scalar_one()
    )

    threads = load_threads(session, season_id, faculty, now_aware)
    assessment = assessment_report(session, season_id, faculty=faculty, assessment_day=target_day, now=now_aware)

    places: dict[str, dict[str, Any]] = {}
    upcoming: list[dict[str, Any]] = []
    for slot in slots:
        place = places.get(slot.location)
        if place is None:
            place = {"location": slot.location, "slots": 0, "booked": 0}
            places[slot.location] = place
        place["slots"] += 1
        active = [booking for booking in bookings_by_slot.get(slot.id, []) if faculty_matches(booking.faculty, faculty)]
        place["booked"] += len(active)
        for booking in active:
            upcoming.append(
                {
                    "time": msk_time(slot.startsAt),
                    "candidate": _person_name(booking.lastName, booking.firstName),
                    "location": slot.location,
                    "room": slot.room,
                    "started": as_utc(slot.startsAt) <= now_aware,
                }
            )
    upcoming.sort(key=lambda row: str(row["time"]))
    place_list = list(places.values())
    place_list.sort(key=lambda row: int(row["slots"]), reverse=True)
    assessment_day = assessment["days"][0] if assessment["days"] else None
    return {
        "day": target_day,
        "places": place_list,
        "upcoming": upcoming[:12],
        "assessment": (
            {
                "attended": assessment_day["attended"],
                "missed": assessment_day["missed"],
                "pending": assessment_day["pending"],
            }
            if assessment_day
            else {"attended": 0, "missed": 0, "pending": 0}
        ),
        "reschedules": reschedules,
        "waiting": sum(1 for row in threads if float(row["waitingHours"]) >= 6),
    }


def free_seats(
    session: Session,
    season_id: str,
    filters: Any = None,
    *,
    faculty: str | None = None,
) -> dict[str, Any]:
    mapping, _ = _as_filters(filters, None)
    faculty = _pick(mapping, "faculty", "faculty", faculty)
    slots = session.execute(
        select(InterviewSlots.id, InterviewSlots.startsAt, InterviewSlots.location).where(
            InterviewSlots.seasonId == season_id, InterviewSlots.archivedAt.is_(None)
        )
    ).all()
    slot_ids = [row.id for row in slots]
    bookings_by_slot: dict[str, list[Any]] = defaultdict(list)
    if slot_ids:
        for slot_id, user_faculty in session.execute(
            select(InterviewBookings.slotId, Users.faculty)
            .join(Applications, Applications.id == InterviewBookings.applicationId)
            .join(Users, Users.id == Applications.userId)
            .where(InterviewBookings.slotId.in_(slot_ids), InterviewBookings.cancelledAt.is_(None))
        ).all():
            bookings_by_slot[slot_id].append(user_faculty)

    rows: dict[str, dict[str, Any]] = {}
    for slot in slots:
        day = msk_day_key(slot.startsAt)
        key = f"{day}|{slot.location}"
        row = rows.get(key)
        if row is None:
            row = {"day": day, "location": slot.location, "slots": 0, "booked": 0}
            rows[key] = row
        row["slots"] += 1
        row["booked"] += sum(
            1 for user_faculty in bookings_by_slot.get(slot.id, []) if faculty_matches(user_faculty, faculty)
        )

    waiting = session.execute(
        select(AssessmentInvites.attended)
        .select_from(Applications)
        .join(Users, Users.id == Applications.userId)
        .outerjoin(AssessmentInvites, AssessmentInvites.applicationId == Applications.id)
        .outerjoin(
            InterviewBookings,
            (InterviewBookings.applicationId == Applications.id) & InterviewBookings.cancelledAt.is_(None),
        )
        .where(
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
            InterviewBookings.id.is_(None),
            *_user_slice_conditions(faculty),
        )
    ).all()
    ordered_rows = sorted(
        rows.values(),
        key=lambda row: (row["day"], ru_sort_key(str(row["location"]))),
    )
    return {
        "rows": ordered_rows,
        "notBooked": len(waiting),
        "eligibleNotBooked": sum(1 for row in waiting if row.attended),
    }


# ---------------------------------------------------------------------------
# Качество оценок: согласованность, скорость, разрывы
# ---------------------------------------------------------------------------


def reviewer_agreement(session: Session, season_id: str) -> dict[str, Any]:
    criteria = session.execute(
        select(
            Criteria.id,
            Criteria.title,
            Criteria.maxScore,
            Criteria.stageKind,
        )
        .where(
            Criteria.seasonId == season_id,
            Criteria.stageKind.in_(("APPLICATION", "HOMEWORK", "INTERVIEW")),
        )
        .order_by(Criteria.order.asc(), Criteria.id.asc())
    ).all()
    score_rows = session.execute(
        select(
            ReviewScores.score,
            ReviewScores.criterionId,
            Reviews.stageKind,
            Users.firstName,
            Users.lastName,
        )
        .join(Reviews, Reviews.id == ReviewScores.reviewId)
        .join(Applications, Applications.id == Reviews.applicationId)
        .join(Users, Users.id == Reviews.reviewerId)
        .where(Applications.seasonId == season_id, Applications.status == "SUBMITTED")
    ).all()

    by_key: dict[str, dict[str, Any]] = {}
    overall: dict[str, list[float]] = defaultdict(list)
    for row in score_rows:
        stage = str(_val(row.stageKind))
        name = _person_name(row.lastName, row.firstName)
        reviewer_key = f"{stage}:{row.criterionId}:{name}"
        reviewer = by_key.get(reviewer_key)
        if reviewer is None:
            reviewer = {"stage": stage, "criterionId": row.criterionId, "reviewer": name, "scores": []}
            by_key[reviewer_key] = reviewer
        reviewer["scores"].append(row.score)
        overall[f"{stage}:{row.criterionId}"].append(row.score)

    result: dict[str, list[dict[str, Any]]] = {"APPLICATION": [], "HOMEWORK": [], "INTERVIEW": []}
    for criterion in criteria:
        stage = str(_val(criterion.stageKind))
        if stage not in result:
            continue
        reviewers = [
            {
                "name": row["reviewer"],
                "mean": mean1(row["scores"]),
                "n": len(row["scores"]),
            }
            for row in by_key.values()
            if row["stage"] == stage and row["criterionId"] == criterion.id
        ]
        reviewers.sort(key=lambda item: ru_sort_key(str(item["name"])))
        all_scores = overall.get(f"{stage}:{criterion.id}")
        result[stage].append(
            {
                "title": criterion.title,
                "maxScore": criterion.maxScore,
                "overall": mean1(all_scores) if all_scores else None,
                "reviewers": reviewers,
            }
        )
    return result


def speed(session: Session, season_id: str) -> dict[str, Any]:
    stages: list[dict[str, Any]] = []
    for stage in EVALUATED_STAGES:
        reviews = session.execute(
            select(Reviews.applicationId, Reviews.updatedAt, Applications.submittedAt)
            .join(Applications, Applications.id == Reviews.applicationId)
            .where(
                Reviews.stageKind == stage,
                Applications.seasonId == season_id,
                Applications.status == "SUBMITTED",
            )
        ).all()
        first: dict[str, float] = {}
        for review in reviews:
            if review.submittedAt is None:
                continue
            minutes = max(0.0, (as_utc(review.updatedAt) - as_utc(review.submittedAt)).total_seconds() / 60.0)
            current = first.get(review.applicationId)
            if current is None or minutes < current:
                first[review.applicationId] = minutes
        values = list(first.values())
        stages.append({"stage": stage, "medianMinutes": median(values), "samples": len(values)})

    bookings = session.execute(
        select(InterviewBookings.createdAt, InterviewSlots.startsAt)
        .join(InterviewSlots, InterviewSlots.id == InterviewBookings.slotId)
        .where(
            InterviewBookings.cancelledAt.is_(None),
            InterviewSlots.seasonId == season_id,
            InterviewSlots.archivedAt.is_(None),
        )
    ).all()
    leads = [(as_utc(row.startsAt) - as_utc(row.createdAt)).total_seconds() / HOUR for row in bookings]
    leads = [hours for hours in leads if hours >= 0]
    return {
        "stages": stages,
        "bookingLeadHours": median(leads),
        "bookingSamples": len(leads),
    }


def final_rows(
    session: Session,
    season_id: str,
    filters: Any = None,
    *,
    faculty: str | None = None,
    course: str | None = None,
) -> list[dict[str, Any]]:
    mapping, _ = _as_filters(filters, None)
    faculty = _pick(mapping, "faculty", "faculty", faculty)
    course = _pick(mapping, "course", "course", course)
    criteria = session.execute(
        select(Criteria.id, Criteria.maxScore, Criteria.stageKind).where(
            Criteria.seasonId == season_id,
            Criteria.stageKind.in_(FINAL_PARTS_LIST),
        )
    ).all()
    criteria_by_stage: dict[str, list[dict[str, Any]]] = defaultdict(list)
    max_by_stage: dict[str, int] = defaultdict(int)
    for criterion in criteria:
        stage = str(_val(criterion.stageKind))
        criteria_by_stage[stage].append({"id": criterion.id, "maxScore": criterion.maxScore})
        max_by_stage[stage] += int(criterion.maxScore)

    applications = session.execute(
        select(
            Applications.id,
            Applications.lastName,
            Applications.firstName,
            Users.faculty,
        )
        .join(Users, Users.id == Applications.userId)
        .where(
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
            *_user_slice_conditions(faculty, course),
        )
    ).all()
    app_ids = [row.id for row in applications]
    reviews_by_app: dict[str, list[Any]] = defaultdict(list)
    scores_by_review: dict[str, list[dict[str, Any]]] = defaultdict(list)
    decisions_by_app: dict[str, list[tuple[Any, Any]]] = defaultdict(list)
    if app_ids:
        reviews = session.execute(
            select(Reviews.id, Reviews.applicationId, Reviews.stageKind).where(
                Reviews.applicationId.in_(app_ids),
                Reviews.stageKind.in_(FINAL_PARTS_LIST),
            )
        ).all()
        for review in reviews:
            reviews_by_app[review.applicationId].append(review)
        if reviews:
            for review_id, criterion_id, score in session.execute(
                select(ReviewScores.reviewId, ReviewScores.criterionId, ReviewScores.score).where(
                    ReviewScores.reviewId.in_([review.id for review in reviews])
                )
            ).all():
                scores_by_review[review_id].append({"criterionId": criterion_id, "score": score})
        for app_id, decision_value, published_at in session.execute(
            select(StageDecisions.applicationId, StageDecisions.outcome, StageDecisions.publishedAt).where(
                StageDecisions.applicationId.in_(app_ids),
                StageDecisions.stageKind == "INTERVIEW",
            )
        ).all():
            decisions_by_app[app_id].append((decision_value, published_at))

    rows: list[dict[str, Any]] = []
    for application in applications:
        parts: dict[str, dict[str, Any]] = {}
        for stage in FINAL_PARTS_LIST:
            if max_by_stage[stage] == 0:
                continue
            stage_criteria = criteria_by_stage[stage]
            totals = [
                review_summary(stage_criteria, scores_by_review.get(review.id, []))["total"]
                for review in reviews_by_app.get(application.id, [])
                if str(_val(review.stageKind)) == stage
            ]
            totals_int = [int(total) for total in totals if total is not None]
            parts[stage] = {
                "average": mean1(totals_int),
                "max": max_by_stage[stage],
            }
        scored = [part["average"] for part in parts.values() if part["average"] is not None]
        decision = decisions_by_app.get(application.id, [None])[0]
        outcome = _val(decision[0]) if decision is not None else None
        published = bool(decision is not None and decision[1] is not None)
        rows.append(
            {
                "id": application.id,
                "name": _person_name(application.lastName, application.firstName),
                "faculty": application.faculty,
                "average": round1(sum(float(value) for value in scored)) if scored else None,
                "parts": parts,
                "accepted": outcome == "PASSED" and published,
                "rejected": outcome == "REJECTED" and published,
            }
        )
    return rows


def score_gaps(
    session: Session,
    season_id: str,
    filters: Any = None,
    *,
    faculty: str | None = None,
    course: str | None = None,
) -> dict[str, Any]:
    mapping, _ = _as_filters(filters, None)
    faculty = _pick(mapping, "faculty", "faculty", faculty)
    course = _pick(mapping, "course", "course", course)
    rows = final_rows(session, season_id, faculty=faculty, course=course)
    gaps: list[dict[str, Any]] = []
    for row in rows:
        application = row["parts"].get("APPLICATION")
        interview = row["parts"].get("INTERVIEW")
        application_pct = pct_round(
            application["average"] if application else None,
            application["max"] if application else 0,
        )
        interview_pct = pct_round(
            interview["average"] if interview else None,
            interview["max"] if interview else 0,
        )
        if application_pct is None or interview_pct is None:
            continue
        homework = row["parts"].get("HOMEWORK")
        assessment = row["parts"].get("ASSESSMENT")
        gaps.append(
            {
                "id": row["id"],
                "name": row["name"],
                "faculty": row["faculty"],
                "application": application_pct,
                "homework": pct_round(
                    homework["average"] if homework else None,
                    homework["max"] if homework else 0,
                ),
                "assessment": pct_round(
                    assessment["average"] if assessment else None,
                    assessment["max"] if assessment else 0,
                ),
                "interview": interview_pct,
                "gap": interview_pct - application_pct,
            }
        )
    gaps.sort(key=lambda item: abs(int(item["gap"])), reverse=True)
    return {"rows": gaps[:15]}


def final_scores(
    session: Session,
    season_id: str,
    filters: Any = None,
    *,
    faculty: str | None = None,
    course: str | None = None,
) -> dict[str, Any]:
    mapping, _ = _as_filters(filters, None)
    faculty = _pick(mapping, "faculty", "faculty", faculty)
    course = _pick(mapping, "course", "course", course)
    rows = final_rows(session, season_id, faculty=faculty, course=course)
    totals: dict[str, int] = {}
    for stage in FINAL_PARTS_LIST:
        totals[stage] = max([0] + [int(row["parts"][stage]["max"]) for row in rows if stage in row["parts"]])
    max_total = sum(totals.values())
    histogram = [0] * (max_total + 1)
    scored = [row for row in rows if row["average"] is not None]
    for row in scored:
        index = min(int(float(row["average"]) // 1), max_total)
        histogram[index] += 1
    stage_means = []
    for stage in FINAL_PARTS_LIST:
        values = [
            row["parts"][stage]["average"]
            for row in rows
            if stage in row["parts"] and row["parts"][stage]["average"] is not None
        ]
        mean = mean1(values)
        if totals[stage] > 0:
            stage_means.append({"stage": stage, "mean": mean, "max": totals[stage]})
    return {
        "count": len(scored),
        "mean": mean1([float(row["average"]) for row in scored]),
        "maxTotal": max_total,
        "histogram": histogram,
        "stageMeans": stage_means,
        "accepted": sum(1 for row in rows if row["accepted"]),
        "rejected": sum(1 for row in rows if row["rejected"]),
    }


def faculty_outcomes(
    session: Session,
    season_id: str,
    filters: Any = None,
    *,
    faculty: str | None = None,
    course: str | None = None,
) -> list[dict[str, Any]]:
    mapping, _ = _as_filters(filters, None)
    faculty = _pick(mapping, "faculty", "faculty", faculty)
    course = _pick(mapping, "course", "course", course)
    rows = final_rows(session, season_id, faculty=faculty, course=course)
    groups: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = row["faculty"] or NO_FACULTY
        item = groups.get(key)
        if item is None:
            item = {
                "faculty": row["faculty"],
                "submitted": 0,
                "accepted": 0,
                "rejected": 0,
                "pending": 0,
                "meanFinal": None,
                "finals": [],
            }
            groups[key] = item
        item["submitted"] += 1
        if row["accepted"]:
            item["accepted"] += 1
        elif row["rejected"]:
            item["rejected"] += 1
        else:
            item["pending"] += 1
        if row["average"] is not None:
            item["finals"].append(float(row["average"]))
    result = []
    for item in groups.values():
        finals = item.pop("finals")
        item["meanFinal"] = mean1(finals) if finals else None
        result.append(item)
    result.sort(
        key=lambda row: (
            -int(row["submitted"]),
            ru_sort_key(str(row["faculty"] or "")),
        )
    )
    return result


def not_booked(
    session: Session,
    season_id: str,
    filters: Any = None,
    now: datetime | None = None,
    *,
    faculty: str | None = None,
) -> dict[str, Any]:
    mapping, now = _as_filters(filters, now)
    faculty = _pick(mapping, "faculty", "faculty", faculty)
    now_aware = now_utc(now)
    user_conditions = _user_slice_conditions(faculty)
    assessment_rows = session.execute(
        select(Applications.id, Applications.lastName, Applications.firstName, Users.faculty)
        .join(Users, Users.id == Applications.userId)
        .outerjoin(AssessmentInvites, AssessmentInvites.applicationId == Applications.id)
        .where(
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
            Users.status == "ACTIVE",
            *user_conditions,
            (AssessmentInvites.id.is_(None)) | (AssessmentInvites.answer.is_(None)),
        )
        .order_by(Applications.submittedAt.asc())
    ).all()
    interview_rows = session.execute(
        select(Applications.id, Applications.lastName, Applications.firstName, Users.faculty)
        .join(Users, Users.id == Applications.userId)
        .join(AssessmentInvites, AssessmentInvites.applicationId == Applications.id)
        .outerjoin(
            InterviewBookings,
            (InterviewBookings.applicationId == Applications.id) & InterviewBookings.cancelledAt.is_(None),
        )
        .where(
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
            Users.status == "ACTIVE",
            InterviewBookings.id.is_(None),
            AssessmentInvites.attended.is_(True),
            *user_conditions,
        )
        .order_by(Applications.submittedAt.asc())
    ).all()
    last_slot = session.execute(
        select(InterviewSlots.startsAt)
        .where(InterviewSlots.seasonId == season_id, InterviewSlots.archivedAt.is_(None))
        .order_by(InterviewSlots.startsAt.desc())
        .limit(1)
    ).scalar_one_or_none()
    last_day = msk_day_key(last_slot) if last_slot is not None else None
    today_key = msk_day_key(now_aware)
    days_left: int | None = None
    if last_day:
        last_date = datetime.fromisoformat(f"{last_day}T00:00:00+03:00")
        today_date = datetime.fromisoformat(f"{today_key}T00:00:00+03:00")
        days_left = max(0, round_js((last_date - today_date).total_seconds() / 86400.0))

    def to_row(row: Any) -> dict[str, Any]:
        return {
            "id": row.id,
            "name": _person_name(row.lastName, row.firstName),
            "faculty": row.faculty,
        }

    tally: dict[str, dict[str, Any]] = {}
    for row in assessment_rows:
        key = row.faculty or NO_FACULTY
        item = tally.get(key)
        if item is None:
            item = {"faculty": row.faculty, "assessment": 0, "interview": 0}
            tally[key] = item
        item["assessment"] += 1
    for row in interview_rows:
        key = row.faculty or NO_FACULTY
        item = tally.get(key)
        if item is None:
            item = {"faculty": row.faculty, "assessment": 0, "interview": 0}
            tally[key] = item
        item["interview"] += 1
    by_faculty = sorted(
        tally.values(),
        key=lambda item: int(item["assessment"]) + int(item["interview"]),
        reverse=True,
    )
    return {
        "assessment": {"count": len(assessment_rows), "rows": [to_row(row) for row in assessment_rows[:50]]},
        "interview": {
            "count": len(interview_rows),
            "rows": [{**to_row(row), "daysLeft": days_left} for row in interview_rows[:50]],
        },
        "byFaculty": by_faculty,
    }


# ---------------------------------------------------------------------------
# Доставки и вовлечённость
# ---------------------------------------------------------------------------


def deliveries(
    session: Session,
    season_id: str,
    days: int = 14,
    now: datetime | None = None,
) -> dict[str, Any]:
    del season_id  # отчёт глобальный по всем уведомлениям, как в исходнике
    now_aware = now_utc(now)
    from_dt = naive_utc(now_aware - timedelta(days=days))
    rows = session.execute(
        text(
            """
            SELECT to_char(("createdAt" AT TIME ZONE 'UTC') AT TIME ZONE 'Europe/Moscow', 'YYYY-MM-DD') AS day,
                   status, count(*) AS n
            FROM notification_deliveries
            WHERE "createdAt" >= :from_dt
            GROUP BY 1, 2
            """
        ),
        {"from_dt": from_dt},
    ).mappings()
    categories_rows = session.execute(
        text(
            """
            SELECT n.category,
                   count(DISTINCT n.id) AS created,
                   count(DISTINCT CASE WHEN d.status = 'SENT' THEN n.id END) AS sent,
                   count(DISTINCT CASE WHEN d.status = 'FAILED' THEN n.id END) AS failed
            FROM notifications n
            LEFT JOIN notification_deliveries d ON d."notificationId" = n.id
            WHERE n."createdAt" >= :from_dt
            GROUP BY 1
            """
        ),
        {"from_dt": from_dt},
    ).mappings()

    by_day: dict[str, dict[str, Any]] = {}
    for index in range(days - 1, -1, -1):
        day = msk_day_key(now_aware - timedelta(days=index))
        by_day[day] = {"day": day, "sent": 0, "failed": 0, "skipped": 0}
    for row in rows:
        point = by_day.get(str(row["day"]))
        if point is None:
            continue
        status = str(_val(row["status"]))
        count = int(row["n"])
        if status == "SENT":
            point["sent"] += count
        elif status == "FAILED":
            point["failed"] += count
        elif status == "SKIPPED":
            point["skipped"] += count
    return {
        "days": list(by_day.values()),
        "categories": [
            {
                "category": str(_val(row["category"])),
                "created": int(row["created"]),
                "sent": int(row["sent"]),
                "failed": int(row["failed"]),
            }
            for row in categories_rows
        ],
    }


def engagement(
    session: Session,
    season_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    now_aware = now_utc(now)
    week_ago = naive_utc(now_aware - timedelta(days=7))
    candidate = _candidate_conditions()
    players = int(
        session.execute(
            select(func.count())
            .select_from(Users)
            .where(*candidate, exists(select(GameResults.id).where(GameResults.userId == Users.id)))
        ).scalar_one()
    )
    plays = int(
        session.execute(
            select(func.count()).select_from(GameResults).join(Users, Users.id == GameResults.userId).where(*candidate)
        ).scalar_one()
    )
    players7 = int(
        session.execute(
            select(func.count())
            .select_from(Users)
            .where(
                *candidate,
                exists(select(GameResults.id).where(GameResults.userId == Users.id, GameResults.createdAt >= week_ago)),
            )
        ).scalar_one()
    )
    plays7 = int(
        session.execute(
            select(func.count())
            .select_from(GameResults)
            .join(Users, Users.id == GameResults.userId)
            .where(*candidate, GameResults.createdAt >= week_ago)
        ).scalar_one()
    )
    quiz = session.execute(
        select(QuizAttempts.score, QuizAttempts.total).where(QuizAttempts.seasonId == season_id)
    ).all()
    mean_percent: int | None = None
    if quiz:
        share_sum = sum((row.score / row.total) if row.total else 0.0 for row in quiz)
        mean_percent = round_js(share_sum / len(quiz) * 100)

    day = msk_day_key(now_aware - timedelta(days=6))
    daily7_row = (
        session.execute(
            text('SELECT count(DISTINCT "userId") AS n FROM daily_solutions WHERE date >= :day'),
            {"day": day},
        )
        .mappings()
        .first()
    )
    solvers7 = int(daily7_row["n"]) if daily7_row and daily7_row["n"] is not None else 0
    solvers = int(
        session.execute(
            select(func.count(func.distinct(DailySolutions.userId))).select_from(DailySolutions)
        ).scalar_one()
    )
    player_set = set(session.execute(select(GameResults.userId).distinct()).scalars().all())

    def share(user_ids: Sequence[str]) -> dict[str, int]:
        return {
            "total": len(user_ids),
            "players": sum(1 for user_id in user_ids if user_id in player_set),
        }

    submitted = list(
        session.execute(
            select(Applications.userId).where(Applications.seasonId == season_id, Applications.status == "SUBMITTED")
        )
        .scalars()
        .all()
    )
    booked = list(
        session.execute(
            select(Applications.userId)
            .join(InterviewBookings, InterviewBookings.applicationId == Applications.id)
            .where(Applications.seasonId == season_id, InterviewBookings.cancelledAt.is_(None))
            .distinct()
        )
        .scalars()
        .all()
    )
    accepted = list(
        session.execute(
            select(Applications.userId)
            .join(StageDecisions, StageDecisions.applicationId == Applications.id)
            .where(
                Applications.seasonId == season_id,
                StageDecisions.stageKind == "INTERVIEW",
                StageDecisions.outcome == "PASSED",
                StageDecisions.publishedAt.is_not(None),
            )
            .distinct()
        )
        .scalars()
        .all()
    )
    return {
        "games": {"players": players, "plays": plays, "players7": players7, "plays7": plays7},
        "quiz": {"takers": len(quiz), "meanPercent": mean_percent},
        "daily": {"solvers": solvers, "solvers7": solvers7},
        "byStage": [
            {"key": "submitted", "label": "Отправили анкету", **share(submitted)},
            {"key": "booked", "label": "Записались на собес", **share(booked)},
            {"key": "accepted", "label": "Прошли отбор", **share(accepted)},
        ],
    }


# ---------------------------------------------------------------------------
# Прохождение по дням, корпуса, мастера
# ---------------------------------------------------------------------------


def milestones_by_day(
    session: Session,
    season_id: str,
    filters: Any = None,
    from_: datetime | None = None,
    to: datetime | None = None,
    now: datetime | None = None,
    *,
    faculty: str | None = None,
    course: str | None = None,
    building: str | None = None,
) -> dict[str, Any]:
    mapping, _ = _as_filters(filters, None)
    faculty = _pick(mapping, "faculty", "faculty", faculty)
    course = _pick(mapping, "course", "course", course)
    building = _pick(mapping, "building", "building", building)
    now_aware = now_utc(now)
    start = as_utc(from_) if from_ is not None else now_aware - timedelta(days=30)
    end = as_utc(to) if to is not None else now_aware
    start_day = msk_day_key(start)
    end_day = msk_day_key(end)

    reserve_row = session.execute(
        select(
            AssessmentSessions.startsAt,
            AssessmentSessions.building,
            AssessmentSessions.invited,
        )
        .where(AssessmentSessions.seasonId == season_id, AssessmentSessions.reserve.is_(True))
        .order_by(AssessmentSessions.startsAt.asc(), AssessmentSessions.id.asc())
        .limit(1)
    ).first()
    reserve_starts_at = slot_starts_at(reserve_row.startsAt, reserve_row.invited) if reserve_row else None

    applications = session.execute(
        select(Applications.id, Applications.submittedAt, Users.faculty)
        .join(Users, Users.id == Applications.userId)
        .where(
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
            *_user_slice_conditions(faculty, course),
        )
    ).all()
    app_ids = [row.id for row in applications]
    invites: dict[str, Any] = {}
    bookings_by_app: dict[str, list[Any]] = defaultdict(list)
    decisions_by_app: dict[str, list[Any]] = defaultdict(list)
    if app_ids:
        for invite_row in session.execute(
            select(
                AssessmentInvites.applicationId,
                AssessmentInvites.attended,
                AssessmentInvites.answer,
                AssessmentInvites.reserveQueued,
                AssessmentSessions.startsAt,
                AssessmentSessions.building,
                AssessmentSessions.invited,
            )
            .join(AssessmentSessions, AssessmentSessions.id == AssessmentInvites.sessionId)
            .where(AssessmentInvites.applicationId.in_(app_ids))
        ).all():
            invites[invite_row.applicationId] = invite_row
        for booking_row in session.execute(
            select(
                InterviewBookings.applicationId,
                InterviewSlots.startsAt,
                InterviewSlots.archivedAt,
                InterviewSlots.location,
            )
            .join(InterviewSlots, InterviewSlots.id == InterviewBookings.slotId)
            .where(
                InterviewBookings.applicationId.in_(app_ids),
                InterviewBookings.cancelledAt.is_(None),
            )
        ).all():
            bookings_by_app[booking_row.applicationId].append(booking_row)
        for app_id, published_at in session.execute(
            select(StageDecisions.applicationId, StageDecisions.publishedAt).where(
                StageDecisions.applicationId.in_(app_ids),
                StageDecisions.stageKind == "INTERVIEW",
                StageDecisions.outcome == "PASSED",
                StageDecisions.publishedAt.is_not(None),
            )
        ).all():
            decisions_by_app[app_id].append(published_at)

    day_map: dict[str, dict[str, Any]] = {}
    totals = {"submitted": 0, "assessment": 0, "interviews": 0, "accepted": 0}
    buildings: dict[str, dict[str, Any]] = {}
    faculties: dict[str, dict[str, Any]] = {}

    def day_of(value: datetime) -> str | None:
        key = msk_day_key(value)
        return key if start_day <= key <= end_day else None

    def touch(key: str) -> dict[str, Any]:
        row = day_map.get(key)
        if row is None:
            row = {"day": key, "submitted": 0, "assessment": 0, "interviews": 0, "accepted": 0}
            day_map[key] = row
        return row

    def faculty_row(user_faculty: str | None) -> dict[str, Any]:
        key = user_faculty or NO_FACULTY
        row = faculties.get(key)
        if row is None:
            row = {
                "faculty": user_faculty,
                "submitted": 0,
                "assessment": 0,
                "interviews": 0,
                "accepted": 0,
            }
            faculties[key] = row
        return row

    def building_ok(location: str | None) -> bool:
        return not building or location == building

    for application in applications:
        if not faculty_matches(application.faculty, faculty):
            continue
        faculty_item = faculty_row(application.faculty)
        if application.submittedAt is not None:
            key = day_of(application.submittedAt)
            if key:
                touch(key)["submitted"] += 1
            totals["submitted"] += 1
            faculty_item["submitted"] += 1

        invite = invites.get(application.id)
        if invite is not None and invite.attended:
            day = _attendance_day(
                slot_starts_at(invite.startsAt, invite.invited),
                _val(invite.answer),
                bool(invite.reserveQueued),
                bool(invite.attended),
                reserve_starts_at,
            )
            if day is not None and building_ok(invite.building):
                key = day_of(day)
                if key:
                    touch(key)["assessment"] += 1
                totals["assessment"] += 1
                faculty_item["assessment"] += 1
                building_key = invite.building or "Без корпуса"
                entry = buildings.get(building_key)
                if entry is None:
                    entry = {"building": building_key, "assessment": 0, "interviews": 0}
                    buildings[building_key] = entry
                entry["assessment"] += 1

        for booking in bookings_by_app.get(application.id, []):
            if booking.archivedAt is not None or not building_ok(booking.location):
                continue
            key = day_of(booking.startsAt)
            if key:
                touch(key)["interviews"] += 1
            totals["interviews"] += 1
            faculty_item["interviews"] += 1
            building_key = booking.location or "Без корпуса"
            entry = buildings.get(building_key)
            if entry is None:
                entry = {"building": building_key, "assessment": 0, "interviews": 0}
                buildings[building_key] = entry
            entry["interviews"] += 1

        for published_at in decisions_by_app.get(application.id, []):
            if published_at is None:
                continue
            key = day_of(published_at)
            if key:
                touch(key)["accepted"] += 1
            totals["accepted"] += 1
            faculty_item["accepted"] += 1

    building_list = list(buildings.values())
    building_list.sort(key=lambda item: int(item["assessment"]) + int(item["interviews"]), reverse=True)
    faculty_list = list(faculties.values())
    faculty_list.sort(
        key=lambda row: (
            -int(row["submitted"]),
            ru_sort_key(str(row["faculty"] or "")),
        )
    )
    return {
        "days": sorted(day_map.values(), key=lambda row: row["day"]),
        "totals": totals,
        "buildings": building_list,
        "faculties": faculty_list,
    }


def master_interviews_by_day(
    session: Session,
    season_id: str,
    master_id: str,
    from_: datetime | None = None,
    to: datetime | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    now_aware = now_utc(now)
    start = naive_utc(from_ if from_ is not None else now_aware - timedelta(days=30))
    end = naive_utc(to if to is not None else now_aware)
    slots = session.execute(
        select(InterviewSlots.id, InterviewSlots.startsAt)
        .join(SlotInterviewers, SlotInterviewers.slotId == InterviewSlots.id)
        .where(
            InterviewSlots.seasonId == season_id,
            InterviewSlots.archivedAt.is_(None),
            InterviewSlots.startsAt >= start,
            InterviewSlots.startsAt <= end,
            SlotInterviewers.userId == master_id,
        )
    ).all()
    slot_ids = [row.id for row in slots]
    active_counts: dict[str, int] = defaultdict(int)
    if slot_ids:
        for slot_id in (
            session.execute(
                select(InterviewBookings.slotId).where(
                    InterviewBookings.slotId.in_(slot_ids),
                    InterviewBookings.cancelledAt.is_(None),
                )
            )
            .scalars()
            .all()
        ):
            active_counts[slot_id] += 1
    days: dict[str, dict[str, Any]] = {}
    for slot in slots:
        key = msk_day_key(slot.startsAt)
        row = days.get(key)
        if row is None:
            row = {"day": key, "slots": 0, "booked": 0}
            days[key] = row
        row["slots"] += 1
        row["booked"] += active_counts.get(slot.id, 0)
    return sorted(days.values(), key=lambda row: row["day"])


def staff_masters(session: Session, season_id: str) -> list[dict[str, str]]:
    reviewer_ids = (
        session.execute(
            select(Reviews.reviewerId)
            .join(Applications, Applications.id == Reviews.applicationId)
            .where(Applications.seasonId == season_id)
            .distinct()
        )
        .scalars()
        .all()
    )
    interviewer_ids = (
        session.execute(
            select(SlotInterviewers.userId)
            .join(InterviewSlots, InterviewSlots.id == SlotInterviewers.slotId)
            .where(InterviewSlots.seasonId == season_id)
            .distinct()
        )
        .scalars()
        .all()
    )
    all_ids = sorted(set(reviewer_ids) | set(interviewer_ids))
    if not all_ids:
        return []
    people = session.execute(
        select(
            Users.id,
            Users.firstName,
            Users.lastName,
            Users.telegramUsername,
            Users.email,
        ).where(Users.id.in_(all_ids))
    ).all()
    rows = [
        {
            "id": person.id,
            "name": _display(person.firstName, person.lastName, person.telegramUsername, person.email),
        }
        for person in people
    ]
    rows.sort(key=lambda row: ru_sort_key(row["name"]))
    return rows


def source_options(session: Session, season_id: str) -> list[str]:
    options = session.execute(
        select(FormQuestions.options)
        .where(
            FormQuestions.seasonId == season_id,
            FormQuestions.stageKind == "APPLICATION",
            FormQuestions.label.ilike("%узнал%"),
        )
        .limit(1)
    ).scalar_one_or_none()
    return list(options or [])


def dashboard_payload(
    session: Session,
    season_id: str,
    *,
    faculty: str = "",
    course: str = "",
    source: str = "",
    assessment_day: str = "",
    interview_day: str = "",
    day: str = "",
    building: str = "",
    master: str = "",
    from_: datetime | None = None,
    to: datetime | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Все отчёты дашборда одним объектом (единый ``now`` на запрос)."""
    now_aware = now_utc(now)
    course_filter = course or None
    source_filter = source or None
    start = from_ if from_ is not None else now_aware - timedelta(days=30)
    end = to if to is not None else now_aware
    gaps = score_gaps(session, season_id, faculty=faculty, course=course)
    master_days = master_interviews_by_day(session, season_id, master, start, end, now_aware) if master else []
    return {
        "funnel": funnel(session, season_id, faculty=faculty, course=course, source=source_filter or ""),
        "daily": daily(session, season_id, 30, now_aware),
        "stages": {
            "APPLICATION": stage_stats(session, season_id, "APPLICATION"),
            "HOMEWORK": stage_stats(session, season_id, "HOMEWORK"),
            "INTERVIEW": stage_stats(session, season_id, "INTERVIEW"),
        },
        "breakdowns": breakdowns(session, season_id),
        "channels": channels(session),
        "games": games_activity(session),
        "assessment": assessment_report(
            session,
            season_id,
            faculty=faculty,
            assessment_day=assessment_day,
            interview_day=interview_day,
            now=now_aware,
        ),
        "interviews": interviews_report(
            session,
            season_id,
            faculty=faculty,
            interview_day=interview_day,
        ),
        "today": today_board(session, season_id, faculty=faculty, day=day, now=now_aware),
        "seats": free_seats(session, season_id, faculty=faculty),
        "backlog": message_backlog(session, season_id, faculty=faculty, now=now_aware),
        "agreement": reviewer_agreement(session, season_id),
        "speed": speed(session, season_id),
        "gaps": gaps["rows"],
        "final": final_scores(session, season_id, faculty=faculty, course=course_filter or ""),
        "faculties": faculty_outcomes(session, season_id, course=course_filter or ""),
        "waiting": not_booked(session, season_id, faculty=faculty, now=now_aware),
        "deliveries": deliveries(session, season_id, 14, now_aware),
        "activity": engagement(session, season_id, now_aware),
        "sourceOptions": source_options(session, season_id),
        "milestones": milestones_by_day(
            session,
            season_id,
            faculty=faculty,
            course=course_filter or "",
            building=building,
            from_=start,
            to=end,
            now=now_aware,
        ),
        "masters": staff_masters(session, season_id),
        "masterDays": master_days,
    }
