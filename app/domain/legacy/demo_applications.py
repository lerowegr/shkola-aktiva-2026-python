"""Демо-кандидаты для кабинета мастера.

Порт scripts/demo-applications.ts: второй мастер и 8 кандидатов с
отправленными анкетами, а также демо-тексты лендинга. Все люди только с
почтой @demo.local; существующие пользователи не перезаписываются, повторный
запуск ничего не дублирует.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.applications.assignment import assign_application
from app.domain.demo.scenario import DEMO_DOMAIN
from app.domain.legacy.errors import LegacyError
from app.domain.site.content import DEFAULT_CONTENT, SiteContent
from app.models import (
    Answers,
    Applications,
    FormQuestions,
    Roles,
    Seasons,
    SiteContents,
    UserRoles,
    Users,
)

CANDIDATES: list[tuple[str, str, str, str, str, str]] = [
    ("Смирнова", "Алина", "Олеговна", "alina_sm", "Очная", "1 курс"),
    ("Петрова", "Нина", "Сергеевна", "nina_three", "Очная", "2 курс"),
    ("Юсупова", "Амина", "Рустамовна", "amina_yu", "Очная", "1 курс"),
    ("Белов", "Артём", "Сергеевич", "artem_belov", "Очно-заочная", "3 курс"),
    ("Лебедева", "Полина", "Андреевна", "polina_leb", "Очная", "1 курс"),
    ("Григорьев", "Максим", "Павлович", "max_grig", "Очная", "2 курс"),
    ("Орехова", "Софья", "Денисовна", "sonya_or", "Очная", "1 курс"),
    ("Фомина", "Дарья", "Ильинична", "dasha_fom", "Заочная", "4 курс"),
]

LONG_ANSWERS = [
    "Сильные стороны: ответственность, умею слушать, быстро учусь. Слабые: перфекционизм, "
    "иногда затягиваю с решениями, не люблю просить помощи. Стараюсь делить задачи на шаги "
    "и советоваться с командой.",
    "Люблю настольные игры, катаюсь на велосипеде и снимаю короткие ролики для своего канала. "
    "Последний год учусь рисовать в Procreate.",
    "Подрабатываю репетитором по математике два вечера в неделю, остальное время свободно.",
    "В школе была в совете старшеклассников: организовывали осенний бал и день самоуправления. "
    "Отвечала за афиши и регистрацию гостей.",
    "Умею монтировать видео в CapCut и верстать презентации в Figma.",
    "Хочу попасть в сообщество активных людей и научиться организовывать мероприятия с нуля.",
    "Хочу прокачать софт-скиллы, найти друзей и понять, в каком направлении студактива мне интереснее всего.",
]


def _value(item: Any) -> str:
    return str(item.value) if hasattr(item, "value") else str(item)


def _demo_answer(question: FormQuestions, index: int, username: str, form: str, course: str, long_index: int) -> Any:
    question_type = _value(question.type)
    options = list(question.options or [])
    if question_type == "SINGLE_CHOICE":
        if question.label.startswith("Курс"):
            return course
        if question.label.startswith("Форма"):
            return form
        return options[index % len(options)] if options else None
    if question_type == "URL":
        return f"https://vk.com/{username}"
    if question_type == "SHORT_TEXT":
        return f"ПИ2{4 - (index % 3)}-{(index % 4) + 1}"
    answer = LONG_ANSWERS[long_index % len(LONG_ANSWERS)]
    if question.required or index % 2 == 0:
        return answer
    return None


def _demo_content() -> SiteContent:
    base = DEFAULT_CONTENT.model_dump()
    base.update(
        {
            "about": {
                "title": "Что такое Школа Актива",
                "text": (
                    "Школа Актива собирает студентов, которым мало просто ходить на пары. "
                    "Здесь учатся придумывать события, вести проекты и договариваться в команде, "
                    "а потом делают это в своём вузе. Несколько дней вместе, много практики и люди, "
                    "с которыми потом хочется работать дальше."
                ),
                "points": ["Практика вместо лекций", "Команда на весь год", "Свой проект к концу Школы"],
            },
            "program": {
                "title": "Программа",
                "items": [
                    {
                        "title": "Мастер-классы",
                        "text": "Как придумать событие, найти на него людей и деньги и не выгореть по дороге.",
                    },
                    {
                        "title": "Командные кейсы",
                        "text": "Команды решают настоящие задачи студенческого совета вместе с наставниками.",
                    },
                    {
                        "title": "Защита проектов",
                        "text": "В конце Школы команды показывают свои идеи и получают обратную связь.",
                    },
                    {
                        "title": "Вечерняя программа",
                        "text": "Игры, костёр и разговоры, ради которых многие и приезжают.",
                    },
                    {
                        "title": "Встречи с выпускниками",
                        "text": "Те, кто прошёл Школу раньше, рассказывают, что из этого вышло.",
                    },
                ],
            },
            "people": {
                "title": "Люди Школы",
                "items": [
                    {"name": "Аня (пример)", "role": "Участница", "photos": []},
                    {"name": "Миша (пример)", "role": "Медиа", "photos": []},
                    {"name": "Лиза (пример)", "role": "Ивент", "photos": []},
                    {"name": "Дима (пример)", "role": "Куратор", "photos": []},
                    {"name": "Соня (пример)", "role": "Мастер отбора", "photos": []},
                    {"name": "Глеб (пример)", "role": "Участник", "photos": []},
                ],
            },
            "history": {
                "title": "История",
                "items": [
                    {
                        "year": "2023",
                        "title": "Пример: первая Школа",
                        "text": "Демо-текст. Настоящую историю впишут организаторы в админке.",
                        "photo": None,
                    },
                    {
                        "year": "2024",
                        "title": "Пример: вторая Школа",
                        "text": "Демо-текст. Замените в «Админка → Сайт → История».",
                        "photo": None,
                    },
                    {"year": "2025", "title": "Пример: третья Школа", "text": "Демо-текст.", "photo": None},
                    {"year": "2026", "title": "Пример: эта Школа", "text": "Демо-текст.", "photo": None},
                ],
            },
            "venue": {
                "title": "Где и когда",
                "place": "Загородная база (пример)",
                "dates": "Летом 2026 (пример)",
                "text": "Демо-текст. Точное место и даты появятся здесь, когда их объявят.",
                "photos": [],
            },
            "contacts": {"telegram": "https://t.me/example", "vk": "", "email": ""},
        }
    )
    return SiteContent.model_validate(base)


def run_demo_applications(session: Session, now: datetime | None = None) -> dict[str, Any]:
    """Добавить демо-кандидатов и тексты сайта. Коммит делает вызывающий (кроме назначений)."""
    now = now or utcnow()
    season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
    if season is None:
        raise LegacyError("Нет текущего сезона — сначала выполните seed.")
    master = session.execute(select(Roles).where(Roles.slug == "master")).scalar_one_or_none()
    if master is None:
        raise LegacyError("Нет роли «Мастер отбора» — сначала выполните seed.")

    master_email = f"voronov@{DEMO_DOMAIN}"
    voronov = session.execute(select(Users).where(Users.email == master_email)).scalar_one_or_none()
    if voronov is None:
        voronov = Users(email=master_email, firstName="Илья", lastName="Воронов")
        session.add(voronov)
        session.flush()
    existing_role = session.execute(
        select(UserRoles).where(UserRoles.userId == voronov.id, UserRoles.roleId == master.id)
    ).scalar_one_or_none()
    if existing_role is None:
        session.add(UserRoles(id=new_cuid(), userId=voronov.id, roleId=master.id, assignedAt=now))
        session.flush()

    questions = (
        session.execute(
            select(FormQuestions)
            .where(FormQuestions.seasonId == season.id, FormQuestions.stageKind == "APPLICATION")
            .order_by(FormQuestions.order.asc())
        )
        .scalars()
        .all()
    )

    created = 0
    for index, (last_name, first_name, middle_name, username, form, course) in enumerate(CANDIDATES):
        email = f"{username}@{DEMO_DOMAIN}"
        user = session.execute(select(Users).where(Users.email == email)).scalar_one_or_none()
        if user is None:
            user = Users(
                email=email,
                firstName=first_name,
                lastName=last_name,
                telegramUsername=username,
            )
            session.add(user)
            session.flush()
        exists = session.execute(
            select(Applications.id).where(Applications.seasonId == season.id, Applications.userId == user.id)
        ).scalar_one_or_none()
        if exists is not None:
            continue

        application = Applications(
            seasonId=season.id,
            userId=user.id,
            status="SUBMITTED",
            lastName=last_name,
            firstName=first_name,
            middleName=middle_name,
            studentId=None if index % 3 == 0 else f"2024{1000 + index * 37}",
            submittedAt=now - timedelta(hours=(len(CANDIDATES) - index) * 3),
            updatedAt=now,
        )
        session.add(application)
        session.flush()
        long_index = 0
        for question in questions:
            if _value(question.type) in ("LONG_TEXT", "MULTI_CHOICE") or _value(question.type) not in (
                "SINGLE_CHOICE",
                "URL",
                "SHORT_TEXT",
            ):
                value = _demo_answer(question, index, username, form, course, long_index)
                long_index += 1
            else:
                value = _demo_answer(question, index, username, form, course, long_index)
            if value is None or value == "":
                continue
            session.add(
                Answers(
                    applicationId=application.id,
                    questionId=question.id,
                    value=value,
                    updatedAt=now,
                )
            )
        session.flush()
        assign_application(session, application.id, "APPLICATION", None)
        created += 1

    site_created = False
    if session.execute(select(SiteContents.id).where(SiteContents.seasonId == season.id)).scalar_one_or_none() is None:
        content = _demo_content()
        session.add(
            SiteContents(
                id=new_cuid(),
                seasonId=season.id,
                data=content.model_dump(),
                updatedAt=now,
                updatedById=None,
            )
        )
        session.flush()
        site_created = True

    return {
        "created": created,
        "master_id": voronov.id,
        "master_email": master_email,
        "candidates": len(CANDIDATES),
        "site_content": site_created,
    }
