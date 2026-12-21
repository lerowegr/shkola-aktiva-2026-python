from datetime import datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import msk_day_key, utcnow
from app.db.session import get_db
from app.domain.assessment.candidate import (
    answer_invite,
    choose_slot,
)
from app.domain.assessment.capacity import used_assessment_places
from app.domain.assessment.rules import (
    balance,
    can_change_answer,
    day_of,
    invites_faculty,
    place_of,
)
from app.domain.assessment.sessions import (
    auto_invite,
    invite_reserve_queue,
    invite_session,
    load_overview,
    notify_change,
)
from app.main import create_app
from app.models import (
    Applications,
    Assessmentanswer,
    AssessmentInvites,
    AssessmentSessions,
    Notifications,
    Seasons,
    Stages,
    Users,
    Userstatus,
)


def make_season(db: Session) -> tuple[Seasons, Stages]:
    db.execute(update(Seasons).values(isCurrent=False))
    season = Seasons(id=new_cuid(), slug=f"t-{new_cuid()[-8:]}", title="Тест", year=2026, isCurrent=True)
    db.add(season)
    db.flush()
    now = utcnow()
    stage = Stages(
        id=new_cuid(),
        seasonId=season.id,
        kind="ASSESSMENT",
        title="Центр оценки",
        description="Описание",
        order=3,
        mode="AUTO",
        opensAt=now - timedelta(days=1),
        closesAt=now + timedelta(days=30),
        createdAt=now,
        updatedAt=now,
    )
    db.add(stage)
    db.flush()
    return season, stage


def make_user(db: Session, **fields: object) -> Users:
    values: dict[str, object] = {
        "id": new_cuid(),
        "email": f"{new_cuid()}@example.com",
        "firstName": "Анна",
        "lastName": "Смирнова",
        "status": Userstatus.ACTIVE,
        "isOwner": True,
        "mustChangePassword": False,
        "updatedAt": utcnow(),
        "onboardedAt": utcnow(),
    }
    values.update(fields)
    user = Users(**values)
    db.add(user)
    db.flush()
    return user


def make_candidate(db: Session, season: Seasons, *, faculty: str | None = "ЮФ") -> tuple[Users, Applications]:
    user = make_user(db, isOwner=False, faculty=faculty, phone="+7 (999) 000-00-00")
    application = Applications(
        id=new_cuid(),
        seasonId=season.id,
        userId=user.id,
        status="SUBMITTED",
        lastName="Смирнова",
        firstName="Анна",
        submittedAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(application)
    db.flush()
    return user, application


def client_for(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def client_as(db: Session, user: Users) -> TestClient:
    token = start_session(db, user.id, Response(), secure=False)
    client = client_for(db)
    client.cookies.set(COOKIE, token)
    return client


def add_slot(
    db: Session,
    season: Seasons,
    *,
    title: str = "Сбор",
    building: str = "Корпус 1",
    room: str = "101",
    days: int = 2,
    capacity: int = 1,
    reserve: bool = False,
    faculties: list[str] | None = None,
) -> AssessmentSessions:
    slot = AssessmentSessions(
        id=new_cuid(),
        seasonId=season.id,
        title=title,
        building=building,
        room=room,
        startsAt=utcnow() + timedelta(days=days),
        note="Заметка",
        faculties=faculties if faculties is not None else ["ЮФ"],
        reserve=reserve,
        capacity=capacity,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(slot)
    db.flush()
    return slot


def invite(db: Session, slot: AssessmentSessions, application: Applications, candidate: Users) -> AssessmentInvites:
    row = AssessmentInvites(
        id=new_cuid(),
        sessionId=slot.id,
        applicationId=application.id,
        invitedAt=utcnow(),
        invitedDay=msk_day_key(slot.startsAt),
        invitedFaculty=candidate.faculty,
        reserveQueued=False,
        reserveOffered=False,
        attended=False,
    )
    db.add(row)
    db.flush()
    return row


def test_pure_rules() -> None:
    assert balance([{"id": "a", "size": 1}, {"id": "b", "size": 0}], ["x", "y", "z"]) == {
        "x": "b",
        "y": "a",
        "z": "b",
    }
    now = datetime(2026, 10, 1, 10, 0)
    assert can_change_answer(now, now + timedelta(hours=2))
    assert not can_change_answer(now, now + timedelta(hours=1, minutes=59))
    assert can_change_answer(now, None)
    slot = type("S", (), {"reserve": False, "faculties": ["ЮФ"]})()
    assert invites_faculty(slot, "ЮФ") and not invites_faculty(slot, "ФФ")
    reserve = type("R", (), {"reserve": True, "faculties": []})()
    assert invites_faculty(reserve, None)

    class Inv:
        sessionId = "s1"
        answer: Any = "GOING"
        reserveQueued = False

    assert day_of(Inv(), "r1") == "s1"
    Inv.answer = "RESERVE"
    assert day_of(Inv(), "r1") == "r1"
    Inv.answer = "CANT"
    assert day_of(Inv(), "r1") is None
    place = place_of({"building": " Корпус 2 ", "room": "", "startsAt": now, "note": " "})
    assert place["building"] == "Корпус 2" and place["room"] is None and place["note"] is None


def test_save_session_and_capacity(db: Session) -> None:
    season, _ = make_season(db)
    owner = make_user(db, isOwner=True)
    client = client_as(db, owner)
    slots = client.get("/api/staff/assessment")
    assert slots.status_code == 200 and slots.json()["sessions"] == []

    bad = client.post(
        "/api/staff/assessment/session",
        json={
            "title": "",
            "building": "",
            "room": "",
            "startsAt": "2026-10-20T10:00:00.000Z",
            "note": "",
            "faculties": ["ЮФ"],
            "reserve": False,
        },
    )
    assert bad.json() == {"ok": False, "message": "Назовите сбор — например, «Понедельник: СНиМК и МЭО»."}

    created = client.post(
        "/api/staff/assessment/session",
        json={
            "title": "Понедельник",
            "building": "Корпус 1",
            "room": "101",
            "startsAt": (utcnow() + timedelta(days=2)).isoformat() + "Z",
            "note": "",
            "faculties": ["ЮФ", "Неизвестный"],
            "reserve": False,
            "capacity": 1,
        },
    )
    assert created.json()["ok"] and created.json()["message"] == "Сбор создан. Теперь пригласите кандидатов."
    slot = db.execute(select(AssessmentSessions).where(AssessmentSessions.seasonId == season.id)).scalar_one()
    assert slot.faculties == ["ЮФ"] and slot.capacity == 1

    overview = client.get("/api/staff/assessment").json()
    assert len(overview["sessions"]) == 1
    assert overview["sessions"][0]["counts"]["invited"] == 0
    assert overview["notInvited"] == 0 and overview["hasReserve"] is False


def test_invite_choose_reserve_and_queue(db: Session) -> None:
    season, _ = make_season(db)
    candidate, application = make_candidate(db, season)
    candidate2, application2 = make_candidate(db, season)
    slot = add_slot(db, season, capacity=1)

    invited = invite_session(db, season.id, slot.id)
    assert invited.ok and (invited.data or {})["invited"] == 2
    rows = db.execute(select(AssessmentInvites).where(AssessmentInvites.sessionId == slot.id)).scalars().all()
    assert len(rows) == 2 and all(row.invitedDay for row in rows)
    again = invite_session(db, season.id, slot.id)
    assert again.ok and (again.data or {})["skipped"] == 2 and (again.data or {})["invited"] == 0

    # Кандидат видит приглашение и единственный слот; «Буду» занимает место.
    client1 = client_as(db, candidate)
    view = client1.get("/api/cabinet/assessment").json()
    assert view["invite"] and view["invite"]["answer"] is None
    assert len(view["invite"]["slots"]) == 1 and view["invite"]["slots"][0]["id"] == slot.id
    assert view["invite"]["slots"][0]["full"] is False

    answered = client1.post("/api/cabinet/assessment/answer", json={"answer": "GOING"})
    assert answered.json()["ok"] is True
    db.expire_all()
    slot_row = db.get(AssessmentSessions, slot.id)
    assert slot_row is not None and used_assessment_places(db, slot_row) == 1
    invite1 = db.execute(
        select(AssessmentInvites).where(AssessmentInvites.applicationId == application.id)
    ).scalar_one()
    assert getattr(invite1.answer, "value", invite1.answer) == "GOING" and invite1.sessionId == slot.id

    # Второй кандидат: место занято, уходит в резервную очередь.
    client2 = client_as(db, candidate2)
    full_view = client2.get("/api/cabinet/assessment").json()
    assert full_view["invite"]["slots"][0]["full"] is True
    reserve_answer = client2.post("/api/cabinet/assessment/answer", json={"answer": "RESERVE"})
    assert reserve_answer.json()["ok"] is True
    db.expire_all()
    invite2 = db.execute(
        select(AssessmentInvites).where(AssessmentInvites.applicationId == application2.id)
    ).scalar_one()
    assert getattr(invite2.answer, "value", invite2.answer) == "RESERVE" and invite2.reserveQueued is True

    overview = load_overview(db, season.id)
    assert len(overview["reserveQueue"]) == 1 and overview["reserveQueue"][0]["offered"] is False
    assert overview["sessions"][0]["counts"]["going"] == 1

    reserve_slot = add_slot(db, season, title="Резерв", reserve=True, faculties=[], capacity=5, days=4)
    offer = invite_reserve_queue(db, season.id)
    assert offer.ok and (offer.data or {})["invited"] == 1
    db.expire_all()
    invite2_row = db.get(AssessmentInvites, invite2.id)
    assert invite2_row is not None and invite2_row.reserveOffered is True

    reserve_view = client2.get("/api/cabinet/assessment").json()
    assert reserve_view["invite"]["reserveOffered"] is True
    reserve_choices = reserve_view["invite"]["reserveSlots"]
    assert reserve_choices and reserve_choices[0]["id"] == reserve_slot.id
    picked = client2.post("/api/cabinet/assessment/answer", json={"answer": "GOING", "sessionId": reserve_slot.id})
    assert picked.json()["ok"] is True
    db.expire_all()
    updated2 = db.get(AssessmentInvites, invite2.id)
    assert updated2 is not None and getattr(updated2.answer, "value", updated2.answer) == "GOING"
    assert updated2.sessionId == reserve_slot.id and updated2.reserveQueued is False

    notes = db.execute(select(Notifications).where(Notifications.userId == candidate.id)).scalars().all()
    assert any(row.key and row.key.startswith("assessment-invite:") for row in notes)


def test_auto_invite_and_delete_session(db: Session) -> None:
    season, _ = make_season(db)
    owner = make_user(db, isOwner=True)
    client = client_as(db, owner)
    created = client.post(
        "/api/staff/assessment/session",
        json={
            "title": "Завтра",
            "building": "Корпус 1",
            "room": "201",
            "startsAt": (utcnow() + timedelta(days=1)).isoformat() + "Z",
            "note": "",
            "faculties": ["ЮФ"],
            "reserve": False,
        },
    )
    assert created.json()["ok"]
    slot = db.execute(select(AssessmentSessions).where(AssessmentSessions.seasonId == season.id)).scalar_one()

    # Рассылка ещё не запускалась — поздняя анкета сама не приглашается.
    candidate, application = make_candidate(db, season)
    assert auto_invite(db, application.id) is False

    # После ручной рассылки день считается начатым.
    invited = client.post("/api/staff/assessment/invite", json={"sessionId": slot.id})
    assert invited.json()["ok"] and invited.json()["invited"] == 1
    late_user, late_app = make_candidate(db, season)
    assert auto_invite(db, late_app.id) is True
    late_invite = db.execute(
        select(AssessmentInvites).where(AssessmentInvites.applicationId == late_app.id)
    ).scalar_one()
    assert late_invite.sessionId == slot.id

    # Напоминание неответившим и удаление сбора.
    reminded = client.post("/api/staff/assessment/remind", json={"sessionId": slot.id})
    assert reminded.json()["ok"] and reminded.json()["message"] == "Напомнили: 2."
    deleted = client.post("/api/staff/assessment/session-delete", json={"id": slot.id})
    assert deleted.json()["ok"] and "2" in deleted.json()["message"]
    assert db.get(AssessmentSessions, slot.id) is None
    assert db.execute(select(AssessmentInvites).where(AssessmentInvites.sessionId == slot.id)).first() is None


def test_notify_change(db: Session) -> None:
    season, _ = make_season(db)
    candidate, application = make_candidate(db, season)
    slot = add_slot(db, season)
    row = invite(db, slot, application, candidate)
    row.answer = Assessmentanswer.GOING
    slot.invited = place_of(
        {"building": slot.building, "room": slot.room, "startsAt": slot.startsAt, "note": slot.note}
    )
    db.flush()
    assert notify_change(db, season.id, slot.id).ok is False
    slot.room = "202"
    db.flush()
    result = notify_change(db, season.id, slot.id)
    assert result.ok and (result.data or {})["sent"] == 1
    db.expire_all()
    refreshed = db.get(AssessmentSessions, slot.id)
    assert refreshed is not None and refreshed.room == "202"
    notes = db.execute(select(Notifications).where(Notifications.userId == candidate.id)).scalars().all()
    assert any(row.key and row.key.startswith("assessment-change:") for row in notes)


def test_choose_slot_same_and_late(db: Session) -> None:
    season, _ = make_season(db)
    candidate, application = make_candidate(db, season)
    slot = add_slot(db, season, capacity=2)
    invite(db, slot, application, candidate)
    first = answer_invite(db, candidate.id, "GOING")
    assert first.ok
    again = choose_slot(db, candidate.id, slot.id)
    assert again.ok and "уже записаны" in again.message
    other = add_slot(db, season, title="Другой", capacity=2, days=3)
    # До начала меньше 2 часов — перезапись закрыта (проверка на границе).
    slot.startsAt = utcnow() + timedelta(hours=1)
    slot.invited = place_of(
        {"building": slot.building, "room": slot.room, "startsAt": slot.startsAt, "note": slot.note}
    )
    db.flush()
    db.expire_all()
    late = choose_slot(db, candidate.id, other.id)
    assert late.ok is False and "меньше 2 часов" in late.message
