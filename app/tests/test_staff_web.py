"""Тесты клиентской части тикета 29: 26 шаблонов, права, графики, Mini App.

Не требуют PostgreSQL: шаблоны рендерятся отдельным Jinja2-окружением с
синтетическими данными, повторяющими контракты API тикетов 08–26.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.web import staff as web

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "app" / "templates"
STATIC = ROOT / "app" / "static" / "staff"
FRONTEND = ROOT / "frontend"


def user(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "user-master",
        "name": "Анна Мастер",
        "firstName": "Анна",
        "email": "anna@demo.local",
        "avatar": None,
        "isOwner": False,
        "isStaff": True,
        "permissions": ["applications.review"],
    }
    base.update(overrides)
    return base


def nav(**overrides: Any) -> dict[str, Any]:
    can = {
        "review": True,
        "viewAll": True,
        "assign": True,
        "stages": True,
        "messages": True,
        "decide": True,
        "interviews": True,
        "dashboards": True,
        "roles": True,
        "forms": True,
        "broadcast": True,
        "audit": True,
        "team": True,
        "content": True,
    }
    base: dict[str, Any] = {
        "todo": 2,
        "homeworkTodo": 1,
        "assessmentTodo": 0,
        "messages": 1,
        "stages": {"APPLICATION": "open", "HOMEWORK": "open", "ASSESSMENT": "open", "INTERVIEW": "open"},
        "can": can,
    }
    base.update(overrides)
    return base


def base_context() -> dict[str, Any]:
    return {"user": user(), "nav": nav(), "current_path": "/staff"}


def criteria() -> list[dict[str, Any]]:
    return [
        {
            "id": "crit-1",
            "title": "Мотивация",
            "badge": "Сквозная",
            "description": "Насколько осознанно идёт",
            "indicators": "1) Отвечает по делу\n2) Приводит примеры",
            "examples": "Пример ответа",
            "maxScore": 4,
            "levels": [
                {"score": 0, "text": "Нет мотивации"},
                {"score": 2, "text": "Формально"},
                {"score": 4, "text": "Ярко и по делу"},
            ],
        },
        {
            "id": "crit-2",
            "title": "Команда",
            "badge": None,
            "description": None,
            "indicators": None,
            "examples": None,
            "maxScore": 2,
            "levels": [],
        },
    ]


def review(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "review-1",
        "reviewer": {"id": "user-master", "name": "Анна Мастер"},
        "isMine": True,
        "released": False,
        "scores": {"crit-1": 4},
        "scoreComments": {"crit-1": "Сильное выступление"},
        "markers": {"marker-1": "Лидер"},
        "comment": "Рекомендую",
        "summary": {"total": 4, "max": 6, "status": "progress"},
        "updatedAt": "2026-11-02T09:00:00.000Z",
        "updatedBy": "Анна Мастер",
        "touched": True,
    }
    base.update(overrides)
    return base


def application_row() -> dict[str, Any]:
    return {
        "id": "app-1",
        "name": "Иванов Иван Иванович",
        "initials": "ИИ",
        "telegramUsername": "ivan",
        "faculty": "МЭО",
        "submittedAt": "2026-11-01T09:00:00.000Z",
        "reviewers": [{"id": "user-master", "name": "Анна Мастер", "isMe": True, "released": False}],
        "mine": True,
        "summary": {"total": 4, "max": 6, "status": "progress"},
        "missedAssessment": False,
        "markers": ["Лидер"],
    }


def application_list(scope: str = "mine") -> dict[str, Any]:
    return {
        "rows": [application_row()],
        "counts": {"all": 1, "todo": 1, "done": 0, "missed": 0},
        "unassigned": 1,
        "faculties": {"МЭО": 1},
    }


def card(stage: str = "APPLICATION") -> dict[str, Any]:
    return {
        "stage": stage,
        "id": "app-1",
        "name": "Иванов Иван Иванович",
        "initials": "ИИ",
        "telegramUsername": "ivan",
        "hasTelegram": True,
        "submittedAt": "2026-11-01T09:00:00.000Z",
        "missedAssessment": False,
        "task": "Расскажите о себе" if stage != "APPLICATION" else None,
        "homeworkTasks": [
            {"label": "Задание 1", "help": "# Задание 1\nСделайте презентацию\n[чат]\nКатя: Привет\n[/чат]"}
        ]
        if stage != "APPLICATION"
        else [],
        "submissions": [
            {
                "id": "sub-1",
                "submittedAt": "2026-11-03T10:00:00.000Z",
                "text": "Работа: https://drive.google.com/file/d/1",
                "via": "SITE",
                "file": {"id": "file-1", "filename": "work.pdf", "size": 2048000},
                "current": True,
            },
            {
                "id": "sub-0",
                "submittedAt": "2026-11-02T10:00:00.000Z",
                "text": "Старая версия",
                "via": "TELEGRAM",
                "file": None,
                "current": False,
            },
        ]
        if stage != "APPLICATION"
        else [],
        "interview": {
            "startsAt": "2026-11-05T09:00:00.000Z",
            "endsAt": "2026-11-05T09:45:00.000Z",
            "location": "Корпус 2, аудитория 602",
            "interviewers": ["Анна Мастер"],
        }
        if stage == "INTERVIEW"
        else None,
        "profile": {"lastName": "Иванов", "firstName": "Иван", "middleName": "Иванович", "studentId": "123456"},
        "questions": [
            {"id": "q-1", "section": "О себе", "label": "Почему ША?", "answer": "Хочу развиваться"},
            {"id": "q-2", "section": "О себе", "label": "Ссылка", "answer": "https://example.com/portfolio"},
            {"id": "q-3", "section": "О себе", "label": "Без ответа", "answer": None},
        ],
        "criteria": criteria(),
        "markers": [{"id": "marker-1", "title": "Лидер", "example": "Ведёт за собой"}],
        "reviews": [
            review(),
            review(id="review-2", isMine=False, reviewer={"id": "user-other", "name": "Пётр Мастер"}, released=True),
        ],
    }


def guide() -> dict[str, Any]:
    return {
        "columns": [
            {"id": "user-master", "name": "Анна Мастер", "isMine": True, "assigned": True},
            {"id": "user-other", "name": "Пётр Мастер", "isMine": False, "assigned": True},
        ],
        "notes": [{"questionId": "gq-1", "authorId": "user-other", "note": "Ответил уверенно"}],
        "blocks": [
            {
                "block": "Знакомство",
                "items": [
                    {"id": "gq-1", "text": "Расскажите о себе", "intro": False},
                    {"id": "gq-2", "text": "Вводная", "intro": True},
                ],
            }
        ],
    }


def dashboard_payload() -> dict[str, Any]:
    return {
        "funnel": [
            {"key": "registered", "label": "Вошли на сайт", "count": 40},
            {"key": "started", "label": "Начали анкету", "count": 30},
            {"key": "submitted", "label": "Отправили анкету", "count": 20},
            {"key": "homework", "label": "Сдали ДЗ", "count": 15},
            {"key": "assessment", "label": "Придут на ЦО", "count": 12},
            {"key": "booked", "label": "Записались на собеседование", "count": 10},
            {"key": "accepted", "label": "Прошли отбор", "count": 4},
        ],
        "daily": [{"day": f"2026-11-{day:02d}", "registered": day % 4, "submitted": day % 3} for day in range(1, 31)],
        "stages": {
            "APPLICATION": {
                "max": 6,
                "reviewers": [
                    {"id": "r1", "name": "Анна Мастер", "avatar": None, "assigned": 5, "done": 4, "average": 4.2},
                    {"id": "r2", "name": "Пётр Мастер", "avatar": None, "assigned": 3, "done": 3, "average": 3.1},
                ],
                "histogram": [0, 0, 1, 2, 3, 4],
                "overall": 3.8,
            },
            "HOMEWORK": {"max": 4, "reviewers": [], "histogram": [], "overall": None},
            "INTERVIEW": {"max": 6, "reviewers": [], "histogram": [], "overall": None},
        },
        "breakdowns": [
            {"question": "Курс", "rows": [{"label": "1 курс", "count": 12}, {"label": "2 курс", "count": 8}]}
        ],
        "channels": {
            "candidates": 30,
            "telegram": 24,
            "push": 10,
            "deliveries": [
                {"channel": "TELEGRAM", "sent": 100, "skipped": 5, "failed": 2, "pending": 1},
                {"channel": "PUSH", "sent": 40, "skipped": 3, "failed": 0, "pending": 0},
            ],
        },
        "games": {"players": 12, "plays": 40},
        "assessment": {
            "days": [{"day": "2026-11-02", "reserve": False, "attended": 8, "missed": 2, "pending": 1}],
            "options": [{"day": "2026-11-02", "reserve": False}],
            "conversion": [
                {"key": "attended", "label": "Пришли", "count": 8},
                {"key": "booked", "label": "Записались", "count": 6},
            ],
        },
        "interviews": {
            "days": [{"day": "2026-11-05", "slots": 10, "booked": 8, "scored": 5}],
            "options": [{"day": "2026-11-05"}],
        },
        "today": {
            "day": "2026-11-05",
            "places": [{"location": "Корпус 2", "slots": 10, "booked": 8}],
            "upcoming": [
                {"time": "09:00", "candidate": "Иванов Иван", "location": "Корпус 2", "room": "602", "started": False}
            ],
            "assessment": {"attended": 8, "missed": 2, "pending": 1},
            "reschedules": 1,
            "waiting": 0,
        },
        "seats": {
            "rows": [
                {"day": "2026-11-05", "location": "Корпус 2", "slots": 10, "booked": 8},
                {"day": "2026-11-06", "location": "Корпус 2", "slots": 8, "booked": 5},
            ],
            "notBooked": 5,
            "eligibleNotBooked": 3,
        },
        "backlog": {
            "open": 1,
            "buckets": [
                {"label": "Ждут меньше 6 часов", "count": 1},
                {"label": "От 6 до 24 часов", "count": 0},
                {"label": "Дольше суток", "count": 0},
            ],
            "rows": [
                {"threadId": "t1", "name": "Иванов Иван", "faculty": "МЭО", "waitingHours": 2, "lastByStaff": None}
            ],
        },
        "agreement": {
            "APPLICATION": [
                {
                    "title": "Мотивация",
                    "maxScore": 4,
                    "overall": 3.0,
                    "reviewers": [
                        {"name": "Анна Мастер", "mean": 3.5, "n": 4},
                        {"name": "Пётр Мастер", "mean": 2.5, "n": 3},
                    ],
                },
            ],
            "HOMEWORK": [],
            "INTERVIEW": [],
        },
        "speed": {
            "stages": [
                {"stage": "APPLICATION", "medianMinutes": 12.5, "samples": 20},
                {"stage": "HOMEWORK", "medianMinutes": None, "samples": 0},
                {"stage": "INTERVIEW", "medianMinutes": 5, "samples": 3},
            ],
            "bookingLeadHours": 24.5,
            "bookingSamples": 10,
        },
        "gaps": [
            {
                "id": "app-1",
                "name": "Иванов Иван",
                "faculty": "МЭО",
                "application": 80,
                "homework": 75,
                "assessment": 70,
                "interview": 40,
                "gap": -40,
            }
        ],
        "final": {
            "count": 5,
            "mean": 4.2,
            "maxTotal": 6,
            "histogram": [0, 0, 1, 1, 2, 1],
            "stageMeans": [
                {"stage": "APPLICATION", "mean": 3.8, "max": 4},
                {"stage": "INTERVIEW", "mean": 4.5, "max": 6},
            ],
            "accepted": 2,
            "rejected": 1,
        },
        "faculties": [
            {"faculty": "МЭО", "submitted": 10, "accepted": 3, "rejected": 2, "pending": 5, "meanFinal": 4.1}
        ],
        "waiting": {
            "assessment": {"count": 1, "rows": [{"id": "app-2", "name": "Петров Пётр", "faculty": "МЭО"}]},
            "interview": {
                "count": 1,
                "rows": [{"id": "app-3", "name": "Сидоров Сидор", "faculty": "ВШУ", "daysLeft": 2}],
            },
            "byFaculty": [
                {"faculty": "МЭО", "assessment": 1, "interview": 0},
                {"faculty": "ВШУ", "assessment": 0, "interview": 1},
            ],
        },
        "deliveries": {
            "days": [{"day": "2026-11-04", "sent": 10, "failed": 1, "skipped": 2}],
            "categories": [{"category": "SELECTION", "created": 10, "sent": 9, "failed": 1}],
        },
        "activity": {
            "games": {"players": 12, "plays": 40, "players7": 4, "plays7": 9},
            "quiz": {"takers": 15, "meanPercent": 72},
            "daily": {"solvers": 8, "solvers7": 3},
            "byStage": [{"key": "submitted", "label": "Отправили анкету", "total": 20, "players": 8}],
        },
        "sourceOptions": ["Соцсети", "От друзей"],
        "milestones": {
            "days": [
                {"day": "2026-11-01", "submitted": 4, "assessment": 2, "interviews": 1, "accepted": 0},
                {"day": "2026-11-02", "submitted": 3, "assessment": 5, "interviews": 2, "accepted": 1},
            ],
            "totals": {"submitted": 7, "assessment": 7, "interviews": 3, "accepted": 1},
            "buildings": [{"building": "Корпус 2", "assessment": 5, "interviews": 3}],
            "faculties": [{"faculty": "МЭО", "submitted": 4, "assessment": 4, "interviews": 2, "accepted": 1}],
        },
        "masters": [{"id": "m1", "name": "Анна Мастер"}, {"id": "m2", "name": "Пётр Мастер"}],
        "masterDays": [{"day": "2026-11-05", "slots": 6, "booked": 5}],
    }


def site_content() -> dict[str, Any]:
    photo = {"id": "abc12345678901234567", "alt": "Фото"}
    return {
        "hero": {"tagline": "Отбор в Школу Актива"},
        "about": {"title": "О Школе", "text": "Текст о школе", "points": ["Первый тезис"]},
        "selection": {
            "title": "Как попасть",
            "intro": "Вступление",
            "steps": {
                "APPLICATION": "Анкета",
                "HOMEWORK": "ДЗ",
                "ASSESSMENT": "ЦО",
                "INTERVIEW": "Собес",
                "RESULTS": "Итоги",
            },
        },
        "program": {"title": "Программа", "items": [{"title": "Пункт 1", "text": "Описание"}]},
        "people": {"title": "Люди", "items": [{"name": "Анна", "role": "Медиа", "photos": [photo]}]},
        "history": {
            "title": "История",
            "items": [{"year": "2020", "title": "Первый набор", "text": "Было круто", "photo": photo}],
        },
        "venue": {
            "title": "Место",
            "place": "Лесное озеро",
            "dates": "10-14 июля",
            "text": "Как добраться",
            "photos": [photo],
        },
        "faq": {"title": "Вопросы", "items": [{"question": "Как подать?", "answer": "Заполнить анкету"}]},
        "contacts": {
            "telegram": "https://t.me/schoolofactivity",
            "vk": "https://vk.ru/schoolofactivity",
            "email": "hello@example.com",
        },
    }


def page_contexts() -> dict[str, dict[str, Any]]:
    base = base_context()
    admin_nav = nav()
    return {
        "staff/index.html.j2": {
            **base,
            "current_path": "/staff",
            "nav": nav(todo=2),
            "summary": {"counts": {"all": 3, "todo": 2, "done": 1}},
            "list": application_list("mine"),
        },
        "staff/all.html.j2": {
            **base,
            "current_path": "/staff/all",
            "can_assign": True,
            "summary": {"unassigned": 1},
            "list": application_list("all"),
        },
        "staff/homework.html.j2": {
            **base,
            "current_path": "/staff/homework",
            "list": application_list("mine"),
            "scope": "mine",
        },
        "staff/applications/[id].html.j2": {
            **base,
            "current_path": "/staff",
            "data": {
                "card": card("INTERVIEW"),
                "stage": "INTERVIEW",
                "canEdit": True,
                "canAssign": True,
                "scope": "all",
                "guide": guide(),
                "prev": "app-0",
                "next": "app-2",
            },
            "history": {
                "stages": [
                    {
                        "label": "Анкета",
                        "reviews": [
                            {
                                "reviewer": "Анна Мастер",
                                "total": 5,
                                "max": 6,
                                "percent": 83,
                                "criteria": [{"title": "Мотивация", "max": 4, "score": 4, "comment": "Отлично"}],
                                "markers": [{"title": "Лидер", "note": "Ведёт"}],
                                "comment": "Рекомендую",
                            }
                        ],
                    }
                ]
            },
            "colleagues": [{"id": "user-other", "name": "Пётр Мастер", "load": "2 из 5"}],
            "reviewers": [{"id": "user-other", "name": "Пётр Мастер", "load": "2 из 5"}],
            "can_message": True,
            "can_manage_interviews": True,
        },
        "staff/applications/[id].html.j2#application": {
            **base,
            "current_path": "/staff",
            "data": {
                "card": card("APPLICATION"),
                "stage": "APPLICATION",
                "canEdit": True,
                "canAssign": False,
                "scope": "mine",
                "guide": None,
                "prev": None,
                "next": None,
            },
            "history": {"stages": []},
        },
        "staff/assessment/index.html.j2": {
            **base,
            "current_path": "/staff/assessment",
            "data": {
                "manage": True,
                "viewAll": True,
                "me": "user-master",
                "year": 2026,
                "criteria": 2,
                "notInvited": 1,
                "noFaculty": 1,
                "hasReserve": True,
                "sessions": [
                    {
                        "id": "sess-1",
                        "title": "Понедельник: МЭО",
                        "building": "2",
                        "room": "305",
                        "startsAt": "2026-11-02T05:30:00.000Z",
                        "note": "Вход со двора",
                        "faculties": ["МЭО"],
                        "reserve": False,
                        "capacity": 50,
                        "occupied": 12,
                        "invitedAt": "2026-10-25T09:00:00.000Z",
                        "stale": True,
                        "counts": {"invited": 20, "going": 12, "reserve": 2, "cant": 1, "silent": 5},
                        "groups": [
                            {
                                "id": "grp-1",
                                "title": "Подгруппа 1",
                                "faculty": "МЭО",
                                "experts": [{"id": "user-master", "name": "Анна Мастер"}],
                                "members": 6,
                                "done": 2,
                            }
                        ],
                    }
                ],
                "reserveQueue": [
                    {
                        "applicationId": "app-5",
                        "name": "Резервов Резерв",
                        "faculty": "МЭО",
                        "queuedAt": "2026-11-01T09:00:00.000Z",
                        "offered": False,
                    }
                ],
            },
        },
        "staff/assessment/[id].html.j2": {
            **base,
            "current_path": "/staff/assessment",
            "data": {
                "isExpert": True,
                "manage": True,
                "me": "user-master",
                "sheet": {
                    "id": "grp-1",
                    "title": "Подгруппа 1",
                    "session": {"id": "sess-1", "title": "Понедельник: МЭО"},
                    "building": "2",
                    "room": "305",
                    "startsAt": "2026-11-02T05:30:00.000Z",
                    "note": None,
                    "experts": [
                        {"id": "user-master", "name": "Анна Мастер"},
                        {"id": "user-other", "name": "Пётр Мастер"},
                    ],
                    "criteria": criteria(),
                    "markers": [{"id": "marker-1", "title": "Лидер", "example": "Ведёт за собой"}],
                    "members": [
                        {"applicationId": "app-1", "name": "Иванов Иван", "reviews": [review()]},
                        {
                            "applicationId": "app-2",
                            "name": "Петров Пётр",
                            "reviews": [
                                review(
                                    id="review-3", isMine=False, reviewer={"id": "user-other", "name": "Пётр Мастер"}
                                )
                            ],
                        },
                    ],
                    "notes": {
                        "columns": [
                            {"id": "user-master", "name": "Анна Мастер", "isMine": True, "expert": True},
                            {"id": "user-other", "name": "Пётр Мастер", "isMine": False, "expert": True},
                        ],
                        "tasks": [{"id": "task-1", "title": "Представление инициативы"}],
                        "taskNotes": [
                            {
                                "taskId": "task-1",
                                "applicationId": "app-1",
                                "authorId": "user-other",
                                "text": "Взял роль спикера",
                            }
                        ],
                        "groupNotes": [{"authorId": "user-other", "text": "Атмосфера рабочая"}],
                    },
                },
            },
            "selected": "app-1",
        },
        "staff/assessment/session/[id].html.j2": {
            **base,
            "current_path": "/staff/assessment",
            "data": {
                "manage": True,
                "experts": [{"id": "user-master", "name": "Анна Мастер"}],
                "targets": [
                    {
                        "id": "sess-1",
                        "title": "Понедельник: МЭО",
                        "startsAt": "2026-11-02T05:30:00.000Z",
                        "reserve": False,
                    },
                    {
                        "id": "sess-2",
                        "title": "Вторник: СНиМК",
                        "startsAt": "2026-11-03T05:30:00.000Z",
                        "reserve": False,
                    },
                ],
                "page": {
                    "session": {
                        "id": "sess-1",
                        "title": "Понедельник: МЭО",
                        "building": "2",
                        "room": "305",
                        "startsAt": "2026-11-02T05:30:00.000Z",
                        "note": None,
                        "faculties": ["МЭО"],
                        "reserve": False,
                        "capacity": 50,
                        "occupied": 12,
                        "invitedAt": "2026-10-25T09:00:00.000Z",
                        "stale": False,
                        "counts": {"invited": 20, "going": 12, "reserve": 2, "cant": 1, "silent": 5},
                    },
                    "answers": {
                        "going": [
                            {
                                "applicationId": "app-1",
                                "name": "Иванов Иван",
                                "faculty": "МЭО",
                                "answer": "GOING",
                                "attended": False,
                                "groupId": None,
                                "homeworkLinks": [{"label": "Работа", "url": "https://drive.google.com/file/d/1"}],
                            }
                        ],
                        "reserve": [],
                        "cant": [],
                        "silent": [
                            {
                                "applicationId": "app-2",
                                "name": "Петров Пётр",
                                "faculty": "МЭО",
                                "answer": None,
                                "attended": False,
                                "groupId": "grp-1",
                                "homeworkLinks": [],
                            }
                        ],
                    },
                    "groups": [
                        {
                            "id": "grp-1",
                            "title": "Подгруппа 1",
                            "faculty": "МЭО",
                            "experts": [{"id": "user-master", "name": "Анна Мастер"}],
                            "members": 1,
                            "done": 0,
                            "people": [
                                {
                                    "applicationId": "app-2",
                                    "name": "Петров Пётр",
                                    "faculty": "МЭО",
                                    "answer": None,
                                    "attended": False,
                                    "groupId": "grp-1",
                                    "homeworkLinks": [],
                                }
                            ],
                        }
                    ],
                    "unassigned": [
                        {
                            "applicationId": "app-1",
                            "name": "Иванов Иван",
                            "faculty": "МЭО",
                            "answer": "GOING",
                            "attended": True,
                            "groupId": None,
                            "homeworkLinks": [],
                        }
                    ],
                    "noFaculty": [{"applicationId": "app-9", "name": "Безфакультетов Без", "faculty": None}],
                },
            },
        },
        "staff/assessment/non-attendance.html.j2": {
            **base,
            "current_path": "/staff/assessment/non-attendance",
            "data": {
                "total": 2,
                "faculty": "",
                "days": [
                    {
                        "key": "2026-11-02",
                        "day": "2026-11-02",
                        "reserve": False,
                        "people": [{"id": "app-1", "name": "Иванов Иван", "faculty": "МЭО"}],
                    },
                    {
                        "key": "reserve",
                        "day": None,
                        "reserve": True,
                        "people": [{"id": "app-2", "name": "Петров Пётр", "faculty": None}],
                    },
                ],
            },
        },
        "staff/interviews.html.j2": {
            **base,
            "current_path": "/staff/interviews",
            "nav": nav(),
            "pool": {"people": [{"id": "m1", "name": "Анна Мастер"}, {"id": "m2", "name": "Пётр Мастер"}]},
            "data": {
                "slots": [
                    {
                        "id": "slot-1",
                        "archivedAt": None,
                        "startsAt": "2026-11-05T06:00:00.000Z",
                        "endsAt": "2026-11-05T06:45:00.000Z",
                        "location": "Корпус 2",
                        "room": "602",
                        "capacity": 1,
                        "interviewers": [{"id": "m1", "name": "Анна Мастер"}],
                        "mine": True,
                        "bookings": [
                            {
                                "applicationId": "app-1",
                                "name": "Иванов Иван",
                                "faculty": "МЭО",
                                "hasTelegram": True,
                                "reschedulesUsed": 0,
                                "scoreSummary": [{"label": "Анкета", "percent": 80}, {"label": "ДЗ", "percent": None}],
                            }
                        ],
                    },
                    {
                        "id": "slot-2",
                        "archivedAt": None,
                        "startsAt": "2026-11-06T06:00:00.000Z",
                        "endsAt": "2026-11-06T06:45:00.000Z",
                        "location": "Корпус 1",
                        "room": None,
                        "capacity": 1,
                        "interviewers": [{"id": "m2", "name": "Пётр Мастер"}],
                        "mine": False,
                        "bookings": [],
                    },
                ]
            },
        },
        "staff/decisions.html.j2": {
            **base,
            "current_path": "/staff/decisions",
            "data": {
                "rows": [
                    {
                        "id": "app-1",
                        "name": "Иванов Иван",
                        "initials": "ИИ",
                        "faculty": "МЭО",
                        "telegramUsername": "ivan",
                        "assessmentPassed": True,
                        "decision": "PASSED",
                        "published": False,
                        "average": 4.2,
                        "max": 6,
                        "reviewed": 3,
                        "reviewers": 4,
                        "markers": ["Лидер"],
                        "latestComment": "Сильный кандидат",
                        "commentCount": 1,
                        "parts": [
                            {"stage": "APPLICATION", "average": 3.5, "max": 4},
                            {"stage": "HOMEWORK", "average": None, "max": 4},
                            {"stage": "INTERVIEW", "average": 5, "max": 6},
                        ],
                        "participation": {"state": "confirmed", "hasScan": True},
                    },
                    {
                        "id": "app-2",
                        "name": "Резервов Резерв",
                        "initials": "РР",
                        "faculty": None,
                        "telegramUsername": None,
                        "assessmentPassed": False,
                        "decision": "RESERVE",
                        "published": True,
                        "average": None,
                        "max": 6,
                        "reviewed": 0,
                        "reviewers": 0,
                        "markers": [],
                        "latestComment": None,
                        "commentCount": 0,
                        "parts": [],
                        "participation": None,
                    },
                ]
            },
        },
        "staff/dashboards.html.j2": {
            **base,
            "current_path": "/staff/dashboards",
            "data": dashboard_payload(),
            "master": "m1",
            "faculty": "МЭО",
            "course": "1",
            "source": "Соцсети",
            "building": "Корпус 2",
            "from": "2026-11-01",
            "to": "2026-11-30",
            "cumulative": True,
            "updated_at": "2026-11-05T09:00:00.000Z",
            "tomorrow": "2026-11-06",
            "day_after": "2026-11-07",
            "assessment_day": "2026-11-02",
            "interview_day": "2026-11-05",
            "quality_stage": "APPLICATION",
            "review_stage": "APPLICATION",
        },
        "staff/messages.html.j2": {
            **base,
            "current_path": "/staff/messages",
            "list": {
                "rows": [
                    {
                        "id": "thread-1",
                        "name": "Иванов Иван",
                        "initials": "ИИ",
                        "telegramUsername": "ivan",
                        "applicationStatus": "submitted",
                        "lastText": "Здравствуйте!",
                        "lastAuthor": "CANDIDATE",
                        "lastMessageAt": "2026-11-05T09:00:00.000Z",
                        "unread": True,
                    }
                ],
                "unread": 1,
            },
            "thread_id": "thread-1",
            "thread": {
                "id": "thread-1",
                "name": "Иванов Иван",
                "telegramUsername": "ivan",
                "hasTelegram": True,
                "application": {"id": "app-1", "status": "SUBMITTED"},
                "messages": [
                    {
                        "id": "msg-1",
                        "author": "CANDIDATE",
                        "authorName": "Иван",
                        "text": "Здравствуйте!",
                        "via": "SITE",
                        "createdAt": "2026-11-05T09:00:00.000Z",
                    },
                    {
                        "id": "msg-2",
                        "author": "STAFF",
                        "authorName": "Анна Мастер",
                        "text": "Добрый день!",
                        "via": "SITE",
                        "createdAt": "2026-11-05T09:05:00.000Z",
                    },
                    {
                        "id": "msg-3",
                        "author": "BOT",
                        "authorName": "Бот",
                        "text": "Напоминание",
                        "via": "TELEGRAM",
                        "createdAt": "2026-11-05T09:06:00.000Z",
                    },
                ],
            },
        },
        "staff/me.html.j2": {
            **base,
            "current_path": "/staff/me",
            "user": user(avatar="/api/avatars/key"),
            "data": {
                "firstName": "Анна",
                "lastName": "Мастер",
                "email": "anna@demo.local",
                "login": "anna",
                "telegram": {"linked": True, "username": "anna_master"},
                "passwordSetAt": "2026-09-01T09:00:00.000Z",
                "isOwner": False,
                "since": "2026-01-01T09:00:00.000Z",
                "roles": [{"name": "Мастер отбора", "color": "#1c63ff"}],
                "work": [{"stage": "APPLICATION", "assigned": 5, "done": 3}],
                "interviews": 2,
            },
        },
        "staff/stages.html.j2": {
            **base,
            "current_path": "/staff/stages",
            "data": {
                "season": {
                    "title": "Школа Актива 2026",
                    "stages": [
                        {
                            "id": "st-1",
                            "kind": "APPLICATION",
                            "title": "Анкета",
                            "description": "Заполните анкету",
                            "state": "open",
                            "mode": "AUTO",
                            "opensAt": "2026-10-01T00:00:00.000Z",
                            "closesAt": "2026-10-31T20:59:00.000Z",
                        },
                        {
                            "id": "st-2",
                            "kind": "HOMEWORK",
                            "title": "Домашнее задание",
                            "description": None,
                            "state": "upcoming",
                            "mode": "CLOSED",
                            "opensAt": None,
                            "closesAt": None,
                        },
                    ],
                }
            },
        },
        "staff/admin/index.html.j2": {**base, "current_path": "/staff/admin", "nav": admin_nav},
        "staff/admin/people.html.j2": {
            **base,
            "current_path": "/staff/admin/people",
            "nav": admin_nav,
            "user": user(isOwner=True),
            "data": {
                "people": [
                    {
                        "id": "user-master",
                        "name": "Анна Мастер",
                        "nickname": "anna",
                        "email": "anna@demo.local",
                        "telegramUsername": "anna_master",
                        "avatar": None,
                        "blocked": False,
                        "isOwner": False,
                        "hasPassword": True,
                        "hasTelegram": True,
                        "roles": [{"id": "role-1", "name": "Мастер"}],
                        "application": "none",
                        "faculty": "МЭО",
                    },
                    {
                        "id": "user-draft",
                        "name": "Черновиков Иван",
                        "nickname": None,
                        "email": None,
                        "telegramUsername": None,
                        "avatar": None,
                        "blocked": False,
                        "isOwner": False,
                        "hasPassword": False,
                        "hasTelegram": False,
                        "roles": [],
                        "application": "draft",
                        "faculty": "МЭО",
                    },
                ]
            },
            "roles": {
                "roles": [
                    {"id": "role-1", "name": "Мастер", "grantable": True},
                    {"id": "role-2", "name": "Техадмин", "grantable": False},
                ]
            },
            "scope": "staff",
            "q": "",
        },
        "staff/admin/roles.html.j2": {
            **base,
            "current_path": "/staff/admin/roles",
            "nav": admin_nav,
            "data": {
                "groups": [
                    {
                        "key": "selection",
                        "label": "Отбор",
                        "permissions": [
                            {
                                "key": "applications.review",
                                "label": "Оценивать анкеты",
                                "description": "Проверять анкеты",
                            },
                            {
                                "key": "applications.assign",
                                "label": "Распределять",
                                "description": "Назначать мастеров",
                            },
                        ],
                    },
                    {
                        "key": "system",
                        "label": "Система",
                        "permissions": [{"key": "audit.view", "label": "Журнал", "description": "Смотреть журнал"}],
                    },
                ],
                "roles": [
                    {
                        "id": "role-1",
                        "name": "Мастер",
                        "description": "Оценивает",
                        "color": "#1c63ff",
                        "permissions": ["applications.review"],
                        "isSystem": False,
                        "people": 2,
                        "grantable": True,
                    },
                    {
                        "id": "role-2",
                        "name": "Техадмин",
                        "description": None,
                        "color": "#be2aff",
                        "permissions": ["applications.review", "applications.assign", "audit.view"],
                        "isSystem": True,
                        "people": 1,
                        "grantable": False,
                    },
                ],
            },
        },
        "staff/admin/forms.html.j2": {
            **base,
            "current_path": "/staff/admin/forms",
            "nav": admin_nav,
            "data": {
                "sections": [{"id": "sec-1", "title": "О себе", "description": "Расскажите о себе", "homework": False}],
                "questions": [
                    {
                        "id": "q-1",
                        "section": "О себе",
                        "type": "LONG_TEXT",
                        "label": "Почему ША?",
                        "help": "Подробно",
                        "required": True,
                        "options": [],
                        "maxLength": 3000,
                        "minLength": 200,
                        "format": None,
                        "answers": 3,
                    },
                    {
                        "id": "q-2",
                        "section": "О себе",
                        "type": "SINGLE_CHOICE",
                        "label": "Курс",
                        "help": None,
                        "required": True,
                        "options": ["1 курс", "2 курс"],
                        "maxLength": None,
                        "minLength": None,
                        "format": None,
                        "answers": 0,
                    },
                    {
                        "id": "q-3",
                        "section": "Без раздела",
                        "type": "SHORT_TEXT",
                        "label": "Telegram",
                        "help": None,
                        "required": False,
                        "options": [],
                        "maxLength": 100,
                        "minLength": 0,
                        "format": "TELEGRAM",
                        "answers": 0,
                    },
                ],
                "criteria": [
                    {
                        "id": "crit-1",
                        "stageKind": "APPLICATION",
                        "title": "Мотивация",
                        "badge": None,
                        "description": "Описание",
                        "indicators": None,
                        "examples": None,
                        "maxScore": 4,
                        "levels": [{"score": 0, "text": "Нет"}, {"score": 4, "text": "Да"}],
                        "scores": 2,
                    },
                    {
                        "id": "crit-2",
                        "stageKind": "INTERVIEW",
                        "title": "Речь",
                        "badge": "Сквозная",
                        "description": None,
                        "indicators": None,
                        "examples": None,
                        "maxScore": 2,
                        "levels": [],
                        "scores": 0,
                    },
                ],
                "markers": [
                    {
                        "id": "marker-1",
                        "stageKind": "APPLICATION",
                        "title": "Лидер",
                        "example": "Ведёт за собой",
                        "notes": 1,
                    },
                    {
                        "id": "marker-2",
                        "stageKind": "INTERVIEW",
                        "title": "Стрессоустойчивость",
                        "example": None,
                        "notes": 0,
                    },
                ],
            },
        },
        "staff/admin/forms-preview.html.j2": {
            **base,
            "current_path": "/staff/admin/forms-preview",
            "data": {
                "sections": [{"id": "sec-1", "title": "О себе", "description": "Расскажите", "homework": False}],
                "questions": [
                    {
                        "id": "q-1",
                        "section": "О себе",
                        "type": "LONG_TEXT",
                        "label": "Почему ША?",
                        "help": "Подробно",
                        "required": True,
                        "options": [],
                        "maxLength": 3000,
                        "minLength": 200,
                        "format": None,
                    },
                    {
                        "id": "q-2",
                        "section": "О себе",
                        "type": "SINGLE_CHOICE",
                        "label": "Курс",
                        "help": None,
                        "required": True,
                        "options": ["1 курс", "2 курс"],
                        "maxLength": None,
                        "minLength": None,
                        "format": None,
                    },
                    {
                        "id": "q-3",
                        "section": "О себе",
                        "type": "URL",
                        "label": "Портфолио",
                        "help": None,
                        "required": False,
                        "options": [],
                        "maxLength": None,
                        "minLength": None,
                        "format": None,
                    },
                ],
            },
        },
        "staff/admin/guide.html.j2": {
            **base,
            "current_path": "/staff/admin/guide",
            "nav": admin_nav,
            "data": {
                "questions": [
                    {
                        "id": "gq-1",
                        "order": 1,
                        "block": "Знакомство",
                        "text": "Расскажите о себе",
                        "intro": False,
                        "_count": {"notes": 2},
                    },
                    {
                        "id": "gq-2",
                        "order": 2,
                        "block": "Знакомство",
                        "text": "Вводная",
                        "intro": True,
                        "_count": {"notes": 0},
                    },
                ]
            },
        },
        "staff/admin/broadcast.html.j2": {
            **base,
            "current_path": "/staff/admin/broadcast",
            "nav": admin_nav,
            "segment": "sha_arrival",
            "preview": {"count": 12},
            "arrival_options": ["Буду", "поменялись планы"],
        },
        "staff/admin/broadcast.html.j2#participation": {
            **base,
            "current_path": "/staff/admin/broadcast",
            "nav": admin_nav,
            "segment": "sha_participation",
            "preview": {"count": 5},
        },
        "staff/admin/site.html.j2": {
            **base,
            "current_path": "/staff/admin/site",
            "nav": admin_nav,
            "data": {"content": site_content(), "defaults": site_content(), "images": []},
        },
        "staff/admin/quiz.html.j2": {
            **base,
            "current_path": "/staff/admin/quiz",
            "nav": admin_nav,
            "results": {
                "canExport": True,
                "stats": {
                    "participants": 5,
                    "average": 7.5,
                    "distribution": [{"score": 0, "count": 0}, {"score": 1, "count": 1}, {"score": 2, "count": 4}],
                    "questions": [
                        {"question": "Кто основал ША?", "answered": 5, "correctShare": 0.8, "averageMs": 5200},
                        {"question": "Сколько дней?", "answered": 5, "correctShare": 0.4, "averageMs": 8100},
                    ],
                    "bySource": {"site": 3, "bot": 2},
                },
            },
            "quiz": {
                "questions": [
                    {
                        "id": "qq-1",
                        "order": 1,
                        "text": "Кто основал ША?",
                        "options": ["А", "Б"],
                        "correct": 0,
                        "isActive": True,
                    },
                    {
                        "id": "qq-2",
                        "order": 2,
                        "text": "Сколько дней?",
                        "options": ["3", "5"],
                        "correct": 1,
                        "isActive": False,
                    },
                ]
            },
        },
        "staff/admin/audit.html.j2": {
            **base,
            "current_path": "/staff/admin/audit",
            "nav": admin_nav,
            "group": "review",
            "data": {
                "more": True,
                "rows": [
                    {
                        "id": "a-1",
                        "action": "review.score",
                        "label": "Балл по критерию",
                        "actor": "Анна Мастер",
                        "subject": "Иванов Иван",
                        "entityType": "review",
                        "entityId": "r1",
                        "meta": {"criterion": "Мотивация", "from": 2, "to": 4},
                        "createdAt": "2026-11-05T09:00:00.000Z",
                    },
                    {
                        "id": "a-2",
                        "action": "role.save",
                        "label": "Изменение роли",
                        "actor": None,
                        "subject": None,
                        "entityType": "role",
                        "entityId": "role-1",
                        "meta": {"name": "Мастер", "direction": -1},
                        "createdAt": "2026-11-04T09:00:00.000Z",
                    },
                ],
            },
        },
        "staff/admin/assessment-tasks.html.j2": {
            **base,
            "current_path": "/staff/admin/assessment-tasks",
            "nav": admin_nav,
            "data": {
                "tasks": [
                    {"id": "task-1", "title": "Представление инициативы", "order": 1, "active": True},
                    {"id": "task-2", "title": "Рефлексия", "order": 2, "active": False},
                ]
            },
        },
        "tg/index.html.j2": {},
    }


def render(template: str, context: dict[str, Any]) -> str:
    env = web.create_staff_environment(str(TEMPLATES))
    return str(env.get_template(template.split("#", 1)[0]).render(**context))


@pytest.mark.parametrize("template", list(page_contexts().keys()))
def test_every_ticket_29_template_renders(template: str) -> None:
    context = page_contexts()[template]
    html = render(template, context)
    assert "<!DOCTYPE html>" in html
    assert "Школа Актива" in html
    assert "Traceback" not in html
    assert "Undefined" not in html


def test_page_registry_has_26_pages_and_templates_exist() -> None:
    assert len(web.STAFF_PAGES) == 26
    urls = [page["url"] for page in web.STAFF_PAGES]
    assert len(set(urls)) == 26
    for page in web.STAFF_PAGES:
        assert (TEMPLATES / page["template"]).is_file(), page["template"]


def test_required_25_staff_routes_and_tg_covered() -> None:
    urls = {page["url"] for page in web.STAFF_PAGES}
    expected = {
        "/staff",
        "/staff/all",
        "/staff/applications/{id}",
        "/staff/homework",
        "/staff/assessment",
        "/staff/assessment/{id}",
        "/staff/assessment/session/{id}",
        "/staff/assessment/non-attendance",
        "/staff/interviews",
        "/staff/decisions",
        "/staff/dashboards",
        "/staff/messages",
        "/staff/me",
        "/staff/stages",
        "/staff/admin",
        "/staff/admin/people",
        "/staff/admin/roles",
        "/staff/admin/forms",
        "/staff/admin/forms-preview",
        "/staff/admin/guide",
        "/staff/admin/broadcast",
        "/staff/admin/site",
        "/staff/admin/quiz",
        "/staff/admin/audit",
        "/staff/admin/assessment-tasks",
        "/tg",
    }
    assert urls == expected


def test_nav_tabs_follow_permissions_not_role_names() -> None:
    master = nav(can={"review": True, "interviews": True})
    tabs = web.nav_tabs(master, "/staff")
    assert [tab["to"] for tab in tabs] == ["/staff", "/staff/homework", "/staff/assessment", "/staff/interviews"]
    assert tabs[0]["active"] is True

    owner = nav(can={key: True for key in nav()["can"]})
    tabs = web.nav_tabs(owner, "/staff/admin/people")
    assert len(tabs) == 9
    admin_tab = next(tab for tab in tabs if tab["to"] == "/staff/admin")
    assert admin_tab["active"] is True
    only_interviews = web.nav_tabs({"can": {}, "stages": {"INTERVIEW": "upcoming"}}, "/staff")
    assert [tab["to"] for tab in only_interviews] == ["/staff/interviews"]
    assert only_interviews[0]["locked"] is True


def test_locked_tabs_respect_stage_and_assign_rights() -> None:
    locked = nav(
        can={"review": True, "assign": False, "interviews": False, "messages": True},
        stages={"APPLICATION": "upcoming", "HOMEWORK": "upcoming", "ASSESSMENT": "upcoming", "INTERVIEW": "upcoming"},
    )
    tabs = {tab["to"]: tab for tab in web.nav_tabs(locked, "/staff")}
    assert tabs["/staff"]["locked"] is True
    assert tabs["/staff/messages"]["locked"] is False
    assert tabs["/staff/assessment"]["locked"] is True
    assert tabs["/staff/interviews"]["locked"] is True

    assigner = nav(
        can={"review": True, "assign": True, "interviews": True},
        stages={"APPLICATION": "upcoming", "HOMEWORK": "upcoming", "ASSESSMENT": "upcoming", "INTERVIEW": "upcoming"},
    )
    tabs2 = {tab["to"]: tab for tab in web.nav_tabs(assigner, "/staff")}
    assert tabs2["/staff/assessment"]["locked"] is False
    assert tabs2["/staff/interviews"]["locked"] is False


def test_admin_sections_rights() -> None:
    sections = web.admin_sections(nav(can={"stages": True, "forms": True}))
    assert [item["to"] for item in sections] == [
        "/staff/stages",
        "/staff/admin/forms",
        "/staff/admin/quiz",
        "/staff/admin/guide",
        "/staff/admin/assessment-tasks",
    ]
    assert web.admin_sections({"can": {}}) == []


def test_can_access_page_rights() -> None:
    assert web.can_access("/staff/decisions", nav(can={"decide": True}))
    assert not web.can_access("/staff/decisions", nav(can={"review": True}))
    assert web.can_access("/staff/applications/x", nav(can={"review": True}))
    assert web.can_access("/staff/assessment/session/x", nav(can={"assign": True}))
    assert not web.can_access("/staff/assessment/session/x", nav(can={"review": True}))
    assert web.can_access("/tg", None)


def test_master_sees_only_allowed_tabs_in_rendered_layout() -> None:
    html = render(
        "staff/index.html.j2",
        {
            **page_contexts()["staff/index.html.j2"],
            "nav": nav(can={"review": True, "viewAll": False, "messages": False}),
            "user": user(),
        },
    )
    assert 'href="/staff"' in html
    assert 'href="/staff/decisions"' not in html
    assert 'href="/staff/dashboards"' not in html
    assert 'href="/staff/admin"' not in html


def test_template_autoescape_escapes_user_data() -> None:
    html = render(
        "staff/messages.html.j2",
        {
            **page_contexts()["staff/messages.html.j2"],
            "thread": {**page_contexts()["staff/messages.html.j2"]["thread"], "name": "<script>alert(1)</script>"},
        },
    )
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_charts_have_accessible_svg_legend_tooltip_and_table() -> None:
    html = render("staff/dashboards.html.j2", page_contexts()["staff/dashboards.html.j2"])
    assert html.count('role="img"') >= 6
    assert html.count('tabindex="0"') >= 6
    assert 'class="chart-svg"' in html
    assert "data-chart-tip" in html
    assert "Таблица данных" in html
    assert "<table" in html
    assert "chart-legend" in html
    assert 'aria-label="' in html
    # Одна ось: тики только слева у сетки.
    assert 'class="chart-grid"' in html


def test_charts_use_brand_palette_and_rounded_bars() -> None:
    html = render("staff/dashboards.html.j2", page_contexts()["staff/dashboards.html.j2"])
    assert "#1c63ff" in html
    assert "#ff8511" in html
    assert "Q" in html  # columnPath со скруглённой вершиной
    assert "chart-bar" in html


def test_dashboard_sections_and_filters_preserved() -> None:
    html = render("staff/dashboards.html.j2", page_contexts()["staff/dashboards.html.j2"])
    for anchor in [
        "now",
        "flow",
        "faculties",
        "masters",
        "seats",
        "backlog",
        "funnel",
        "waiting",
        "quality",
        "final",
        "cuts",
        "channels",
    ]:
        assert f'id="{anchor}"' in html
    assert 'data-query-param="faculty"' in html
    assert 'data-query-param="course"' in html
    assert 'data-query-param="from"' in html
    assert 'data-autorefresh="30"' in html


def test_dashboard_negative_agreement_is_signed() -> None:
    context = page_contexts()["staff/dashboards.html.j2"]
    html = render("staff/dashboards.html.j2", context)
    assert "+0,5" in html or "−0,5" in html


def test_application_review_autosave_and_readonly_others() -> None:
    html = render("staff/applications/[id].html.j2", page_contexts()["staff/applications/[id].html.j2"])
    assert "data-review-panel" in html
    assert 'data-autosave-url="/api/staff/reviews/text"' in html
    assert "data-score-button" in html
    assert "только просмотр" in html
    assert "Проверяет Пётр Мастер" in html
    assert "data-score-button" in html
    # Чужая возвращённая оценка не редактируется: у её кнопок disabled.
    readonly_index = html.index("Проверяет Пётр Мастер")
    readonly_part = html[readonly_index : readonly_index + 5000]
    assert "disabled" in readonly_part


def test_application_interview_guide_and_booking_control() -> None:
    html = render("staff/applications/[id].html.j2", page_contexts()["staff/applications/[id].html.j2"])
    assert "Сценарий собеседования" in html
    assert "data-poll-guide" in html
    assert 'data-autosave-url="/api/staff/interviews/note"' in html
    assert "Управление записью на собеседование" in html
    assert 'id="previous-reviews"' in html


def test_assessment_notes_polling_and_autosave() -> None:
    html = render("staff/assessment/[id].html.j2", page_contexts()["staff/assessment/[id].html.j2"])
    assert "data-poll-notes" in html
    assert "Фон подгруппы" in html
    assert "Задания: Иванов Иван" in html
    assert 'data-autosave-url="/api/staff/assessment/group-note"' in html
    assert 'data-autosave-url="/api/staff/assessment/task-note"' in html
    assert "Оценки других экспертов" in html


def test_assessment_session_manage_actions_and_confirms() -> None:
    html = render("staff/assessment/session/[id].html.j2", page_contexts()["staff/assessment/session/[id].html.j2"])
    assert "Ответы на приглашение" in html
    assert "Не в подгруппе" in html
    assert "Подгруппы: 1" in html
    assert "Без факультета" in html
    assert "data-confirm=" in html
    assert 'data-action="/api/staff/assessment/message"' in html
    assert 'data-action="/api/staff/assessment/group"' in html


def test_interviews_slots_forms_and_filters() -> None:
    html = render("staff/interviews.html.j2", page_contexts()["staff/interviews.html.j2"])
    assert "Добавить расписание мастера" in html
    assert "Пригласить на собеседования" in html
    assert "Пригласить новых участников резерва" in html
    assert "Добавить расписание из таблицы" in html
    assert "data-interview-import" in html
    assert "Изменить запись" in html
    assert "Передать слот" in html
    assert "Указать аудиторию" in html
    assert 'href="/api/staff/interviews/export"' in html


def test_decisions_actions_comments_and_exports() -> None:
    html = render("staff/decisions.html.j2", page_contexts()["staff/decisions.html.j2"])
    assert "Итоги отбора" in html
    assert 'data-decision="PASSED"' in html
    assert "data-comments-toggle" in html
    assert "data-comments-panel" in html
    assert "Пригласить" in html  # резерв опубликован
    assert "/api/staff/decisions/export" in html
    assert "selection.csv" in html
    assert "participant" not in html.lower() or "участника" in html


def test_messages_chat_and_mobile_back() -> None:
    html = render("staff/messages.html.j2", page_contexts()["staff/messages.html.j2"])
    assert "data-thread-pane" in html
    assert 'data-action="/api/staff/messages/send"' in html
    assert "Здравствуйте!" in html
    assert "Добрый день!" in html
    assert "через Telegram" in html
    assert 'aria-label="К списку"' in html


def test_me_profile_avatar_and_work() -> None:
    html = render("staff/me.html.j2", page_contexts()["staff/me.html.j2"])
    assert "data-avatar-upload" in html
    assert "Аватарка" in html
    assert 'data-action="/api/staff/me/profile"' in html
    assert "Анна Мастер" in html
    assert "/api/telegram/link" in html
    assert "из 5 оценено" in html


def test_stages_form_datetime_and_modes() -> None:
    html = render("staff/stages.html.j2", page_contexts()["staff/stages.html.j2"])
    assert 'data-action="/api/staff/stages/update"' in html
    assert 'value="2026-10-01T03:00"' in html  # 2026-10-01T00:00Z → 03:00 МСК
    assert 'name="mode"' in html
    assert 'name="description"' in html


def test_admin_people_roles_invites_forms() -> None:
    people_html = render("staff/admin/people.html.j2", page_contexts()["staff/admin/people.html.j2"])
    assert "Пригласить организатора" in people_html
    assert "data-invite-form" in people_html
    assert "data-accept-application" in people_html
    assert "Ссылка для пароля" in people_html
    assert "Заблокировать" in people_html
    assert "Сбросить ник" in people_html
    roles_html = render("staff/admin/roles.html.j2", page_contexts()["staff/admin/roles.html.j2"])
    assert 'data-action="/api/admin/roles/save"' in roles_html
    assert "permissions" in roles_html
    assert "Сильнее ваших прав" in roles_html


def test_admin_forms_editors_and_preview() -> None:
    forms_html = render("staff/admin/forms.html.j2", page_contexts()["staff/admin/forms.html.j2"])
    assert 'data-action="/api/admin/forms/section"' in forms_html
    assert 'data-action="/api/admin/forms/question"' in forms_html
    assert 'data-action="/api/admin/forms/criterion"' in forms_html
    assert 'data-action="/api/admin/forms/marker"' in forms_html
    assert "levels[0][text]" in forms_html
    assert "Посмотреть как кандидат" in forms_html
    preview_html = render("staff/admin/forms-preview.html.j2", page_contexts()["staff/admin/forms-preview.html.j2"])
    assert "data-preview-form" in preview_html
    assert "data-preview-check" in preview_html
    assert "ничего не отправляется" in preview_html.lower()


def test_admin_broadcast_confirm_and_arrival_options() -> None:
    html = render("staff/admin/broadcast.html.j2", page_contexts()["staff/admin/broadcast.html.j2"])
    assert "data-broadcast-segment" in html
    assert "data-broadcast-review" in html
    assert "data-broadcast-confirm" in html
    assert "data-arrival-options" in html
    assert "arrivalOptions" in html
    assert "data-arrival-results" in html
    participation = render(
        "staff/admin/broadcast.html.j2", page_contexts()["staff/admin/broadcast.html.j2#participation"]
    )
    assert "questions[consent]" in participation
    assert "sha_participation" in participation


def test_admin_site_editor_sections_and_photos() -> None:
    html = render("staff/admin/site.html.j2", page_contexts()["staff/admin/site.html.j2"])
    assert 'id="site-form"' in html
    for key in ["hero", "about", "selection", "program", "people", "history", "venue", "faq", "contacts"]:
        assert f'data-tab="{key}"' in html
        assert f'data-tab-panel="{key}"' in html
    assert "data-photo-input" in html
    assert 'name="people[items][0][photos][0][id]"' in html
    assert 'name="history[items][0][photo][id]"' in html
    assert "data-site-save" in html
    assert "https://" in html


def test_admin_quiz_audit_tasks_guide() -> None:
    quiz_html = render("staff/admin/quiz.html.j2", page_contexts()["staff/admin/quiz.html.j2"])
    assert "Прошли" in quiz_html
    assert "data-quiz-form" in quiz_html
    assert "/api/admin/quiz/results.csv" in quiz_html
    assert "Р”Р°" not in quiz_html
    audit_html = render("staff/admin/audit.html.j2", page_contexts()["staff/admin/audit.html.j2"])
    assert "data-audit-more" in audit_html
    assert "Балл по критерию" in audit_html
    assert "Мотивация: 2 → 4" in audit_html
    tasks_html = render("staff/admin/assessment-tasks.html.j2", page_contexts()["staff/admin/assessment-tasks.html.j2"])
    assert "data-task-move" in tasks_html
    assert "Задания ЦО" in tasks_html
    guide_html = render("staff/admin/guide.html.j2", page_contexts()["staff/admin/guide.html.j2"])
    assert 'data-action="/api/admin/interview-guide/save"' in guide_html
    assert "data-post-body" in guide_html


def test_admin_people_search_scope_and_nav() -> None:
    html = render("staff/admin/people.html.j2", page_contexts()["staff/admin/people.html.j2"])
    assert 'data-search-debounce="q"' in html
    assert 'aria-label="Разделы админки"' in html
    assert 'href="/staff/admin/roles"' in html


def test_tg_miniapp_shell_states_and_script() -> None:
    html = render("tg/index.html.j2", {})
    assert "data-tg-root" in html
    for state in ["loading", "outside", "message", "ready"]:
        assert f'data-tg-state="{state}"' in html
    assert "data-tg-retry" in html
    assert "data-tg-site" in html
    assert 'href="/test"' in html
    assert "/static/staff/tg.js" in html
    assert "viewport-fit=cover" in html
    assert 'href="/login"' in html
    assert "telegram-web-app.js" not in html


def test_static_tg_js_contract() -> None:
    js = (STATIC / "tg.js").read_text(encoding="utf-8")
    assert "/api/auth/telegram-miniapp" in js
    assert "/api/session" in js
    assert "sha:tg-init-data" in js
    assert "tgWebAppData" in js
    assert "miniAppTarget" in js
    assert "?.ready" in js or ".ready()" in js
    assert ".expand()" in js
    assert "requestWriteAccess" in js
    assert "mustChangePassword" in js
    assert "screen" in js and "to" in js
    assert "loadTelegramSdk" in js
    assert 'script.src = "https://telegram.org/js/telegram-web-app.js"' in js


def test_static_staff_js_contract() -> None:
    js = (STATIC / "staff.js").read_text(encoding="utf-8")
    for needle in [
        "NETWORK_ERROR",
        "Сессия истекла",
        "Недостаточно прав",
        "location.assign(`/login?from=",
        "dataset.pending",
        "beforeunload",
        "data-confirm",
        "autosave",
        "data-poll-notes",
        "data-poll-guide",
        "data-poll-thread",
        "data-chart",
        "ArrowLeft",
        "ArrowRight",
        "aria-live",
        "staff-confirm",
        "data-score-button",
        "data-decision",
        "data-photo-input",
        "data-autorefresh",
    ]:
        assert needle in js, needle
    # Двойная отправка: проверка pending до fetch и снятие после.
    assert 'if (form.dataset.pending === "1") return;' in js
    assert 'credentials: "same-origin"' in js
    # Подсказка графика обновляется в role=status/aria-live контейнере.
    assert 'role="status" aria-live="polite"' in (TEMPLATES / "staff/_charts.html.j2").read_text(encoding="utf-8")


def test_mobile_375_css_and_reduced_motion() -> None:
    css = (STATIC / "staff.css").read_text(encoding="utf-8")
    assert "overflow-x: hidden" in css
    assert "max-width: 639px" in css
    assert "prefers-reduced-motion: reduce" in css
    assert "min-height: 2.75rem" in css
    assert ".table-wrap" in css
    assert "overflow-x: auto" in css
    assert "--color-brand-blue: #1c63ff" in css
    assert "--color-accent: #1c63ff" in css
    assert "@media (min-width: 768px)" in css


def test_templates_have_no_nuxt_only_syntax_or_links() -> None:
    for path in TEMPLATES.rglob("*.j2"):
        if "staff" not in path.parts and "tg" not in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        assert "NuxtLink" not in text, path
        assert "useFetch" not in text, path
        assert "$fetch" not in text, path
        assert "definePageMeta" not in text, path


def test_frontend_modules_do_not_import_server() -> None:
    forbidden = ("~~/lib/db", "app.models", "app.api", "from app.", "node:fs", "child_process")
    for path in FRONTEND.rglob("*.ts"):
        if "node_modules" in path.parts or ".frontend-dist" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for needle in forbidden:
            assert needle not in text, f"{path}: {needle}"
    for path in [STATIC / "staff.js", STATIC / "tg.js"]:
        text = path.read_text(encoding="utf-8")
        for needle in forbidden:
            assert needle not in text, f"{path}: {needle}"


def test_python_helpers_formatting_and_charts() -> None:
    assert web.msk_time("2026-11-02T05:30:00.000Z") == "08:30"
    assert web.msk_format("2026-11-02T05:30:00.000Z", "d MMMM, HH:mm") == "2 ноября, 08:30"
    assert web.msk_format("2026-11-02T05:30:00.000Z", "EEEE, d MMMM") == "понедельник, 2 ноября"
    assert web.msk_day_key("2026-10-05T23:30:00Z") == "2026-10-06"
    assert web.msk_from_input("2026-10-15T23:59") == "2026-10-15T20:59:00Z"
    assert web.msk_input_value("2026-10-15T20:59:00Z") == "2026-10-15T23:59"
    assert web.msk_from_input("bad") is None
    assert web.nice_scale(20) == {"max": 20, "ticks": [0, 5, 10, 15, 20]}
    assert web.nice_scale(7) == {"max": 8, "ticks": [0, 2, 4, 6, 8]}
    assert web.nice_scale(0) == {"max": 1, "ticks": [0, 1]}
    assert web.format_delta(1.2) == "+1,2"
    assert web.format_delta(-0.4) == "−0,4"
    assert web.percent_of(1, 4) == "25%"
    assert web.percent_of(1, 0) == "—"
    assert web.column_path(10, 20, 12, 60) == "M10 80V24Q10 20 14 20H18Q22 20 22 24V80Z"
    assert web.plural(3, ("работа", "работы", "работ")) == "работы"
    assert web.short_day("2026-10-05") == "5 окт."
    assert web.initials_of("Катя Белова") == "КБ"
    assert 0 <= web.avatar_tone("seed") < 6
    assert web.place_line("2", "305") == "Корпус 2, аудитория 305"
    assert (
        web.homework_links("Работа: https://drive.google.com/file/d/1")[0]["url"] == "https://drive.google.com/file/d/1"
    )


def test_python_review_summary_and_allowed_scores() -> None:
    crit = [{"id": "a", "maxScore": 4}, {"id": "b", "maxScore": 2}]
    assert web.review_summary(crit, []) == {"total": None, "max": 6, "status": "new"}
    assert web.review_summary(crit, [{"criterionId": "a", "score": 3}]) == {"total": 3, "max": 6, "status": "progress"}
    assert web.review_summary(crit, [{"criterionId": "a", "score": 3}, {"criterionId": "b", "score": 2}]) == {
        "total": 5,
        "max": 6,
        "status": "done",
    }
    assert web.allowed_scores(
        {"maxScore": 4, "levels": [{"score": 0, "text": "нет"}, {"score": 2, "text": "да"}, {"score": 4, "text": ""}]}
    ) == [0, 2]
    assert web.allowed_scores({"maxScore": 2}) == [0, 1, 2]


def test_staff_error_template_explains_forbidden() -> None:
    html = render("staff/error.html.j2", {**base_context(), "error_status": 403})
    assert "Нет доступа" in html
    assert "Недостаточно прав" in html
    assert 'href="/staff"' in html


def test_register_staff_filters_isolated_environment() -> None:
    env = web.create_staff_environment(str(TEMPLATES))
    assert "msk_format" in env.filters
    assert "nice_scale" in env.filters
    assert "nav_tabs" in env.filters
    assert env.autoescape


def test_frontend_chart_and_shared_tests_exist() -> None:
    assert (FRONTEND / "charts" / "chart.ts").is_file()
    assert (FRONTEND / "charts" / "chart.test.ts").is_file()
    assert (FRONTEND / "shared" / "moscow.ts").is_file()
    assert (FRONTEND / "shared" / "telegram.ts").is_file()
    assert (FRONTEND / "shared" / "miniapp-entry.ts").is_file()
    assert (FRONTEND / "shared" / "review.ts").is_file()
    assert (FRONTEND / "shared" / "api.ts").is_file() or (FRONTEND / "shared" / "http.ts").is_file()


def test_docs_and_artifacts_exist() -> None:
    assert (ROOT / "docs" / "frontend-staff.md").is_file()
    assert (ROOT / "docs" / "visual-baseline" / "staff").is_dir()
