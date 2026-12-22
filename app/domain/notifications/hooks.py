"""Подключение доменных проверок к разносчику уведомлений."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.domain.interviews import interview_invite_is_current, interview_reminder_is_current
from app.domain.notifications.worker import WorkerHooks
from app.domain.participation import (
    arrival_poll_path,
    is_arrival_poll_key,
    participation_notification,
    participation_notification_is_current,
)
from app.models import Notifications


def build_worker_hooks(session: Session) -> WorkerHooks:
    """Проверки актуальности и специальные адреса/вложения для worker."""

    def keep_after_read(key: str | None, channel: str) -> bool:
        if participation_notification(key):
            return True
        return channel == "TELEGRAM" and is_arrival_poll_key(key)

    def message_url(notification: Notifications) -> str | None:
        if is_arrival_poll_key(notification.key):
            return arrival_poll_path(notification.id)
        return notification.url

    def arrival_notification_id(notification: Notifications, channel: str) -> str | None:
        if channel == "TELEGRAM" and is_arrival_poll_key(notification.key):
            return notification.id
        return None

    def attachment(key: str | None) -> str | None:
        match = participation_notification(key)
        if match and match.group(2) == "invite":
            return "parentConsent"
        return None

    def reminder_current(key: str | None, now: datetime) -> bool:
        return interview_reminder_is_current(session, key, now)

    def invite_current(key: str | None, user_id: str, now: datetime) -> bool:
        return interview_invite_is_current(session, key, user_id, now)

    def participation_current(key: str | None, user_id: str, now: datetime) -> bool:
        match = participation_notification(key)
        if match is None:
            return True
        return participation_notification_is_current(session, match, user_id, now)

    return WorkerHooks(
        keep_after_read_channel=keep_after_read,
        message_url=message_url,
        arrival_notification_id=arrival_notification_id,
        attachment=attachment,
        reminder_current=reminder_current,
        invite_current=invite_current,
        participation_current=participation_current,
    )
