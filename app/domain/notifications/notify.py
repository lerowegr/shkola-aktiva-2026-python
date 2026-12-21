"""Единственный вход для уведомлений.

Колокольчик пишется сразу. Telegram и пуш ставятся в очередь и уходят
разносчиком через минуту, если человек не прочитал на сайте. Функция
никогда не бросает наружу: уведомление не отменяет действие.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.notifications.categories import EXTERNAL_CHANNELS, channel_enabled
from app.domain.notifications.schedule import delivery_time
from app.models import (
    NotificationDeliveries,
    NotificationPreferences,
    Notifications,
    PushSubscriptions,
    Users,
    Userstatus,
)

logger = logging.getLogger("sha.notifications")


@dataclass(frozen=True)
class NotifyInput:
    user_id: str
    category: str
    title: str
    body: str | None = None
    url: str | None = None
    key: str | None = None
    arrival_options: tuple[str, ...] | None = None


@dataclass(frozen=True)
class NotifyOptions:
    urgent: bool = False
    now: datetime | None = None
    deliver_at: datetime | None = None
    force_telegram: bool = False
    telegram_only: bool = False


def enqueue_notifications(session: Session, inputs: list[NotifyInput], options: NotifyOptions | None = None) -> int:
    """Записывает уведомления и доставки. Можно вызвать внутри чужой транзакции."""
    options = options or NotifyOptions()
    if not inputs:
        return 0
    now = options.now or utcnow()

    values = []
    for item in inputs:
        row: dict[str, Any] = {
            "id": new_cuid(),
            "userId": item.user_id,
            "category": item.category,
            "title": item.title,
            "body": item.body,
            "url": item.url,
            "key": item.key,
        }
        if item.arrival_options is not None:
            row["arrivalOptions"] = list(item.arrival_options)
        values.append(row)

    created = session.execute(
        insert(Notifications)
        .values(values)
        .on_conflict_do_nothing(index_elements=[Notifications.userId, Notifications.key])
        .returning(Notifications.id, Notifications.userId, Notifications.category)
    ).all()
    if not created:
        return 0

    user_ids = {row.userId for row in created}
    people = session.execute(
        select(Users.id, Users.telegramId).where(Users.id.in_(user_ids), Users.status == Userstatus.ACTIVE)
    ).all()
    active = {row.id: row.telegramId for row in people}
    prefs = (
        session.execute(select(NotificationPreferences).where(NotificationPreferences.userId.in_(user_ids)))
        .scalars()
        .all()
    )
    push_users = set(
        session.execute(
            select(PushSubscriptions.userId)
            .where(PushSubscriptions.userId.in_(user_ids))
            .group_by(PushSubscriptions.userId)
        )
        .scalars()
        .all()
    )

    scheduled_at = options.deliver_at or delivery_time(now, urgent=options.urgent)
    deliveries: list[dict[str, Any]] = []
    for created_row in created:
        user_id = created_row.userId
        if user_id not in active:
            continue
        own_prefs = [pref for pref in prefs if pref.userId == user_id]
        for channel in EXTERNAL_CHANNELS:
            if options.telegram_only and channel != "TELEGRAM":
                continue
            if channel == "TELEGRAM" and options.force_telegram:
                if active[user_id] is None:
                    continue
            elif not channel_enabled(own_prefs, channel, created_row.category):
                continue
            available = active[user_id] is not None if channel == "TELEGRAM" else user_id in push_users
            if not available:
                continue
            deliveries.append(
                {
                    "id": new_cuid(),
                    "notificationId": created_row.id,
                    "userId": user_id,
                    "channel": channel,
                    "scheduledAt": scheduled_at,
                }
            )

    if deliveries:
        session.execute(
            insert(NotificationDeliveries)
            .values(deliveries)
            .on_conflict_do_nothing(
                index_elements=[NotificationDeliveries.notificationId, NotificationDeliveries.channel]
            )
        )
    return len(created)


def notify(session: Session, inputs: list[NotifyInput], options: NotifyOptions | None = None) -> int:
    """Уведомления в отдельной транзакции; ошибка логируется и не мешает действию."""
    if not inputs:
        return 0
    try:
        count = enqueue_notifications(session, inputs, options)
        session.commit()
        return count
    except Exception:
        session.rollback()
        logger.exception("Не удалось создать уведомления")
        return 0
