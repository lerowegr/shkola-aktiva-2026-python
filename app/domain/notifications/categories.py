"""Категории уведомлений и что включено по умолчанию.

Колокольчик не выключается: это журнал того, что происходило с человеком,
и к нему привязаны остальные доставки. Выключаются внешние каналы.
"""

from __future__ import annotations

from typing import Any, Literal

ExternalChannel = Literal["TELEGRAM", "PUSH"]

EXTERNAL_CHANNELS: tuple[ExternalChannel, ...] = ("TELEGRAM", "PUSH")


def value(item: Any) -> str:
    """Строковое значение enum или обычной строки."""
    return str(item.value) if hasattr(item, "value") else str(item)


CATEGORIES: dict[str, dict[str, Any]] = {
    "SELECTION": {
        "label": "Отбор",
        "description": "Открытие этапов, дедлайны и результаты",
        "staffOnly": False,
        "defaults": {"TELEGRAM": True, "PUSH": True},
    },
    "MESSAGES": {
        "label": "Сообщения",
        "description": "Ответы организаторов и новые сообщения",
        "staffOnly": False,
        "defaults": {"TELEGRAM": True, "PUSH": True},
    },
    "REVIEW": {
        "label": "Анкеты на проверку",
        "description": "Вам назначили анкету",
        "staffOnly": True,
        "defaults": {"TELEGRAM": False, "PUSH": False},
    },
    "SYSTEM": {
        "label": "Важное",
        "description": "Объявления организаторов",
        "staffOnly": False,
        "defaults": {"TELEGRAM": True, "PUSH": True},
    },
}


def channel_enabled(prefs: list[Any], channel: str, category: Any) -> bool:
    """Явная настройка или значение по умолчанию."""
    category_key = value(category)
    for pref in prefs:
        if value(pref.channel) == channel and value(pref.category) == category_key:
            return bool(pref.enabled)
    return bool(CATEGORIES[category_key]["defaults"][channel])
