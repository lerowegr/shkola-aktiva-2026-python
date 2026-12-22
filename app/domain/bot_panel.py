"""Состояние панели бота и защита от повторной обработки Telegram-сообщений.

Панель хранится в таблице settings под тем же ключом, что и в исходном боте:
``bot-interview-panel:<actorId>`` для мастера и
``bot-candidate-interview-panel:<userId>`` для кандидата. В данных только
``chatId`` и ``messageId``. Для входящих сообщений кандидата ключ
``bot-incoming-message:<chatId>:<messageId>`` в той же таблице делает
обработку идемпотентной даже после перезапуска процесса: повторный update
не создаёт второе сообщение в переписке и не перезаписывает скан.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.models import Settings

PANEL_PREFIX = "bot-interview-panel:"
CANDIDATE_PANEL_PREFIX = "bot-candidate-interview-panel:"
INCOMING_MESSAGE_PREFIX = "bot-incoming-message:"

DEDUP_MAX_SIZE = 4096
DEDUP_TTL = timedelta(hours=1)


@dataclass(frozen=True)
class PanelState:
    chat_id: int
    message_id: int


def panel_key(actor_id: str) -> str:
    return f"{PANEL_PREFIX}{actor_id}"


def candidate_panel_key(user_id: str) -> str:
    return f"{CANDIDATE_PANEL_PREFIX}{user_id}"


def incoming_message_key(chat_id: int, message_id: int) -> str:
    return f"{INCOMING_MESSAGE_PREFIX}{chat_id}:{message_id}"


def _int_value(value: Any, *, positive: bool = False) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if positive and value <= 0:
        return None
    return value


def load_bot_panel(session: Session, key: str) -> PanelState | None:
    row = session.get(Settings, key)
    if row is None or not isinstance(row.data, dict):
        return None
    chat_id = _int_value(row.data.get("chatId"))
    message_id = _int_value(row.data.get("messageId"), positive=True)
    if chat_id is None or message_id is None:
        return None
    return PanelState(chat_id=chat_id, message_id=message_id)


def save_bot_panel(session: Session, key: str, state: PanelState, now: datetime | None = None) -> None:
    moment = now or utcnow()
    data: dict[str, Any] = {"chatId": state.chat_id, "messageId": state.message_id}
    row = session.get(Settings, key)
    if row is None:
        session.add(Settings(id=key, data=data, updatedAt=moment))
    else:
        row.data = data
        row.updatedAt = moment
    session.commit()


def incoming_message_seen(session: Session, chat_id: int, message_id: int) -> bool:
    return session.get(Settings, incoming_message_key(chat_id, message_id)) is not None


def claim_incoming_message(session: Session, chat_id: int, message_id: int, now: datetime | None = None) -> bool:
    """Занять ключ Telegram-сообщения. False — сообщение уже обработано."""
    moment = now or utcnow()
    statement = (
        insert(Settings)
        .values(
            id=incoming_message_key(chat_id, message_id),
            data={"kind": "telegram-message", "chatId": chat_id, "messageId": message_id},
            updatedAt=moment,
        )
        .on_conflict_do_nothing(index_elements=[Settings.id])
        .returning(Settings.id)
    )
    return session.execute(statement).scalar_one_or_none() is not None


class UpdateDeduplicator:
    """LRU/TTL по update_id в памяти одного процесса.

    Telegram повторяет update при таймауте; обработчик пропускает уже
    виденный update_id. При перезапуске память пуста, поэтому побочные
    эффекты дополнительно идемпотентны на уровне БД.
    """

    def __init__(
        self,
        max_size: int = DEDUP_MAX_SIZE,
        ttl: timedelta = DEDUP_TTL,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._max_size = max(1, max_size)
        self._ttl_seconds = max(0.0, ttl.total_seconds())
        self._clock = clock or time.monotonic
        self._seen: OrderedDict[int, float] = OrderedDict()
        self._lock = threading.Lock()

    def is_duplicate(self, update_id: int, now: float | None = None) -> bool:
        moment = self._clock() if now is None else now
        with self._lock:
            cutoff = moment - self._ttl_seconds
            for seen_id, seen_at in list(self._seen.items()):
                if seen_at > cutoff:
                    break
                del self._seen[seen_id]
            if update_id in self._seen:
                self._seen.move_to_end(update_id)
                return True
            self._seen[update_id] = moment
            while len(self._seen) > self._max_size:
                self._seen.popitem(last=False)
            return False

    def clear(self) -> None:
        with self._lock:
            self._seen.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._seen)


UpdateDeduper = UpdateDeduplicator
