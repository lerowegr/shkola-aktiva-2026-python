"""Разносчик уведомлений во внешние каналы.

Берёт созревшие доставки и шлёт. Повтор, пропуск и удаление мёртвых подписок
проверяются тестом без сети: отправители приходят снаружи. Захват доставки —
условным обновлением: два прохода не отправят одно дважды.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.models import (
    Deliverystatus,
    NotificationDeliveries,
    Notifications,
    PushSubscriptions,
    Users,
    Userstatus,
)

logger = logging.getLogger("sha.notifications")

MAX_ATTEMPTS = 3
TELEGRAM_GAP_MS = 40


@dataclass(frozen=True)
class OutgoingMessage:
    title: str
    body: str | None
    url: str | None
    arrival_notification_id: str | None = None
    attachment: str | None = None


@dataclass(frozen=True)
class PushTarget:
    endpoint: str
    p256dh: str
    auth: str


class PushError(Exception):
    """Ошибка push-провайдера: статус нужен разносчику для удаления подписки."""

    status_code: int | None = None

    def __init__(self, message: str = "Ошибка push-провайдера", status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class Senders:
    telegram: Callable[[str, OutgoingMessage], None] | None = None
    push: Callable[[PushTarget, OutgoingMessage], None] | None = None


@dataclass
class WorkerHooks:
    """Точки, которые заполняют доменные тикеты (15, 18), не создавая циклов."""

    keep_after_read: Callable[[str | None], bool] = lambda key: False
    # Каналу важно знать, прочитан ли опрос приезда: его кнопка живёт только в Telegram.
    keep_after_read_channel: Callable[[str | None, str], bool] | None = None
    message_url: Callable[[Notifications], str | None] = lambda notification: notification.url
    arrival_notification_id: Callable[[Notifications, str], str | None] = lambda notification, channel: None
    attachment: Callable[[str | None], str | None] = lambda key: None
    reminder_current: Callable[[str | None, datetime], bool] = lambda key, now: True
    invite_current: Callable[[str | None, str, datetime], bool] = lambda key, user_id, now: True
    participation_current: Callable[[str | None, str, datetime], bool] = lambda key, user_id, now: True


@dataclass
class WorkerResult:
    sent: int = 0
    skipped: int = 0
    failed: int = 0
    retried: int = 0


def process_deliveries(
    session: Session,
    senders: Senders,
    *,
    now: datetime | None = None,
    limit: int = 50,
    gap_ms: int = TELEGRAM_GAP_MS,
    hooks: WorkerHooks | None = None,
) -> WorkerResult:
    now = now or utcnow()
    hooks = hooks or WorkerHooks()
    result = WorkerResult()

    due = session.execute(
        select(NotificationDeliveries, Notifications, Users)
        .join(Notifications, Notifications.id == NotificationDeliveries.notificationId)
        .join(Users, Users.id == NotificationDeliveries.userId)
        .where(NotificationDeliveries.status == Deliverystatus.PENDING, NotificationDeliveries.scheduledAt <= now)
        .order_by(NotificationDeliveries.scheduledAt)
        .limit(limit)
    ).all()

    for delivery, notification, user in due:
        previous_attempts = delivery.attempts
        claimed = session.execute(
            update(NotificationDeliveries)
            .where(
                NotificationDeliveries.id == delivery.id,
                NotificationDeliveries.status == Deliverystatus.PENDING,
                NotificationDeliveries.attempts == previous_attempts,
            )
            .values(attempts=previous_attempts + 1)
        )
        if not (claimed.rowcount if isinstance(claimed, CursorResult) else 0):
            session.commit()
            continue
        session.commit()

        attempt = previous_attempts + 1
        channel = delivery.channel.value

        delivery_id = delivery.id

        def skip(reason: str, delivery_id: str = delivery_id) -> None:
            session.execute(
                update(NotificationDeliveries)
                .where(NotificationDeliveries.id == delivery_id)
                .values(status=Deliverystatus.SKIPPED, error=reason)
            )
            session.commit()
            result.skipped += 1

        keep_after_read = (
            hooks.keep_after_read_channel(notification.key, channel)
            if hooks.keep_after_read_channel is not None
            else hooks.keep_after_read(notification.key)
        )
        if notification.readAt is not None and not keep_after_read:
            skip("Прочитано на сайте раньше")
            continue
        if user.status != Userstatus.ACTIVE:
            skip("Доступ закрыт")
            continue
        if not hooks.reminder_current(notification.key, now):
            skip("Напоминание о записи больше не актуально")
            continue
        if not hooks.invite_current(notification.key, delivery.userId, now):
            skip("Приглашение на собеседование больше не актуально")
            continue
        if not hooks.participation_current(notification.key, delivery.userId, now):
            skip("Приглашение или напоминание об анкете участия больше не актуально")
            continue

        message = OutgoingMessage(
            title=notification.title,
            body=notification.body,
            url=hooks.message_url(notification),
            arrival_notification_id=hooks.arrival_notification_id(notification, channel),
            attachment=hooks.attachment(notification.key),
        )

        try:
            if channel == "TELEGRAM":
                if senders.telegram is None:
                    skip("Бот не настроен")
                    continue
                if not user.telegramId:
                    skip("Telegram не привязан")
                    continue
                senders.telegram(user.telegramId, message)
                if gap_ms:
                    time.sleep(gap_ms / 1000)
            else:
                if senders.push is None:
                    skip("Пуши не настроены")
                    continue
                targets = (
                    session.execute(select(PushSubscriptions).where(PushSubscriptions.userId == delivery.userId))
                    .scalars()
                    .all()
                )
                if not targets:
                    skip("Нет подписки на пуши")
                    continue
                delivered = 0
                last_error: Exception | None = None
                for target in targets:
                    try:
                        senders.push(PushTarget(target.endpoint, target.p256dh, target.auth), message)
                        delivered += 1
                    except Exception as error:  # noqa: BLE001 - статус решает, жива ли подписка
                        status = getattr(error, "status_code", None)
                        if status in (404, 410):
                            # Подписку уже могли удалить параллельно: ошибку удаления
                            # не превращаем в повтор всей доставки.
                            try:
                                with session.begin_nested():
                                    session.execute(delete(PushSubscriptions).where(PushSubscriptions.id == target.id))
                            except Exception:  # noqa: BLE001 - мёртвую подписку удалим позже
                                logger.warning("Не удалось удалить просроченную push-подписку %s", target.id)
                        else:
                            last_error = error
                if delivered == 0:
                    if last_error:
                        raise last_error
                    skip("Подписки устарели")
                    continue

            session.execute(
                update(NotificationDeliveries)
                .where(NotificationDeliveries.id == delivery.id)
                .values(status=Deliverystatus.SENT, sentAt=now, error=None)
            )
            session.commit()
            result.sent += 1
        except Exception as error:  # noqa: BLE001 - любая ошибка отправителя = повтор
            text = str(error)[:500]
            if attempt >= MAX_ATTEMPTS:
                session.execute(
                    update(NotificationDeliveries)
                    .where(NotificationDeliveries.id == delivery.id)
                    .values(status=Deliverystatus.FAILED, error=text)
                )
                result.failed += 1
            else:
                session.execute(
                    update(NotificationDeliveries)
                    .where(NotificationDeliveries.id == delivery.id)
                    .values(error=text, scheduledAt=now + timedelta(minutes=attempt * 2))
                )
                result.retried += 1
            session.commit()
            logger.warning("Доставка %s не удалась: %s", delivery.id, text)

    return result
