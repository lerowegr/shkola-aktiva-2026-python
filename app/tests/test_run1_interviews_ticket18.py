from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select, update
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.serialization import js_iso
from app.core.time import utcnow
from app.db.session import get_db
from app.domain import interview_guide
from app.domain.interviews import (
    BOOKING_LOCK,
    change_deadline,
    due_reminders,
    interview_invitation_text,
    interview_invite_is_current,
    interview_reminder_is_current,
    materialize_interview_reminders,
    preview_invitations,
    send_interview_invitations,
)
from app.main import create_app
from app.models import (
    Applications,
    AssessmentGroups,
    AssessmentInvites,
    AssessmentMembers,
    AssessmentSessions,
    AuditLogs,
    InterviewBookings,
    InterviewSlots,
    Notifications,
    Roles,
    Seasons,
    Settings,
    SlotInterviewers,
    StageDecisions,
    Stages,
    UserRoles,
    Users,
    Userstatus,
)

FIXED = datetime(2026, 11, 1, 12, 0)


def job_data(setting: Settings | None) -> dict[str, Any]:
    assert setting is not None
    assert isinstance(setting.data, dict)
    return cast(dict[str, Any], setting.data)


def make_user(db: Session, **fields: object) -> Users:
    values: dict[str, object] = {
        "id": new_cuid(),
        "email": f"{new_cuid()}@example.com",
        "firstName": "Анна",
        "lastName": "Смирнова",
        "status": Userstatus.ACTIVE,
        "isOwner": False,
        "mustChangePassword": False,
        "updatedAt": utcnow(),
    }
    values.update(fields)
    user = Users(**values)
    db.add(user)
    db.flush()
    return user


def make_role_user(db: Session, *permissions: str) -> Users:
    role = Roles(
        id=new_cuid(),
        name=f"Роль {new_cuid()[-6:]}",
        slug=f"role-{new_cuid()[-8:]}",
        permissions=list(permissions),
        isSystem=False,
        priority=1,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(role)
    db.flush()
    user = make_user(db)
    db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id, assignedAt=utcnow()))
    db.flush()
    return user


def make_season(
    db: Session,
    *,
    with_interview: bool = True,
    now: datetime | None = None,
    mode: str = "AUTO",
    opens_at: datetime | None = None,
    closes_at: datetime | None = None,
) -> Seasons:
    db.execute(update(Seasons).values(isCurrent=False))
    season = Seasons(id=new_cuid(), slug=f"s-{new_cuid()[-8:]}", title="Сезон", year=2026, isCurrent=True)
    db.add(season)
    db.flush()
    if with_interview:
        base = now or utcnow()
        db.add(
            Stages(
                id=new_cuid(),
                seasonId=season.id,
                kind="INTERVIEW",
                title="Собеседование",
                order=4,
                mode=mode,
                opensAt=opens_at if opens_at is not None else base - timedelta(days=1),
                closesAt=closes_at if closes_at is not None else base + timedelta(days=30),
                createdAt=utcnow(),
                updatedAt=utcnow(),
            )
        )
        db.flush()
    return season


def interview_stage(db: Session, season: Seasons) -> Stages:
    return db.execute(select(Stages).where(Stages.seasonId == season.id, Stages.kind == "INTERVIEW")).scalar_one()


def make_candidate(
    db: Session,
    season: Seasons,
    *,
    first_name: str = "Анна",
    last_name: str = "Смирнова",
    attended: bool = True,
    telegram: str | None = None,
    status: str = "SUBMITTED",
    owner: bool = False,
    blocked: bool = False,
    with_role: bool = False,
    faculty: str = "ЮФ",
    decision: str | None = None,
    published: bool = True,
) -> tuple[Users, Applications]:
    user = make_user(
        db,
        firstName=first_name,
        lastName=last_name,
        telegramId=telegram,
        isOwner=owner,
        status=Userstatus.BLOCKED if blocked else Userstatus.ACTIVE,
        faculty=faculty,
    )
    if with_role:
        role = Roles(
            id=new_cuid(),
            name=f"R {new_cuid()[-5:]}",
            slug=f"r-{new_cuid()[-7:]}",
            permissions=[],
            isSystem=False,
            priority=1,
            createdAt=utcnow(),
            updatedAt=utcnow(),
        )
        db.add(role)
        db.flush()
        db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id, assignedAt=utcnow()))
    app = Applications(
        id=new_cuid(),
        seasonId=season.id,
        userId=user.id,
        status=status,
        lastName=last_name,
        firstName=first_name,
        submittedAt=utcnow() if status == "SUBMITTED" else None,
        updatedAt=utcnow(),
    )
    assessment_session = AssessmentSessions(
        id=new_cuid(),
        seasonId=season.id,
        title="ЦО",
        startsAt=utcnow() + timedelta(days=1),
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add_all([app, assessment_session])
    db.flush()
    db.add(
        AssessmentInvites(
            id=new_cuid(),
            sessionId=assessment_session.id,
            applicationId=app.id,
            invitedAt=utcnow(),
            attended=attended,
        )
    )
    if decision is not None:
        db.add(
            StageDecisions(
                id=new_cuid(),
                applicationId=app.id,
                stageKind="INTERVIEW",
                outcome=decision,
                decidedAt=utcnow(),
                publishedAt=utcnow() if published else None,
            )
        )
    db.flush()
    return user, app


def make_slot(
    db: Session,
    season: Seasons,
    *,
    starts_at: datetime,
    interviewers: list[str] | None = None,
    location: str = "Корпус 1",
    room: str | None = "101",
    capacity: int = 1,
    archived: bool = False,
    created_by: str | None = None,
) -> InterviewSlots:
    slot = InterviewSlots(
        id=new_cuid(),
        seasonId=season.id,
        startsAt=starts_at,
        endsAt=starts_at + timedelta(minutes=45),
        location=location,
        room=room,
        capacity=capacity,
        archivedAt=utcnow() if archived else None,
        createdById=created_by,
        createdAt=utcnow(),
    )
    db.add(slot)
    db.flush()
    for interviewer in interviewers or []:
        db.add(SlotInterviewers(id=new_cuid(), slotId=slot.id, userId=interviewer))
    db.flush()
    return slot


def make_booking(
    db: Session, slot: InterviewSlots, application: Applications, *, cancelled: bool = False
) -> InterviewBookings:
    booking = InterviewBookings(
        id=new_cuid(),
        slotId=slot.id,
        applicationId=application.id,
        createdAt=utcnow(),
        cancelledAt=utcnow() if cancelled else None,
    )
    db.add(booking)
    db.flush()
    return booking


def make_reserve_setup(db: Session, season: Seasons) -> tuple[AssessmentGroups, AssessmentSessions, AssessmentSessions]:
    reserve_session = AssessmentSessions(
        id=new_cuid(),
        seasonId=season.id,
        title="Резервный ЦО",
        reserve=True,
        startsAt=utcnow() + timedelta(days=1),
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    normal_session = AssessmentSessions(
        id=new_cuid(),
        seasonId=season.id,
        title="Обычный ЦО",
        reserve=False,
        startsAt=utcnow() + timedelta(days=1),
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add_all([reserve_session, normal_session])
    db.flush()
    group = AssessmentGroups(
        id=new_cuid(),
        seasonId=season.id,
        sessionId=reserve_session.id,
        title="Подгруппа",
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(group)
    db.flush()
    return group, reserve_session, normal_session


def add_to_group(db: Session, group: AssessmentGroups, application: Applications) -> None:
    db.add(AssessmentMembers(id=new_cuid(), groupId=group.id, applicationId=application.id, addedAt=utcnow()))
    db.flush()


def client_for(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def client_as(db: Session, user: Users) -> TestClient:
    client = client_for(db)
    client.cookies.set(COOKIE, start_session(db, user.id, Response(), secure=False))
    return client


def test_invitations_preview_and_wrapper_api(db: Session) -> None:
    now = utcnow()
    season = make_season(db, now=now)
    master = make_role_user(db, "interviews.manage")
    second_master = make_role_user(db, "interviews.manage")
    eligible, _ = make_candidate(db, season, first_name="Анна", last_name="Иванова", telegram="100")
    unpublished, _ = make_candidate(
        db, season, first_name="Егор", last_name="Петров", decision="REJECTED", published=False
    )
    make_candidate(db, season, first_name="Нет", last_name="Явки", attended=False)
    make_candidate(db, season, first_name="Опубл", last_name="Решение", decision="REJECTED", published=True)
    make_candidate(db, season, first_name="Владелец", last_name="Сайта", owner=True)
    make_candidate(db, season, first_name="С", last_name="Ролью", with_role=True)
    make_candidate(db, season, first_name="Блок", last_name="Блокирован", blocked=True)
    make_candidate(db, season, first_name="Черновик", last_name="Анкеты", status="DRAFT")
    occupied_user, occupied_app = make_candidate(db, season, first_name="Занят", last_name="Слот")
    make_slot(db, season, starts_at=now + timedelta(days=3), interviewers=[master.id])
    make_slot(db, season, starts_at=now + timedelta(days=3, hours=1), interviewers=[])
    make_slot(db, season, starts_at=now + timedelta(days=3, hours=2), interviewers=[master.id, second_master.id])
    make_slot(db, season, starts_at=now + timedelta(days=3, hours=3), interviewers=[master.id], capacity=2)
    make_slot(db, season, starts_at=now - timedelta(hours=1), interviewers=[master.id])
    make_slot(db, season, starts_at=now + timedelta(days=3, hours=4), interviewers=[master.id], archived=True)
    occupied_slot = make_slot(db, season, starts_at=now + timedelta(days=3, hours=5), interviewers=[master.id])
    make_booking(db, occupied_slot, occupied_app)

    already, already_app = make_candidate(db, season, first_name="Уже", last_name="Приглашён")
    from app.domain.notifications.notify import NotifyInput, notify

    notify(
        db,
        [NotifyInput(already.id, "SELECTION", "Старое", key=f"interview-invite:{season.id}")],
        None,
    )

    boss = client_as(db, master)
    response = boss.get("/api/staff/interviews/invitations")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"invitation"}
    invitation = body["invitation"]
    assert invitation["count"] == 2
    assert invitation["availableSlots"] == 1
    assert invitation["state"] == "open"
    assert invitation["opensAt"] == js_iso(interview_stage(db, season).opensAt or now)
    assert invitation["text"] == interview_invitation_text(interview_stage(db, season).opensAt, "open")
    assert "Привет!" in invitation["text"] and "Запись откроется" not in invitation["text"]

    # Участник без права interviews.manage получает 403.
    candidate_client = client_as(db, eligible)
    assert candidate_client.get("/api/staff/interviews/invitations").status_code == 403

    sent = boss.post("/api/staff/interviews/invite", json={})
    assert sent.status_code == 200
    assert sent.json()["ok"] is True and sent.json()["count"] == 2
    again = boss.post("/api/staff/interviews/invite", json={})
    assert again.json()["ok"] is True and again.json()["count"] == 0

    all_notifications = (
        db.execute(select(Notifications).where(Notifications.key == f"interview-invite:{season.id}")).scalars().all()
    )
    notifications = [item for item in all_notifications if item.title != "Старое"]
    assert {item.userId for item in notifications} == {eligible.id, unpublished.id}
    templates = {item.title for item in notifications}
    assert templates == {"Приглашение на собеседование в Школу Актива"}
    assert all(item.url == "/cabinet/interview" and item.category.value == "SELECTION" for item in notifications)
    assert all(item.body == invitation["text"] for item in notifications)

    audits = (
        db.execute(select(AuditLogs).where(AuditLogs.action == "interview.invites_send").order_by(AuditLogs.id))
        .scalars()
        .all()
    )
    assert len(audits) == 2
    stage = interview_stage(db, season)
    assert all(
        item.actorId == master.id and item.entityType == "stage" and item.entityId == stage.id for item in audits
    )
    metas = [item.meta for item in audits]
    assert {"requestedCount": 2, "state": "open"} in metas
    assert {"requestedCount": 0, "state": "open"} in metas


def test_invitations_null_without_stage_and_service_permission(db: Session) -> None:
    season = make_season(db, with_interview=False)
    master = make_role_user(db, "interviews.manage")
    candidate = make_user(db)
    boss = client_as(db, master)
    response = boss.get("/api/staff/interviews/invitations")
    assert response.status_code == 200 and response.json() == {"invitation": None}
    refused = boss.post("/api/staff/interviews/invite", json={})
    assert refused.json() == {"ok": False, "message": "Этап собеседования не создан."}
    assert send_interview_invitations(db, season.id, candidate.id, utcnow()) == {
        "ok": False,
        "message": "Нет права приглашать на собеседования.",
    }


def test_send_invitations_fixed_now_audit_and_delivery_options(db: Session) -> None:
    season = make_season(db, now=FIXED)
    master = make_role_user(db, "interviews.manage")
    user, _ = make_candidate(db, season, telegram="777")
    stage = interview_stage(db, season)
    result = send_interview_invitations(db, season.id, master.id, FIXED)
    assert result == {"ok": True, "count": 1, "message": "Создано приглашений: 1."}
    audit = db.execute(select(AuditLogs).where(AuditLogs.action == "interview.invites_send")).scalar_one()
    assert audit.meta == {"requestedCount": 1, "state": "open"}
    assert audit.entityType == "stage" and audit.entityId == stage.id and audit.actorId == master.id
    notification = db.execute(select(Notifications).where(Notifications.userId == user.id)).scalar_one()
    assert notification.key == f"interview-invite:{season.id}"
    assert notification.title == "Приглашение на собеседование в Школу Актива"
    assert notification.body == interview_invitation_text(stage.opensAt, "open")
    assert notification.url == "/cabinet/interview"
    delivery = notification.notification_deliveries[0]
    assert delivery.channel.value == "TELEGRAM"
    assert delivery.scheduledAt == FIXED + timedelta(minutes=1)
    assert send_interview_invitations(db, season.id, master.id, FIXED)["count"] == 0


def test_interview_reminder_and_invite_predicates(db: Session) -> None:
    season = make_season(db, now=FIXED)
    master = make_role_user(db, "applications.review")
    user, app = make_candidate(db, season, attended=True)
    slot = make_slot(db, season, starts_at=datetime(2026, 11, 3, 7, 0), interviewers=[master.id])

    assert interview_invite_is_current(db, f"interview-invite:{season.id}", user.id, FIXED)
    assert interview_invite_is_current(db, "other-key", user.id, FIXED)
    invite = db.execute(select(AssessmentInvites).where(AssessmentInvites.applicationId == app.id)).scalar_one()
    invite.attended = False
    db.flush()
    assert interview_invite_is_current(db, f"interview-invite:{season.id}", user.id, FIXED) is False
    invite.attended = True
    db.flush()
    assert interview_invite_is_current(db, f"interview-invite:{season.id}", user.id, FIXED)
    # Активная запись делает приглашение неактуальным, отменённая — нет.
    booking = make_booking(db, slot, app)
    assert interview_invite_is_current(db, f"interview-invite:{season.id}", user.id, FIXED) is False
    booking.cancelledAt = FIXED
    db.flush()
    assert interview_invite_is_current(db, f"interview-invite:{season.id}", user.id, FIXED)
    db.add(
        StageDecisions(
            id=new_cuid(),
            applicationId=app.id,
            stageKind="INTERVIEW",
            outcome="PASSED",
            decidedAt=FIXED,
            publishedAt=FIXED,
        )
    )
    db.flush()
    assert interview_invite_is_current(db, f"interview-invite:{season.id}", user.id, FIXED) is False

    key = f"booking:{booking.id}:24h"
    assert interview_reminder_is_current(db, "unknown", FIXED)
    assert interview_reminder_is_current(db, "booking:missing:24h", FIXED) is False
    assert interview_reminder_is_current(db, key, FIXED) is False  # запись отменена
    booking.cancelledAt = None
    db.flush()
    assert interview_reminder_is_current(db, key, FIXED) is True
    assert interview_reminder_is_current(db, f"booking:{booking.id}:1h", FIXED) is True
    assert interview_reminder_is_current(db, key, datetime(2026, 11, 3, 7, 0)) is False
    assert (
        interview_reminder_is_current(db, f"booking:{booking.id}:meeting-place", datetime(2026, 11, 3, 6, 54)) is False
    )
    assert (
        interview_reminder_is_current(db, f"booking:{booking.id}:meeting-place", datetime(2026, 11, 3, 6, 55)) is True
    )
    assert (
        interview_reminder_is_current(db, f"booking:{booking.id}:meeting-place", datetime(2026, 11, 3, 6, 56, 1))
        is True
    )
    assert (
        interview_reminder_is_current(db, f"booking:{booking.id}:meeting-place", datetime(2026, 11, 3, 7, 0)) is False
    )

    deadline_key = f"booking:{booking.id}:change-deadline"
    assert interview_reminder_is_current(db, deadline_key, datetime(2026, 11, 2, 12, 59, 59)) is False
    assert interview_reminder_is_current(db, deadline_key, datetime(2026, 11, 2, 13, 0)) is True
    assert interview_reminder_is_current(db, deadline_key, datetime(2026, 11, 2, 15, 0)) is False
    invite.attended = False
    db.flush()
    assert interview_reminder_is_current(db, deadline_key, datetime(2026, 11, 2, 14, 0)) is False
    invite.attended = True
    app.interviewReschedulesUsed = 1
    db.flush()
    assert interview_reminder_is_current(db, deadline_key, datetime(2026, 11, 2, 14, 0)) is False
    app.interviewReschedulesUsed = 0
    db.flush()
    assert interview_reminder_is_current(db, deadline_key, datetime(2026, 11, 2, 14, 0)) is True
    assert change_deadline(slot.startsAt) == datetime(2026, 11, 2, 15, 0)


def test_reserve_preview_schedule_validation_and_audit(db: Session) -> None:
    season = make_season(db, now=FIXED)
    master = make_role_user(db, "interviews.manage")
    group, reserve_session, normal_session = make_reserve_setup(db, season)
    normal_group = AssessmentGroups(
        id=new_cuid(),
        seasonId=season.id,
        sessionId=normal_session.id,
        title="Обычная",
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(normal_group)
    db.flush()
    petrov_user, petrov_app = make_candidate(db, season, first_name="Борис", last_name="Петров", faculty="МЭО")
    ivanov_user, ivanov_app = make_candidate(db, season, first_name="Алексей", last_name="Иванов")
    add_to_group(db, group, petrov_app)
    add_to_group(db, group, ivanov_app)
    # Исключаемые: обычный сбор, без явки, опубликованное решение, запись, роль, владелец, блокировка.
    normal_user, normal_app = make_candidate(db, season, first_name="Нормальный", last_name="Сбор")
    add_to_group(db, normal_group, normal_app)
    no_attendance_user, no_attendance_app = make_candidate(
        db, season, first_name="Без", last_name="Явки", attended=False
    )
    add_to_group(db, group, no_attendance_app)
    decided_user, decided_app = make_candidate(
        db, season, first_name="С", last_name="Решением", decision="REJECTED", published=True
    )
    add_to_group(db, group, decided_app)
    booked_user, booked_app = make_candidate(db, season, first_name="С", last_name="Записью")
    add_to_group(db, group, booked_app)
    booked_slot = make_slot(db, season, starts_at=FIXED + timedelta(days=3), interviewers=[master.id])
    make_booking(db, booked_slot, booked_app)
    role_user, role_app = make_candidate(db, season, first_name="С", last_name="Ролью", with_role=True)
    add_to_group(db, group, role_app)
    owner_user, owner_app = make_candidate(db, season, first_name="Владелец", last_name="Сайта", owner=True)
    add_to_group(db, group, owner_app)
    blocked_user, blocked_app = make_candidate(db, season, first_name="Блок", last_name="Блокирован", blocked=True)
    add_to_group(db, group, blocked_app)
    draft_user, draft_app = make_candidate(db, season, first_name="Черновик", last_name="Анкеты", status="DRAFT")
    add_to_group(db, group, draft_app)

    preview = interview_guide.preview_reserve_invitations(db, season.id)
    assert [(p["applicationId"], p["name"], p["faculty"]) for p in preview["people"]] == [
        (ivanov_app.id, "Иванов Алексей", "ЮФ"),
        (petrov_app.id, "Петров Борис", "МЭО"),
    ]
    assert preview["scheduled"] is None

    assert interview_guide.schedule_reserve_invitations(db, season.id, petrov_user.id, FIXED + timedelta(days=1)) == {
        "ok": False,
        "message": "Нет права приглашать на собеседования.",
    }
    for bad_time in (
        datetime(2026, 11, 2, 5, 0, 1),
        datetime(2026, 11, 2, 4, 59, 59),
        datetime(2026, 11, 1, 5, 0),
        datetime(2026, 11, 10, 5, 0),
    ):
        result = interview_guide.schedule_reserve_invitations(db, season.id, master.id, bad_time, FIXED)
        assert result == {"ok": False, "message": "Выберите будущую дату в 08:00 по Москве в пределах недели."}

    boss = client_as(db, master)
    for bad_value in ("2026-11-02T08:00:00", "2026-11-02 08:00:00+03:00", 123, "not-a-date"):
        bad_schema = boss.post("/api/staff/interviews/reserve-invitations", json={"sendAt": bad_value})
        assert bad_schema.status_code == 200
        assert bad_schema.json()["ok"] is False and bad_schema.json()["message"]

    list_response = boss.get("/api/staff/interviews/reserve-invitations")
    assert list_response.status_code == 200
    assert [p["name"] for p in list_response.json()["people"]] == ["Иванов Алексей", "Петров Борис"]

    assert BOOKING_LOCK == 918274
    send_at = datetime(2026, 11, 2, 5, 0)
    scheduled = interview_guide.schedule_reserve_invitations(db, season.id, master.id, send_at, FIXED)
    assert scheduled == {
        "ok": True,
        "count": 2,
        "message": "На 08:00 МСК запланировано приглашений: 2. Перед отправкой допуск и запись проверятся повторно.",
    }
    setting = db.get(Settings, f"interview-reserve-invites:{season.id}")
    assert setting is not None
    assert setting.data == {
        "seasonId": season.id,
        "actorId": master.id,
        "applicationIds": [ivanov_app.id, petrov_app.id],
        "sendAt": js_iso(send_at),
        "status": "PENDING",
    }
    audit = db.execute(select(AuditLogs).where(AuditLogs.action == "interview.reserve_invites_schedule")).scalar_one()
    assert audit.actorId == master.id and audit.entityType == "season" and audit.entityId == season.id
    assert audit.meta == {
        "count": 2,
        "sendAt": js_iso(send_at),
        "applicationIds": [ivanov_app.id, petrov_app.id],
    }
    scheduled_preview = interview_guide.preview_reserve_invitations(db, season.id)["scheduled"]
    assert scheduled_preview == {
        "sendAt": js_iso(send_at),
        "status": "PENDING",
        "count": 2,
        "sent": 0,
    }
    duplicate = interview_guide.schedule_reserve_invitations(db, season.id, master.id, send_at, FIXED)
    assert duplicate == {
        "ok": False,
        "message": "Рассылка резерву уже запланирована. Дождитесь её выполнения.",
    }
    # После DONE планирование снова разрешено.
    setting.data = {**setting.data, "status": "DONE", "sent": 2}
    db.flush()
    again = interview_guide.schedule_reserve_invitations(db, season.id, master.id, send_at, FIXED)
    assert again["ok"] is True
    msgs = [
        row.meta
        for row in db.execute(
            select(AuditLogs).where(AuditLogs.action == "interview.reserve_invites_schedule")
        ).scalars()
    ]
    assert len(msgs) == 2


def test_reserve_schedule_exactly_week_allowed(db: Session) -> None:
    now = datetime(2026, 11, 1, 5, 0)
    season = make_season(db, now=now)
    master = make_role_user(db, "interviews.manage")
    group, _reserve, _normal = make_reserve_setup(db, season)
    _user, app = make_candidate(db, season)
    add_to_group(db, group, app)
    exactly_week = now + timedelta(days=7)
    assert interview_guide.schedule_reserve_invitations(db, season.id, master.id, exactly_week, now)["ok"] is True


def test_materialize_reserve_invitations_lease_recheck_and_audit(db: Session) -> None:
    season = make_season(db, now=FIXED)
    master = make_role_user(db, "interviews.manage")
    group, _reserve, _normal = make_reserve_setup(db, season)
    user, app = make_candidate(db, season, telegram="555")
    add_to_group(db, group, app)
    send_at = datetime(2026, 11, 2, 5, 0)
    assert interview_guide.schedule_reserve_invitations(db, season.id, master.id, send_at, FIXED)["ok"] is True
    setting_id = f"interview-reserve-invites:{season.id}"

    assert interview_guide.materialize_reserve_invitations(db, send_at - timedelta(seconds=1)) == 0
    stage = interview_stage(db, season)
    db.execute(update(Stages).where(Stages.id == stage.id).values(mode="CLOSED"))
    db.flush()
    assert interview_guide.materialize_reserve_invitations(db, send_at) == 0
    db.execute(update(Stages).where(Stages.id == stage.id).values(mode="AUTO"))
    db.flush()

    # Чужой lease ещё не истёк — job не забираем.
    setting = db.get(Settings, setting_id)
    assert setting is not None
    running = {**job_data(setting), "status": "RUNNING", "leaseUntil": js_iso(send_at + timedelta(seconds=120))}
    setting.data = running
    db.flush()
    assert interview_guide.materialize_reserve_invitations(db, send_at) == 0
    assert db.execute(select(Notifications)).first() is None

    # Истёкший lease (и даже RUNNING без lease) подхватывается заново.
    lease_expired = {**running, "leaseUntil": js_iso(send_at - timedelta(seconds=1))}
    setting.data = lease_expired
    db.flush()
    assert interview_guide.materialize_reserve_invitations(db, send_at) == 1
    db.refresh(setting)
    final_job = job_data(setting)
    assert final_job["status"] == "DONE"
    assert final_job["sent"] == 1
    assert final_job["leaseUntil"] is None
    notification = db.execute(select(Notifications).where(Notifications.userId == user.id)).scalar_one()
    assert notification.key == f"interview-invite:{season.id}"
    assert notification.category.value == "SELECTION"
    assert notification.title == "Приглашение на собеседование в Школе Актива"
    assert notification.url == "/cabinet/interview"
    assert notification.body == (
        "Привет!\n\nТы прошёл центр оценки — приглашаем на последний этап отбора, собеседование. "
        "Выбери в личном кабинете удобный корпус, день и время на этой неделе, с 3 по 8 ноября. "
        "Ограничений по факультетам нет.\n\nЗапись на каждый день закрывается в 20:00 по Москве накануне. "
        "Перезаписаться можно только 1 раз и не позднее 18:00 по Москве накануне собеседования.\n\n"
        "Точное место встречи и подробности тебе напишут в личные сообщения за 5 минут до начала.\n\n"
        "Ждём твою запись!"
    )
    delivery = notification.notification_deliveries[0]
    assert delivery.channel.value == "TELEGRAM" and delivery.scheduledAt == send_at
    audit = db.execute(select(AuditLogs).where(AuditLogs.action == "interview.reserve_invites_send")).scalar_one()
    assert audit.actorId == master.id and audit.entityType == "season" and audit.entityId == season.id
    assert audit.meta == {"sent": 1, "remaining": 0, "scheduledAt": js_iso(send_at)}
    assert interview_guide.materialize_reserve_invitations(db, send_at) == 0
    assert len(db.execute(select(Notifications)).scalars().all()) == 1


def test_reserve_materializer_skips_booked_and_rechecks_after_failed_notify(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    season = make_season(db, now=FIXED)
    master = make_role_user(db, "interviews.manage")
    group, _reserve, _normal = make_reserve_setup(db, season)
    first_user, first_app = make_candidate(db, season, first_name="Первый", last_name="Кандидат")
    second_user, second_app = make_candidate(db, season, first_name="Второй", last_name="Кандидат")
    add_to_group(db, group, first_app)
    add_to_group(db, group, second_app)
    send_at = datetime(2026, 11, 2, 5, 0)

    # Записался между планированием и отправкой — приглашение не уходит.
    assert interview_guide.schedule_reserve_invitations(db, season.id, master.id, send_at, FIXED)["ok"] is True
    slot = make_slot(db, season, starts_at=FIXED + timedelta(days=3), interviewers=[master.id])
    make_booking(db, slot, first_app)
    captured: dict[str, Any] = {}

    def failing_notify(session: Session, inputs: list[Any], options: Any = None) -> int:
        setting = session.get(Settings, f"interview-reserve-invites:{season.id}")
        data = job_data(setting)
        captured["status"] = data["status"]
        captured["leaseUntil"] = data["leaseUntil"]
        captured["options"] = options
        captured["keys"] = [item.key for item in inputs]
        return 0

    monkeypatch.setattr(interview_guide, "notify", failing_notify)
    assert interview_guide.materialize_reserve_invitations(db, send_at) == 0
    setting = db.get(Settings, f"interview-reserve-invites:{season.id}")
    assert captured["status"] == "RUNNING"
    assert captured["leaseUntil"] == js_iso(send_at + timedelta(seconds=120))
    assert captured["options"].deliver_at == send_at and captured["options"].urgent is True
    assert captured["keys"] == [f"interview-invite:{season.id}"]
    pending_job = job_data(setting)
    assert pending_job["status"] == "PENDING"
    assert pending_job["leaseUntil"] is None and pending_job["sent"] == 0
    audit = db.execute(select(AuditLogs).where(AuditLogs.action == "interview.reserve_invites_send")).scalar_one()
    assert audit.meta == {"sent": 0, "remaining": 1, "scheduledAt": js_iso(send_at)}
    assert db.execute(select(Notifications)).first() is None

    # Возвращаем настоящий notify: на следующем проходе приглашение уходит.
    monkeypatch.undo()
    assert interview_guide.materialize_reserve_invitations(db, send_at) == 1
    db.refresh(setting)
    after_job = job_data(setting)
    assert after_job["status"] == "DONE" and after_job["sent"] == 1
    notifications = db.execute(select(Notifications)).scalars().all()
    assert len(notifications) == 1 and notifications[0].userId == second_user.id
    assert first_user.id != second_user.id


def test_due_reminders_and_interview_reminders_windows(db: Session) -> None:
    starts = datetime(2026, 11, 3, 7, 0)
    assert due_reminders(
        [
            {"id": "a", "startsAt": starts + timedelta(hours=23)},
            {"id": "b", "startsAt": starts + timedelta(minutes=40)},
            {"id": "c", "startsAt": starts + timedelta(days=2)},
            {"id": "d", "startsAt": starts - timedelta(minutes=1)},
        ],
        starts,
    ) == [
        {"bookingId": "a", "kind": "24h"},
        {"bookingId": "b", "kind": "24h"},
        {"bookingId": "b", "kind": "1h"},
    ]

    season = make_season(db, now=FIXED)
    master = make_role_user(db, "applications.review")
    candidate, app = make_candidate(db, season, telegram="123")
    slot = make_slot(db, season, starts_at=starts, interviewers=[master.id])
    booking = make_booking(db, slot, app)

    assert materialize_interview_reminders(db, starts - timedelta(hours=25)) == 0
    assert materialize_interview_reminders(db, starts - timedelta(hours=23)) == 1
    daily = db.execute(select(Notifications).where(Notifications.key == f"booking:{booking.id}:24h")).scalar_one()
    assert daily.title == "Напоминание о собеседовании"
    assert daily.body == "3 ноября, в 10:00, Корпус 1, аудитория 101."
    assert daily.url == "/cabinet/interview"
    assert daily.notification_deliveries[0].scheduledAt == starts - timedelta(hours=23) + timedelta(minutes=1)
    assert materialize_interview_reminders(db, starts - timedelta(hours=23)) == 0

    assert materialize_interview_reminders(db, starts - timedelta(minutes=50)) == 2
    candidate_hour = db.execute(
        select(Notifications).where(
            Notifications.key == f"booking:{booking.id}:1h", Notifications.userId == candidate.id
        )
    ).scalar_one()
    assert candidate_hour.category.value == "SELECTION"
    assert candidate_hour.body == "В 10:00, Корпус 1, аудитория 101. Ждём вас!"
    master_hour = db.execute(
        select(Notifications).where(Notifications.key == f"booking:{booking.id}:1h", Notifications.userId == master.id)
    ).scalar_one()
    assert master_hour.category.value == "SYSTEM"
    assert master_hour.body == "В 10:00, Корпус 1, аудитория 101"
    assert master_hour.url == f"/staff/applications/{app.id}?stage=INTERVIEW"
    assert materialize_interview_reminders(db, starts - timedelta(minutes=40)) == 0

    assert materialize_interview_reminders(db, starts - timedelta(minutes=6)) == 0
    assert materialize_interview_reminders(db, starts - timedelta(minutes=5)) == 1
    meeting = db.execute(
        select(Notifications).where(Notifications.key == f"booking:{booking.id}:meeting-place")
    ).scalar_one()
    assert meeting.userId == master.id and meeting.category.value == "SYSTEM"
    assert meeting.title == "Собеседование через 5 минут — напишите участнику"
    assert meeting.body == (
        "В 10:00, Корпус 1, аудитория 101. Отправьте участнику точное место и подробности встречи в личные сообщения."
    )
    assert materialize_interview_reminders(db, starts - timedelta(minutes=5)) == 0
    assert db.execute(select(Notifications).where(Notifications.userId == candidate.id)).scalars().all() is not None


def test_interview_reminders_deadline_attendance_and_quiet_hours(db: Session) -> None:
    season = make_season(db, now=FIXED)
    master = make_role_user(db, "applications.review")
    starts = datetime(2026, 11, 3, 7, 0)
    candidate, app = make_candidate(db, season, telegram="123")
    no_attendance_user, no_attendance_app = make_candidate(db, season, attended=False)
    used_user, used_app = make_candidate(db, season)
    used_app.interviewReschedulesUsed = 1
    slot1 = make_slot(db, season, starts_at=starts, interviewers=[master.id])
    slot2 = make_slot(db, season, starts_at=starts + timedelta(hours=1), interviewers=[master.id])
    slot3 = make_slot(db, season, starts_at=starts + timedelta(hours=2), interviewers=[master.id])
    booking1 = make_booking(db, slot1, app)
    booking2 = make_booking(db, slot2, no_attendance_app)
    booking3 = make_booking(db, slot3, used_app)
    # У третьей записи свой дедлайн из-за другого дня? Нет, тот же день; окно то же.
    assert materialize_interview_reminders(db, datetime(2026, 11, 2, 12, 59, 59)) >= 0
    assert (
        db.execute(select(Notifications).where(Notifications.key == f"booking:{booking1.id}:change-deadline")).first()
        is None
    )
    materialize_interview_reminders(db, datetime(2026, 11, 2, 13, 0))
    deadline = db.execute(
        select(Notifications).where(Notifications.key == f"booking:{booking1.id}:change-deadline")
    ).scalar_one()
    assert deadline.title == "Перезапись на собеседование — до 18:00 сегодня"
    assert deadline.body == (
        "Если хотите выбрать другое время, сделайте это в кабинете до 18:00 по Москве. "
        "Самостоятельная перезапись доступна один раз. После 18:00 перенос возможен только через организаторов."
    )
    assert (
        db.execute(select(Notifications).where(Notifications.key == f"booking:{booking2.id}:change-deadline")).first()
        is None
    )
    assert (
        db.execute(select(Notifications).where(Notifications.key == f"booking:{booking3.id}:change-deadline")).first()
        is None
    )
    assert materialize_interview_reminders(db, datetime(2026, 11, 2, 14, 0)) == 0
    assert materialize_interview_reminders(db, datetime(2026, 11, 2, 15, 0)) == 0
    # В 18:00 окно закрыто: новая запись дедлайна уже не получает.
    late_user, late_app = make_candidate(db, season)
    late_slot = make_slot(db, season, starts_at=starts + timedelta(hours=1), interviewers=[master.id])
    late_booking = make_booking(db, late_slot, late_app)
    materialize_interview_reminders(db, datetime(2026, 11, 2, 15, 0))
    assert (
        db.execute(
            select(Notifications).where(Notifications.key == f"booking:{late_booking.id}:change-deadline")
        ).first()
        is None
    )

    # Отменённая запись не получает напоминаний.
    cancel_user, cancel_app = make_candidate(db, season)
    cancel_slot = make_slot(db, season, starts_at=datetime(2026, 11, 4, 7, 0), interviewers=[master.id])
    cancel_booking = make_booking(db, cancel_slot, cancel_app, cancelled=True)
    materialize_interview_reminders(db, datetime(2026, 11, 3, 8, 0))
    assert (
        db.execute(select(Notifications).where(Notifications.key == f"booking:{cancel_booking.id}:24h")).first() is None
    )
    assert (
        db.execute(select(Notifications).where(Notifications.key == f"booking:{cancel_booking.id}:1h")).first() is None
    )

    # Дневное напоминание за сутки не срочное: в 23:30 МСК уходит к 08:00 МСК.
    quiet_user, quiet_app = make_candidate(db, season, telegram="999")
    quiet_slot = make_slot(db, season, starts_at=datetime(2026, 11, 3, 19, 0), interviewers=[master.id])
    quiet_booking = make_booking(db, quiet_slot, quiet_app)
    materialize_interview_reminders(db, datetime(2026, 11, 2, 20, 30))
    quiet_notification = db.execute(
        select(Notifications).where(Notifications.key == f"booking:{quiet_booking.id}:24h")
    ).scalar_one()
    assert quiet_notification.notification_deliveries[0].scheduledAt == datetime(2026, 11, 3, 5, 0)


def test_reserve_published_decision_excluded_in_materializer(db: Session) -> None:
    season = make_season(db, now=FIXED)
    master = make_role_user(db, "interviews.manage")
    group, _reserve, _normal = make_reserve_setup(db, season)
    user, app = make_candidate(db, season)
    add_to_group(db, group, app)
    send_at = datetime(2026, 11, 2, 5, 0)
    assert interview_guide.schedule_reserve_invitations(db, season.id, master.id, send_at, FIXED)["ok"] is True
    db.add(
        StageDecisions(
            id=new_cuid(),
            applicationId=app.id,
            stageKind="INTERVIEW",
            outcome="PASSED",
            decidedAt=FIXED,
            publishedAt=FIXED,
        )
    )
    db.flush()
    assert interview_guide.materialize_reserve_invitations(db, send_at) == 0
    setting = db.get(Settings, f"interview-reserve-invites:{season.id}")
    done_job = job_data(setting)
    assert done_job["status"] == "DONE" and done_job["sent"] == 0
    assert db.execute(select(Notifications).where(Notifications.userId == user.id)).first() is None


def test_preview_invitations_returns_none_without_stage(db: Session) -> None:
    season = make_season(db, with_interview=False)
    assert preview_invitations(db, season.id, FIXED) is None


def test_reserve_and_materialize_take_advisory_lock_918274(db: Session) -> None:
    season = make_season(db, now=FIXED)
    master = make_role_user(db, "interviews.manage")
    group, _reserve, _normal = make_reserve_setup(db, season)
    _user, app = make_candidate(db, season, telegram="555")
    add_to_group(db, group, app)
    statements: list[str] = []

    def listener(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: Any) -> None:
        statements.append(statement)

    connection = db.connection()
    event.listen(connection, "before_cursor_execute", listener)
    try:
        send_at = datetime(2026, 11, 2, 5, 0)
        assert interview_guide.schedule_reserve_invitations(db, season.id, master.id, send_at, FIXED)["ok"]
        assert any("pg_advisory_xact_lock(918274)" in sql for sql in statements)
        statements.clear()
        assert interview_guide.materialize_reserve_invitations(db, send_at) == 1
        assert any("pg_advisory_xact_lock(918274)" in sql for sql in statements)
    finally:
        event.remove(connection, "before_cursor_execute", listener)
