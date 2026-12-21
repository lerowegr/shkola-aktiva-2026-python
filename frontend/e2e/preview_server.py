# ruff: noqa: E501
"""Локальный стенд-превью кабинета кандидата для Playwright и визуальной сверки.

Не для продакшена и не заменяет FastAPI-приложение: поднимает только роутер
страниц `app.web.candidate_pages` с синтетическими данными и мок-API, чтобы
проверить шаблоны Jinja, сборку Vite, острова Vue и мобильный вид 375px без
базы и секретов.

Запуск из корня репозитория:

    .venv/bin/python frontend/e2e/preview_server.py --port 8765
    cd frontend && E2E_BASE_URL=http://127.0.0.1:8765 npm run test:e2e
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# Настройки читаются из окружения: база не нужна, зависимости подменяются ниже.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://sha:sha@127.0.0.1:1/sha_preview")

from fastapi import FastAPI, Request, Response  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from app.api.deps import current_user  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.domain.participation import QUESTIONS  # noqa: E402
from app.domain.users.actor import CurrentUser  # noqa: E402
from app.web import candidate_pages as pages  # noqa: E402
from app.web.candidate_pages import ViteAssets  # noqa: E402

PREVIEW_LOGIN = "candidate@demo.local"
PREVIEW_PASSWORD = "preview-password-2026"

CANDIDATE = CurrentUser(
    id="preview-user",
    email=PREVIEW_LOGIN,
    first_name="Анна",
    last_name="Смирнова",
    name="Анна Смирнова",
    telegram_username="anna_preview",
    has_telegram=True,
    avatar=None,
    status="ACTIVE",
    is_owner=False,
    is_active=True,
    permissions=[],
    is_staff=False,
    needs_profile=False,
    must_change_password=False,
)

SEASON: dict[str, Any] = {
    "id": "season-preview",
    "slug": "2026",
    "title": "Школа Актива 2026",
    "year": 2026,
    "stages": [
        {
            "id": "st-app",
            "kind": "APPLICATION",
            "title": "Анкета",
            "order": 1,
            "opensAt": "2026-10-01T00:00:00.000Z",
            "closesAt": "2026-11-10T21:00:00.000Z",
            "state": "open",
        },
        {
            "id": "st-co",
            "kind": "ASSESSMENT",
            "title": "Центр оценки",
            "order": 2,
            "opensAt": "2026-11-15T00:00:00.000Z",
            "closesAt": "2026-11-25T21:00:00.000Z",
            "state": "open",
        },
        {
            "id": "st-iv",
            "kind": "INTERVIEW",
            "title": "Собеседование",
            "order": 3,
            "opensAt": "2026-11-20T00:00:00.000Z",
            "closesAt": "2026-12-10T21:00:00.000Z",
            "state": "open",
        },
        {
            "id": "st-res",
            "kind": "RESULTS",
            "title": "Итоги",
            "order": 4,
            "opensAt": None,
            "closesAt": None,
            "state": "upcoming",
        },
    ],
}

APPLICATION: dict[str, Any] = {
    "seasonTitle": "Школа Актива 2026",
    "stage": {"state": "open", "opensAt": "2026-10-01T00:00:00.000Z", "closesAt": "2026-11-10T21:00:00.000Z"},
    "questions": [
        {
            "id": "q-course",
            "section": "О себе",
            "type": "SINGLE_CHOICE",
            "label": "На каком курсе учишься?",
            "help": None,
            "required": True,
            "options": ["1 курс", "2 курс"],
            "maxLength": None,
            "minLength": None,
            "format": None,
        },
        {
            "id": "q-motivation",
            "section": "О себе",
            "type": "LONG_TEXT",
            "label": "Почему ты хочешь в Школу Актива?",
            "help": "Расскажи о себе и о том, что тебя вдохновляет.\n\n# Задание 1. Знакомство\nНапиши короткое эссе.",
            "required": True,
            "options": [],
            "maxLength": 2000,
            "minLength": 50,
            "format": None,
        },
        {
            "id": "q-vk",
            "section": "О себе",
            "type": "SHORT_TEXT",
            "label": "Ссылка на ВК",
            "help": None,
            "required": False,
            "options": [],
            "maxLength": 200,
            "minLength": None,
            "format": "VK",
        },
        {
            "id": "q-homework",
            "section": "Домашнее задание",
            "type": "URL",
            "label": "Ссылка на папку с домашним заданием",
            "help": "Загрузи выполненные задания в папку на Google Диске и вставь ссылку.",
            "required": True,
            "options": [],
            "maxLength": 500,
            "minLength": None,
            "format": None,
        },
    ],
    "sections": [
        {"title": "О себе", "description": "Пара вопросов о тебе — ответы сохраняются сами.", "homework": False},
        {"title": "Домашнее задание", "description": "Ссылка на папку с работами.", "homework": True},
    ],
    "application": {
        "id": "draft-preview",
        "status": "DRAFT",
        "submittedAt": None,
        "profile": {"lastName": "", "firstName": "", "middleName": "", "studentId": ""},
        "answers": {},
    },
    "editable": True,
}

ASSESSMENT: dict[str, Any] = {
    "title": "Центр оценки",
    "description": "Очный групповой этап: задания в команде вместе с другими кандидатами.",
    "state": "open",
    "opensAt": "2026-11-15T00:00:00.000Z",
    "closesAt": "2026-11-25T21:00:00.000Z",
    "invite": {
        "answer": None,
        "reserveQueued": False,
        "reserveOffered": False,
        "invitedDay": "2026-11-22",
        "faculty": "МЭО",
        "session": {
            "building": "Корпус 2",
            "room": "305",
            "startsAt": "2026-11-22T09:00:00.000Z",
            "note": None,
            "title": "Сбор МЭО",
            "reserve": False,
        },
        "reserve": None,
        "day": None,
        "canChange": True,
        "changeClosesAt": None,
        "slots": [
            {
                "id": "slot-1",
                "building": "Корпус 2",
                "room": "305",
                "startsAt": "2026-11-22T09:00:00.000Z",
                "note": None,
                "title": "Сбор МЭО",
                "reserve": False,
                "current": False,
                "full": False,
                "closed": False,
            },
            {
                "id": "slot-2",
                "building": "Корпус 2",
                "room": "306",
                "startsAt": "2026-11-22T12:00:00.000Z",
                "note": None,
                "title": "Сбор МЭО",
                "reserve": False,
                "current": False,
                "full": True,
                "closed": False,
            },
        ],
        "reserveSlots": [],
    },
}

INTERVIEW: dict[str, Any] = {
    "state": "open",
    "allowed": True,
    "eligibilityMessage": None,
    "final": None,
    "booking": None,
    "reschedulesUsed": 0,
    "bookingCancelled": False,
    "slots": [
        {
            "id": "iv-1",
            "startsAt": "2026-12-01T10:00:00.000Z",
            "endsAt": "2026-12-01T10:45:00.000Z",
            "location": "Корпус 1",
            "room": "101",
        },
        {
            "id": "iv-2",
            "startsAt": "2026-12-01T11:00:00.000Z",
            "endsAt": "2026-12-01T11:45:00.000Z",
            "location": "Корпус 1",
            "room": "102",
        },
        {
            "id": "iv-3",
            "startsAt": "2026-12-02T10:00:00.000Z",
            "endsAt": "2026-12-02T10:45:00.000Z",
            "location": "Корпус 2",
            "room": "201",
        },
    ],
}

PARTICIPATION: dict[str, Any] = {
    "questions": dict(QUESTIONS),
    "submitted": False,
    "attending": None,
    "scanReceived": False,
    "name": "Смирнова Анна",
    "faculty": "МЭО",
    "studentId": "123456",
}

PROFILE: dict[str, Any] = {
    "nickname": "anna_preview",
    "avatar": None,
    "displayName": "anna_preview",
    "nicknameChangedAt": None,
}

ONBOARDING: dict[str, Any] = {
    "lastName": "Смирнова",
    "firstName": "Анна",
    "middleName": "",
    "course": "1",
    "faculty": "МЭО",
    "studentId": "123456",
    "phone": "+7 (999) 123-45-67",
    "done": False,
    "needsCredentials": False,
    "login": "anna.preview",
    "email": PREVIEW_LOGIN,
}

MESSAGES: list[dict[str, Any]] = [
    {
        "id": "m1",
        "author": "STAFF",
        "authorName": "Организаторы",
        "text": "Здравствуйте! Это тестовое сообщение.",
        "via": "SITE",
        "createdAt": "2026-12-20T10:00:00.000Z",
    },
]

PREFERENCES: list[dict[str, Any]] = [
    {
        "category": "SELECTION",
        "label": "Отбор",
        "description": "Открытие этапов, дедлайны и результаты",
        "channels": {"TELEGRAM": True, "PUSH": True},
    },
    {
        "category": "MESSAGES",
        "label": "Сообщения",
        "description": "Ответы организаторов и новые сообщения",
        "channels": {"TELEGRAM": True, "PUSH": True},
    },
    {
        "category": "SYSTEM",
        "label": "Важное",
        "description": "Объявления организаторов",
        "channels": {"TELEGRAM": True, "PUSH": True},
    },
]

RATING: dict[str, Any] = {
    "rows": [
        {"rank": 1, "name": "Игрок A1B2", "avatar": None, "points": 1875, "played": 3, "isMe": False, "fullName": None},
        {
            "rank": 2,
            "name": "anna_preview",
            "avatar": None,
            "points": 1620,
            "played": 2,
            "isMe": True,
            "fullName": None,
        },
    ],
    "players": 2,
    "me": {"rank": 2, "points": 1620, "players": 2},
}

BOARD: dict[str, Any] = {
    "rows": [
        {
            "rank": 1,
            "name": "Игрок A1B2",
            "avatar": None,
            "score": 12,
            "moves": 12,
            "durationMs": 41000,
            "isMe": False,
            "fullName": None,
        },
        {
            "rank": 2,
            "name": "anna_preview",
            "avatar": None,
            "score": 14,
            "moves": 14,
            "durationMs": 52000,
            "isMe": True,
            "fullName": None,
        },
    ],
    "players": 2,
    "me": {"rank": 2, "players": 2},
}

GAMES: dict[str, Any] = {
    "games": [
        {
            "game": "MEMORY",
            "best": {"score": 14, "moves": 14, "durationMs": 52000},
            "rank": 2,
            "players": 2,
            "plays": 3,
        },
        {"game": "SLIDE", "best": None, "rank": None, "players": 0, "plays": 0},
        {"game": "CATCH", "best": None, "rank": None, "players": 0, "plays": 0},
        {"game": "TETRIS", "best": None, "rank": None, "players": 0, "plays": 0},
        {"game": "PIXEL", "best": None, "rank": None, "players": 0, "plays": 0},
        {"game": "SNAKE", "best": None, "rank": None, "players": 0, "plays": 0},
        {"game": "MERGE", "best": None, "rank": None, "players": 0, "plays": 0},
    ],
    "staff": False,
}

TEST_DATA: dict[str, Any] = {
    "done": None,
    "questions": [
        {
            "id": "tq1",
            "text": "Что такое Школа Актива?",
            "options": ["Проект для активистов", "Факультет", "Спортивная секция"],
        },
        {"id": "tq2", "text": "Сколько этапов в отборе?", "options": ["Пять", "Два", "Восемь"]},
    ],
}

DAILY: dict[str, Any] = {"date": "2026-12-22", "kind": "MEMORY", "seed": 12345, "solved": False, "streak": 0, "best": 0}

USER_STATE = {
    "application": json.loads(json.dumps(APPLICATION)),
    "assessment": json.loads(json.dumps(ASSESSMENT)),
    "interview": json.loads(json.dumps(INTERVIEW)),
    "participation": json.loads(json.dumps(PARTICIPATION)),
}


def configure_pages() -> None:
    pages.assets = ViteAssets(ROOT / ".frontend-dist")
    pages._config = lambda: {  # type: ignore[assignment]
        "appUrl": "http://127.0.0.1:8765",
        "telegramBotUsername": "school_bot",
        "vapidPublicKey": "",
        "demo": False,
    }
    pages._season_payload = lambda session: SEASON  # type: ignore[assignment]
    pages._load_application = lambda session, user: USER_STATE["application"]  # type: ignore[assignment]
    pages._load_assessment = lambda session, user: USER_STATE["assessment"]  # type: ignore[assignment]
    pages._load_interview = lambda session, user: USER_STATE["interview"]  # type: ignore[assignment]
    pages._load_participation_form = lambda session, user: USER_STATE["participation"]  # type: ignore[assignment]
    pages._load_profile = lambda session, user: PROFILE  # type: ignore[assignment]
    pages._load_messages = lambda session, user: {"messages": MESSAGES, "telegram": True}  # type: ignore[assignment]
    pages._load_preferences = lambda session, user: {  # type: ignore[assignment]
        "rows": PREFERENCES,
        "telegram": {"linked": True, "username": "anna_preview"},
        "pushDevices": 0,
    }
    pages._load_onboarding = lambda session, user: ONBOARDING  # type: ignore[assignment]
    pages._load_arrival_poll = lambda session, user, nid: {  # type: ignore[assignment]
        "title": "Подтверди приезд",
        "body": "До Школы Актива осталось меньше суток. Подтверди участие кнопкой ниже.",
        "options": ["Буду", "Планы поменялись"],
        "answered": False,
    }
    pages._load_daily = lambda session, user: DAILY  # type: ignore[assignment]
    pages._load_rating = lambda session, user: RATING  # type: ignore[assignment]
    pages._load_games = lambda session, user: GAMES  # type: ignore[assignment]
    pages._load_test = lambda session, user: TEST_DATA  # type: ignore[assignment]


def build_app() -> FastAPI:
    configure_pages()
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def preview_user(request: Request) -> CurrentUser | None:
        return CANDIDATE if request.cookies.get("sha_session") == "preview" else None

    app.dependency_overrides[current_user] = preview_user
    app.dependency_overrides[get_db] = lambda: None

    @app.get("/manifest.webmanifest")
    def manifest() -> JSONResponse:
        return JSONResponse(
            {
                "name": "Школа Актива 2026",
                "short_name": "Школа Актива",
                "lang": "ru",
                "start_url": "/cabinet",
                "scope": "/",
                "display": "standalone",
                "background_color": "#252525",
                "theme_color": "#252525",
                "icons": [
                    {"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
                    {"src": "/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
                ],
            }
        )

    @app.get("/sw.js")
    def service_worker() -> Response:
        return Response(
            "self.addEventListener('install', () => self.skipWaiting());\n"
            "self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));\n",
            media_type="application/javascript",
        )

    @app.get("/offline.html")
    def offline() -> HTMLResponse:
        return HTMLResponse(
            "<!doctype html><html lang='ru'><title>Нет связи — Школа Актива</title><body><h1>Нет связи</h1></body></html>"
        )

    @app.get("/favicon-32.png")
    def favicon() -> Response:
        return Response(status_code=204)

    @app.get("/fonts/{name}")
    def font(name: str) -> Response:
        return Response(status_code=204)

    assets_dir = ROOT / ".frontend-dist" / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/api/session")
    def session(request: Request) -> JSONResponse:
        user = preview_user(request)
        return JSONResponse({"user": user.to_dict() if user else None})

    @app.post("/api/auth/password-login")
    async def password_login(request: Request) -> JSONResponse:
        body = await request.json()
        if body.get("email") == PREVIEW_LOGIN and body.get("password") == PREVIEW_PASSWORD:
            reply = JSONResponse({"ok": True, "message": "Здравствуйте!"})
            reply.set_cookie("sha_session", "preview", httponly=True, samesite="lax")
            return reply
        return JSONResponse({"ok": False, "message": "Логин или пароль не подходят."})

    @app.post("/api/auth/logout")
    def logout() -> JSONResponse:
        reply = JSONResponse({"ok": True})
        reply.delete_cookie("sha_session")
        return reply

    @app.post("/api/auth/telegram-code")
    def telegram_code() -> JSONResponse:
        return JSONResponse({"code": "preview", "expiresIn": 300})

    @app.get("/api/auth/telegram-status")
    def telegram_status() -> JSONResponse:
        return JSONResponse({"done": False, "expired": False})

    @app.get("/api/notifications")
    def notifications() -> JSONResponse:
        return JSONResponse(
            {
                "items": [
                    {
                        "id": "n1",
                        "category": "SELECTION",
                        "title": "Анкета открыта",
                        "body": "Заполните анкету до дедлайна.",
                        "url": "/cabinet/application",
                        "read": False,
                        "createdAt": "2026-12-20T10:00:00.000Z",
                    },
                    {
                        "id": "n2",
                        "category": "MESSAGES",
                        "title": "Сообщение от Школы Актива",
                        "body": "Здравствуйте! Это тестовое сообщение.",
                        "url": "/cabinet/messages",
                        "read": True,
                        "createdAt": "2026-12-19T10:00:00.000Z",
                    },
                ],
                "unread": 1,
            }
        )

    @app.post("/api/notifications/read")
    def notifications_read() -> JSONResponse:
        return JSONResponse({"ok": True})

    @app.get("/api/notifications/preferences")
    def preferences() -> JSONResponse:
        return JSONResponse(
            {"rows": PREFERENCES, "telegram": {"linked": True, "username": "anna_preview"}, "pushDevices": 0}
        )

    @app.post("/api/notifications/preferences")
    def preferences_save() -> JSONResponse:
        return JSONResponse({"ok": True})

    @app.post("/api/notifications/arrival")
    def arrival_answer() -> JSONResponse:
        return JSONResponse({"ok": True, "message": "Спасибо за твой ответ"})

    @app.get("/api/cabinet/application")
    def application() -> JSONResponse:
        return JSONResponse({"data": USER_STATE["application"]})

    @app.post("/api/cabinet/application/answer")
    async def application_answer(request: Request) -> JSONResponse:
        body = await request.json()
        USER_STATE["application"]["application"]["answers"][body["questionId"]] = body["value"]
        return JSONResponse({"ok": True})

    @app.post("/api/cabinet/application/profile")
    async def application_profile(request: Request) -> JSONResponse:
        body = await request.json()
        USER_STATE["application"]["application"]["profile"].update(body)
        return JSONResponse({"ok": True})

    @app.post("/api/cabinet/application/submit")
    def application_submit() -> JSONResponse:
        return JSONResponse(
            {
                "ok": False,
                "message": "Заполните обязательные поля.",
                "problems": [{"field": "q-course", "message": "Ответьте на вопрос «На каком курсе учишься?»."}],
            }
        )

    @app.get("/api/cabinet/assessment")
    def assessment() -> JSONResponse:
        return JSONResponse({"assessment": USER_STATE["assessment"]})

    @app.post("/api/cabinet/assessment/answer")
    async def assessment_answer(request: Request) -> JSONResponse:
        body = await request.json()
        invite = USER_STATE["assessment"]["invite"]
        if body.get("answer") == "CANT":
            invite["answer"] = "CANT"
            return JSONResponse({"ok": True, "message": "Вы отказались от записи."})
        slot = next((s for s in invite["slots"] if s["id"] == body.get("sessionId")), None)
        if slot is None:
            return JSONResponse({"ok": False, "message": "Выберите конкретное время в списке слотов."})
        invite["answer"] = "GOING"
        invite["day"] = slot
        return JSONResponse({"ok": True, "message": "Вы записаны на выбранное время."})

    @app.get("/api/cabinet/interview")
    def interview() -> JSONResponse:
        return JSONResponse({"interview": USER_STATE["interview"]})

    @app.post("/api/cabinet/interview/book")
    async def interview_book(request: Request) -> JSONResponse:
        body = await request.json()
        slot = next((s for s in USER_STATE["interview"]["slots"] if s["id"] == body.get("slotId")), None)
        if slot is None:
            return JSONResponse({"ok": False, "message": "Это время уже недоступно — выберите другое."})
        USER_STATE["interview"]["booking"] = {
            **slot,
            "slotId": slot["id"],
            "canChange": True,
            "changeDeadline": "2026-11-30T15:00:00.000Z",
        }
        USER_STATE["interview"]["slots"] = [s for s in USER_STATE["interview"]["slots"] if s["id"] != slot["id"]]
        return JSONResponse({"ok": True, "message": "Вы записаны на собеседование."})

    @app.get("/api/cabinet/messages")
    def messages() -> JSONResponse:
        return JSONResponse({"messages": MESSAGES, "telegram": True})

    @app.post("/api/cabinet/messages/send")
    async def messages_send(request: Request) -> JSONResponse:
        body = await request.json()
        MESSAGES.append(
            {
                "id": f"m{len(MESSAGES) + 1}",
                "author": "CANDIDATE",
                "text": body.get("text", ""),
                "via": "SITE",
                "createdAt": "2026-12-21T10:00:00.000Z",
            }
        )
        return JSONResponse({"ok": True, "message": "Сообщение отправлено."})

    @app.get("/api/cabinet/participation")
    def participation() -> JSONResponse:
        return JSONResponse({"form": USER_STATE["participation"]})

    @app.post("/api/cabinet/participation/submit")
    def participation_submit() -> JSONResponse:
        USER_STATE["participation"]["submitted"] = True
        return JSONResponse({"ok": True, "message": "Ваши данные успешно отправлены организаторам"})

    @app.get("/api/cabinet/profile")
    def profile() -> JSONResponse:
        return JSONResponse(PROFILE)

    @app.post("/api/cabinet/profile/nickname")
    async def profile_nickname(request: Request) -> JSONResponse:
        body = await request.json()
        if len(body.get("nickname", "")) < 3:
            return JSONResponse({"ok": False, "message": "Ник — от 3 до 20 символов."})
        PROFILE["nickname"] = body["nickname"]
        PROFILE["displayName"] = body["nickname"]
        return JSONResponse({"ok": True})

    @app.post("/api/cabinet/profile/avatar-delete")
    def profile_avatar_delete() -> JSONResponse:
        PROFILE["avatar"] = None
        return JSONResponse({"ok": True})

    @app.get("/api/cabinet/rating")
    def rating() -> JSONResponse:
        return JSONResponse(RATING)

    @app.get("/api/cabinet/games")
    def games() -> JSONResponse:
        return JSONResponse(GAMES)

    @app.get("/api/cabinet/games/board")
    def board() -> JSONResponse:
        return JSONResponse(BOARD)

    @app.post("/api/cabinet/games/result")
    def game_result() -> JSONResponse:
        return JSONResponse(
            {
                "ok": True,
                "record": True,
                "standing": {
                    "game": "MEMORY",
                    "best": {"score": 8, "moves": 8, "durationMs": 30000},
                    "rank": 1,
                    "players": 2,
                    "plays": 1,
                },
            }
        )

    @app.get("/api/cabinet/test")
    def test_get() -> JSONResponse:
        return JSONResponse(TEST_DATA)

    @app.post("/api/cabinet/test/submit")
    async def test_submit(request: Request) -> JSONResponse:
        body = await request.json()
        answers = body.get("answers", [])
        return JSONResponse({"ok": True, "score": len(answers), "total": len(TEST_DATA["questions"])})

    @app.get("/api/cabinet/daily")
    def daily() -> JSONResponse:
        return JSONResponse(DAILY)

    @app.post("/api/cabinet/daily/solve")
    def daily_solve() -> JSONResponse:
        return JSONResponse({"ok": True, "streak": 1, "best": 1})

    @app.get("/api/cabinet/arrival/{notification_id}")
    def arrival(notification_id: str) -> JSONResponse:
        return JSONResponse(
            {
                "poll": {
                    "title": "Подтверди приезд",
                    "body": "Ждём тебя",
                    "options": ["Буду", "Планы поменялись"],
                    "answered": False,
                }
            }
        )

    @app.post("/api/cabinet/onboarding")
    def onboarding() -> JSONResponse:
        return JSONResponse({"ok": True, "message": "Готово, добро пожаловать!"})

    @app.post("/api/telegram/link")
    def telegram_link() -> JSONResponse:
        return JSONResponse({"ok": True, "link": "https://t.me/school_bot?start=link_preview"})

    @app.get("/participation/parent-consent.docx")
    def parent_consent() -> Response:
        return (
            FileResponse(ROOT / "frontend" / "public" / "participation" / "parent-consent.docx")
            if (ROOT / "frontend" / "public" / "participation" / "parent-consent.docx").exists()
            else Response(status_code=404)
        )

    app.include_router(pages.router)
    return app


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not (ROOT / ".frontend-dist" / ".vite" / "manifest.json").exists():
        raise SystemExit("Сначала соберите фронтенд: cd frontend && npm run build")
    uvicorn.run(build_app(), host="127.0.0.1", port=args.port, log_level="warning")
