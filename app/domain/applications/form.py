"""Правила анкеты: форматы ответов, нормализация, проверка перед отправкой.

Чистый модуль: те же правила используются формой и сервером.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit, urlunsplit

VK_HOSTS = {"vk.com", "vk.ru", "m.vk.com", "m.vk.ru", "www.vk.com", "www.vk.ru"}
TELEGRAM_HOSTS = re.compile(r"^(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me)/", re.I)
GROUP_RE = re.compile(r"^[А-ЯЁA-Z]{1,8}\d{2}-\d{1,2}[А-ЯЁA-Z]?$")


@dataclass(frozen=True)
class Formatted:
    ok: bool
    value: str = ""
    message: str | None = None


def format_value(fmt: str, raw: str) -> Formatted:
    value = raw.strip()
    if not value:
        return Formatted(True, "")

    if fmt == "DIGITS":
        digits = re.sub(r"\s+", "", value)
        return (
            Formatted(True, digits)
            if re.fullmatch(r"\d+", digits)
            else Formatted(False, message="Только цифры, без букв и знаков.")
        )

    if fmt == "GROUP":
        group = re.sub(r"\s+", "", value).replace("–", "-").replace("—", "-").upper()
        return (
            Formatted(True, group)
            if GROUP_RE.fullmatch(group)
            else Formatted(
                False,
                message=(
                    "Номер группы — буквы, две цифры года и номер через дефис; в конце может быть буква. "
                    "Например, Ю26-3В или ТЦБМ23-2."
                ),
            )
        )

    if fmt == "PHONE":
        digits = re.sub(r"\D", "", value)
        if len(digits) == 11 and digits[0] in ("7", "8"):
            digits = digits[1:]
        if len(digits) != 10:
            return Formatted(False, message="Номер телефона — 10 цифр после +7, например +7 999 123-45-67.")
        return Formatted(True, f"+7 ({digits[:3]}) {digits[3:6]}-{digits[6:8]}-{digits[8:]}")

    if fmt == "VK":
        name = value
        if re.search(r"[./]", value) and not value.startswith("@"):
            candidate = value if re.match(r"^https?://", value, re.I) else f"https://{value}"
            try:
                parsed = urlsplit(candidate)
            except ValueError:
                return Formatted(False, message="Нужна ссылка на страницу ВКонтакте, например vk.ru/ivan.")
            if (parsed.hostname or "").lower() not in VK_HOSTS:
                return Formatted(False, message="Нужна ссылка на страницу ВКонтакте, например vk.ru/ivan.")
            name = next((part for part in parsed.path.split("/") if part), "")
        name = name.removeprefix("@")
        return (
            Formatted(True, f"https://vk.ru/{name}")
            if re.fullmatch(r"[A-Za-z0-9_.]{2,64}", name)
            else Formatted(False, message="Нужна ссылка на страницу ВКонтакте, например vk.ru/ivan.")
        )

    if fmt == "TELEGRAM":
        name = TELEGRAM_HOSTS.sub("", value).removeprefix("@")
        name = re.sub(r"/.*$", "", name)
        return (
            Formatted(True, f"@{name}")
            if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", name)
            else Formatted(
                False, message="Ник в Telegram — 5–32 латинские буквы, цифры или «_», например @ivan_petrov."
            )
        )

    return Formatted(True, value)


def normalize_url(raw: str) -> str | None:
    """Ссылка как её вписывают люди: «vk.com/id1» без схемы — нормально."""
    value = raw.strip()
    if not value:
        return None
    with_scheme = value if re.match(r"^[a-z][a-z0-9+.-]*:", value, re.I) else f"https://{value}"
    try:
        parsed = urlsplit(with_scheme)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    if "." not in (parsed.hostname or ""):
        return None
    path = parsed.path or "/"
    return urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, parsed.fragment))


def is_google_drive(value: str) -> bool:
    url = normalize_url(value)
    if not url:
        return False
    host = (urlsplit(url).hostname or "").lower()
    return host in ("drive.google.com", "docs.google.com")


def short_by(question: dict[str, Any], value: str) -> int | None:
    minimum = question.get("minLength")
    if not minimum:
        return None
    missing = int(minimum) - len(value.strip())
    return missing if missing > 0 else None


@dataclass(frozen=True)
class Normalized:
    ok: bool
    value: Any = None
    message: str | None = None


def normalize_answer(question: dict[str, Any], raw: Any) -> Normalized:
    qtype = question.get("type")
    options = question.get("options") or []
    if qtype == "MULTI_CHOICE":
        if not isinstance(raw, list) or any(not isinstance(item, str) for item in raw):
            return Normalized(False, message="Выберите варианты из списка.")
        if any(item not in options for item in raw):
            return Normalized(False, message="Такого варианта нет. Обновите страницу.")
        return Normalized(True, [option for option in options if option in raw])
    if qtype == "SINGLE_CHOICE":
        if not isinstance(raw, str):
            return Normalized(False, message="Выберите вариант из списка.")
        if raw != "" and raw not in options:
            return Normalized(False, message="Такого варианта нет. Обновите страницу.")
        return Normalized(True, raw)
    if not isinstance(raw, str):
        return Normalized(False, message="Ответ должен быть текстом.")
    max_length = question.get("maxLength")
    if max_length is not None and len(raw) > max_length:
        return Normalized(False, message=f"Ответ длиннее {max_length} знаков — сократите его.")
    fmt = question.get("format")
    if fmt:
        formatted = format_value(fmt, raw)
        if formatted.ok and formatted.value:
            return Normalized(True, formatted.value)
    return Normalized(True, raw)


def is_empty_answer(value: Any) -> bool:
    if isinstance(value, list):
        return len(value) == 0
    if isinstance(value, str):
        return value.strip() == ""
    return True


def submit_problems(
    questions: list[dict[str, Any]],
    answers: dict[str, Any],
    profile: dict[str, Any],
) -> list[dict[str, str]]:
    problems: list[dict[str, str]] = []
    if is_empty_answer(profile.get("lastName")):
        problems.append({"field": "lastName", "message": "Укажите фамилию."})
    if is_empty_answer(profile.get("firstName")):
        problems.append({"field": "firstName", "message": "Укажите имя."})
    if is_empty_answer(profile.get("studentId")):
        problems.append({"field": "studentId", "message": "Укажите номер студенческого билета."})
    elif not format_value("DIGITS", profile.get("studentId") or "").ok:
        problems.append({"field": "studentId", "message": "Номер студенческого — только цифры."})

    for question in questions:
        qid = question["id"]
        value = answers.get(qid)
        if is_empty_answer(value):
            if question.get("required"):
                problems.append({"field": qid, "message": f"Ответьте на вопрос «{question['label']}»."})
            continue
        if question.get("type") == "URL" and isinstance(value, str) and not normalize_url(value):
            problems.append(
                {"field": qid, "message": f"В вопросе «{question['label']}» нужна ссылка, например vk.ru/id123."}
            )
            continue
        if not isinstance(value, str):
            continue
        fmt = question.get("format")
        if fmt:
            formatted = format_value(fmt, value)
            if not formatted.ok:
                problems.append({"field": qid, "message": formatted.message or "Неверный формат."})
    return problems


def step_problems(
    questions: list[dict[str, Any]],
    answers: dict[str, Any],
    profile: dict[str, Any],
    fields: list[str],
) -> list[dict[str, str]]:
    wanted = set(fields)
    return [problem for problem in submit_problems(questions, answers, profile) if problem["field"] in wanted]
