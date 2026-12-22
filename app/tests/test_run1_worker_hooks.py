from __future__ import annotations

import contextlib
import json
import signal
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.notifications import telegram_sender
from app.domain.notifications.hooks import build_worker_hooks
from app.domain.notifications.inbox import mark_read
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.notifications.telegram_sender import (
    PARENT_CONSENT_CAPTION,
    create_document_sender,
    create_telegram_sender,
    mini_app_link,
    telegram_button,
)
from app.domain.notifications.worker import OutgoingMessage, Senders, WorkerResult, process_deliveries
from app.models import (
    Applications,
    AssessmentInvites,
    AssessmentSessions,
    InterviewBookings,
    InterviewSlots,
    NotificationDeliveries,
    Notifications,
    Participation,
    PushSubscriptions,
    Seasons,
    SlotInterviewers,
    StageDecisions,
    Stages,
    Users,
    Userstatus,
)
from app.workers import notifications as workers

UTC = datetime(2026, 11, 1, 12, 0)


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


def make_season(db: Session) -> Seasons:
    db.execute(update(Seasons).values(isCurrent=False))
    season = Seasons(id=new_cuid(), slug=f"s-{new_cuid()[-8:]}", title="Сезон", year=2026, isCurrent=True)
    db.add(season)
    db.flush()
    return season


def make_candidate(db: Session, season: Seasons, *, attended: bool = True) -> tuple[Users, Applications]:
    user = make_user(db, telegramId=new_cuid())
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
        title="ЦО",
        startsAt=utcnow() + timedelta(days=1),
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add_all([app, session_row])
    db.flush()
    db.add(
        AssessmentInvites(
            id=new_cuid(),
            sessionId=session_row.id,
            applicationId=app.id,
            invitedAt=utcnow(),
            attended=attended,
        )
    )
    db.flush()
    return user, app


def test_arrival_poll_is_kept_after_read_only_in_telegram(db: Session) -> None:
    user = make_user(db, telegramId="555")
    db.add(PushSubscriptions(id=new_cuid(), userId=user.id, endpoint="https://push.example/1", p256dh="p", auth="a"))
    db.flush()
    notify(
        db,
        [
            NotifyInput(
                user.id,
                "SELECTION",
                "Подтверди участие",
                "Опрос приезда",
                "/cabinet",
                key="sha-arrival:s1:poll",
                arrival_options=("Буду", "Не смогу"),
            )
        ],
        NotifyOptions(now=UTC, urgent=True),
    )
    notification = db.execute(select(Notifications).where(Notifications.userId == user.id)).scalar_one()
    mark_read(db, user.id, None)
    telegram: list[tuple[str, OutgoingMessage]] = []
    push: list[str] = []
    result = process_deliveries(
        db,
        Senders(
            telegram=lambda chat_id, message: telegram.append((chat_id, message)),
            push=lambda target, message: push.append(message.title),
        ),
        now=UTC + timedelta(minutes=2),
        gap_ms=0,
        hooks=build_worker_hooks(db),
    )
    assert result.sent == 1 and result.skipped == 1
    assert push == []
    assert len(telegram) == 1
    chat_id, message = telegram[0]
    assert chat_id == "555"
    assert message.url == f"/cabinet/arrival/{notification.id}"
    assert message.arrival_notification_id == notification.id
    push_delivery = db.execute(
        select(NotificationDeliveries).where(
            NotificationDeliveries.notificationId == notification.id,
            NotificationDeliveries.channel == "PUSH",
        )
    ).scalar_one()
    assert push_delivery.status.value == "SKIPPED"
    assert push_delivery.error == "Прочитано на сайте раньше"


def test_participation_invite_keeps_after_read_and_attaches_consent(db: Session) -> None:
    season = make_season(db)
    user, app = make_candidate(db, season)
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
    db.add(
        Participation(
            applicationId=app.id,
            invitedAt=utcnow() - timedelta(days=1),
            questions={},
        )
    )
    db.flush()
    key = f"sha-participation:{app.id}:invite"
    notify(
        db,
        [NotifyInput(user.id, "SYSTEM", "Приглашение", "Заполни анкету", "/cabinet/participation", key=key)],
        NotifyOptions(now=UTC, urgent=True),
    )
    mark_read(db, user.id, None)
    telegram: list[OutgoingMessage] = []
    result = process_deliveries(
        db,
        Senders(telegram=lambda chat_id, message: telegram.append(message)),
        now=UTC + timedelta(minutes=2),
        gap_ms=0,
        hooks=build_worker_hooks(db),
    )
    assert result.sent == 1 and result.skipped == 0
    assert telegram[0].attachment == "parentConsent"
    assert telegram[0].url == "/cabinet/participation"


def test_stale_participation_reminder_is_skipped_after_submit(db: Session) -> None:
    season = make_season(db)
    user, app = make_candidate(db, season)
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
    participation = Participation(
        applicationId=app.id,
        invitedAt=utcnow() - timedelta(days=1),
        questions={},
    )
    db.add(participation)
    db.flush()
    key = f"sha-participation:{app.id}:invite"
    notify(
        db,
        [NotifyInput(user.id, "SYSTEM", "Приглашение", "Заполни анкету", "/cabinet/participation", key=key)],
        NotifyOptions(now=UTC, urgent=True),
    )
    participation.submittedAt = utcnow()
    db.flush()
    telegram: list[OutgoingMessage] = []
    result = process_deliveries(
        db,
        Senders(telegram=lambda chat_id, message: telegram.append(message)),
        now=UTC + timedelta(minutes=2),
        gap_ms=0,
        hooks=build_worker_hooks(db),
    )
    assert result.skipped == 1 and result.sent == 0 and telegram == []
    delivery = db.execute(select(NotificationDeliveries)).scalar_one()
    assert delivery.error == "Приглашение или напоминание об анкете участия больше не актуально"


def test_stale_interview_invite_and_reminder_are_skipped(db: Session) -> None:
    season = make_season(db)
    user, app = make_candidate(db, season, attended=True)
    db.add(
        Stages(
            id=new_cuid(),
            seasonId=season.id,
            kind="INTERVIEW",
            title="Собес",
            order=4,
            mode="AUTO",
            opensAt=utcnow() - timedelta(days=1),
            closesAt=utcnow() + timedelta(days=10),
            createdAt=utcnow(),
            updatedAt=utcnow(),
        )
    )
    master = make_user(db)
    db.flush()
    invite_key = f"interview-invite:{season.id}"
    notify(
        db,
        [NotifyInput(user.id, "SELECTION", "Приглашение", "Текст", "/cabinet/interview", key=invite_key)],
        NotifyOptions(now=UTC, urgent=True),
    )
    invite = db.execute(select(AssessmentInvites).where(AssessmentInvites.applicationId == app.id)).scalar_one()
    invite.attended = False
    db.flush()
    result = process_deliveries(
        db,
        Senders(telegram=lambda chat_id, message: None),
        now=UTC + timedelta(minutes=2),
        gap_ms=0,
        hooks=build_worker_hooks(db),
    )
    assert result.skipped == 1
    delivery = db.execute(select(NotificationDeliveries)).scalar_one()
    assert delivery.error == "Приглашение на собеседование больше не актуально"

    invite.attended = True
    slot = InterviewSlots(
        id=new_cuid(),
        seasonId=season.id,
        startsAt=UTC + timedelta(days=1),
        endsAt=UTC + timedelta(days=1, minutes=45),
        location="Корпус 1",
        createdAt=utcnow(),
    )
    db.add(slot)
    db.flush()
    db.add(SlotInterviewers(id=new_cuid(), slotId=slot.id, userId=master.id))
    booking = InterviewBookings(id=new_cuid(), slotId=slot.id, applicationId=app.id, createdAt=utcnow())
    db.add(booking)
    db.flush()
    notify(
        db,
        [
            NotifyInput(
                user.id,
                "SELECTION",
                "Напоминание",
                "Текст",
                "/cabinet/interview",
                key=f"booking:{booking.id}:24h",
            )
        ],
        NotifyOptions(now=UTC + timedelta(minutes=5), urgent=True),
    )
    booking.cancelledAt = utcnow()
    db.flush()
    result = process_deliveries(
        db,
        Senders(telegram=lambda chat_id, message: None),
        now=UTC + timedelta(minutes=7),
        gap_ms=0,
        hooks=build_worker_hooks(db),
    )
    assert result.skipped == 1
    errors = db.execute(select(NotificationDeliveries.error)).scalars().all()
    assert "Напоминание о записи больше не актуально" in errors


def test_worker_jobs_interval_and_assessment_job(db: Session) -> None:
    workers.register_default_jobs()
    by_name = {job.name: job for job in workers.JOBS}
    assert by_name["interview-reserve-invites"].every_seconds == workers.INTERVAL_SECONDS
    assert by_name["interview-reminders"].every_seconds == workers.REMINDERS_EVERY_SECONDS
    assert "assessment-reminders" in by_name
    now = utcnow()
    frequent = workers.run_jobs(db, now, every_seconds=workers.INTERVAL_SECONDS)
    assert "interview-reserve-invites" in frequent
    assert "interview-reminders" not in frequent
    reminders = workers.run_jobs(db, now, every_seconds=workers.REMINDERS_EVERY_SECONDS)
    assert "assessment-reminders" in reminders
    assert "interview-reminders" in reminders
    assert "interview-reserve-invites" not in reminders


def test_create_senders_wires_document_sender(monkeypatch: pytest.MonkeyPatch) -> None:
    document = lambda chat_id, message: None  # noqa: E731
    telegram = lambda chat_id, message: None  # noqa: E731
    push = lambda target, message: None  # noqa: E731
    captured: dict[str, Any] = {}

    monkeypatch.setattr(workers, "create_document_sender", lambda: document)
    monkeypatch.setattr(workers, "create_telegram_sender", lambda **kwargs: captured.update(kwargs) or telegram)
    monkeypatch.setattr(workers, "create_push_sender", lambda: push)
    senders = workers.create_senders()
    assert captured["document_sender"] is document
    assert senders.telegram is telegram and senders.push is push


def test_worker_main_passes_hooks_and_runs_reserve_every_tick(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hooks = object()
    senders = Senders()
    session = SimpleNamespace(rollback=lambda: None)
    called: dict[str, Any] = {}
    stops: list[Any] = []

    class Factory:
        def __call__(self) -> Any:
            return contextlib.nullcontext(session)

    monkeypatch.setattr(
        workers,
        "get_settings",
        lambda: SimpleNamespace(notification_worker="on", app_env="development"),
    )
    monkeypatch.setattr(workers, "register_default_jobs", lambda: None)
    monkeypatch.setattr(workers, "create_senders", lambda: senders)
    monkeypatch.setattr(workers, "get_session_factory", lambda: Factory())
    monkeypatch.setattr(workers, "utcnow", lambda: UTC)
    monkeypatch.setattr(workers, "build_worker_hooks", lambda current: hooks)

    def fake_run_jobs(session_arg: Any, now: Any, *, every_seconds: int | None = None) -> dict[str, int]:
        called.setdefault("jobs", []).append(every_seconds)
        return {}

    monkeypatch.setattr(workers, "run_jobs", fake_run_jobs)

    def fake_process(session_arg: Any, senders_arg: Any, *, now: Any, hooks: Any = None) -> WorkerResult:
        called["process"] = (senders_arg, hooks)
        return WorkerResult()

    monkeypatch.setattr(workers, "process_deliveries", fake_process)
    monotonic_values = iter([100.0, 101.0])

    class Clock:
        @staticmethod
        def monotonic() -> float:
            return next(monotonic_values)

    monkeypatch.setattr(workers, "time", Clock())

    def fake_signal(signum: int, handler: Any) -> None:
        stops.append(handler)

    monkeypatch.setattr(signal, "signal", fake_signal)

    def fake_sleep(seconds: float) -> None:
        stops[0](2, None)

    monkeypatch.setattr(Clock, "sleep", staticmethod(fake_sleep), raising=False)
    # time.sleep вызывается у модуля time, который мы подменили объектом Clock.
    workers.main()
    assert called["process"] == (senders, hooks)
    assert workers.REMINDERS_EVERY_SECONDS in called["jobs"]
    assert workers.INTERVAL_SECONDS in called["jobs"]


def test_telegram_sender_miniapp_link_and_buttons() -> None:
    base = "https://sha.example"
    assert mini_app_link("/cabinet/messages", base) == "https://sha.example/tg?to=%2Fcabinet%2Fmessages"
    assert mini_app_link("/cabinet/messages?x=1&y=2", base) == (
        "https://sha.example/tg?to=%2Fcabinet%2Fmessages%3Fx%3D1%26y%3D2"
    )
    button = telegram_button(OutgoingMessage("x", None, "/cabinet/participation", attachment="parentConsent"), base)
    assert button is not None
    cell = button["inline_keyboard"][0][0]  # type: ignore[index]
    assert cell["text"] == "Открыть анкету"
    assert cell["web_app"]["url"] == "https://sha.example/tg?to=%2Fcabinet%2Fparticipation"
    arrival_button = telegram_button(OutgoingMessage("x", None, None, arrival_notification_id="n1"), base)
    assert arrival_button is not None
    arrival_cell = arrival_button["inline_keyboard"][0][0]  # type: ignore[index]
    assert arrival_cell["web_app"]["url"] == "https://sha.example/tg?to=%2Fcabinet%2Farrival%2Fn1"


def test_parent_consent_document_short_and_long_caption(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    doc = tmp_path / "parent-consent.docx"
    doc.write_bytes(b"PK-docx-content")
    monkeypatch.setattr(telegram_sender, "parent_consent_path", lambda: doc)
    calls: list[dict[str, Any]] = []

    def fake_post(url: str, **kwargs: Any) -> Any:
        calls.append({"url": url, **kwargs})
        return SimpleNamespace(status_code=200, text="")

    monkeypatch.setattr(httpx, "post", fake_post)
    sender = create_document_sender("token", "https://sha.example")
    sender(
        "777",
        OutgoingMessage("Приглашение", "Заполни анкету", "/cabinet/participation", attachment="parentConsent"),
    )
    assert len(calls) == 1
    first = calls[0]
    assert first["url"].endswith("/sendDocument")
    assert first["files"]["document"][0] == "Заявление для несовершеннолетних.docx"
    assert first["files"]["document"][1] == b"PK-docx-content"
    assert first["data"]["caption"].startswith("<b>Приглашение</b>")
    assert PARENT_CONSENT_CAPTION in first["data"]["caption"]
    markup = json.loads(first["data"]["reply_markup"])
    assert markup["inline_keyboard"][0][0]["text"] == "Открыть анкету"

    calls.clear()
    long_message = OutgoingMessage("Приглашение", "Текст " * 250, "/cabinet/participation", attachment="parentConsent")
    sender("777", long_message)
    assert [call["url"].rsplit("/", 1)[-1] for call in calls] == ["sendMessage", "sendDocument"]
    assert calls[1]["data"]["caption"] == PARENT_CONSENT_CAPTION
    assert "reply_markup" not in calls[1]["data"]
    assert calls[0]["json"]["reply_markup"]["inline_keyboard"][0][0]["text"] == "Открыть анкету"


def test_create_telegram_sender_uses_custom_document_sender(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_post(*args: Any, **kwargs: Any) -> Any:
        return SimpleNamespace(status_code=200, text="")

    monkeypatch.setattr(httpx, "post", fake_post)
    seen: list[OutgoingMessage] = []
    sender = create_telegram_sender(
        token="123:test",
        base="https://sha.example",
        document_sender=lambda chat_id, message: seen.append(message),
    )
    assert sender is not None
    sender("42", OutgoingMessage("Тема", "Тело", "/cabinet/participation", attachment="parentConsent"))
    assert len(seen) == 1 and seen[0].attachment == "parentConsent"
