from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Criteria,
    GameResults,
    Messages,
    MessageThreads,
    NotificationDeliveries,
    Notifications,
    QuizAttempts,
)
from app.services import dashboards as dash
from app.services.reporting.timefmt import naive_utc
from app.tests.helpers import (
    book,
    decide,
    invite,
    make_assessment_session,
    make_candidate,
    make_criterion,
    make_review,
    make_season,
    make_slot,
    make_user,
)

NOW = datetime(2026, 11, 4, 9, 0, tzinfo=UTC)
NOW_NAIVE = naive_utc(NOW)


def _candidate(
    db: Session,
    season: object,
    *,
    faculty: str | None = "ЮФ",
    submitted: bool = True,
    submitted_at: datetime | None = None,
) -> Any:
    return make_candidate(
        db,
        season,  # type: ignore[arg-type]
        first_name="Анна",
        last_name="Кандидатова",
        faculty=faculty,
        submitted=submitted,
        submitted_at=submitted_at or (NOW_NAIVE - timedelta(hours=48) if submitted else None),
    )


def _review(
    db: Session,
    season: object,
    application: object,
    reviewer: object,
    stage: str,
    score: int,
    saved_at: datetime = NOW_NAIVE,
) -> None:
    criterion = db.execute(
        select(Criteria).where(Criteria.seasonId == season.id, Criteria.stageKind == stage).limit(1)  # type: ignore[attr-defined]
    ).scalar_one_or_none()
    if criterion is None:
        criterion = make_criterion(db, season, stage, title=f"Критерий {stage}", max_score=4)  # type: ignore[arg-type]
    make_review(
        db,
        application,  # type: ignore[arg-type]
        reviewer,  # type: ignore[arg-type]
        stage,
        scores=[(criterion, score)],
        updated_at=saved_at,
    )


def _slot_at(db: Session, season: object, hours: float, location: str = "Главный корпус") -> Any:
    starts = NOW_NAIVE + timedelta(hours=hours)
    return make_slot(db, season, starts, location=location)  # type: ignore[arg-type]


def test_today_board_and_backlog(db: Session) -> None:
    season = make_season(db)
    _user, application = _candidate(db, season, faculty="МЭО")
    first = _slot_at(db, season, 2)
    _slot_at(db, season, 4, "Второй корпус")
    book(db, application, first)
    old = _slot_at(db, season, -48)
    book(db, application, old, cancelled_at=NOW_NAIVE - timedelta(minutes=40))
    thread = MessageThreads(
        id="th-today",
        seasonId=season.id,
        candidateId=application.userId,
        lastMessageAt=NOW_NAIVE - timedelta(hours=8),
    )
    db.add(thread)
    db.flush()
    db.add(
        Messages(
            id="msg-today",
            threadId=thread.id,
            author="CANDIDATE",
            text="Когда собеседование?",
            createdAt=NOW_NAIVE - timedelta(hours=8),
        )
    )
    db.flush()

    board = dash.today_board(db, season.id, now=NOW)
    assert board["day"] == "2026-11-04"
    assert len(board["places"]) == 2
    assert len(board["upcoming"]) == 1
    assert board["upcoming"][0]["started"] is False
    assert board["upcoming"][0]["location"] == "Главный корпус"
    assert board["reschedules"] == 1
    assert board["waiting"] == 1

    backlog = dash.message_backlog(db, season.id, now=NOW)
    assert backlog["open"] == 1
    assert "Кандидатов" in backlog["rows"][0]["name"]
    assert backlog["rows"][0]["lastByStaff"] is None
    assert next(bucket for bucket in backlog["buckets"] if bucket["label"].startswith("От 6"))["count"] == 1


def test_free_seats(db: Session) -> None:
    season = make_season(db)
    _user, application = _candidate(db, season, faculty="ЮФ")
    session = make_assessment_session(db, season, datetime(2026, 11, 1, 10, 0))
    invite(db, application, session, attended=True)
    booked = _slot_at(db, season, 30)
    book(db, application, booked)
    _shy_user, shy = _candidate(db, season, faculty="ЮФ")
    invite(db, shy, session, attended=True)
    _candidate(db, season, faculty="МЭО")

    report = dash.free_seats(db, season.id, faculty="ЮФ")
    assert len(report["rows"]) == 1
    assert report["rows"][0] | {} == {
        "day": "2026-11-05",
        "location": "Главный корпус",
        "slots": 1,
        "booked": 1,
    }
    assert report["notBooked"] == 1
    assert report["eligibleNotBooked"] == 1


def test_not_booked(db: Session) -> None:
    season = make_season(db)
    _silent_user, silent = _candidate(db, season)
    _attended_user, attended = _candidate(db, season)
    session = make_assessment_session(db, season, datetime(2026, 11, 1, 10, 0))
    invite(db, attended, session, attended=True, answer="GOING")
    _slot_at(db, season, 30)

    report = dash.not_booked(db, season.id, now=NOW)
    assert report["assessment"]["count"] == 1
    assert report["assessment"]["rows"][0]["id"] == silent.id
    assert report["interview"]["count"] == 1
    assert report["interview"]["rows"][0]["id"] == attended.id
    assert report["interview"]["rows"][0]["daysLeft"] == 1
    assert report["byFaculty"] == [{"faculty": "ЮФ", "assessment": 1, "interview": 1}]


def test_reviewer_agreement(db: Session) -> None:
    season = make_season(db)
    katya = make_user(db, firstName="Катя")
    ilya = make_user(db, firstName="Илья")
    _u1, first = _candidate(db, season)
    _u2, second = _candidate(db, season)
    criterion = make_criterion(db, season, "APPLICATION", title="Критерий", max_score=4)
    make_review(db, first, katya, "APPLICATION", scores=[(criterion, 4)])
    make_review(db, second, katya, "APPLICATION", scores=[(criterion, 4)])
    make_review(db, first, ilya, "APPLICATION", scores=[(criterion, 0)])

    report = dash.reviewer_agreement(db, season.id)
    row = report["APPLICATION"][0]
    assert row["overall"] == 2.7
    katya_row = next(item for item in row["reviewers"] if item["name"] == "Катя")
    ilya_row = next(item for item in row["reviewers"] if item["name"] == "Илья")
    assert katya_row == {"name": "Катя", "mean": 4, "n": 2}
    assert ilya_row == {"name": "Илья", "mean": 0, "n": 1}


def test_speed_median_minutes(db: Session) -> None:
    season = make_season(db)
    master = make_user(db, firstName="Мастер")
    _user, application = _candidate(db, season)
    _review(
        db,
        season,
        application,
        master,
        "APPLICATION",
        3,
        saved_at=NOW_NAIVE - timedelta(hours=47),
    )
    report = dash.speed(db, season.id)
    anketa = next(stage for stage in report["stages"] if stage["stage"] == "APPLICATION")
    assert anketa["samples"] == 1
    assert anketa["medianMinutes"] == 60


def test_score_gaps_sort_by_abs_gap(db: Session) -> None:
    season = make_season(db)
    master = make_user(db, firstName="Мастер")
    _u1, big = _candidate(db, season)
    _u2, small = _candidate(db, season)
    _review(db, season, big, master, "APPLICATION", 4)
    _review(db, season, big, master, "INTERVIEW", 0)
    _review(db, season, small, master, "APPLICATION", 4)
    _review(db, season, small, master, "INTERVIEW", 4)

    report = dash.score_gaps(db, season.id)
    assert report["rows"][0]["gap"] == -100
    assert report["rows"][0]["id"] == big.id
    assert report["rows"][1]["gap"] == 0


def test_final_scores_and_faculty_outcomes(db: Session) -> None:
    season = make_season(db)
    master = make_user(db, firstName="Мастер")
    _u1, first = _candidate(db, season, faculty="МЭО")
    _u2, second = _candidate(db, season, faculty="ЮФ")
    _review(db, season, first, master, "APPLICATION", 4)
    _review(db, season, first, master, "INTERVIEW", 4)
    _review(db, season, second, master, "APPLICATION", 2)
    _review(db, season, second, master, "INTERVIEW", 2)
    decide(db, first, "PASSED", published=True)

    report = dash.final_scores(db, season.id)
    assert report["count"] == 2
    assert report["maxTotal"] == 8
    assert report["histogram"][8] == 1
    assert report["histogram"][4] == 1
    assert [part["mean"] for part in report["stageMeans"]] == [3, 3]
    assert report["accepted"] == 1
    assert report["rejected"] == 0
    assert report["mean"] == 6

    faculties = dash.faculty_outcomes(db, season.id)
    meo = next(row for row in faculties if row["faculty"] == "МЭО")
    assert meo["submitted"] == 1
    assert meo["accepted"] == 1
    assert meo["meanFinal"] == 8
    assert meo["pending"] == 0
    assert [row["faculty"] for row in dash.faculty_outcomes(db, season.id, faculty="МЭО")] == ["МЭО"]
    assert [row["faculty"] for row in dash.faculty_outcomes(db, season.id, faculty="ЮФ")] == ["ЮФ"]


def test_deliveries_and_engagement(db: Session) -> None:
    season = make_season(db)
    player_user, player_app = _candidate(db, season)
    quiet_user, quiet_app = _candidate(db, season)
    db.add(
        GameResults(
            id="game-1",
            userId=player_user.id,
            game="MEMORY",
            score=8,
            moves=8,
            durationMs=30000,
            createdAt=NOW_NAIVE,
        )
    )
    db.add(
        QuizAttempts(
            id="quiz-1",
            seasonId=season.id,
            userId=player_user.id,
            score=9,
            total=10,
            durationMs=60000,
            answers=[],
            source="SITE",
            completedAt=NOW_NAIVE,
        )
    )
    notification = Notifications(
        id="notif-1",
        userId=quiet_user.id,
        category="SELECTION",
        title="Проверка",
        key="k1",
        createdAt=NOW_NAIVE,
    )
    db.add(notification)
    db.flush()
    db.add(
        NotificationDeliveries(
            id="delivery-1",
            notificationId=notification.id,
            userId=quiet_user.id,
            channel="TELEGRAM",
            status="SENT",
            scheduledAt=NOW_NAIVE,
            createdAt=NOW_NAIVE,
        )
    )
    db.flush()

    report = dash.deliveries(db, season.id, 14, NOW)
    assert report["days"][-1] | {} == {"day": "2026-11-04", "sent": 1, "failed": 0, "skipped": 0}
    assert len(report["days"]) == 14
    assert report["categories"][0] | {} == {
        "category": "SELECTION",
        "created": 1,
        "sent": 1,
        "failed": 0,
    }

    activity = dash.engagement(db, season.id, NOW)
    assert activity["quiz"] == {"takers": 1, "meanPercent": 90}
    submitted = next(row for row in activity["byStage"] if row["key"] == "submitted")
    assert submitted["total"] == 2
    assert submitted["players"] == 1
    assert player_app.id and quiet_app.id


def test_milestones_masters_and_staff_masters(db: Session) -> None:
    season = make_season(db)
    master = make_user(db, firstName="Мастер", lastName="Отбора")
    _user, application = make_candidate(
        db,
        season,
        first_name="Анна",
        last_name="Иванова",
        faculty="МЭО",
        submitted_at=NOW_NAIVE - timedelta(hours=24),
    )
    session = make_assessment_session(
        db,
        season,
        NOW_NAIVE - timedelta(hours=48),
        building="Главный",
    )
    invite(db, application, session, attended=True, answer="GOING")
    slot = make_slot(db, season, NOW_NAIVE, location="Главный", master=master)
    book(db, application, slot)
    decide(db, application, "PASSED", published=True, published_at=NOW_NAIVE)

    report = dash.milestones_by_day(
        db,
        season.id,
        from_=NOW_NAIVE - timedelta(days=4),
        to=NOW_NAIVE,
        now=NOW,
    )
    assert report["totals"] == {"submitted": 1, "assessment": 1, "interviews": 1, "accepted": 1}
    today = next(row for row in report["days"] if row["day"] == "2026-11-04")
    assert today["interviews"] == 1 and today["accepted"] == 1
    day_before = next(row for row in report["days"] if row["day"] == "2026-11-02")
    assert day_before["assessment"] == 1
    submitted_day = next(row for row in report["days"] if row["day"] == "2026-11-03")
    assert submitted_day["submitted"] == 1
    assert report["buildings"] == [{"building": "Главный", "assessment": 1, "interviews": 1}]
    assert report["faculties"] == [
        {
            "faculty": "МЭО",
            "submitted": 1,
            "assessment": 1,
            "interviews": 1,
            "accepted": 1,
        }
    ]

    # totals вне диапазона from..to сохраняются, дни — только внутри.
    narrow = dash.milestones_by_day(
        db,
        season.id,
        from_=NOW_NAIVE,
        to=NOW_NAIVE,
        now=NOW,
    )
    assert narrow["totals"]["submitted"] == 1
    assert narrow["totals"]["assessment"] == 1
    assert all(row["day"] == "2026-11-04" for row in narrow["days"])

    filtered = dash.milestones_by_day(
        db,
        season.id,
        building="Главный",
        from_=NOW_NAIVE - timedelta(days=4),
        to=NOW_NAIVE,
        now=NOW,
    )
    assert filtered["totals"]["assessment"] == 1
    empty_building = dash.milestones_by_day(
        db,
        season.id,
        building="Другой",
        from_=NOW_NAIVE - timedelta(days=4),
        to=NOW_NAIVE,
        now=NOW,
    )
    assert empty_building["totals"]["interviews"] == 0
    assert empty_building["buildings"] == []

    master_days = dash.master_interviews_by_day(
        db,
        season.id,
        master.id,
        NOW_NAIVE - timedelta(days=4),
        NOW_NAIVE,
        NOW,
    )
    assert master_days == [{"day": "2026-11-04", "slots": 1, "booked": 1}]
    assert dash.staff_masters(db, season.id) == [{"id": master.id, "name": "Мастер Отбора"}]


def test_channels_and_games_activity(db: Session) -> None:
    season = make_season(db)
    first = make_user(db, telegramId="100")
    second = make_user(db, telegramId=None)
    make_user(db, isOwner=True)
    db.add(GameResults(id="g-a", userId=first.id, game="MEMORY", score=1, durationMs=1000))
    db.add(GameResults(id="g-b", userId=first.id, game="MEMORY", score=2, durationMs=1000))
    from app.models import PushSubscriptions

    db.add(
        PushSubscriptions(
            id="push-1",
            userId=first.id,
            endpoint="https://push.example/1",
            p256dh="k",
            auth="a",
        )
    )
    db.add(
        PushSubscriptions(
            id="push-2",
            userId=first.id,
            endpoint="https://push.example/2",
            p256dh="k",
            auth="a",
        )
    )
    notification = Notifications(
        id="n-chan",
        userId=second.id,
        category="SYSTEM",
        title="Т",
        key="chan",
        createdAt=NOW_NAIVE,
    )
    db.add(notification)
    db.flush()
    db.add(
        NotificationDeliveries(
            id="d-1",
            notificationId=notification.id,
            userId=first.id,
            channel="PUSH",
            status="PENDING",
            scheduledAt=NOW_NAIVE,
        )
    )
    db.add(
        NotificationDeliveries(
            id="d-2",
            notificationId=notification.id,
            userId=second.id,
            channel="TELEGRAM",
            status="SENT",
            scheduledAt=NOW_NAIVE,
        )
    )
    db.flush()
    channels = dash.channels(db)
    assert channels["candidates"] == 2
    assert channels["telegram"] == 1
    assert channels["push"] == 1
    push = next(row for row in channels["deliveries"] if row["channel"] == "PUSH")
    telegram = next(row for row in channels["deliveries"] if row["channel"] == "TELEGRAM")
    assert push == {"channel": "PUSH", "sent": 0, "skipped": 0, "failed": 0, "pending": 1}
    assert telegram == {"channel": "TELEGRAM", "sent": 1, "skipped": 0, "failed": 0, "pending": 0}
    assert dash.games_activity(db) == {"players": 1, "plays": 2}
    assert season.id
