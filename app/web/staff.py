"""Помощники кабинета организатора, админки, дашбордов и Mini App.

Здесь только чистые функции без БД и HTTP: форматирование московского
времени, математика SVG-графиков, аватары, права/вкладки, реестр 26 страниц
тикета 29 и регистрация Jinja-фильтров. Серверные обработчики страниц
интегратор пишет поверх существующих сервисов и передаёт сюда контекст.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

MSK = ZoneInfo("Europe/Moscow")

FACULTIES: tuple[str, ...] = ("МЭО", "СНиМК", "ВШУ", "НАБ", "ИТиАБД", "ФЭБ", "ЮФ", "ФФ")
COURSES: tuple[str, ...] = ("1", "2")
NO_FACULTY = "none"

FACULTY_OPTIONS: tuple[tuple[str, str], ...] = (
    (("", "Все факультеты"),) + tuple((faculty, faculty) for faculty in FACULTIES) + ((NO_FACULTY, "Не указан"),)
)

_MONTHS = (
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
)
_MONTHS_SHORT = (
    "янв.",
    "февр.",
    "мар.",
    "апр.",
    "мая",
    "июн.",
    "июл.",
    "авг.",
    "сент.",
    "окт.",
    "нояб.",
    "дек.",
)
_WEEKDAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")
_WEEKDAYS_SHORT = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")

_AVATAR_TONES = (
    "bg-brand-green-soft text-[#1c6b12]",
    "bg-brand-purple-soft text-[#6a1a91]",
    "bg-brand-orange-soft text-[#8a4200]",
    "bg-brand-blue-soft text-[#10389a]",
    "bg-brand-yellow-soft text-[#7a5d00]",
    "bg-brand-red-soft text-[#8f0f0e]",
)

STAGES = ("APPLICATION", "HOMEWORK", "ASSESSMENT", "INTERVIEW")
STAGE_LABELS = {
    "APPLICATION": "Анкета",
    "HOMEWORK": "Домашнее задание",
    "ASSESSMENT": "Центр оценки",
    "INTERVIEW": "Собеседование",
}

ADMIN_SECTIONS: tuple[dict[str, str], ...] = (
    {"to": "/staff/stages", "label": "Этапы", "about": "Даты и режимы этапов отбора", "permission": "stages"},
    {"to": "/staff/admin/people", "label": "Люди", "about": "Организаторы, роли, блокировка", "permission": "team"},
    {"to": "/staff/admin/roles", "label": "Роли", "about": "Наборы прав для организаторов", "permission": "roles"},
    {
        "to": "/staff/admin/forms",
        "label": "Анкета и оценка",
        "about": "Вопросы, разделы, критерии и маркеры",
        "permission": "forms",
    },
    {"to": "/staff/admin/quiz", "label": "Тест про ША", "about": "Вопросы теста и результаты", "permission": "forms"},
    {
        "to": "/staff/admin/guide",
        "label": "Сценарий собеса",
        "about": "Блоки и вопросы собеседования",
        "permission": "forms",
    },
    {
        "to": "/staff/admin/assessment-tasks",
        "label": "Задания ЦО",
        "about": "Задания центра оценки для комментариев экспертов",
        "permission": "forms",
    },
    {"to": "/staff/admin/site", "label": "Сайт", "about": "Тексты и фото главной страницы", "permission": "content"},
    {
        "to": "/staff/admin/broadcast",
        "label": "Рассылки",
        "about": "Сообщения кандидатам по сегментам",
        "permission": "broadcast",
    },
    {"to": "/staff/admin/audit", "label": "Журнал", "about": "Кто что менял", "permission": "audit"},
)


# ---------------------------------------------------------------------------
# Даты и московское время
# ---------------------------------------------------------------------------


def as_msk_datetime(value: datetime | date | str) -> datetime:
    """Привести дату/ISO-строку к Москве. Naive-время считаем UTC, как в БД."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day, tzinfo=UTC)
    else:
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(MSK)


def msk_time(value: datetime | date | str) -> str:
    return as_msk_datetime(value).strftime("%H:%M")


def msk_day(value: datetime | date | str) -> str:
    dt = as_msk_datetime(value)
    return f"{_WEEKDAYS[dt.weekday()]}, {dt.day} {_MONTHS[dt.month - 1]}"


def msk_date(value: datetime | date | str) -> str:
    dt = as_msk_datetime(value)
    return f"{dt.day} {_MONTHS[dt.month - 1]}"


def msk_day_key(value: datetime | date | str) -> str:
    return as_msk_datetime(value).strftime("%Y-%m-%d")


def msk_format(value: datetime | date | str, pattern: str = "d MMMM, HH:mm") -> str:
    """Формат в духе date-fns, но всегда по Москве."""
    dt = as_msk_datetime(value)
    tokens = {
        "yyyy": f"{dt.year:04d}",
        "yy": f"{dt.year % 100:02d}",
        "MMMM": _MONTHS[dt.month - 1],
        "MMM": _MONTHS_SHORT[dt.month - 1],
        "MM": f"{dt.month:02d}",
        "M": str(dt.month),
        "EEEE": _WEEKDAYS[dt.weekday()],
        "EEE": _WEEKDAYS_SHORT[dt.weekday()],
        "dd": f"{dt.day:02d}",
        "d": str(dt.day),
        "HH": f"{dt.hour:02d}",
        "mm": f"{dt.minute:02d}",
        "ss": f"{dt.second:02d}",
    }
    regex = re.compile("|".join(sorted((re.escape(token) for token in tokens), key=len, reverse=True)))
    return regex.sub(lambda match: tokens[match.group(0)], pattern)


def msk_is_today(value: datetime | date | str, now: datetime | None = None) -> bool:
    current = as_msk_datetime(now or datetime.now(UTC))
    return msk_day_key(value) == current.strftime("%Y-%m-%d")


def msk_input_value(value: datetime | date | str | None) -> str:
    if not value:
        return ""
    return as_msk_datetime(value).strftime("%Y-%m-%dT%H:%M")


def msk_from_input(value: str | None) -> str | None:
    """`2026-10-15T23:59` из поля — это 23:59 по Москве; вернуть ISO UTC."""
    if not value:
        return None
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})", value)
    if not match:
        return None
    year, month, day, hour, minute = (int(part) for part in match.groups())
    local = datetime(year, month, day, hour, minute, tzinfo=MSK)
    return local.astimezone(UTC).isoformat().replace("+00:00", "Z")


def short_day(day: str) -> str:
    parsed = date.fromisoformat(day[:10])
    return f"{parsed.day} {_MONTHS_SHORT[parsed.month - 1]}"


def stage_state(stage: Mapping[str, Any], now: datetime | None = None) -> str:
    """Копия lib/stages.ts: ручной режим важнее дат."""
    mode = stage.get("mode")
    if mode == "OPEN":
        return "open"
    if mode == "CLOSED":
        return "closed"
    current = now or datetime.now(UTC)
    opens = stage.get("opensAt")
    closes = stage.get("closesAt")
    if not opens or current < as_msk_datetime(opens):
        return "upcoming"
    if closes and current >= as_msk_datetime(closes):
        return "closed"
    return "open"


# ---------------------------------------------------------------------------
# Числа, графики и склонения
# ---------------------------------------------------------------------------


def _clean_number(value: float) -> int | float:
    rounded = round(value, 4)
    return int(rounded) if float(rounded).is_integer() else rounded


def nice_scale(maximum: float, count: int = 4) -> dict[str, Any]:
    """Круглые деления оси: 0, 5, 10, 15, 20, а не 0, 4.25, 8.5."""
    if maximum <= 0:
        return {"max": 1, "ticks": [0, 1]}
    raw = maximum / count
    power = 10 ** int(math.floor(math.log10(raw)))
    step: float | None = None
    for multiplier in (1, 2, 5, 10):
        candidate = multiplier * power
        if candidate >= raw:
            step = candidate
            break
    if step is None:
        step = raw
    step = max(1, step)
    top = int(math.ceil(maximum / step) * step)
    tick_count = int(round(top / step)) + 1
    ticks = [_clean_number(index * step) for index in range(tick_count)]
    return {"max": top, "ticks": ticks}


def format_count(value: int | float) -> str:
    number = int(value) if float(value).is_integer() else value
    if isinstance(number, int):
        return f"{number:,}".replace(",", "\u00a0")
    whole, frac = f"{number:,.1f}".split(".")
    return f"{whole.replace(',', chr(160))},{frac}"


def format_score(value: int | float) -> str:
    rounded = round(float(value), 1)
    if rounded.is_integer():
        return format_count(int(rounded))
    return f"{rounded:.1f}".replace(".", ",")


def format_delta(value: int | float) -> str:
    if value == 0:
        return "0"
    sign = "+" if value > 0 else "−"
    return f"{sign}{format_score(abs(value))}"


def percent_of(part: int | float, whole: int | float) -> str:
    if whole <= 0:
        return "—"
    return f"{math.floor(part / whole * 100 + 0.5)}%"


def plural(count: int, forms: Sequence[str]) -> str:
    mod10 = count % 10
    mod100 = count % 100
    if mod10 == 1 and mod100 != 11:
        return forms[0]
    if 2 <= mod10 <= 4 and (mod100 < 12 or mod100 > 14):
        return forms[1]
    return forms[2]


def column_path(x: float, y: float, width: float, height: float, radius: float = 4) -> str:
    """Столбик от основания вверх: скруглена только вершина."""
    r = min(radius, width / 2, height)
    nx, ny, nw, nh, nr = (_clean_number(value) for value in (x, y, width, height, r))
    return (
        f"M{nx} {_clean_number(y + height)}V{_clean_number(y + r)}"
        f"Q{nx} {ny} {_clean_number(x + r)} {ny}H{_clean_number(x + width - r)}"
        f"Q{_clean_number(x + width)} {ny} {_clean_number(x + width)} {_clean_number(y + r)}"
        f"V{_clean_number(y + height)}Z"
    )


def stack_segments(values: Sequence[float], scale_max: float, plot_height: float) -> list[dict[str, float]]:
    """Снизу вверх: высоты сегментов стопки и их верхние y (без PAD)."""
    result: list[dict[str, float]] = []
    base = plot_height
    for value in values:
        height = (value / scale_max) * plot_height if scale_max > 0 else 0
        top = base - height
        result.append({"height": height, "y": top, "base": base})
        base = top
    return result


def review_summary(
    criteria: Sequence[Mapping[str, Any]],
    scores: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    maximum = sum(int(criterion.get("maxScore", 0)) for criterion in criteria)
    known = {str(criterion.get("id")) for criterion in criteria}
    counted = [score for score in scores if str(score.get("criterionId")) in known]
    if not counted:
        return {"total": None, "max": maximum, "status": "new"}
    total = sum(int(score.get("score", 0)) for score in counted)
    done = all(any(score.get("criterionId") == criterion.get("id") for score in counted) for criterion in criteria)
    return {"total": total, "max": maximum, "status": "done" if done else "progress"}


def allowed_scores(criterion: Mapping[str, Any]) -> list[int]:
    levels = criterion.get("levels") or []
    described: list[int] = []
    for level in levels:
        score = level.get("score")
        text = (level.get("text") or "").strip()
        if (
            text
            and isinstance(score, int)
            and 0 <= score <= int(criterion.get("maxScore", 0))
            and score not in described
        ):
            described.append(score)
    return sorted(described) if described else list(range(int(criterion.get("maxScore", 0)) + 1))


# ---------------------------------------------------------------------------
# Люди, факультеты, разное
# ---------------------------------------------------------------------------


def avatar_tone(seed: str) -> int:
    value = 0
    for char in seed:
        value = (value * 31 + ord(char)) & 0xFFFFFFFF
    return value % len(_AVATAR_TONES)


def initials_of(name: str) -> str:
    words = [word for word in re.split(r"[\s@.]+", name.lstrip("@")) if word]
    if not words:
        return "?"
    return ((words[0][0] if words[0] else "") + (words[1][0] if len(words) > 1 and words[1] else "")).upper() or "?"


def parse_faculty_filter(raw: Any) -> str:
    if raw == NO_FACULTY:
        return NO_FACULTY
    return raw if raw in FACULTIES else ""


def faculty_matches(faculty: str | None, selected: str) -> bool:
    if not selected:
        return True
    if selected == NO_FACULTY:
        return not faculty
    return faculty == selected


def place_line(building: str | tuple[str | None, str | None] | None = None, room: str | None = None) -> str:
    # В шаблонах вызывается и как фильтр для пары (building, room), и как функция.
    if room is None and isinstance(building, (tuple, list)):
        building, room = building
    parts: list[str] = []
    if building:
        parts.append(f"корпус {building}")
    if room:
        parts.append(f"аудитория {room}")
    line = ", ".join(parts)
    return line[:1].upper() + line[1:] if line else ""


def homework_links(text: str | None) -> list[dict[str, str]]:
    """Прямые ссылки из текста сданного ДЗ (порт lib/applications/homework.ts)."""
    links: list[dict[str, str]] = []
    seen: set[str] = set()
    for line in (text or "").splitlines():
        matches = list(re.finditer(r"https?://[^\s<>\"']+", line, flags=re.IGNORECASE))
        label = line[: matches[0].start()].strip() if matches else ""
        label = re.sub(r":\s*$", "", label) or "Домашнее задание"
        for match in matches:
            raw = re.sub(r"[.,;!?]+$", "", match.group(0))
            if raw in seen:
                continue
            seen.add(raw)
            links.append({"label": label, "url": raw})
    return links


def nav_tabs(nav: Mapping[str, Any] | None, path: str = "/staff") -> list[dict[str, Any]]:
    """Вкладки шапки по правам и этапам — порт app/layouts/staff.vue."""
    if not nav:
        return []
    can = nav.get("can") or {}
    stages = nav.get("stages") or {}
    raw_tabs: list[dict[str, Any]] = [
        {
            "to": "/staff",
            "label": "Мои анкеты",
            "icon": "user-check",
            "show": bool(can.get("review")),
            "locked": stages.get("APPLICATION") == "upcoming",
            "badge": int(nav.get("todo") or 0),
        },
        {
            "to": "/staff/all",
            "label": "Все анкеты",
            "icon": "file-text",
            "show": bool(can.get("viewAll")),
            "locked": stages.get("APPLICATION") == "upcoming",
            "badge": 0,
        },
        {
            "to": "/staff/messages",
            "label": "Сообщения",
            "icon": "message-square",
            "show": bool(can.get("messages")),
            "locked": False,
            "badge": int(nav.get("messages") or 0),
        },
        {
            "to": "/staff/homework",
            "label": "Оценка ДЗ",
            "icon": "clipboard-check",
            "show": bool(can.get("review") or can.get("viewAll")),
            "locked": stages.get("HOMEWORK") == "upcoming",
            "badge": int(nav.get("homeworkTodo") or 0),
        },
        {
            "to": "/staff/assessment",
            "label": "Центр оценки",
            "icon": "users",
            "show": bool(can.get("review") or can.get("assign")),
            "locked": stages.get("ASSESSMENT") == "upcoming" and not can.get("assign"),
            "badge": int(nav.get("assessmentTodo") or 0),
        },
        {
            "to": "/staff/interviews",
            "label": "Собеседования",
            "icon": "mic",
            "show": True,
            "locked": stages.get("INTERVIEW") == "upcoming" and not can.get("interviews"),
            "badge": 0,
        },
        {
            "to": "/staff/decisions",
            "label": "Итоги",
            "icon": "gavel",
            "show": bool(can.get("decide")),
            "locked": False,
            "badge": 0,
        },
        {
            "to": "/staff/dashboards",
            "label": "Дашборды",
            "icon": "chart",
            "show": bool(can.get("dashboards")),
            "locked": False,
            "badge": 0,
        },
        {
            "to": "/staff/admin",
            "label": "Админка",
            "icon": "settings",
            "show": any(can.get(key) for key in ("stages", "team", "roles", "forms", "content", "broadcast", "audit")),
            "locked": False,
            "badge": 0,
        },
    ]
    tabs = [tab for tab in raw_tabs if tab["show"]]
    for tab in tabs:
        tab["active"] = _tab_active(tab["to"], path)
    return tabs


def _tab_active(to: str, path: str) -> bool:
    if to == "/staff":
        return path == "/staff"
    if to == "/staff/admin":
        return path.startswith("/staff/admin") or path == "/staff/stages"
    if to == "/staff/all":
        return path == "/staff/all"
    return path.startswith(to)


def admin_sections(nav: Mapping[str, Any] | None) -> list[dict[str, str]]:
    """Разделы админки по правам — порт composables/useAdminSections.ts."""
    can = (nav or {}).get("can") or {}
    return [dict(item) for item in ADMIN_SECTIONS if can.get(item["permission"])]


def can_access(route: str, nav: Mapping[str, Any] | None) -> bool:
    """Есть ли право открыть страницу (сервер всё равно проверяет повторно)."""
    can = (nav or {}).get("can") or {}
    rules: dict[str, str | tuple[str, ...]] = {
        "/staff": "review",
        "/staff/all": "viewAll",
        "/staff/homework": ("review", "viewAll"),
        "/staff/assessment": ("review", "assign"),
        "/staff/interviews": (),
        "/staff/decisions": "decide",
        "/staff/dashboards": "dashboards",
        "/staff/messages": "messages",
        "/staff/me": (),
        "/staff/stages": "stages",
        "/staff/admin": ("stages", "team", "roles", "forms", "content", "broadcast", "audit"),
        "/staff/admin/people": "team",
        "/staff/admin/roles": ("roles", "team"),
        "/staff/admin/forms": "forms",
        "/staff/admin/forms-preview": "forms",
        "/staff/admin/guide": "forms",
        "/staff/admin/quiz": "forms",
        "/staff/admin/broadcast": "broadcast",
        "/staff/admin/site": "content",
        "/staff/admin/audit": "audit",
        "/staff/admin/assessment-tasks": "forms",
    }
    key = route.rstrip("/") or "/"
    if key.startswith("/staff/applications/"):
        return bool(can.get("review") or can.get("viewAll"))
    if key.startswith("/staff/assessment/session/"):
        return bool(can.get("assign") or can.get("viewAll"))
    if key.startswith("/staff/assessment/"):
        return bool(can.get("review") or can.get("assign") or can.get("viewAll"))
    if key == "/tg":
        return True
    required = rules.get(key)
    if required is None:
        return False
    if isinstance(required, str):
        return bool(can.get(required))
    if not required:
        return True
    return any(can.get(item) for item in required)


# ---------------------------------------------------------------------------
# Реестр 26 страниц тикета 29
# ---------------------------------------------------------------------------


def _page(
    url: str,
    template: str,
    title: str,
    section: str,
    access: str = "staff",
    permission: str | None = None,
) -> dict[str, Any]:
    return {
        "url": url,
        "template": template,
        "title": title,
        "section": section,
        "access": access,
        "permission": permission,
    }


STAFF_PAGES: tuple[dict[str, Any], ...] = (
    _page("/staff", "staff/index.html.j2", "Мои анкеты", "staff", permission="applications.review"),
    _page("/staff/all", "staff/all.html.j2", "Все анкеты", "staff", permission="applications.view_all"),
    _page(
        "/staff/applications/{id}",
        "staff/applications/[id].html.j2",
        "Анкета",
        "staff",
        permission="applications.review|applications.view_all",
    ),
    _page(
        "/staff/homework",
        "staff/homework.html.j2",
        "Оценка ДЗ",
        "staff",
        permission="applications.review|applications.view_all",
    ),
    _page(
        "/staff/assessment",
        "staff/assessment/index.html.j2",
        "Центр оценки",
        "staff",
        permission="applications.review|applications.assign",
    ),
    _page(
        "/staff/assessment/non-attendance",
        "staff/assessment/non-attendance.html.j2",
        "ЦО не пройден — по дням",
        "staff",
        permission="applications.assign|applications.view_all",
    ),
    _page(
        "/staff/assessment/{id}",
        "staff/assessment/[id].html.j2",
        "Подгруппа ЦО",
        "staff",
        permission="applications.review|applications.assign|applications.view_all",
    ),
    _page(
        "/staff/assessment/session/{id}",
        "staff/assessment/session/[id].html.j2",
        "Сбор ЦО",
        "staff",
        permission="applications.assign|applications.view_all",
    ),
    _page("/staff/interviews", "staff/interviews.html.j2", "Собеседования", "staff"),
    _page("/staff/decisions", "staff/decisions.html.j2", "Итоги отбора", "staff", permission="applications.decide"),
    _page("/staff/dashboards", "staff/dashboards.html.j2", "Дашборды", "staff", permission="dashboards.view"),
    _page("/staff/messages", "staff/messages.html.j2", "Сообщения", "staff", permission="messages.reply"),
    _page("/staff/me", "staff/me.html.j2", "Мой кабинет", "staff"),
    _page("/staff/stages", "staff/stages.html.j2", "Этапы", "staff", permission="stages.manage"),
    _page("/staff/admin", "staff/admin/index.html.j2", "Админка", "admin"),
    _page("/staff/admin/people", "staff/admin/people.html.j2", "Люди", "admin", permission="users.manage"),
    _page("/staff/admin/roles", "staff/admin/roles.html.j2", "Роли", "admin", permission="roles.manage|users.manage"),
    _page("/staff/admin/forms", "staff/admin/forms.html.j2", "Анкета и оценка", "admin", permission="forms.manage"),
    _page(
        "/staff/admin/forms-preview",
        "staff/admin/forms-preview.html.j2",
        "Анкета глазами кандидата",
        "admin",
        permission="forms.manage",
    ),
    _page("/staff/admin/guide", "staff/admin/guide.html.j2", "Сценарий собеса", "admin", permission="forms.manage"),
    _page(
        "/staff/admin/broadcast",
        "staff/admin/broadcast.html.j2",
        "Рассылки",
        "admin",
        permission="notifications.broadcast",
    ),
    _page("/staff/admin/site", "staff/admin/site.html.j2", "Сайт", "admin", permission="content.manage"),
    _page("/staff/admin/quiz", "staff/admin/quiz.html.j2", "Тест про ША", "admin", permission="forms.manage"),
    _page("/staff/admin/audit", "staff/admin/audit.html.j2", "Журнал действий", "admin", permission="audit.view"),
    _page(
        "/staff/admin/assessment-tasks",
        "staff/admin/assessment-tasks.html.j2",
        "Задания ЦО",
        "admin",
        permission="forms.manage",
    ),
    _page("/tg", "tg/index.html.j2", "Школа Актива", "telegram", access="public"),
)


# ---------------------------------------------------------------------------
# Jinja2-фильтры и окружение
# ---------------------------------------------------------------------------


def register_staff_filters(env: Any) -> Any:
    """Зарегистрировать фильтры/глобалы тикета 29 в Jinja2-окружении."""
    env.filters.update(
        {
            "msk_time": msk_time,
            "msk_day": msk_day,
            "msk_date": msk_date,
            "msk_day_key": msk_day_key,
            "msk_format": msk_format,
            "msk_is_today": msk_is_today,
            "msk_input_value": msk_input_value,
            "msk_from_input": msk_from_input,
            "short_day": short_day,
            "nice_scale": nice_scale,
            "format_count": format_count,
            "format_score": format_score,
            "format_delta": format_delta,
            "percent_of": percent_of,
            "plural": plural,
            "column_path": column_path,
            "avatar_tone": avatar_tone,
            "initials_of": initials_of,
            "parse_faculty_filter": parse_faculty_filter,
            "faculty_matches": faculty_matches,
            "place_line": place_line,
            "homework_links": homework_links,
            "nav_tabs": nav_tabs,
            "admin_sections": admin_sections,
            "can_access": can_access,
            "review_summary": review_summary,
            "allowed_scores": allowed_scores,
        }
    )
    env.globals.update(
        {
            "FACULTIES": FACULTIES,
            "COURSES": COURSES,
            "FACULTY_OPTIONS": FACULTY_OPTIONS,
            "STAGE_LABELS": STAGE_LABELS,
            "STAFF_PAGES": STAFF_PAGES,
            "staff_asset": staff_asset,
            "column_path": column_path,
            "nice_scale": nice_scale,
            "format_count": format_count,
            "format_score": format_score,
            "format_delta": format_delta,
            "percent_of": percent_of,
            "plural": plural,
            "msk_format": msk_format,
            "msk_time": msk_time,
            "msk_day": msk_day,
            "msk_day_key": msk_day_key,
        }
    )
    return env


def staff_asset(name: str) -> str:
    """URL статики тикета 29.

    Интегратор может переопределить глобал `staff_asset` в окружении и отдавать
    хешированные файлы из manifest Vite (тикет 27). По умолчанию — файлы из
    `app/static/staff/`.
    """
    return f"/static/staff/{name.lstrip('/')}"


def create_staff_environment(templates_dir: str | None = None) -> Any:
    """Отдельное Jinja2-окружение для тестов и превью (не трогает 27)."""
    from pathlib import Path

    from jinja2 import Environment, FileSystemLoader, select_autoescape

    root = Path(templates_dir) if templates_dir else Path(__file__).resolve().parents[1] / "templates"
    env = Environment(
        loader=FileSystemLoader(str(root)),
        autoescape=select_autoescape(("html", "j2", "xml")),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    return register_staff_filters(env)


def render_staff_page(template: str, context: Mapping[str, Any] | None = None, templates_dir: str | None = None) -> str:
    """Отрендерить страницу тикета 29 с переданным контекстом."""
    env = create_staff_environment(templates_dir)
    return str(env.get_template(template).render(**(context or {})))


def page_for_url(url: str) -> dict[str, Any] | None:
    """Найти запись реестра по URL (с точностью до параметров-заглушек)."""
    for page in STAFF_PAGES:
        if page["url"] == url:
            return page
    return None


def json_ready(value: Any) -> Any:
    """Безопасно привести даты/множества к JSON-совместимому виду для tojson."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(key): json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_ready(item) for item in value]
    return value


def iter_pages_by_section(section: str) -> Iterable[dict[str, Any]]:
    return (page for page in STAFF_PAGES if page["section"] == section)
