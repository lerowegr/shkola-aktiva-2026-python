"""Колокольчик, отметки прочтения и настройки каналов."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.domain.notifications.categories import CATEGORIES, EXTERNAL_CHANNELS, channel_enabled, value
from app.models import NotificationPreferences, Notifications, PushSubscriptions

INBOX_LIMIT = 20


def read_inbox(session: Session, user_id: str) -> dict[str, Any]:
    rows = (
        session.execute(
            select(Notifications)
            .where(Notifications.userId == user_id)
            .order_by(Notifications.createdAt.desc())
            .limit(INBOX_LIMIT)
        )
        .scalars()
        .all()
    )
    unread = session.execute(
        select(func.count())
        .select_from(Notifications)
        .where(Notifications.userId == user_id, Notifications.readAt.is_(None))
    ).scalar_one()

    return {
        "items": [
            {
                "id": row.id,
                "category": row.category,
                "title": row.title,
                "body": row.body,
                "url": row.url,
                "read": row.readAt is not None,
                "createdAt": row.createdAt,
            }
            for row in rows
        ],
        "unread": unread,
    }


def mark_read(session: Session, user_id: str, ids: list[str] | None) -> None:
    statement = update(Notifications).where(Notifications.userId == user_id, Notifications.readAt.is_(None))
    if ids:
        statement = statement.where(Notifications.id.in_(ids))
    session.execute(statement.values(readAt=utcnow()))


def read_preferences(session: Session, user_id: str, is_staff: bool) -> list[dict[str, Any]]:
    prefs = (
        session.execute(select(NotificationPreferences).where(NotificationPreferences.userId == user_id))
        .scalars()
        .all()
    )

    result = []
    for category, meta in CATEGORIES.items():
        if meta["staffOnly"] and not is_staff:
            continue
        result.append(
            {
                "category": category,
                "label": meta["label"],
                "description": meta["description"],
                "channels": {channel: channel_enabled(list(prefs), channel, category) for channel in EXTERNAL_CHANNELS},
            }
        )
    return result


def set_preference(session: Session, user_id: str, channel: str, category: str, enabled: bool) -> None:
    session.execute(
        insert(NotificationPreferences)
        .values(
            id=__import__("app.core.ids", fromlist=["new_cuid"]).new_cuid(),
            userId=user_id,
            channel=channel,
            category=category,
            enabled=enabled,
        )
        .on_conflict_do_update(
            index_elements=[
                NotificationPreferences.userId,
                NotificationPreferences.channel,
                NotificationPreferences.category,
            ],
            set_={"enabled": enabled},
        )
    )


def push_device_count(session: Session, user_id: str) -> int:
    return session.execute(
        select(func.count()).select_from(PushSubscriptions).where(PushSubscriptions.userId == user_id)
    ).scalar_one()


__all__ = ["INBOX_LIMIT", "mark_read", "push_device_count", "read_inbox", "read_preferences", "set_preference", "value"]
