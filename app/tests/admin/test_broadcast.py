from datetime import datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.api.admin.broadcast import router as broadcast_router
from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.admin.broadcast import SEGMENTS, segment_user_ids, send_broadcast
from app.domain.participation import QUESTIONS
from app.main import create_app
from app.models import (
    Applications,
    Applicationstatus,
    Assessmentanswer,
    AssessmentInvites,
    AssessmentSessions,
    AuditLogs,
    Decisionoutcome,
    InterviewBookings,
    InterviewSlots,
    Notifications,
    Participation,
    Roles,
    Seasons,
    StageDecisions,
    Stagekind,
    Submissions,
    UserRoles,
    Users,
    Userstatus,
)


def make_user(db: Session, **fields: Any) -> Users:
    values: dict[str, Any] = {
        "id": new_cuid(),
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


def make_season(db: Session) -> Seasons:
    season = Seasons(
        id=new_cuid(),
        slug=f"s-{new_cuid()[-6:]}",
        title="Сезон",
        year=2026,
        isCurrent=True,
        updatedAt=utcnow(),
    )
    db.add(season)
    db.flush()
    return season


def make_candidate(
    db: Session,
    season_id: str,
    status: Applicationstatus = Applicationstatus.SUBMITTED,
    *,
    blocked: bool = False,
    **fields: Any,
) -> tuple[Users, Applications]:
    user = make_user(
        db,
        status=Userstatus.BLOCKED if blocked else Userstatus.ACTIVE,
        **fields,
    )
    application = Applications(
        id=new_cuid(),
        seasonId=season_id,
        userId=user.id,
        status=status,
        updatedAt=utcnow(),
    )
    db.add(application)
    db.flush()
    return user, application


def make_broadcaster(db: Session) -> Users:
    user = make_user(db)
    role = Roles(
        id=new_cuid(),
        name=f"broadcast-{new_cuid()[-6:]}",
        slug=f"broadcast-{new_cuid()[-8:]}",
        isSystem=False,
        priority=0,
        permissions=["notifications.broadcast"],
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(role)
    db.flush()
    db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id, assignedAt=utcnow()))
    db.flush()
    return user


def client_for(db: Session, user: Users | None = None) -> TestClient:
    app = create_app()
    app.include_router(broadcast_router)
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    if user is not None:
        token = start_session(db, user.id, Response(), secure=False)
        client.cookies.set(COOKIE, token)
    return client


def test_segments_drafts_submitted_and_blocked(db: Session) -> None:
    season = make_season(db)
    draft, _ = make_candidate(db, season.id, Applicationstatus.DRAFT)
    sent, _ = make_candidate(db, season.id, Applicationstatus.SUBMITTED)
    make_candidate(db, season.id, Applicationstatus.DRAFT, blocked=True)

    assert segment_user_ids(db, season.id, "drafts") == [draft.id]
    assert segment_user_ids(db, season.id, "submitted") == [sent.id]
    assert len(SEGMENTS) == 15


def test_segments_assessment_and_bookings(db: Session) -> None:
    season = make_season(db)
    silent, silent_app = make_candidate(db, season.id)
    going, going_app = make_candidate(db, season.id)
    cant, cant_app = make_candidate(db, season.id)
    not_invited, _ = make_candidate(db, season.id)
    make_candidate(db, season.id, Applicationstatus.DRAFT)
    assessment = AssessmentSessions(
        id=new_cuid(),
        seasonId=season.id,
        title="Сбор",
        startsAt=datetime(2026, 10, 10, 10, 0),
        faculties=["МЭО"],
        updatedAt=utcnow(),
    )
    db.add(assessment)
    db.flush()
    db.add_all(
        [
            AssessmentInvites(id=new_cuid(), sessionId=assessment.id, applicationId=silent_app.id),
            AssessmentInvites(
                id=new_cuid(),
                sessionId=assessment.id,
                applicationId=going_app.id,
                answer=Assessmentanswer.GOING,
            ),
            AssessmentInvites(
                id=new_cuid(),
                sessionId=assessment.id,
                applicationId=cant_app.id,
                answer=Assessmentanswer.CANT,
            ),
        ]
    )
    db.flush()

    assert sorted(segment_user_ids(db, season.id, "no_assessment")) == sorted([silent.id, not_invited.id])
    assert segment_user_ids(db, season.id, "in_assessment") == [going.id]


def test_segments_homework_booked_and_not_booked(db: Session) -> None:
    season = make_season(db)
    waiting, waiting_app = make_candidate(db, season.id)
    booked, booked_app = make_candidate(db, season.id)
    db.add_all(
        [
            Submissions(
                id=new_cuid(),
                applicationId=waiting_app.id,
                stageKind=Stagekind.HOMEWORK,
                submittedAt=utcnow(),
            ),
            Submissions(
                id=new_cuid(),
                applicationId=booked_app.id,
                stageKind=Stagekind.HOMEWORK,
                submittedAt=utcnow(),
                replacedAt=None,
            ),
        ]
    )
    slot = InterviewSlots(
        id=new_cuid(),
        seasonId=season.id,
        startsAt=datetime(2026, 10, 11, 10, 0),
        endsAt=datetime(2026, 10, 11, 10, 30),
        location="301",
    )
    db.add(slot)
    db.flush()
    db.add(InterviewBookings(id=new_cuid(), slotId=slot.id, applicationId=booked_app.id, createdAt=utcnow()))
    db.flush()

    assert set(segment_user_ids(db, season.id, "homework_submitted")) == {waiting.id, booked.id}
    assert segment_user_ids(db, season.id, "not_booked") == [waiting.id]
    assert segment_user_ids(db, season.id, "booked") == [booked.id]


def test_segments_candidates_exclude_staff(db: Session) -> None:
    season = make_season(db)
    role = Roles(
        id=new_cuid(),
        name="М",
        slug=f"m-{new_cuid()[-6:]}",
        isSystem=False,
        priority=0,
        permissions=[],
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(role)
    db.flush()
    staff = make_user(db)
    db.add(UserRoles(id=new_cuid(), userId=staff.id, roleId=role.id, assignedAt=utcnow()))
    candidate, _ = make_candidate(db, season.id, Applicationstatus.DRAFT)
    db.flush()

    assert segment_user_ids(db, season.id, "candidates") == [candidate.id]
    assert staff.id in segment_user_ids(db, season.id, "staff")


def test_segments_accepted_and_published_results(db: Session) -> None:
    season = make_season(db)
    passed, passed_app = make_candidate(db, season.id)
    published, published_app = make_candidate(db, season.id)
    reserve, reserve_app = make_candidate(db, season.id)
    rejected, rejected_app = make_candidate(db, season.id)
    blocked, blocked_app = make_candidate(db, season.id, blocked=True)
    db.add_all(
        [
            StageDecisions(
                id=new_cuid(),
                applicationId=passed_app.id,
                stageKind=Stagekind.INTERVIEW,
                outcome=Decisionoutcome.PASSED,
                decidedAt=utcnow(),
            ),
            StageDecisions(
                id=new_cuid(),
                applicationId=published_app.id,
                stageKind=Stagekind.INTERVIEW,
                outcome=Decisionoutcome.PASSED,
                decidedAt=utcnow(),
                publishedAt=utcnow(),
            ),
            StageDecisions(
                id=new_cuid(),
                applicationId=reserve_app.id,
                stageKind=Stagekind.INTERVIEW,
                outcome=Decisionoutcome.RESERVE,
                decidedAt=utcnow(),
            ),
            StageDecisions(
                id=new_cuid(),
                applicationId=rejected_app.id,
                stageKind=Stagekind.INTERVIEW,
                outcome=Decisionoutcome.REJECTED,
                decidedAt=utcnow(),
                publishedAt=utcnow(),
            ),
            StageDecisions(
                id=new_cuid(),
                applicationId=blocked_app.id,
                stageKind=Stagekind.INTERVIEW,
                outcome=Decisionoutcome.PASSED,
                decidedAt=utcnow(),
                publishedAt=utcnow(),
            ),
        ]
    )
    db.flush()

    assert sorted(segment_user_ids(db, season.id, "sha_message")) == sorted([passed.id, published.id])
    assert segment_user_ids(db, season.id, "sha_test") in ([passed.id, published.id], [published.id, passed.id])
    assert segment_user_ids(db, season.id, "accepted") == [published.id]
    assert segment_user_ids(db, season.id, "rejected") == [rejected.id]
    assert reserve.id not in segment_user_ids(db, season.id, "accepted")


def test_send_broadcast_creates_notifications(db: Session) -> None:
    season = make_season(db)
    candidate, _ = make_candidate(db, season.id, Applicationstatus.DRAFT, telegramId=new_cuid())
    count = send_broadcast(
        db,
        season.id,
        "candidates",
        "Дедлайн завтра",
        None,
        "/cabinet",
    )
    assert count == 1
    notification = db.execute(select(Notifications).where(Notifications.userId == candidate.id)).scalar_one()
    assert notification.category.value == "SYSTEM"
    assert notification.title == "Дедлайн завтра"
    assert notification.url == "/cabinet"
    key = notification.key or ""
    assert key.startswith("broadcast:")
    assert len(key) == len("broadcast:") + 12


def test_broadcast_api_validation_permission_and_audit(db: Session) -> None:
    season = make_season(db)
    broadcaster = make_broadcaster(db)
    candidate, _ = make_candidate(db, season.id, Applicationstatus.DRAFT)
    plain = make_user(db)

    anonymous = client_for(db)
    assert anonymous.get("/api/admin/broadcast/preview?segment=drafts").status_code == 403
    assert (
        client_for(db, plain)
        .post(
            "/api/admin/broadcast/send",
            json={"segment": "drafts", "title": "Привет", "body": None, "url": None},
        )
        .status_code
        == 403
    )

    client = client_for(db, broadcaster)
    preview = client.get("/api/admin/broadcast/preview?segment=drafts")
    assert preview.status_code == 200
    assert preview.json() == {"count": 1}
    assert client.get("/api/admin/broadcast/preview?segment=unknown").status_code == 400

    bad_title = client.post(
        "/api/admin/broadcast/send",
        json={"segment": "drafts", "title": "  ", "body": None, "url": None},
    )
    assert bad_title.status_code == 200
    assert bad_title.json()["ok"] is False
    assert bad_title.json()["message"] == "Напишите заголовок."

    bad_segment = client.post(
        "/api/admin/broadcast/send",
        json={"segment": "nope", "title": "Привет", "body": None, "url": None},
    )
    assert bad_segment.status_code == 200
    assert bad_segment.json()["message"] == "Недопустимое значение."

    sent = client.post(
        "/api/admin/broadcast/send",
        json={"segment": "drafts", "title": "Дедлайн", "body": "Скоро", "url": "/cabinet"},
    )
    assert sent.status_code == 200
    assert sent.json() == {"ok": True, "message": "Поставлено в очередь: 1."}
    notification = db.execute(select(Notifications).where(Notifications.userId == candidate.id)).scalar_one()
    assert notification.title == "Дедлайн"

    logs = db.execute(select(AuditLogs).where(AuditLogs.action == "broadcast.send")).scalars().all()
    assert len(logs) == 1
    assert logs[0].meta == {"segment": "drafts", "title": "Дедлайн", "count": 1}


def test_broadcast_arrival_test_and_participation_special_cases(db: Session) -> None:
    season = make_season(db)
    broadcaster = make_broadcaster(db)
    accepted, accepted_app = make_candidate(db, season.id, telegramId=new_cuid())
    db.add(
        StageDecisions(
            id=new_cuid(),
            applicationId=accepted_app.id,
            stageKind=Stagekind.INTERVIEW,
            outcome=Decisionoutcome.PASSED,
            decidedAt=utcnow(),
        )
    )
    db.flush()

    client = client_for(db, broadcaster)
    missing_options = client.post(
        "/api/admin/broadcast/send",
        json={"segment": "sha_arrival", "title": "Привет", "body": None, "url": None},
    )
    assert missing_options.json() == {"ok": False, "message": "Добавь варианты ответа."}

    arrival = client.post(
        "/api/admin/broadcast/send",
        json={
            "segment": "sha_arrival",
            "title": "Привет",
            "body": "Подтверди",
            "url": "/ignored",
            "arrivalOptions": ["Буду", "Не смогу"],
        },
    )
    assert arrival.json()["ok"] is True
    notification = db.execute(
        select(Notifications).where(Notifications.key.like(f"sha-arrival:{season.id}:%"))
    ).scalar_one()
    assert notification.url is None
    assert notification.arrivalOptions == ["Буду", "Не смогу"]

    test_send = client.post(
        "/api/admin/broadcast/send",
        json={"segment": "sha_test", "title": "Тест", "body": None, "url": "/cabinet"},
    )
    assert test_send.json()["ok"] is True
    test_notification = db.execute(select(Notifications).where(Notifications.title == "Тест")).scalar_one()
    assert test_notification.url == "/test"

    no_questions = client.post(
        "/api/admin/broadcast/send",
        json={"segment": "sha_participation", "title": "Анкета", "body": None, "url": None},
    )
    assert no_questions.json() == {"ok": False, "message": "Проверьте формулировки вопросов анкеты."}

    invite = client.post(
        "/api/admin/broadcast/send",
        json={
            "segment": "sha_participation",
            "title": "Анкета участника",
            "body": "Заполни",
            "url": None,
            "questions": QUESTIONS,
        },
    )
    assert invite.json() == {"ok": True, "message": "Поставлено в очередь: 1."}
    participation = db.get(Participation, accepted_app.id)
    assert participation is not None
    assert participation.questions == QUESTIONS
    invite_notification = db.execute(
        select(Notifications).where(Notifications.key == f"sha-participation:{accepted_app.id}:invite")
    ).scalar_one()
    assert invite_notification.url == "/cabinet/participation"
