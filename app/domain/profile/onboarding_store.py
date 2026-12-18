"""Знакомство на базе.

Что подставить в форму: уже сохранённое, иначе из анкеты текущего сезона,
иначе имя и фамилию из Telegram. Регистрация участника идёт только через
Telegram, поэтому у пришедшего оттуда ещё нет пароля: здесь же он задаёт
логин, почту и пароль, чтобы входить и без Telegram.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security.passwords import hash_password
from app.core.time import utcnow
from app.domain.profile.onboarding import (
    CredentialsInput,
    OnboardingInput,
    Problem,
    check_credentials,
    check_onboarding,
)
from app.models import Applications, Seasons, Users


@dataclass(frozen=True)
class OnboardingView:
    last_name: str
    first_name: str
    middle_name: str
    course: str
    faculty: str
    student_id: str
    phone: str
    done: bool
    needs_credentials: bool
    login: str
    email: str

    def to_dict(self) -> dict[str, object]:
        return {
            "lastName": self.last_name,
            "firstName": self.first_name,
            "middleName": self.middle_name,
            "course": self.course,
            "faculty": self.faculty,
            "studentId": self.student_id,
            "phone": self.phone,
            "done": self.done,
            "needsCredentials": self.needs_credentials,
            "login": self.login,
            "email": self.email,
        }


def load_onboarding(session: Session, user_id: str) -> OnboardingView:
    user = session.get(Users, user_id)
    if user is None:
        raise LookupError("Пользователь не найден")
    application = session.execute(
        select(Applications)
        .join(Seasons, Seasons.id == Applications.seasonId)
        .where(Applications.userId == user_id, Seasons.isCurrent.is_(True))
        .limit(1)
    ).scalar_one_or_none()

    return OnboardingView(
        last_name=user.lastName or (application.lastName if application else "") or "",
        first_name=user.firstName or (application.firstName if application else "") or "",
        middle_name=user.middleName or (application.middleName if application else "") or "",
        course=user.course or "",
        faculty=user.faculty or "",
        student_id=user.studentId or (application.studentId if application else "") or "",
        phone=user.phone or "",
        done=user.onboardedAt is not None,
        needs_credentials=user.passwordHash is None,
        login=user.login or "",
        email=user.email or "",
    )


@dataclass(frozen=True)
class SaveResult:
    ok: bool
    problems: list[Problem] = field(default_factory=list)


def save_onboarding(
    session: Session,
    user_id: str,
    data: OnboardingInput,
    credentials: CredentialsInput | None = None,
) -> SaveResult:
    user = session.get(Users, user_id)
    if user is None:
        return SaveResult(ok=False, problems=[Problem("form", "Войдите заново.")])

    before_onboarded = user.onboardedAt
    needs_credentials = user.passwordHash is None

    checked = check_onboarding(data)
    problems: list[Problem] = [] if checked.ok else list(checked.problems)

    new_credentials: dict[str, str] | None = None
    if needs_credentials:
        creds = check_credentials(credentials or CredentialsInput())
        if not creds.ok:
            problems.extend(creds.problems)
        else:
            assert creds.value is not None
            by_login = session.execute(
                select(Users.id).where(Users.login == creds.value["login"], Users.id != user_id)
            ).scalar_one_or_none()
            by_email = session.execute(
                select(Users.id).where(Users.email == creds.value["email"], Users.id != user_id)
            ).scalar_one_or_none()
            if by_login:
                problems.append(Problem("login", "Такой логин уже занят — придумайте другой."))
            if by_email:
                problems.append(
                    Problem(
                        "email",
                        "Эта почта уже привязана к другому аккаунту. Укажите другую или напишите организаторам.",
                    )
                )
            if not by_login and not by_email:
                new_credentials = {
                    "login": creds.value["login"],
                    "email": creds.value["email"],
                    "passwordHash": hash_password(creds.value["password"]),
                }

    if not checked.ok or problems:
        return SaveResult(ok=False, problems=problems)
    assert checked.value is not None

    try:
        with session.begin_nested():
            user.lastName = checked.value["lastName"]
            user.firstName = checked.value["firstName"]
            user.middleName = checked.value["middleName"]
            user.course = checked.value["course"]
            user.faculty = checked.value["faculty"]
            user.studentId = checked.value["studentId"]
            user.phone = checked.value["phone"]
            if before_onboarded is None:
                user.onboardedAt = utcnow()
            if new_credentials:
                user.login = new_credentials["login"]
                user.email = new_credentials["email"]
                user.passwordHash = new_credentials["passwordHash"]
                user.passwordSetAt = utcnow()
            session.flush()
    except IntegrityError:
        # Два человека взяли один логин в одну секунду.
        return SaveResult(
            ok=False, problems=[Problem("login", "Такой логин или почта уже заняты — попробуйте другие.")]
        )

    season_id = session.execute(select(Seasons.id).where(Seasons.isCurrent.is_(True))).scalar_one_or_none()
    if season_id:
        session.execute(
            update(Applications)
            .where(
                Applications.userId == user_id,
                Applications.status == "DRAFT",
                Applications.seasonId == season_id,
            )
            .values(
                lastName=checked.value["lastName"],
                firstName=checked.value["firstName"],
                middleName=checked.value["middleName"],
                studentId=checked.value["studentId"],
            )
        )
    return SaveResult(ok=True)
