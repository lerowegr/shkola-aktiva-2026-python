"""Знакомство при первом входе: кто ты — до анкеты, теста и кабинета.

Чистый модуль: одни правила для формы в браузере и для сервера. Группа и VK
сюда не входят — они в анкете отбора.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.domain.auth.login import login_problem, normalize_login
from app.domain.auth.password_rules import password_problem

COURSES = ("1", "2")
FACULTIES = ("МЭО", "СНиМК", "ВШУ", "НАБ", "ИТиАБД", "ФЭБ", "ЮФ", "ФФ")

NAME_RE = re.compile(r"^[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё' -]{0,59}$")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")


@dataclass
class OnboardingInput:
    last_name: str = ""
    first_name: str = ""
    middle_name: str = ""
    course: str = ""
    faculty: str = ""
    student_id: str = ""
    phone: str = ""


@dataclass(frozen=True)
class Problem:
    field: str
    message: str


@dataclass(frozen=True)
class OnboardingResult:
    ok: bool
    value: dict[str, str | None] | None = None
    problems: list[Problem] = field(default_factory=list)


@dataclass
class CredentialsInput:
    login: str = ""
    email: str = ""
    password: str = ""
    repeat: str = ""


@dataclass(frozen=True)
class CredentialsResult:
    ok: bool
    value: dict[str, str] | None = None
    problems: list[Problem] = field(default_factory=list)


def format_digits(raw: str) -> tuple[bool, str, str | None]:
    """Часть formatValue(DIGITS), принадлежащая знакомству."""
    value = raw.strip()
    if not value:
        return True, "", None
    digits = re.sub(r"\s+", "", value)
    if re.fullmatch(r"\d+", digits):
        return True, digits, None
    return False, "", "Только цифры, без букв и знаков."


def format_phone(raw: str) -> tuple[bool, str, str | None]:
    """Часть formatValue(PHONE): +7 и 10 цифр, на выходе единый вид."""
    value = raw.strip()
    if not value:
        return True, "", None
    digits = re.sub(r"\D", "", value)
    if len(digits) == 11 and digits[0] in ("7", "8"):
        digits = digits[1:]
    if len(digits) != 10:
        return False, "", "Номер телефона — 10 цифр после +7, например +7 999 123-45-67."
    return True, f"+7 ({digits[:3]}) {digits[3:6]}-{digits[6:8]}-{digits[8:]}", None


def check_onboarding(data: OnboardingInput) -> OnboardingResult:
    problems: list[Problem] = []

    def name(field: str, api_field: str, label: str, required: bool) -> str:
        value = re.sub(r"\s+", " ", getattr(data, field).strip())
        if not value:
            if required:
                problems.append(Problem(api_field, f"Укажите {label}."))
            return value
        if not NAME_RE.fullmatch(value):
            problems.append(Problem(api_field, f"{label[0].upper()}{label[1:]} — только буквы, пробел и дефис."))
        return value

    last_name = name("last_name", "lastName", "фамилию", True)
    first_name = name("first_name", "firstName", "имя", True)
    middle_name = name("middle_name", "middleName", "отчество", False)

    if data.course not in COURSES:
        problems.append(Problem("course", "Выберите курс."))
    if data.faculty not in FACULTIES:
        problems.append(Problem("faculty", "Выберите факультет."))

    student_ok, student_id, student_error = format_digits(data.student_id)
    if not data.student_id.strip():
        problems.append(Problem("studentId", "Укажите номер студенческого билета."))
    elif not student_ok:
        problems.append(Problem("studentId", "Номер студенческого — только цифры."))

    phone_ok, phone, phone_error = format_phone(data.phone)
    if not data.phone.strip():
        problems.append(Problem("phone", "Укажите телефон — по нему свяжемся, если не ответите в Telegram."))
    elif not phone_ok:
        problems.append(Problem("phone", phone_error or "Телефон указан неверно."))

    if problems:
        return OnboardingResult(ok=False, problems=problems)
    return OnboardingResult(
        ok=True,
        value={
            "lastName": last_name,
            "firstName": first_name,
            "middleName": middle_name or None,
            "course": data.course,
            "faculty": data.faculty,
            "studentId": student_id,
            "phone": phone,
        },
    )


def check_credentials(data: CredentialsInput) -> CredentialsResult:
    problems: list[Problem] = []
    login = normalize_login(data.login)
    email = data.email.strip().lower()

    bad_login = login_problem(login)
    if bad_login:
        problems.append(Problem("login", bad_login))
    if not email:
        problems.append(Problem("email", "Укажите почту — на неё можно будет войти вместо логина."))
    elif not EMAIL_RE.fullmatch(email) or len(email) > 120:
        problems.append(Problem("email", "Почта указана неверно: нужен адрес вида name@mail.ru."))

    bad_password = password_problem(data.password, {"email": email})
    if bad_password:
        problems.append(Problem("password", bad_password))
    elif login and login in data.password.lower():
        problems.append(Problem("password", "Пароль повторяет логин — его угадают с первой попытки."))
    if data.password and data.repeat != data.password:
        problems.append(Problem("repeat", "Пароли не совпадают."))

    if problems:
        return CredentialsResult(ok=False, problems=problems)
    return CredentialsResult(ok=True, value={"login": login, "email": email, "password": data.password})
