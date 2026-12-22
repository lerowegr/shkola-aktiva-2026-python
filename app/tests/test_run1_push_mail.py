from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any, Literal

import pytest
from pywebpush import WebPushException  # type: ignore[import-untyped]
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ids import new_cuid
from app.core.mail import send_mail
from app.core.time import utcnow
from app.domain.notifications import push_sender
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.notifications.push_sender import create_push_sender
from app.domain.notifications.worker import OutgoingMessage, PushError, PushTarget, Senders, process_deliveries
from app.models import (
    Deliverystatus,
    NotificationDeliveries,
    PushSubscriptions,
    Users,
    Userstatus,
)

UTC = datetime(2026, 10, 1, 12, 0)


@pytest.fixture
def fresh_settings() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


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


def test_create_push_sender_payload_and_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        push_sender,
        "get_settings",
        lambda: SimpleNamespace(vapid_public_key="", vapid_private_key="", vapid_subject=""),
    )
    assert create_push_sender() is None

    calls: list[dict[str, Any]] = []

    def fake_webpush(**kwargs: Any) -> None:
        calls.append(kwargs)

    monkeypatch.setattr(push_sender, "webpush", fake_webpush)
    sender = create_push_sender(" public ", " private ", " mailto:test@example.com ")
    assert sender is not None
    sender(
        PushTarget("https://push.example/1", "p256dh-key", "auth-key"),
        OutgoingMessage("Привет <мир>", "Текст", "/cabinet/interview"),
    )
    assert len(calls) == 1
    call = calls[0]
    assert call["subscription_info"] == {
        "endpoint": "https://push.example/1",
        "keys": {"p256dh": "p256dh-key", "auth": "auth-key"},
    }
    assert json.loads(call["data"]) == {"title": "Привет <мир>", "body": "Текст", "url": "/cabinet/interview"}
    assert call["vapid_private_key"] == "private"
    assert call["vapid_claims"] == {"sub": "mailto:test@example.com"}
    assert call["ttl"] == 86400

    def fail_gone(**kwargs: Any) -> None:
        raise WebPushException("gone", response=SimpleNamespace(status_code=410, text="gone"))

    monkeypatch.setattr(push_sender, "webpush", fail_gone)
    with pytest.raises(PushError) as exc_info:
        sender(PushTarget("https://push.example/1", "k", "a"), OutgoingMessage("x", None, None))
    assert exc_info.value.status_code == 410
    assert str(exc_info.value) == "Push: 410"

    def fail_server(**kwargs: Any) -> None:
        raise WebPushException("boom", response=SimpleNamespace(status_code=503, text="boom"))

    monkeypatch.setattr(push_sender, "webpush", fail_server)
    with pytest.raises(PushError) as server_error:
        sender(PushTarget("https://push.example/1", "k", "a"), OutgoingMessage("x", None, None))
    assert server_error.value.status_code == 503


def test_worker_deletes_subscription_via_real_push_sender(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    user = make_user(db)
    db.add(PushSubscriptions(id=new_cuid(), userId=user.id, endpoint="https://push.example/dead", p256dh="p", auth="a"))
    db.flush()
    notify(db, [NotifyInput(user.id, "SYSTEM", "Новость", key="push:dead")], NotifyOptions(now=UTC, urgent=True))
    monkeypatch.setattr(
        push_sender,
        "get_settings",
        lambda: SimpleNamespace(vapid_public_key="pub", vapid_private_key="priv", vapid_subject="mailto:x@y.z"),
    )

    def gone(**kwargs: Any) -> None:
        raise WebPushException("gone", response=SimpleNamespace(status_code=410, text="gone"))

    monkeypatch.setattr(push_sender, "webpush", gone)
    sender = create_push_sender()
    result = process_deliveries(db, Senders(push=sender), now=UTC + timedelta(minutes=2), gap_ms=0)
    assert result.skipped == 1
    assert result.failed == 0 and result.retried == 0
    assert db.execute(select(PushSubscriptions).where(PushSubscriptions.userId == user.id)).first() is None
    delivery = db.execute(select(NotificationDeliveries).where(NotificationDeliveries.userId == user.id)).scalar_one()
    assert delivery.status == Deliverystatus.SKIPPED
    assert delivery.error == "Подписки устарели"


def test_worker_push_server_error_is_not_swallowed(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    user = make_user(db)
    db.add(PushSubscriptions(id=new_cuid(), userId=user.id, endpoint="https://push.example/1", p256dh="p", auth="a"))
    db.flush()
    notify(db, [NotifyInput(user.id, "SYSTEM", "Новость", key="push:retry")], NotifyOptions(now=UTC, urgent=True))
    monkeypatch.setattr(
        push_sender,
        "get_settings",
        lambda: SimpleNamespace(vapid_public_key="pub", vapid_private_key="priv", vapid_subject=""),
    )

    def fail(**kwargs: Any) -> None:
        raise WebPushException("boom", response=SimpleNamespace(status_code=500, text="boom"))

    monkeypatch.setattr(push_sender, "webpush", fail)
    sender = create_push_sender()
    result = process_deliveries(db, Senders(push=sender), now=UTC + timedelta(minutes=2), gap_ms=0)
    assert result.retried == 1 and result.skipped == 0 and result.failed == 0
    assert db.execute(select(PushSubscriptions).where(PushSubscriptions.userId == user.id)).scalar_one() is not None
    delivery = db.execute(select(NotificationDeliveries).where(NotificationDeliveries.userId == user.id)).scalar_one()
    assert delivery.status == Deliverystatus.PENDING
    assert delivery.attempts == 1
    assert delivery.error == "Push: 500"
    assert delivery.scheduledAt == UTC + timedelta(minutes=2, seconds=120)


def test_send_mail_without_smtp_logs(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, fresh_settings: None
) -> None:
    monkeypatch.setenv("SMTP_URL", "   ")
    get_settings.cache_clear()
    with caplog.at_level(logging.INFO, logger="sha.mail"):
        send_mail("anna@example.com", "Тема", "Текст письма")
    assert "[письмо] кому: anna@example.com" in caplog.text
    assert "[письмо] тема: Тема" in caplog.text
    assert "Текст письма" in caplog.text


def test_send_mail_strips_mail_from_and_propagates_errors(
    monkeypatch: pytest.MonkeyPatch, fresh_settings: None
) -> None:
    created: list[FakeSMTP] = []

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: float | None = None) -> None:
            self.host, self.port = host, port
            self.tls = False
            self.login_args: tuple[str, str] | None = None
            self.message: Any = None
            created.append(self)

        def __enter__(self) -> FakeSMTP:
            return self

        def __exit__(self, *args: object) -> Literal[False]:
            return False

        def starttls(self) -> None:
            self.tls = True

        def login(self, username: str, password: str) -> None:
            self.login_args = (username, password)

        def send_message(self, message: Any) -> None:
            self.message = message

    monkeypatch.setattr("app.core.mail.smtplib.SMTP", FakeSMTP)
    monkeypatch.setenv("SMTP_URL", " smtp://user:pass@mail.example:587 ")
    monkeypatch.setenv("MAIL_FROM", "  Школа Актива <custom@example.com>  ")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    get_settings.cache_clear()
    send_mail("anna@example.com", "Тема", "Текст")
    assert len(created) == 1
    smtp = created[0]
    assert (smtp.host, smtp.port) == ("mail.example", 587)
    assert smtp.tls is True and smtp.login_args == ("user", "pass")
    assert smtp.message["From"] == "Школа Актива <custom@example.com>"
    assert smtp.message["To"] == "anna@example.com"
    assert smtp.message["Subject"] == "Тема"
    assert "Текст" in smtp.message.get_content()

    monkeypatch.setenv("MAIL_FROM", "   ")
    get_settings.cache_clear()
    send_mail("anna@example.com", "Тема", "Текст")
    assert created[-1].message["From"] == "Школа Актива <no-reply@example.com>"

    class FailingSMTP(FakeSMTP):
        def send_message(self, message: Any) -> None:
            raise RuntimeError("SMTP недоступен")

    monkeypatch.setattr("app.core.mail.smtplib.SMTP", FailingSMTP)
    with pytest.raises(RuntimeError, match="SMTP недоступен"):
        send_mail("anna@example.com", "Тема", "Текст")
