from datetime import datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.notifications.categories import CATEGORIES, EXTERNAL_CHANNELS, channel_enabled
from app.domain.notifications.inbox import mark_read, read_inbox, read_preferences, set_preference
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.notifications.schedule import delivery_time
from app.domain.notifications.selection_reminders import materialize_application_deadline
from app.domain.notifications.stage_open import materialize_stage_open
from app.domain.notifications.telegram_sender import telegram_button, telegram_text
from app.domain.notifications.worker import OutgoingMessage, Senders, WorkerHooks, process_deliveries
from app.main import create_app
from app.models import (
    NotificationDeliveries,
    NotificationPreferences,
    Notifications,
    PushSubscriptions,
    Seasons,
    Stages,
    Users,
    Userstatus,
)
from app.workers.notifications import register_default_jobs, run_jobs

UTC = datetime(2026, 10, 1, 12, 0)


def make_user(db: Session, **fields: object) -> Users:
    values: dict[str, object] = {
        "id": new_cuid(),
        "email": f"{new_cuid()}@example.com",
        "firstName": "Анна",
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
    season = Seasons(id=new_cuid(), slug=f"s-{new_cuid()[:8]}", title="Сезон", year=2026, isCurrent=True)
    db.add(season)
    db.flush()
    return season


def client_for(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def test_delivery_time_quiet_hours() -> None:
    assert delivery_time(datetime(2026, 10, 1, 12, 0), urgent=False) == datetime(2026, 10, 1, 12, 1)
    assert delivery_time(datetime(2026, 10, 1, 12, 0), urgent=True) == datetime(2026, 10, 1, 12, 1)
    # 23:30 МСК (20:30 UTC) несрочное ждёт 08:00 МСК = 05:00 UTC следующего дня.
    assert delivery_time(datetime(2026, 10, 1, 20, 30), urgent=False) == datetime(2026, 10, 2, 5, 0)
    assert delivery_time(datetime(2026, 10, 1, 20, 30), urgent=True) == datetime(2026, 10, 1, 20, 31)
    # 03:00 МСК (00:00 UTC) — ждём 08:00 МСК того же дня = 05:00 UTC.
    assert delivery_time(datetime(2026, 10, 2, 0, 0), urgent=False) == datetime(2026, 10, 2, 5, 0)


def test_categories_defaults() -> None:
    assert EXTERNAL_CHANNELS == ("TELEGRAM", "PUSH")
    assert list(CATEGORIES) == ["SELECTION", "MESSAGES", "REVIEW", "SYSTEM"]
    assert channel_enabled([], "TELEGRAM", "SELECTION") is True
    assert channel_enabled([], "PUSH", "REVIEW") is False
    pref = type("P", (), {"channel": "TELEGRAM", "category": "SELECTION", "enabled": False})()
    assert channel_enabled([pref], "TELEGRAM", "SELECTION") is False


def test_notify_creates_inbox_deliveries_and_dedupes(db: Session) -> None:
    user = make_user(db, telegramId=new_cuid())
    blocked = make_user(db, telegramId=new_cuid(), status=Userstatus.BLOCKED)

    count = notify(
        db,
        [
            NotifyInput(user.id, "SELECTION", "Заголовок", "Текст", "/cabinet", key="k:1"),
            NotifyInput(blocked.id, "SELECTION", "Заблокированному", key="k:2"),
        ],
        NotifyOptions(now=UTC, urgent=True),
    )
    # Запись в колокольчик создаётся обоим, а доставка — только активному.
    assert count == 2
    delivery_users = db.execute(select(NotificationDeliveries.userId)).scalars().all()
    assert delivery_users == [user.id]
    again = notify(db, [NotifyInput(user.id, "SELECTION", "Дубль", key="k:1")], NotifyOptions(now=UTC))
    assert again == 0

    inbox = read_inbox(db, user.id)
    assert inbox["unread"] == 1 and len(inbox["items"]) == 1
    delivery = db.execute(select(NotificationDeliveries).where(NotificationDeliveries.userId == user.id)).scalar_one()
    assert delivery.channel.value == "TELEGRAM"
    assert delivery.status.value == "PENDING"
    assert delivery.scheduledAt == UTC + timedelta(minutes=1)


def test_preferences_read_write(db: Session) -> None:
    user = make_user(db)
    assert [row["category"] for row in read_preferences(db, user.id, False)] == ["SELECTION", "MESSAGES", "SYSTEM"]
    assert len(read_preferences(db, user.id, True)) == 4

    set_preference(db, user.id, "TELEGRAM", "SELECTION", False)
    set_preference(db, user.id, "TELEGRAM", "SELECTION", False)
    rows = db.execute(select(NotificationPreferences).where(NotificationPreferences.userId == user.id)).scalars().all()
    assert len(rows) == 1 and rows[0].enabled is False
    staff_rows = {row["category"]: row["channels"] for row in read_preferences(db, user.id, True)}
    assert staff_rows["SELECTION"]["TELEGRAM"] is False


def test_worker_sends_skips_and_retries(db: Session) -> None:
    user = make_user(db, telegramId=new_cuid())
    notify(
        db,
        [NotifyInput(user.id, "SYSTEM", "Привет", "Текст", "/cabinet", key="w:1")],
        NotifyOptions(now=UTC, urgent=True),
    )

    sent: list[tuple[str, OutgoingMessage]] = []
    senders = Senders(telegram=lambda chat, message: sent.append((chat, message)), push=None)
    result = process_deliveries(db, senders, now=UTC + timedelta(minutes=2), limit=50, gap_ms=0)
    assert result.sent == 1 and len(sent) == 1 and sent[0][1].title == "Привет"

    # Повторный проход не отправляет уже отправленное.
    again = process_deliveries(db, senders, now=UTC + timedelta(minutes=3), limit=50, gap_ms=0)
    assert again.sent == 0 and len(sent) == 1

    # Прочитанное на сайте пропускается.
    notify(db, [NotifyInput(user.id, "SYSTEM", "Прочитано", key="w:2")], NotifyOptions(now=UTC, urgent=True))
    mark_read(db, user.id, None)
    db.commit()
    skipped = process_deliveries(db, senders, now=UTC + timedelta(minutes=10), limit=50, gap_ms=0)
    assert skipped.skipped == 1


def test_worker_retry_and_failure(db: Session) -> None:
    user = make_user(db, telegramId=new_cuid())
    notify(db, [NotifyInput(user.id, "SYSTEM", "Упадёт", key="w:3")], NotifyOptions(now=UTC, urgent=True))

    def explode(chat: str, message: OutgoingMessage) -> None:
        raise RuntimeError("сеть недоступна")

    first = process_deliveries(db, Senders(telegram=explode), now=UTC + timedelta(minutes=2), limit=50, gap_ms=0)
    assert first.retried == 1
    delivery = db.execute(select(NotificationDeliveries).where(NotificationDeliveries.userId == user.id)).scalar_one()
    assert delivery.attempts == 1 and delivery.status.value == "PENDING"
    assert delivery.scheduledAt == UTC + timedelta(minutes=2, seconds=120)

    # Ещё две попытки — и FAILED.
    for minute in (6, 20):
        process_deliveries(db, Senders(telegram=explode), now=UTC + timedelta(minutes=minute), limit=50, gap_ms=0)
    db.refresh(delivery)
    assert delivery.attempts == 3 and delivery.status.value == "FAILED"
    assert delivery.error == "сеть недоступна"


def test_worker_push_and_dead_subscription(db: Session) -> None:
    user = make_user(db)
    db.add(PushSubscriptions(id=new_cuid(), userId=user.id, endpoint="https://push.example/1", p256dh="p", auth="a"))
    db.flush()
    notify(db, [NotifyInput(user.id, "SYSTEM", "Пуш", key="w:4")], NotifyOptions(now=UTC, urgent=True))
    got: list[str] = []

    class Gone(Exception):
        status_code = 410

    def push(target: object, message: OutgoingMessage) -> None:
        got.append(message.title)
        raise Gone()

    result = process_deliveries(db, Senders(push=push), now=UTC + timedelta(minutes=2), limit=50, gap_ms=0)
    assert result.skipped == 1 and got == ["Пуш"]
    assert db.execute(select(PushSubscriptions).where(PushSubscriptions.userId == user.id)).first() is None


def test_worker_hook_keeps_after_read(db: Session) -> None:
    user = make_user(db, telegramId=new_cuid())
    notify(db, [NotifyInput(user.id, "SELECTION", "Опрос", key="arrival:1")], NotifyOptions(now=UTC, urgent=True))
    mark_read(db, user.id, None)
    sent: list[str] = []
    hooks = WorkerHooks(keep_after_read=lambda key: key == "arrival:1")
    result = process_deliveries(
        db,
        Senders(telegram=lambda chat, message: sent.append(message.title)),
        now=UTC + timedelta(minutes=2),
        limit=50,
        gap_ms=0,
        hooks=hooks,
    )
    assert result.sent == 1 and sent == ["Опрос"]


def test_telegram_sender_texts_and_buttons() -> None:
    message = OutgoingMessage("Заголовок <b>", "строка & текст", "/cabinet/messages")
    base = "https://sha.example"
    assert telegram_text(message, base) == "<b>Заголовок &lt;b&gt;</b>\n\nстрока &amp; текст"
    assert telegram_text(message, "http://localhost:8000").endswith("http://localhost:8000/cabinet/messages")

    def first_button(markup: dict[str, object] | None) -> dict[str, Any]:
        assert markup is not None
        keyboard: Any = markup["inline_keyboard"]
        return dict(keyboard[0][0])

    assert first_button(telegram_button(message, base))["text"] == "Открыть"
    iv = first_button(telegram_button(OutgoingMessage("x", None, "/cabinet/interview"), base))
    assert iv["callback_data"] == "ivc:menu"
    slot = first_button(telegram_button(OutgoingMessage("x", None, "/staff/interviews?botSlot=abc"), base))
    assert slot["callback_data"] == "iv:slot:abc"
    arrival = first_button(telegram_button(OutgoingMessage("x", None, None, arrival_notification_id="n1"), base))
    assert "web_app" in arrival


def test_notifications_api(db: Session) -> None:
    user = make_user(db, telegramId=new_cuid())
    notify(db, [NotifyInput(user.id, "SYSTEM", "Первое", key="api:1")], NotifyOptions(now=UTC, urgent=True))
    token = start_session(db, user.id, Response(), secure=False)
    client = client_for(db)
    client.cookies.set(COOKIE, token)

    inbox = client.get("/api/notifications")
    assert inbox.status_code == 200 and inbox.json()["unread"] == 1
    assert client.post("/api/notifications/read", json={}).json() == {"ok": True}
    assert client.get("/api/notifications").json()["unread"] == 0

    prefs = client.get("/api/notifications/preferences").json()
    assert prefs["telegram"] == {"linked": True, "username": None}
    assert prefs["pushDevices"] == 0
    assert len(prefs["rows"]) == 3

    saved = client.post(
        "/api/notifications/preferences", json={"channel": "PUSH", "category": "MESSAGES", "enabled": False}
    )
    assert saved.json() == {"ok": True}
    rows = {row["category"]: row["channels"] for row in client.get("/api/notifications/preferences").json()["rows"]}
    assert rows["MESSAGES"]["PUSH"] is False


def test_materializers_and_job_registry(db: Session) -> None:
    season = make_season(db)
    now = utcnow()
    stage = Stages(
        id=new_cuid(),
        seasonId=season.id,
        kind="APPLICATION",
        title="Анкета",
        order=1,
        mode="AUTO",
        opensAt=now - timedelta(days=1),
        closesAt=now + timedelta(hours=12),
        createdAt=now,
        updatedAt=now,
    )
    db.add(stage)
    newcomer = make_user(db, createdAt=now - timedelta(days=2))
    late = make_user(db, createdAt=now + timedelta(days=1))
    db.flush()

    assert materialize_stage_open(db, now) == 1
    assert materialize_stage_open(db, now) == 0
    # Напоминание о дедлайне получают оба, кто ещё не отправил анкету.
    assert materialize_application_deadline(db, now) == 2
    assert materialize_application_deadline(db, now) == 0

    keys = db.execute(select(Notifications.key).where(Notifications.userId == newcomer.id)).scalars().all()
    assert any(key and key.startswith("stage-open:") for key in keys)
    assert any(key and key.startswith("application-deadline:") for key in keys)
    late_keys = db.execute(select(Notifications.key).where(Notifications.userId == late.id)).scalars().all()
    assert late_keys and all(key and key.startswith("application-deadline:") for key in late_keys)

    register_default_jobs()
    results = run_jobs(db, now)
    assert "stage-open" in results and "application-deadline" in results
