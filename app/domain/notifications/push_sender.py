"""Отправка Web Push через VAPID."""

from __future__ import annotations

import json
from collections.abc import Callable

from pywebpush import WebPushException, webpush  # type: ignore[import-untyped]

from app.core.config import get_settings
from app.domain.notifications.worker import OutgoingMessage, PushError, PushTarget


def create_push_sender(
    public_key: str | None = None, private_key: str | None = None, subject: str | None = None
) -> Callable[[PushTarget, OutgoingMessage], None] | None:
    settings = get_settings()
    public_key = (public_key or settings.vapid_public_key or "").strip()
    private_key = (private_key or settings.vapid_private_key or "").strip()
    if not public_key or not private_key:
        return None
    subject = subject or settings.vapid_subject
    options = {"sub": subject}

    def send(target: PushTarget, message: OutgoingMessage) -> None:
        payload = json.dumps({"title": message.title, "body": message.body, "url": message.url})
        try:
            webpush(
                subscription_info={"endpoint": target.endpoint, "keys": {"p256dh": target.p256dh, "auth": target.auth}},
                data=payload,
                vapid_private_key=private_key,
                vapid_claims=dict(options),
                ttl=24 * 60 * 60,
            )
        except WebPushException as error:
            response = getattr(error, "response", None)
            status = getattr(response, "status_code", None)
            raise PushError(f"Push: {status or 'ошибка'}") from error

    return send
