from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.participation import (
    PARTICIPATION_SUCCESS,
    QUESTIONS,
    can_receive_scan,
    invite_to_participation,
    latest_arrival_poll,
    load_participation,
    read_arrival_poll,
    save_arrival_choice,
    save_consent_scan,
    selection_csv,
    submit_participation,
    validate_participation,
)
from app.main import create_app
from app.models import (
    Applications,
    Notifications,
    Participation,
    Seasons,
    StageDecisions,
    Stages,
    Users,
    Userstatus,
)


def make_season(db: Session) -> Seasons:
    db.execute(update(Seasons).values(isCurrent=False))
    season = Seasons(id=new_cuid(), slug=f"s-{new_cuid()[-8:]}", title="Сезон", year=2026, isCurrent=True)
    db.add(season)
    db.flush()
    now = utcnow()
    for kind, order in (("APPLICATION", 1), ("INTERVIEW", 4)):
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


def make_candidate(
    db: Session, season: Seasons, *, accepted: bool = True, telegram: str | None = None
) -> tuple[Users, Applications]:
    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName="Анна",
        lastName="Смирнова",
        middleName="Игоревна",
        faculty="ЮФ",
        status=Userstatus.ACTIVE,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
        onboardedAt=utcnow(),
        telegramId=telegram,
    )
    app = Applications(
        id=new_cuid(),
        seasonId=season.id,
        userId=user.id,
        status="SUBMITTED",
        lastName="Смирнова",
        firstName="Анна",
        middleName="Игоревна",
        studentId="1901234",
        submittedAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add_all([user, app])
    db.flush()
    if accepted:
        db.add(
            StageDecisions(
                id=new_cuid(),
                applicationId=app.id,
                stageKind="INTERVIEW",
                outcome="PASSED",
                decidedAt=utcnow(),
                publishedAt=utcnow(),
            )
        )
        db.flush()
    return user, app


def valid_answers(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "consent": True,
        "attending": True,
        "passportName": "Смирнова Анна Игоревна",
        "passportNumber": "4522 123456",
        "passportDate": "01.01.2024",
        "passportIssuer": "ОВД района",
        "citizenship": "Российская Федерация",
        "studentId": "1901234",
        "diet": "Нет",
        "conditions": "",
        "medication": "",
        "healthNotes": "",
        "minor": False,
    }
    body.update(overrides)
    return body


def client_for(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def test_validation() -> None:
    ok, _, answers = validate_participation(valid_answers())
    assert ok and answers["passportName"].startswith("Смирнова")
    bad, message, _ = validate_participation(valid_answers(consent=False))
    assert not bad and "согласие" in message
    bad, message, _ = validate_participation(valid_answers(passportNumber="123"))
    assert not bad and "4522 123456" in message
    bad, message, _ = validate_participation(valid_answers(passportDate="31.02.2024"))
    assert not bad and "существующую" in message
    bad, message, _ = validate_participation(valid_answers(attending=False, consent=True))
    assert bad and message == ""


def test_invite_load_submit_and_scan(db: Session) -> None:
    season = make_season(db)
    user, app = make_candidate(db, season, telegram="777")
    rejected_user, _ = make_candidate(db, season, accepted=False)
    assert load_participation(db, season.id, user.id) is None

    assert invite_to_participation(db, season.id, "Приглашение", "Текст", QUESTIONS) == 1
    form = load_participation(db, season.id, user.id)
    assert form is not None and form["submitted"] is False and form["scanReceived"] is False
    assert load_participation(db, season.id, rejected_user.id) is None

    minor = valid_answers(minor=True)
    blocked = submit_participation(db, season.id, user.id, minor)
    assert blocked["ok"] is False and "заявление" in blocked["message"]

    pdf = b"%PDF-1.7 test scan"
    assert "формате PDF" in save_consent_scan(db, "777", b"text")
    assert can_receive_scan(db, "777")
    assert save_consent_scan(db, "777", pdf).startswith("Заявление принято")
    db.expire_all()
    record = db.get(Participation, app.id)
    assert record is not None and record.scanMime == "application/pdf" and record.consentScan == pdf

    sent = submit_participation(db, season.id, user.id, minor)
    assert sent == {"ok": True, "message": PARTICIPATION_SUCCESS}
    again = submit_participation(db, season.id, user.id, minor)
    assert again["ok"] is True
    db.expire_all()
    saved = load_participation(db, season.id, user.id)
    assert saved is not None and saved["submitted"] is True and saved["attending"] is True

    # Согласие и скан без несовершеннолетнего не требуются.
    other_season = season
    user2, app2 = make_candidate(db, other_season, telegram="888")
    invite_to_participation(db, season.id, "Ещё", None, QUESTIONS)
    assert submit_participation(db, season.id, user2.id, valid_answers())["ok"] is True


def test_arrival_poll_and_csv(db: Session) -> None:
    season = make_season(db)
    user, app = make_candidate(db, season)
    db.add(Participation(applicationId=app.id, questions=QUESTIONS, invitedAt=utcnow() - timedelta(days=2)))
    notification = Notifications(
        id=new_cuid(),
        userId=user.id,
        category="SYSTEM",
        title="Привет!",
        body="Подтверди участие",
        key=f"sha-arrival:{season.id}:abc",
        arrivalOptions=["Буду", "Не смогу"],
        createdAt=utcnow(),
    )
    db.add(notification)
    db.flush()

    poll = read_arrival_poll(db, notification.id, user.id)
    assert poll and poll["options"] == ["Буду", "Не смогу"] and poll["answered"] is False
    assert read_arrival_poll(db, notification.id, new_cuid()) is None
    assert save_arrival_choice(db, notification.id, 0, user.id) == "saved"
    assert save_arrival_choice(db, notification.id, 1, user.id) == "answered"
    answered_poll = read_arrival_poll(db, notification.id, user.id)
    assert answered_poll is not None and answered_poll["answered"] is True

    latest = latest_arrival_poll(db, season.id)
    assert latest and latest["recipients"][0]["choice"] == 0 and latest["options"] == ["Буду", "Не смогу"]

    csv_file = selection_csv(db, season.id, "participation")
    assert csv_file["count"] == 1
    assert "ID анкеты" in csv_file["text"] and "Смирнова Анна Игоревна" in csv_file["text"]


def test_participation_api_and_scan_access(db: Session) -> None:
    season = make_season(db)
    user, app = make_candidate(db, season, telegram="999")
    invite_to_participation(db, season.id, "Приглашение", None, QUESTIONS)
    db.expire_all()
    save_consent_scan(db, "999", b"\x89PNG\r\n\x1a\nscan")
    db.expire_all()

    token = start_session(db, user.id, Response(), secure=False)
    client = client_for(db)
    client.cookies.set(COOKIE, token)
    loaded = client.get("/api/cabinet/participation")
    loaded_form = loaded.json()["form"]
    assert loaded.status_code == 200
    assert loaded_form is not None
    assert loaded_form["scanReceived"] is True
    sent = client.post("/api/cabinet/participation/submit", json=valid_answers(minor=True))
    assert sent.json() == {"ok": True, "message": PARTICIPATION_SUCCESS}

    poll = Notifications(
        id=new_cuid(),
        userId=user.id,
        category="SYSTEM",
        title="Опрос",
        key=f"sha-arrival:{season.id}:x",
        arrivalOptions=["Да", "Нет"],
    )
    db.add(poll)
    db.flush()
    viewed = client.get(f"/api/cabinet/arrival/{poll.id}")
    assert viewed.status_code == 200 and viewed.json()["poll"]["options"] == ["Да", "Нет"]
    answered = client.post("/api/notifications/arrival", json={"notificationId": poll.id, "choice": 0})
    assert answered.json() == {"ok": True, "message": "Спасибо за твой ответ"}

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
    boss = client_for(db)
    boss.cookies.set(COOKIE, start_session(db, owner.id, Response(), secure=False))
    scan = boss.get("/api/staff/decisions/participation-scan", params={"applicationId": app.id})
    assert scan.status_code == 200 and scan.content.startswith(b"\x89PNG")
    assert scan.headers["content-type"] == "image/png"
    exported = boss.get("/api/staff/decisions/selection.csv", params={"kind": "completed"})
    assert exported.status_code == 200 and exported.headers["content-type"].startswith("text/csv")
    bad = boss.get("/api/staff/decisions/selection.csv", params={"kind": "x"})
    assert bad.status_code == 400
    assert client.get(f"/api/cabinet/arrival/{new_cuid()}").status_code == 404
    results = boss.get("/api/admin/broadcast/arrival-results")
    assert results.status_code == 200 and results.json()["poll"]["recipients"][0]["choice"] == 0
