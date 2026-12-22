from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.assessment.rules import place_of
from app.domain.auth.telegram_init_data import TelegramWebAppUser
from app.domain.demo.scenario import reset_demo
from app.domain.messages import receive_from_telegram
from app.domain.seed import run_seed
from app.main import create_app
from app.models import (
    Applications,
    Assessmentanswer,
    AssessmentGroups,
    AssessmentInvites,
    AssessmentMembers,
    AuditLogs,
    FormQuestions,
    FormSections,
    Notifications,
    Reviews,
    Roles,
    Stages,
    UserRoles,
    Users,
    t_assessment_experts,
)
from app.tests.test_assessment import add_slot, client_as, invite, make_candidate, make_season, make_user


def client_for(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def make_role(db: Session, actor: Users, name: str, permissions: list[str]) -> Roles:
    role = Roles(
        id=new_cuid(),
        name=name,
        slug=f"role-{new_cuid()[-8:]}",
        permissions=permissions,
        isSystem=False,
        priority=1,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(role)
    db.flush()
    if actor is not None:
        db.add(UserRoles(id=new_cuid(), userId=actor.id, roleId=role.id, assignedAt=utcnow()))
        db.flush()
    return role


def test_accept_application_by_staff_end_to_end(db: Session) -> None:
    season, _ = make_season(db)
    now = utcnow()
    app_stage = Stages(
        id=new_cuid(),
        seasonId=season.id,
        kind="APPLICATION",
        title="Анкета",
        order=1,
        mode="CLOSED",
        opensAt=now - timedelta(days=5),
        closesAt=now - timedelta(days=1),
        createdAt=now,
        updatedAt=now,
    )
    db.add(app_stage)
    db.add(
        FormSections(
            id=new_cuid(),
            seasonId=season.id,
            stageKind="APPLICATION",
            order=1,
            title="О себе",
            homework=False,
            createdAt=now,
            updatedAt=now,
        )
    )
    db.add(
        FormSections(
            id=new_cuid(),
            seasonId=season.id,
            stageKind="APPLICATION",
            order=2,
            title="ДЗ",
            homework=True,
            createdAt=now,
            updatedAt=now,
        )
    )
    db.add(
        FormQuestions(
            id=new_cuid(),
            seasonId=season.id,
            stageKind="APPLICATION",
            order=1,
            section="О себе",
            type="LONG_TEXT",
            label="О себе",
            required=False,
            options=[],
            createdAt=now,
            updatedAt=now,
        )
    )
    hw_q = FormQuestions(
        id=new_cuid(),
        seasonId=season.id,
        stageKind="APPLICATION",
        order=2,
        section="ДЗ",
        type="URL",
        label="Ссылка на ДЗ",
        required=False,
        options=[],
        createdAt=now,
        updatedAt=now,
    )
    db.add(hw_q)
    owner = make_user(db, isOwner=True)
    make_role(db, make_user(db, isOwner=False, faculty="ЮФ"), "Мастер", ["applications.review"])
    candidate = make_user(db, isOwner=False, faculty="ЮФ", phone="+7 (999) 111-22-33", course="1")
    application = Applications(
        id=new_cuid(),
        seasonId=season.id,
        userId=candidate.id,
        status="DRAFT",
        firstName=candidate.firstName,
        lastName=candidate.lastName,
        updatedAt=now,
    )
    db.add(application)
    db.flush()
    slot = add_slot(db, season, title="ЮФ", capacity=5)
    slot.invited = place_of(
        {"building": slot.building, "room": slot.room, "startsAt": slot.startsAt, "note": slot.note}
    )
    slot.invitedAt = now
    db.flush()
    client = client_as(db, owner)
    response = client.post(
        "/api/admin/people/accept-application",
        json={"userId": candidate.id, "sessionId": slot.id},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True and body["invited"] is True and body["homeworkPresent"] is False
    db.expire_all()
    saved = db.get(Applications, application.id)
    assert saved is not None and str(getattr(saved.status, "value", saved.status)) == "SUBMITTED"
    assert (
        db.execute(
            select(func.count()).select_from(AssessmentInvites).where(AssessmentInvites.applicationId == application.id)
        ).scalar_one()
        == 1
    )
    assert (
        db.execute(
            select(func.count())
            .select_from(Reviews)
            .where(Reviews.applicationId == application.id, Reviews.stageKind == "APPLICATION")
        ).scalar_one()
        == 1
    )
    assert (
        db.execute(
            select(func.count()).select_from(Notifications).where(Notifications.userId == candidate.id)
        ).scalar_one()
        == 1
    )
    assert (
        db.execute(
            select(func.count())
            .select_from(AuditLogs)
            .where(AuditLogs.action == "application.accept_by_staff", AuditLogs.entityId == application.id)
        ).scalar_one()
        == 1
    )
    # Повтор не создаёт дублей
    again = client.post("/api/admin/people/accept-application", json={"userId": candidate.id, "sessionId": slot.id})
    assert again.json()["ok"] is False


def test_assessment_move_message_and_sheet(db: Session) -> None:
    season, _ = make_season(db)
    owner = make_user(db, isOwner=True)
    candidate, application = make_candidate(db, season)
    first = add_slot(db, season, title="Первый", capacity=1)
    second = add_slot(db, season, title="Второй", capacity=1, days=3)
    row = invite(db, first, application, candidate)
    row.answer = Assessmentanswer.GOING
    db.flush()
    group = AssessmentGroups(
        id=new_cuid(),
        seasonId=season.id,
        sessionId=first.id,
        title="Подгруппа",
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(group)
    db.flush()
    db.add(AssessmentMembers(id=new_cuid(), groupId=group.id, applicationId=application.id, addedAt=utcnow()))
    db.execute(t_assessment_experts.insert().values(groupId=group.id, userId=owner.id))
    db.flush()
    client = client_as(db, owner)
    moved = client.post(
        "/api/staff/assessment/move", json={"applicationId": application.id, "to": second.id, "notify": True}
    )
    assert (
        moved.json()["ok"] is True
        and "перенес" in moved.json()["message"].lower()
        or "Второй" in moved.json()["message"]
    )
    db.expire_all()
    updated_invite = db.execute(
        select(AssessmentInvites).where(AssessmentInvites.applicationId == application.id)
    ).scalar_one()
    assert (
        updated_invite.sessionId == second.id
        and str(getattr(updated_invite.answer, "value", updated_invite.answer)) == "GOING"
    )
    assert (
        db.execute(
            select(func.count()).select_from(AssessmentMembers).where(AssessmentMembers.applicationId == application.id)
        ).scalar_one()
        == 0
    )
    sent = client.post("/api/staff/assessment/message", json={"sessionId": second.id, "text": "Вход со двора"})
    assert sent.json()["ok"] is True and "1" in sent.json()["message"]
    notes = (
        db.execute(
            select(Notifications).where(
                Notifications.userId == candidate.id, Notifications.title == "Центр оценки: сообщение от организаторов"
            )
        )
        .scalars()
        .all()
    )
    assert len(notes) == 1 and notes[0].body == "Вход со двора"

    # Экран подгруппы по старому пути доступен эксперту
    sheet = client.get(f"/api/staff/assessment/{group.id}")
    assert sheet.status_code == 200 and sheet.json()["sheet"]["id"] == group.id and sheet.json()["isExpert"] is True


def test_invite_organizer_delete_and_staff_me_nav(db: Session) -> None:
    season, _ = make_season(db)
    owner = make_user(db, isOwner=True)
    lead_role = make_role(db, owner, "Главный", ["users.manage", "applications.review", "dashboards.view"])
    master = make_user(db, isOwner=False, firstName="Мастер", lastName="Один")
    make_role(db, master, "Мастер", ["applications.review"])
    client = client_as(db, owner)
    invited = client.post(
        "/api/staff/invites",
        json={"email": "new@example.com", "firstName": "Новый", "lastName": "Человек", "roleId": lead_role.id},
    )
    body = invited.json()
    assert body["ok"] is True and body["link"].startswith("http") and "/invite/" in body["link"]
    new_user = db.execute(select(Users).where(Users.email == "new@example.com")).scalar_one()
    assert (
        db.execute(
            select(func.count())
            .select_from(UserRoles)
            .where(UserRoles.userId == new_user.id, UserRoles.roleId == lead_role.id)
        ).scalar_one()
        == 1
    )
    assert (
        db.execute(
            select(func.count())
            .select_from(AuditLogs)
            .where(AuditLogs.action == "invite.create", AuditLogs.entityId == new_user.id)
        ).scalar_one()
        == 1
    )
    team = client.get("/api/staff/team")
    assert team.status_code == 200 and any(p["id"] == new_user.id for p in team.json()["people"])
    colleagues = client.get("/api/staff/colleagues")
    assert colleagues.status_code == 200 and any(p["id"] == master.id for p in colleagues.json()["colleagues"])
    nav = client.get("/api/staff/nav")
    assert nav.status_code == 200 and nav.json()["can"]["team"] is True and "stages" in nav.json()
    me = client.get("/api/staff/me")
    assert me.status_code == 200 and me.json()["email"] == owner.email and "work" in me.json()

    check = client.get(f"/api/admin/people/delete-check?userId={master.id}")
    assert check.status_code == 200 and check.json()["name"] == "Мастер Один"
    deleted = client.post("/api/admin/people/delete", json={"userId": master.id, "successorId": None})
    assert deleted.json()["ok"] is True and "удалён" in deleted.json()["message"]
    assert db.get(Users, master.id) is None


def test_messages_and_push_api(db: Session) -> None:
    season, _ = make_season(db)
    owner = make_user(db, isOwner=True)
    make_role(db, owner, "Главный", ["messages.reply"])
    candidate, application = make_candidate(db, season)
    candidate_client = client_as(db, candidate)
    owner_client = client_as(db, owner)
    sent = candidate_client.post("/api/cabinet/messages/send", json={"text": "Здравствуйте!"})
    assert sent.json() == {"ok": True}
    listed = owner_client.get("/api/staff/messages")
    assert listed.status_code == 200
    data = listed.json()
    assert data["unread"] == 1 and data["rows"][0]["name"] == "Смирнова Анна"
    thread_id = data["rows"][0]["id"]
    opened = owner_client.get(f"/api/staff/messages/{thread_id}")
    assert opened.status_code == 200 and opened.json()["name"] == "Смирнова Анна"
    assert owner_client.get("/api/staff/messages").json()["unread"] == 0
    reply = owner_client.post("/api/staff/messages/send", json={"threadId": thread_id, "text": "Добрый день!"})
    assert reply.json() == {"ok": True}
    note = (
        db.execute(
            select(Notifications).where(
                Notifications.userId == candidate.id, Notifications.title == "Сообщение от Школы Актива"
            )
        )
        .scalars()
        .all()
    )
    assert len(note) == 1 and note[0].body == "Добрый день!"
    opened_thread = owner_client.post("/api/staff/messages/open", json={"applicationId": application.id})
    assert opened_thread.json() == {"ok": True, "threadId": thread_id}
    bad_open = owner_client.post("/api/staff/messages/open", json={"applicationId": "nope"})
    assert bad_open.json()["ok"] is False

    sub = owner_client.post(
        "/api/push/subscribe",
        json={"endpoint": "https://push.example/abc", "keys": {"p256dh": "key1", "auth": "auth1"}},
        headers={"user-agent": "x" * 500},
    )
    assert sub.json() == {"ok": True, "message": "Уведомления на этом устройстве включены."}
    unsub = owner_client.post("/api/push/unsubscribe", json={"endpoint": "https://push.example/abc"})
    assert unsub.json() == {"ok": True, "message": "Уведомления на этом устройстве выключены."}


def test_bot_inbox_ack_and_public_api(db: Session) -> None:
    season, _ = make_season(db)
    tg = TelegramWebAppUser(id="555123", first_name="Даниил", last_name=None, username="dan_kov")
    now = utcnow()
    first = receive_from_telegram(db, tg, "Здравствуйте", now=now)
    assert first["ok"] is True and first["reply"] is not None
    second = receive_from_telegram(db, tg, "И ещё вопрос", now=now + timedelta(minutes=5))
    assert second == {"ok": True, "reply": None}
    from app.models import Messages

    rows = db.execute(select(Messages).order_by(Messages.createdAt)).scalars().all()
    assert [getattr(row.author, "value", row.author) for row in rows] == ["CANDIDATE", "BOT", "CANDIDATE"]
    assert all(getattr(row.via, "value", row.via) == "TELEGRAM" for row in rows)

    client = client_for(db)
    assert client.get("/api/season").status_code == 200
    assert client.get("/api/site").status_code == 200
    assert client.get("/api/demo/accounts").status_code in (200, 404)


def test_demo_routes_disabled_and_reset(db: Session, monkeypatch: Any) -> None:
    import app.api.demo as demo_api

    client = client_for(db)
    assert client.get("/api/demo/accounts").status_code == 404
    run_seed(db, owner_email="owner@example.com")
    db.commit()
    monkeypatch.setattr(
        demo_api,
        "get_settings",
        lambda: type("S", (), {"demo_mode": True, "secure_cookies": False})(),
    )
    created = reset_demo(db)
    assert created == {"staff": 4, "candidates": 11}
    accounts = client.get("/api/demo/accounts")
    assert accounts.status_code == 200 and len(accounts.json()["accounts"]) == 15
    user_id = accounts.json()["accounts"][0]["id"]
    login = client.post("/api/demo/login", json={"userId": user_id})
    assert login.json() == {"ok": True} and COOKIE in login.cookies
    reset = client.post("/api/demo/reset", json={})
    assert reset.json()["ok"] is True and "организаторов 4" in reset.json()["message"]
