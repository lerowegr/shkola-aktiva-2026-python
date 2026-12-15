"""Время Москвы.

В базе время хранится как naive UTC. Показываем и вводим его только по
Москве: сервер может стоять в другом поясе, а кандидат и организатор живут
по московскому времени.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

MSK = ZoneInfo("Europe/Moscow")
UTC = UTC

_WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
_MONTHS = [
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
]


def as_utc(value: datetime | str | date) -> datetime:
    """Приводит значение к aware UTC. Naive считается UTC, как в базе."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if isinstance(value, date) and not isinstance(value, datetime):
        value = datetime(value.year, value.month, value.day)
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def to_msk(value: datetime | str | date) -> datetime:
    return as_utc(value).astimezone(MSK)


def msk_time(value: datetime | str | date) -> str:
    """«14:05»."""
    return to_msk(value).strftime("%H:%M")


def msk_day(value: datetime | str | date) -> str:
    """«понедельник, 14 октября»."""
    msk = to_msk(value)
    return f"{_WEEKDAYS[msk.weekday()]}, {msk.day} {_MONTHS[msk.month - 1]}"


def msk_date(value: datetime | str | date) -> str:
    """«14 октября»."""
    msk = to_msk(value)
    return f"{msk.day} {_MONTHS[msk.month - 1]}"


def msk_day_key(value: datetime | str | date) -> str:
    """Ключ дня «2026-10-14» (формат en-CA, как в исходнике)."""
    return to_msk(value).strftime("%Y-%m-%d")


def msk_is_today(value: datetime | str | date, now: datetime | None = None) -> bool:
    return msk_day_key(value) == msk_day_key(now or datetime.now(UTC))


def msk_format(value: datetime | str | date, pattern: str) -> str:
    """Подмножество токенов date-fns, используемое проектом, по Москве."""
    msk = to_msk(value)
    tokens = {
        "yyyy": f"{msk.year:04d}",
        "yy": f"{msk.year % 100:02d}",
        "MMMM": _MONTHS[msk.month - 1],
        "MMM": _MONTHS[msk.month - 1][:3],
        "MM": f"{msk.month:02d}",
        "M": str(msk.month),
        "dd": f"{msk.day:02d}",
        "d": str(msk.day),
        "HH": f"{msk.hour:02d}",
        "H": str(msk.hour),
        "mm": f"{msk.minute:02d}",
        "m": str(msk.minute),
        "EEEE": _WEEKDAYS[msk.weekday()],
        "EEE": _WEEKDAYS[msk.weekday()][:2],
    }
    result, index = [], 0
    keys = sorted(tokens, key=len, reverse=True)
    while index < len(pattern):
        if pattern[index] == "'":
            end = pattern.find("'", index + 1)
            if end == -1:
                result.append("'")
                index += 1
            else:
                result.append(pattern[index + 1 : end])
                index = end + 1
            continue
        for key in keys:
            if pattern.startswith(key, index):
                result.append(tokens[key])
                index += len(key)
                break
        else:
            result.append(pattern[index])
            index += 1
    return "".join(result)


def msk_input_value(value: str | datetime | None) -> str:
    """Значение для <input type="datetime-local">: московское стенное время."""
    if not value:
        return ""
    return msk_format(value, "yyyy-MM-dd'T'HH:mm")


def msk_from_input(value: str) -> str | None:
    """«2026-10-15T23:59» из поля → ISO UTC, как делал старый сервер."""
    from app.core.serialization import js_iso

    match = __import__("re").match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})", value)
    if not match:
        return None
    year, month, day, hour, minute = map(int, match.groups())
    return js_iso(datetime(year, month, day, hour, minute, tzinfo=MSK))


def utcnow() -> datetime:
    """Naive UTC для записи в базу."""
    return datetime.now(UTC).replace(tzinfo=None)
