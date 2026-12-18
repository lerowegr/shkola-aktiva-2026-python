"""Фильтр по факультету в списках организатора.

Только просмотр: права и выборки от факультета не зависят, отбор единый.
"""

from __future__ import annotations

from app.domain.profile.onboarding import FACULTIES

NO_FACULTY = "none"


def faculty_options() -> list[dict[str, str]]:
    return [
        {"value": "", "label": "Все факультеты"},
        *({"value": faculty, "label": faculty} for faculty in FACULTIES),
        {"value": NO_FACULTY, "label": "Не указан"},
    ]


def parse_faculty_filter(raw: object) -> str:
    if raw == NO_FACULTY:
        return NO_FACULTY
    return str(raw) if isinstance(raw, str) and raw in FACULTIES else ""


def faculty_matches(faculty: str | None, filter_value: str) -> bool:
    if not filter_value:
        return True
    if filter_value == NO_FACULTY:
        return not faculty
    return faculty == filter_value
