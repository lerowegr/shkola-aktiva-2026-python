from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.applications.review import allowed_scores, review_summary
from app.domain.applications.review_store import (
    load_review_history,
    release_review,
    save_score,
    save_text,
    take_review,
    transfer_review,
)
from app.domain.assessment.groups import (
    delete_group,
    load_notes,
    non_attendance,
    place_member,
    save_group,
    save_group_note,
    save_task,
    save_task_note,
    set_attended,
    set_experts,
)
from app.domain.decisions.decisions import (
    FINAL_STAGE,
    candidate_decision,
    promote_reserve,
    publish_decisions,
    rank_for_stage,
    set_decision,
)
from app.main import create_app
from app.models import (
    Applications,
    AssessmentGroups,
    AssessmentInvites,
    AssessmentSessions,
    Criteria,
    Markers,
    Notifications,
    Roles,
    Seasons,
    Stages,
    Users,
    Userstatus,
)

PASSWORD = "Надёжный-пароль-2026"


def make_season(db: Session) -> Seasons:
    db.execute(update(Seasons).values(isCurrent=False))
    season = Seasons(id=new_cuid(), slug=f"s-{new_cuid()[-8:]}", title="Сезон", year=2026, isCurrent=True)
    db.add(season)
    db.flush()
    now = utcnow()
    for kind, order in (("APPLICATION", 1), ("HOMEWORK", 2), ("ASSESSMENT", 3), ("INTERVIEW", 4), ("RESULTS", 5)):
        db.add(
            Stages(
                id=new_cuid(),
                seasonId=season.id,
                kind=kind,
                title=kind,
                order=order,
                mode="AUTO",
                opensAt=now - timedelta(days=1),
                closesAt=now + timedelta(days=10),
                createdAt=now,
                updatedAt=now,
            )
        )
    db.flush()
    return season


def make_master(db: Session, name: str = "Мастер") -> Users:
    suffix = new_cuid()[-8:]
    role = Roles(
        id=new_cuid(),
        name=f"Мастер {suffix}",
        slug=f"m-{suffix}",
        permissions=["applications.review"],
        isSystem=False,
        priority=10,
    )
    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName=name,
        lastName="Тестов",
        status=Userstatus.ACTIVE,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    db.add_all([role, user])
    db.flush()
    from app.models import UserRoles

    db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id))
    db.flush()
    return user


def make_application(db: Session, season: Seasons, name: str = "Анна") -> tuple[Applications, Users]:
    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName=name,
        lastName="Смирнова",
        faculty="ЮФ",
        status=Userstatus.ACTIVE,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    app = Applications(
        id=new_cuid(),
        seasonId=season.id,
        userId=user.id,
        status="SUBMITTED",
        lastName="Смирнова",
        firstName=name,
        submittedAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add_all([user, app])
    db.flush()
    return app, user


def client_as(db: Session, user: Users) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    token = start_session(db, user.id, Response(), secure=False)
    client = TestClient(app)
    client.cookies.set(COOKIE, token)
    return client


def test_review_rules_and_history(db: Session) -> None:
    criteria = [{"id": "a", "maxScore": 3}, {"id": "b", "maxScore": 2}]
    assert review_summary(criteria, []) == {"total": None, "max": 5, "status": "new"}
    assert review_summary(criteria, [{"criterionId": "a", "score": 2}])["status"] == "progress"
    assert review_summary(criteria, [{"criterionId": "a", "score": 2}, {"criterionId": "b", "score": 2}]) == {
        "total": 4,
        "max": 5,
        "status": "done",
    }
    assert allowed_scores(
        {"maxScore": 4, "levels": [{"score": 0, "text": "нет"}, {"score": 2, "text": "да"}, {"score": 4, "text": ""}]}
    ) == [0, 2]
    assert allowed_scores({"maxScore": 2, "levels": []}) == [0, 1, 2]


def review_fixture(db: Session) -> tuple[Any, ...]:
    season = make_season(db)
    master = make_master(db)
    application, candidate = make_application(db, season)
    criterion = Criteria(
        id=new_cuid(),
        seasonId=season.id,
        stageKind="APPLICATION",
        order=1,
        title="Мотивация",
        maxScore=4,
        levels=[{"score": 0, "text": "нет"}, {"score": 2, "text": "средне"}, {"score": 4, "text": "сильно"}],
    )
    marker = Markers(
        id=new_cuid(), seasonId=season.id, stageKind="APPLICATION", order=1, title="Сильные стороны", example="пример"
    )
    db.add_all([criterion, marker])
    db.flush()
    return season, master, application, candidate, criterion, marker


def test_review_flow(db: Session) -> None:
    season, master, application, candidate, criterion, marker = review_fixture(db)
    taken = take_review(db, application_id=application.id, stage_kind="APPLICATION", actor_id=master.id)
    assert taken["ok"]
    review_id = taken["reviewId"]
    assert (
        take_review(db, application_id=application.id, stage_kind="APPLICATION", actor_id=master.id)["reviewId"]
        == review_id
    )

    invalid = save_score(db, review_id=review_id, actor_id=master.id, criterion_id=criterion.id, score=1)
    assert invalid["ok"] is False and "0, 2, 4" in invalid["message"]
    saved = save_score(db, review_id=review_id, actor_id=master.id, criterion_id=criterion.id, score=4)
    assert saved["ok"]

    other = make_master(db, "Другой")
    foreign = save_score(db, review_id=review_id, actor_id=other.id, criterion_id=criterion.id, score=2)
    assert foreign["ok"] is False

    assert save_text(db, review_id=review_id, actor_id=master.id, field="comment", value="Хорошо")["ok"]
    assert save_text(db, review_id=review_id, actor_id=master.id, field="score:" + criterion.id, value="Почему 4")["ok"]
    assert save_text(db, review_id=review_id, actor_id=master.id, field=marker.id, value="Лидер")["ok"]
    too_long = save_text(db, review_id=review_id, actor_id=master.id, field="comment", value="x" * 2001)
    assert too_long["ok"] is False

    history = load_review_history(db, application.id, season.id, load_user_for(db, master))
    assert isinstance(history, dict) and history["stages"][0]["reviews"][0]["total"] == 4
    assert history["stages"][0]["reviews"][0]["percent"] == 100

    # Передача другому мастеру и возврат с сохранением.
    transferred = transfer_review(db, review_id=review_id, actor_id=master.id, to_user_id=other.id)
    assert transferred["ok"]
    assert not save_score(db, review_id=review_id, actor_id=master.id, criterion_id=criterion.id, score=2)["ok"]
    released = release_review(db, review_id=review_id, actor_id=other.id, keep=True)
    assert released["ok"]
    assert not save_score(db, review_id=review_id, actor_id=other.id, criterion_id=criterion.id, score=2)["ok"]
    assert load_review_history(db, application.id, season.id, load_user_for(db, other)) is False


def load_user_for(db: Session, user: Users) -> Any:
    from app.domain.users.actor import load_user

    return load_user(db, user.id)


def test_review_api_and_decisions_api(db: Session) -> None:
    season, master, application, candidate, criterion, marker = review_fixture(db)
    client = client_as(db, master)
    taken = client.post("/api/staff/reviews/take", json={"applicationId": application.id})
    assert taken.json()["ok"]
    review_id = taken.json()["reviewId"]
    scored = client.post(
        "/api/staff/reviews/score", json={"reviewId": review_id, "criterionId": criterion.id, "score": 4}
    )
    assert scored.json()["ok"] and scored.json()["updatedAt"].endswith("Z")
    listing = client.get("/api/staff/applications")
    assert listing.status_code == 200 and listing.json()["rows"][0]["id"] == application.id
    card = client.get(f"/api/staff/applications/{application.id}")
    assert card.status_code == 200 and card.json()["myReviewId"] == review_id

    owner = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName="Владелец",
        status=Userstatus.ACTIVE,
        isOwner=True,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    db.add(owner)
    db.flush()
    boss = client_as(db, owner)
    assert boss.get("/api/staff/decisions").json()["rows"][0]["average"] == 4.0
    set_result = boss.post("/api/staff/decisions/set", json={"applicationId": application.id, "outcome": "RESERVE"})
    assert set_result.json() == {"ok": True}
    published = boss.post("/api/staff/decisions/publish", json={})
    assert published.json()["ok"] is False and "временно отключена" in published.json()["message"]
    comment = boss.post("/api/staff/decisions/comment", json={"applicationId": application.id, "body": "В резерв"})
    assert comment.json()["ok"]
    comments = boss.get("/api/staff/decisions/comments", params={"applicationId": application.id})
    assert comments.json()["comments"][0]["body"] == "В резерв"
    exported = boss.get("/api/staff/decisions/export")
    assert exported.status_code == 200 and exported.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert exported.content[:2] == b"PK"


def test_decision_service(db: Session) -> None:
    season, master, application, candidate, criterion, marker = review_fixture(db)
    review = take_review(db, application_id=application.id, stage_kind="APPLICATION", actor_id=master.id)
    save_score(db, review_id=review["reviewId"], actor_id=master.id, criterion_id=criterion.id, score=4)
    rows = rank_for_stage(db, season.id, "APPLICATION")
    assert rows[0]["average"] == 4.0 and rows[0]["decision"] is None

    assert set_decision(db, application.id, "APPLICATION", "RESERVE", master.id)["ok"] is False
    assert set_decision(db, application.id, FINAL_STAGE, "RESERVE", master.id)["ok"] is True
    assert candidate_decision(db, candidate.id, season.id, FINAL_STAGE) is None
    counts = publish_decisions(db, season.id, FINAL_STAGE)
    assert counts == {"passed": 0, "reserve": 1, "rejected": 0}
    assert candidate_decision(db, candidate.id, season.id, FINAL_STAGE) is None  # резерв не виден
    # Опубликованное решение менять нельзя; из резерва — можно перевести.
    assert set_decision(db, application.id, FINAL_STAGE, "PASSED", master.id)["ok"] is False
    promoted = promote_reserve(db, application.id, season.id, master.id)
    assert promoted["ok"] and candidate_decision(db, candidate.id, season.id, FINAL_STAGE) == "PASSED"
    assert promote_reserve(db, application.id, season.id, master.id)["ok"] is False
    notes = db.execute(select(Notifications).where(Notifications.userId == candidate.id)).scalars().all()
    assert not notes  # резерв не уведомляет


def test_groups_notes_and_attendance(db: Session) -> None:
    season, master, application, candidate, criterion, marker = review_fixture(db)
    slot = AssessmentSessions(
        id=new_cuid(),
        seasonId=season.id,
        title="Сбор",
        startsAt=utcnow() + timedelta(days=1),
        faculties=["ЮФ"],
        capacity=10,
        reserve=False,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(slot)
    db.flush()
    group_id = save_group(
        db, season.id, {"title": "Группа 1", "faculty": "ЮФ", "building": "К1", "room": "101", "sessionId": slot.id}
    )
    group = db.get(AssessmentGroups, group_id)
    assert group is not None and group.title == "Группа 1"

    assert set_experts(db, group_id, [master.id]) == 1
    invite = AssessmentInvites(
        id=new_cuid(),
        sessionId=slot.id,
        applicationId=application.id,
        invitedAt=utcnow(),
        answer="GOING",
    )
    db.add(invite)
    db.flush()
    assert non_attendance(db, season.id)[0]["applicationId"] == application.id
    place_member(db, group_id, application.id)
    db.expire_all()
    stored_invite = db.get(AssessmentInvites, invite.id)
    assert stored_invite is not None and stored_invite.attended is True
    assert non_attendance(db, season.id) == []
    skill_id = save_task(db, season.id, {"title": "Представление"})
    save_task_note(db, task_id=skill_id, application_id=application.id, author_id=master.id, text="Ярко")
    save_group_note(db, group_id=group_id, author_id=master.id, text="Слаженно")
    notes = load_notes(db, season.id, group_id)
    assert notes["tasks"][0]["title"] == "Представление"
    assert notes["taskNotes"][0]["text"] == "Ярко" and notes["groupNotes"][0]["text"] == "Слаженно"

    set_attended(db, application.id, False)
    assert non_attendance(db, season.id)[0]["applicationId"] == application.id
    set_attended(db, season.id, application.id, True)
    assert non_attendance(db, season.id) == []
    assert delete_group(db, group_id) == "Группа 1"
    assert db.get(AssessmentGroups, group_id) is None


def test_groups_api(db: Session) -> None:
    season = make_season(db)
    owner = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName="Владелец",
        status=Userstatus.ACTIVE,
        isOwner=True,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    db.add(owner)
    db.flush()
    master = make_master(db, "Мастер")
    slot = AssessmentSessions(
        id=new_cuid(),
        seasonId=season.id,
        title="Сбор",
        startsAt=utcnow() + timedelta(days=1),
        faculties=["ЮФ"],
        capacity=10,
        reserve=False,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(slot)
    db.flush()
    client = client_as(db, owner)
    created = client.post(
        "/api/staff/assessment/group",
        json={"title": "Группа API", "faculty": "ЮФ", "sessionId": slot.id},
    )
    assert created.json()["ok"]
    group_id = created.json()["id"]
    assert set_experts(db, group_id, [master.id]) == 1
    tasks = client.get("/api/admin/assessment-tasks")
    assert tasks.status_code == 200
    saved = client.post("/api/admin/assessment-tasks/save", json={"title": "Задание API"})
    assert saved.json()["ok"]
    notes = client.get("/api/staff/assessment/notes", params={"groupId": group_id})
    assert notes.status_code == 200 and notes.json()["tasks"][0]["title"] == "Задание API"
    master_client = client_as(db, master)
    saved_note = master_client.post("/api/staff/assessment/group-note", json={"groupId": group_id, "text": "Фон"})
    assert saved_note.json()["ok"]
    deleted = client.post("/api/staff/assessment/group-delete", json={"id": group_id})
    assert deleted.json()["ok"]
