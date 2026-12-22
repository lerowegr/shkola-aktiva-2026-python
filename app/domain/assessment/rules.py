"""Центр оценки: чистые правила раскладки, снимка места и записи."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from app.core.serialization import js_iso
from app.core.time import as_utc, msk_day_key

AssessmentAnswerKind = Literal["GOING", "RESERVE", "CANT"]
ASSESSMENT_CHANGE = timedelta(hours=2)
ANSWER_LABEL = {"GOING": "Буду", "RESERVE": "Резервный день", "CANT": "Не смогут"}


def value_of(item: Any) -> Any:
    return item.value if hasattr(item, "value") else item


def balance(groups: list[dict[str, Any]], candidates: list[str]) -> dict[str, str]:
    """Разложить кандидатов поровну: каждый следующий — в самую маленькую группу."""
    sizes = [{"id": group["id"], "size": int(group["size"])} for group in groups]
    placed: dict[str, str] = {}
    if not sizes:
        return placed
    for candidate in candidates:
        target = sizes[0]
        for group in sizes:
            if group["size"] < target["size"]:
                target = group
        target["size"] += 1
        placed[candidate] = target["id"]
    return placed


def place_of(group: dict[str, Any]) -> dict[str, str | None]:
    starts = group.get("startsAt")
    return {
        "building": (group.get("building") or "").strip() or None,
        "room": (group.get("room") or "").strip() or None,
        "startsAt": js_iso(starts) if starts else None,
        "note": (group.get("note") or "").strip() or None,
    }


def read_place(raw: Any) -> dict[str, str | None] | None:
    if not isinstance(raw, dict):
        return None

    def field(key: str) -> str | None:
        value = raw.get(key)
        return value if isinstance(value, str) and value else None

    return {"building": field("building"), "room": field("room"), "startsAt": field("startsAt"), "note": field("note")}


def place_changed(notified: Any, current: dict[str, str | None]) -> bool:
    old = read_place(notified)
    if old is None:
        return False
    return old != current


def place_problem(place: dict[str, str | None]) -> str | None:
    if not place.get("building") and not place.get("room"):
        return "Укажите корпус или аудиторию — без них кандидатам некуда идти."
    if not place.get("startsAt"):
        return "Укажите дату и время начала."
    return None


def place_line(place: dict[str, str | None]) -> str:
    parts = []
    if place.get("building"):
        parts.append(f"корпус {place['building']}")
    if place.get("room"):
        parts.append(f"аудитория {place['room']}")
    line = ", ".join(parts)
    return line[:1].upper() + line[1:] if line else ""


def slot_starts_at(starts: Any, invited: Any) -> datetime:
    place = read_place(invited)
    raw = place.get("startsAt") if place else None
    return as_utc(raw or starts)


def as_naive(value: Any) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return as_utc(value).replace(tzinfo=None)


def invites_faculty(session: Any, faculty: str | None) -> bool:
    if session.reserve and not (session.faculties or []):
        return True
    return faculty is not None and faculty in (session.faculties or [])


def day_of(invite: Any, reserve_id: str | None) -> str | None:
    if invite.reserveQueued or invite.answer is None or value_of(invite.answer) == "CANT":
        return None
    if value_of(invite.answer) == "RESERVE":
        return reserve_id
    return str(invite.sessionId)


def can_change_answer(now: datetime, *days: Any) -> bool:
    now_utc = as_utc(now)
    for day in days:
        if day is None:
            continue
        if (as_utc(day) - now_utc) < ASSESSMENT_CHANGE:
            return False
    return True


def _field(source: Any, name: str, default: Any = None) -> Any:
    if isinstance(source, dict):
        return source.get(name, default)
    return getattr(source, name, default)


def attendance_day(invite: Any, reserve_starts_at: Any) -> datetime | None:
    """День, на который кандидат реально придёт: резерв — день резервного сбора."""
    answer = _field(invite, "answer")
    answer = value_of(answer) if answer is not None else None
    reserve_queued = bool(_field(invite, "reserveQueued", False))
    attended = bool(_field(invite, "attended", False))
    starts = _field(invite, "sessionStartsAt")
    if reserve_queued:
        return as_utc(starts) if attended and starts is not None else None
    if answer is None or answer == "CANT":
        return as_utc(starts) if attended and starts is not None else None
    if answer == "RESERVE":
        if reserve_starts_at is not None:
            return as_utc(reserve_starts_at)
        return as_utc(starts) if attended and starts is not None else None
    return as_utc(starts) if starts is not None else None


def missed_assessment(invite: Any, reserve_starts_at: Any, now: datetime | None = None) -> bool:
    """День ЦО прошёл, а отметки «пришёл» нет."""
    if bool(_field(invite, "attended", False)):
        return False
    day = attendance_day(invite, reserve_starts_at)
    current = now or datetime.now(UTC)
    if day is None:
        return False
    return msk_day_key(day) < msk_day_key(current)


def assessment_booking_issue(invite: Any, last_session_at: Any, now: datetime) -> str | None:
    if invite is None or bool(_field(invite, "attended", False)) or not last_session_at:
        return None
    if msk_day_key(last_session_at) >= msk_day_key(now):
        return None
    raw_answer = _field(invite, "answer")
    answer = value_of(raw_answer) if raw_answer is not None else None
    if answer == "CANT":
        return "declined"
    if bool(_field(invite, "reserveQueued", False)):
        return "reserve_queue"
    if answer is None:
        return "not_selected"
    return None
