from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models import Answers, UserRoles
from app.services import dashboards as dash
from app.tests.helpers import (
    book,
    decide,
    invite,
    make_application,
    make_assessment_session,
    make_candidate,
    make_criterion,
    make_question,
    make_review,
    make_role,
    make_season,
    make_slot,
    make_user,
)


def test_funnel_counts_each_step(db: Session) -> None:
    season = make_season(db)
    role = make_role(db, permissions=[])
    master = make_user(db)
    db.add(UserRoles(userId=master.id, roleId=role.id))
    db.flush()
    make_user(db)  # только вошёл
    draft_user = make_user(db)
    make_application(db, season, draft_user, status="DRAFT")
    sent_user = make_user(db)
    application = make_application(db, season, sent_user, status="SUBMITTED")
    decide(db, application, "PASSED", published=True)

    steps = {step["key"]: step["count"] for step in dash.funnel(db, season.id)}
    assert steps == {
        "registered": 3,
        "started": 2,
        "submitted": 1,
        "homework": 0,
        "assessment": 0,
        "booked": 0,
        "accepted": 1,
    }
    assert [step["label"] for step in dash.funnel(db, season.id)] == [
        "Вошли на сайт",
        "Начали анкету",
        "Отправили анкету",
        "Сдали ДЗ",
        "Придут на ЦО",
        "Записались на собеседование",
        "Прошли отбор",
    ]


def test_daily_moscow_day_boundary(db: Session) -> None:
    season = make_season(db)
    now = datetime(2026, 10, 10, 12, 0, tzinfo=UTC)
    make_user(db, createdAt=datetime(2026, 10, 8, 23, 30))
    points = dash.daily(db, season.id, 5, now)
    assert len(points) == 5
    by_day = {point["day"]: point for point in points}
    assert by_day["2026-10-09"]["registered"] == 1
    assert by_day["2026-10-08"]["registered"] == 0
    assert [point["day"] for point in points] == [
        "2026-10-06",
        "2026-10-07",
        "2026-10-08",
        "2026-10-09",
        "2026-10-10",
    ]


def test_stage_stats_reviewers_histogram(db: Session) -> None:
    season = make_season(db)
    criterion = make_criterion(db, season, "APPLICATION", title="И", max_score=4)
    katya = make_user(db, firstName="Катя")
    for score in (4, 2, None):
        user = make_user(db)
        application = make_application(db, season, user, status="SUBMITTED")
        make_review(
            db,
            application,
            katya,
            "APPLICATION",
            scores=[(criterion, score)] if score is not None else [],
        )

    stats = dash.stage_stats(db, season.id, "APPLICATION")
    assert stats["reviewers"] == [
        {
            "id": katya.id,
            "name": "Катя",
            "avatar": None,
            "assigned": 3,
            "done": 2,
            "average": 3,
        }
    ]
    assert stats["histogram"] == [0, 0, 1, 0, 1]
    assert stats["overall"] == 3
    assert stats["max"] == 4


def test_assessment_report_attendance_and_conversion(db: Session) -> None:
    season = make_season(db)
    now = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    past = make_assessment_session(db, season, datetime(2026, 10, 20, 7, 0), title="Прошлый")
    future = make_assessment_session(db, season, datetime(2026, 11, 10, 7, 0), title="Будущий")
    make_assessment_session(db, season, datetime(2026, 10, 25, 7, 0), title="Резерв", reserve=True)
    interviewer = make_user(db)
    criterion = make_criterion(db, season, "INTERVIEW", title="Собес", max_score=4)

    def create(
        name: str,
        faculty: str | None,
        session: object,
        answer: str,
        attended: bool = False,
    ) -> object:
        user = make_user(db, firstName=name, faculty=faculty)
        application = make_application(db, season, user, status="SUBMITTED")
        invite(db, application, session, answer=answer, attended=attended)  # type: ignore[arg-type]
        return application

    attended = create("Пришёл", "МЭО", past, "GOING", attended=True)
    create("Прогул", "МЭО", past, "GOING")
    create("Впереди", "МЭО", future, "GOING")
    create("Резерв", "ЮФ", past, "RESERVE", attended=True)
    create("Не смог", "МЭО", past, "CANT")

    slot = make_slot(db, season, datetime(2026, 10, 22, 8, 0), location="2")
    book(db, attended, slot)  # type: ignore[arg-type]
    make_review(db, attended, interviewer, "INTERVIEW", scores=[(criterion, 4)])  # type: ignore[arg-type]
    decide(db, attended, "PASSED", published=True)  # type: ignore[arg-type]

    report = dash.assessment_report(db, season.id, now=now)
    days = {point["day"]: point for point in report["days"]}
    assert days["2026-10-20"] == {
        "day": "2026-10-20",
        "reserve": False,
        "attended": 1,
        "missed": 1,
        "pending": 0,
    }
    assert days["2026-10-25"] == {
        "day": "2026-10-25",
        "reserve": True,
        "attended": 1,
        "missed": 0,
        "pending": 0,
    }
    assert days["2026-11-10"] == {
        "day": "2026-11-10",
        "reserve": False,
        "attended": 0,
        "missed": 0,
        "pending": 1,
    }
    assert [step["count"] for step in report["conversion"]] == [2, 1, 1, 1]
    assert [step["label"] for step in report["conversion"]] == [
        "Пришли на ЦО",
        "Записались на собеседование",
        "Получили оценки собеседования",
        "Приняты в Школу",
    ]

    filtered = dash.assessment_report(db, season.id, faculty="МЭО", assessment_day="2026-10-20", now=now)
    assert len(filtered["days"]) == 1
    assert [step["count"] for step in filtered["conversion"]] == [1, 1, 1, 1]
    assert len(filtered["options"]) == 3

    by_interview_day = dash.assessment_report(db, season.id, interview_day="2026-10-22", now=now)
    assert [step["count"] for step in by_interview_day["conversion"]] == [2, 1, 1, 1]


def test_interviews_report_by_day_and_faculty(db: Session) -> None:
    season = make_season(db)
    interviewer = make_user(db)
    criterion = make_criterion(db, season, "INTERVIEW", title="Собес", max_score=4)
    slot = make_slot(db, season, datetime(2026, 10, 22, 8, 0), location="2")

    def booked(faculty: str, scored: bool) -> None:
        user = make_user(db, faculty=faculty)
        application = make_application(db, season, user, status="SUBMITTED")
        book(db, application, slot)
        if scored:
            make_review(db, application, interviewer, "INTERVIEW", scores=[(criterion, 4)])

    booked("МЭО", True)
    booked("МЭО", False)
    booked("ЮФ", False)

    assert dash.interviews_report(db, season.id)["days"] == [
        {"day": "2026-10-22", "slots": 1, "booked": 3, "scored": 1}
    ]
    assert dash.interviews_report(db, season.id, faculty="МЭО")["days"] == [
        {"day": "2026-10-22", "slots": 1, "booked": 2, "scored": 1}
    ]
    assert dash.interviews_report(db, season.id, interview_day="2026-10-23")["days"] == []


def test_breakdowns_only_submitted_applications(db: Session) -> None:
    season = make_season(db)
    question = make_question(
        db,
        season,
        label="Курс",
        type_="SINGLE_CHOICE",
        options=["1 курс", "2 курс"],
    )
    for status, value in (("SUBMITTED", "1 курс"), ("SUBMITTED", "1 курс"), ("DRAFT", "2 курс")):
        user = make_user(db)
        application = make_application(db, season, user, status=status)
        db.add(Answers(id=f"a-{user.id[-6:]}", applicationId=application.id, questionId=question.id, value=value))
    db.flush()
    assert dash.breakdowns(db, season.id) == [
        {"question": "Курс", "rows": [{"label": "1 курс", "count": 2}, {"label": "2 курс", "count": 0}]}
    ]


def test_funnel_source_filter_and_missing_question(db: Session) -> None:
    season = make_season(db)
    for name in ("vk", "friends"):
        make_candidate(db, season, first_name=name)
    # Нет вопроса «узнал» — источник обнуляет все шаги, кроме registered.
    steps = {step["key"]: step["count"] for step in dash.funnel(db, season.id, source="ВК")}
    assert steps["registered"] == 2
    assert steps["started"] == 0
    assert steps["submitted"] == 0

    season2 = make_season(db)
    question = make_question(
        db,
        season2,
        label="Как ты узнал(-а) об отборе?",
        order=1,
        options=["ВК", "Друзья"],
        section="Контакты",
    )
    vk_user, vk_app = make_candidate(db, season2, first_name="ВК", faculty="МЭО")
    fr_user, fr_app = make_candidate(db, season2, first_name="Друзья", faculty="ЮФ")
    db.add(Answers(id=f"an-{vk_app.id[-8:]}", applicationId=vk_app.id, questionId=question.id, value="ВК"))
    db.add(Answers(id=f"an-{fr_app.id[-8:]}", applicationId=fr_app.id, questionId=question.id, value="Друзья"))
    db.flush()
    all_steps = {step["key"]: step["count"] for step in dash.funnel(db, season2.id)}
    assert all_steps["submitted"] == 2
    sliced = {step["key"]: step["count"] for step in dash.funnel(db, season2.id, source="ВК")}
    assert sliced["started"] == 1 and sliced["submitted"] == 1
    by_faculty = {step["key"]: step["count"] for step in dash.funnel(db, season2.id, faculty="ЮФ")}
    assert by_faculty["started"] == 1 and by_faculty["submitted"] == 1
    none_faculty = {step["key"]: step["count"] for step in dash.funnel(db, season2.id, faculty="none")}
    assert none_faculty["registered"] == 0 and none_faculty["started"] == 0
