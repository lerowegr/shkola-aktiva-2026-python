from datetime import datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.interviews import (
    availability_slots,
    booking_deadline,
    can_book,
    can_reschedule,
    change_deadline,
    create_slots,
    cut_slots,
    delete_slot,
    interview_place,
    load_interview,
    parse_interview_table,
    schedule,
)
from app.main import create_app
from app.models import (
    Applications,
    AssessmentInvites,
    AssessmentSessions,
    InterviewBookings,
    InterviewSlots,
    Reviews,
    Roles,
    Seasons,
    Stages,
    UserRoles,
    Users,
    Userstatus,
)


def make_season(db: Session) -> Seasons:
    db.execute(update(Seasons).values(isCurrent=False))
    season = Seasons(id=new_cuid(), slug=f"s-{new_cuid()[-8:]}", title="Сезон", year=2026, isCurrent=True)
    db.add(season)
    db.flush()
    now = utcnow()
    for kind, order in (("APPLICATION", 1), ("ASSESSMENT", 3), ("INTERVIEW", 4)):
        db.add(
            Stages(
                id=new_cuid(),
                seasonId=season.id,
                kind=kind,
                title=kind,
                order=order,
                mode="AUTO",
                opensAt=now - timedelta(days=1),
                closesAt=now + timedelta(days=30),
                createdAt=now,
                updatedAt=now,
            )
        )
    db.flush()
    return season


def make_master(db: Session) -> Users:
    suffix = new_cuid()[-8:]
    role = Roles(
        id=new_cuid(),
        name=f"Мастер {suffix}",
        slug=f"m-{suffix}",
        permissions=["interviews.manage", "applications.review"],
        isSystem=False,
        priority=10,
    )
    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName="Илья",
        lastName="Мастер",
        status=Userstatus.ACTIVE,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    db.add_all([role, user])
    db.flush()
    db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id))
    db.flush()
    return user


def make_candidate(
    db: Session, season: Seasons, *, attended: bool = True, telegram: str | None = None
) -> tuple[Users, Applications]:
    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName="Анна",
        lastName="Смирнова",
        status=Userstatus.ACTIVE,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
        onboardedAt=utcnow(),
        telegramId=telegram,
        faculty="ЮФ",
    )
    app = Applications(
        id=new_cuid(),
        seasonId=season.id,
        userId=user.id,
        status="SUBMITTED",
        lastName="Смирнова",
        firstName="Анна",
        submittedAt=utcnow(),
        updatedAt=utcnow(),
    )
    session_row = AssessmentSessions(
        id=new_cuid(),
        seasonId=season.id,
        title="Сбор",
        building="К1",
        room="101",
        startsAt=utcnow() + timedelta(days=1),
        faculties=["ЮФ"],
        reserve=False,
        capacity=50,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add_all([user, app, session_row])
    db.flush()
    db.add(
        AssessmentInvites(
            id=new_cuid(), sessionId=session_row.id, applicationId=app.id, invitedAt=utcnow(), attended=attended
        )
    )
    db.flush()
    return user, app


def client_for(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def as_user(db: Session, user: Users) -> TestClient:
    client = client_for(db)
    client.cookies.set(COOKIE, start_session(db, user.id, Response(), secure=False))
    return client


def test_rules_and_availability() -> None:
    # 02.11.2026 — особый дедлайн 02:00 МСК = 31.10 23:00 UTC; обычный день — 20:00 накануне.
    assert booking_deadline(datetime(2026, 11, 2, 9, 0)) == datetime(2026, 11, 1, 23, 0)
    assert booking_deadline(datetime(2026, 11, 3, 9, 0)) == datetime(2026, 11, 2, 17, 0)
    assert change_deadline(datetime(2026, 11, 3, 9, 0)) == datetime(2026, 11, 2, 15, 0)
    assert can_reschedule(datetime(2026, 11, 3, 9, 0), 0, datetime(2026, 11, 2, 15, 0))
    assert not can_reschedule(datetime(2026, 11, 3, 9, 0), 1, datetime(2026, 11, 2, 10, 0))
    assert can_book(datetime(2026, 11, 3, 9, 0), datetime(2026, 11, 2, 17, 0))
    assert not can_book(datetime(2026, 11, 3, 9, 0), datetime(2026, 11, 2, 17, 1))
    assert interview_place(type("S", (), {"location": "К1", "room": None})()) == "К1 — аудиторию сообщим дополнительно"
    assert interview_place(type("S", (), {"location": "К1", "room": "101"})()) == "К1, аудитория 101"

    slots = cut_slots("2026-11-03", "10:00", "12:00", 45, 5)
    assert len(slots) == 2 and slots[0][1] - slots[0][0] == timedelta(minutes=45)
    rows = [{"date": "2026-11-03", "from": "10:00", "to": "12:00", "location": "К1", "interviewerId": "m1"}]
    planned = availability_slots(rows)
    assert len(planned) == 2 and planned[0]["location"] == "К1"

    table = "Дата\tС\tДо\tКорпус\tМастер\n2026-11-03\t10:00\t12:00\tК1\tИлья Мастер\n"
    parsed = parse_interview_table(table, [{"id": "m1", "name": "Илья Мастер"}])
    assert not parsed["errors"] and parsed["rows"][0]["interviewerId"] == "m1"


def test_create_slots_booking_reschedule_and_cancel(db: Session) -> None:
    season = make_season(db)
    master = make_master(db)
    candidate, application = make_candidate(db, season, telegram="555")
    not_attended, _ = make_candidate(db, season, attended=False)
    now = utcnow()
    starts = [
        {"startsAt": now + timedelta(days=3, hours=1), "endsAt": now + timedelta(days=3, hours=1, minutes=45)},
        {"startsAt": now + timedelta(days=3, hours=3), "endsAt": now + timedelta(days=3, hours=3, minutes=45)},
    ]
    created = create_slots(db, season.id, master.id, starts=starts, location="Корпус 1", interviewer_ids=[master.id])
    assert created["ok"] and created["count"] == 2
    slot1, slot2 = created["ids"]
    assert schedule(db, season.id, master.id)[0]["mine"] is True

    view = load_interview(db, candidate.id, now)
    assert view is not None and view["allowed"] is True and len(view["slots"]) == 2
    blocked = load_interview(db, not_attended.id, now)
    assert blocked is not None and blocked["allowed"] is False and "центра оценки" in blocked["eligibilityMessage"]

    first = __import__("app.domain.interviews", fromlist=["book_slot"]).book_slot(db, candidate.id, slot1, now)
    assert first["ok"]
    booking = db.execute(
        select(InterviewBookings).where(
            InterviewBookings.applicationId == application.id, InterviewBookings.cancelledAt.is_(None)
        )
    ).scalar_one()
    assert booking.slotId == slot1
    review = db.execute(
        select(Reviews).where(Reviews.applicationId == application.id, Reviews.stageKind == "INTERVIEW")
    ).scalar_one()
    assert review.reviewerId == master.id
    assert db.execute(select(InterviewSlots).where(InterviewSlots.id == slot1)).scalar_one().capacity == 1

    # Второй кандидат не может занять тот же слот.
    other, _ = make_candidate(db, season)
    second = __import__("app.domain.interviews", fromlist=["book_slot"]).book_slot(db, other.id, slot1, now)
    assert second["ok"] is False and "занято" in second["message"]

    # Перенос один раз: старый слот освобождается, счётчик увеличивается.
    moved = __import__("app.domain.interviews", fromlist=["book_slot"]).book_slot(db, candidate.id, slot2, now)
    assert moved["ok"] and "перезаписаны" in moved["message"]
    db.expire_all()
    refreshed = db.get(Applications, application.id)
    assert refreshed is not None and refreshed.interviewReschedulesUsed == 1
    active = db.execute(
        select(InterviewBookings).where(
            InterviewBookings.applicationId == application.id, InterviewBookings.cancelledAt.is_(None)
        )
    ).scalar_one()
    assert active.slotId == slot2
    again = __import__("app.domain.interviews", fromlist=["book_slot"]).book_slot(db, other.id, slot2, now)
    assert again["ok"] is False and "занято" in again["message"]
    third = __import__("app.domain.interviews", fromlist=["book_slot"]).book_slot(db, candidate.id, slot1, now)
    assert third["ok"] is False

    # Удалить слот с записью нельзя.
    assert delete_slot(db, slot2)["ok"] is False


def test_interview_api(db: Session) -> None:
    season = make_season(db)
    master = make_master(db)
    candidate, application = make_candidate(db, season, telegram="777")
    now = utcnow() + timedelta(days=3)
    boss = as_user(db, master)
    created = boss.post(
        "/api/staff/interviews/slots",
        json={
            "location": "Корпус 1",
            "capacity": 1,
            "interviewerIds": [master.id],
            "slots": [{"startsAt": now.isoformat(), "endsAt": (now + timedelta(minutes=45)).isoformat()}],
        },
    )
    assert created.json()["ok"]
    slot_id = created.json()["ids"][0]
    listed = boss.get("/api/staff/interviews")
    assert listed.status_code == 200 and listed.json()["slots"][0]["id"] == slot_id
    preview = boss.get("/api/staff/interviews/invitations")
    assert preview.status_code == 200 and preview.json()["invitation"]["count"] == 1
    invited = boss.post("/api/staff/interviews/invite", json={})
    assert invited.json()["ok"] and invited.json()["count"] == 1

    client = as_user(db, candidate)
    view = client.get("/api/cabinet/interview")
    assert view.status_code == 200 and view.json()["slots"][0]["id"] == slot_id
    booked = client.post("/api/cabinet/interview/book", json={"slotId": slot_id})
    assert booked.json()["ok"] is True
    cancelled = client.post("/api/cabinet/interview/cancel", json={})
    assert cancelled.json()["ok"] is True
