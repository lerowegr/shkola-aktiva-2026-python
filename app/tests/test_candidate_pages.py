"""Тесты страниц входа и кабинета кандидата без базы: редиректы, рендер, контракт данных."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import current_user
from app.db.session import get_db
from app.domain.users.actor import CurrentUser
from app.web import candidate_pages as pages
from app.web.auth_guard import auth_redirect, home_for, login_redirect, needs_user
from app.web.candidate_pages import ViteAssets

ENTRIES = [
    "login",
    "password",
    "invite",
    "welcome",
    "cabinet-index",
    "application",
    "assessment",
    "interview",
    "messages",
    "participation",
    "profile",
    "settings",
    "rating",
    "daily",
    "games",
    "game",
    "arrival",
]


def make_user(**overrides: Any) -> CurrentUser:
    data: dict[str, Any] = {
        "id": "user-1",
        "email": "candidate@demo.local",
        "first_name": "Анна",
        "last_name": "Смирнова",
        "name": "Анна Смирнова",
        "telegram_username": "anna",
        "has_telegram": True,
        "avatar": None,
        "status": "ACTIVE",
        "is_owner": False,
        "is_active": True,
        "permissions": [],
        "is_staff": False,
        "needs_profile": False,
        "must_change_password": False,
    }
    data.update(overrides)
    return CurrentUser(**data)


def make_manifest(tmp_path: Path) -> Path:
    manifest: dict[str, Any] = {}
    for name in ENTRIES:
        manifest[f"entries/{name}.ts"] = {
            "file": f"assets/entries/{name}.js",
            "isEntry": True,
            "imports": ["_shared.js"],
            "css": [f"assets/{name}.css"],
        }
    manifest["_shared.js"] = {"file": "assets/shared.js", "css": ["assets/main.css"]}
    target = tmp_path / ".vite" / "manifest.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest), encoding="utf-8")
    return tmp_path


def props_of(html: str, island: str) -> dict[str, Any]:
    match = re.search(
        rf'<script type="application/json" data-island-props="{re.escape(island)}">(.*?)</script>', html, re.S
    )
    assert match, f"нет данных острова {island}"
    return cast(dict[str, Any], json.loads(match.group(1)))


def make_client(monkeypatch: Any, tmp_path: Path, user: CurrentUser | None, **loader_overrides: Any) -> TestClient:
    monkeypatch.setattr(pages, "assets", ViteAssets(make_manifest(tmp_path)))
    monkeypatch.setattr(
        pages,
        "_config",
        lambda: {"appUrl": "http://test", "telegramBotUsername": "bot", "vapidPublicKey": "", "demo": False},
    )
    defaults: dict[str, Any] = {
        "_season_payload": lambda session: {"id": "s1", "title": "Сезон", "stages": []},
        "_load_application": lambda session, user: {
            "seasonTitle": "Сезон",
            "stage": {"state": "open", "opensAt": None, "closesAt": None},
            "questions": [],
            "sections": [],
            "application": {"id": None, "status": "DRAFT", "submittedAt": None, "profile": {}, "answers": {}},
            "editable": True,
        },
        "_load_assessment": lambda session, user: None,
        "_load_interview": lambda session, user: None,
        "_load_participation_form": lambda session, user: None,
        "_load_profile": lambda session, user: {"nickname": None, "avatar": None, "displayName": "Игрок 1"},
        "_load_messages": lambda session, user: {"messages": [], "telegram": True},
        "_load_preferences": lambda session, user: {
            "rows": [],
            "telegram": {"linked": True, "username": "anna"},
            "pushDevices": 0,
        },
        "_load_onboarding": lambda session, user: {
            "lastName": "Смирнова",
            "firstName": "Анна",
            "middleName": "",
            "course": "1",
            "faculty": "МЭО",
            "studentId": "123456",
            "phone": "+7 (999) 123-45-67",
            "done": False,
            "needsCredentials": False,
            "login": "",
            "email": "",
        },
        "_load_arrival_poll": lambda session, user, notification_id: {
            "title": "Подтверди приезд",
            "body": "Ждём тебя",
            "options": ["Буду", "Планы поменялись"],
            "answered": False,
        },
    }
    defaults.update(loader_overrides)
    for name, value in defaults.items():
        monkeypatch.setattr(pages, name, value)

    app = FastAPI()
    app.include_router(pages.router)
    app.dependency_overrides[get_db] = lambda: SimpleNamespace()
    app.dependency_overrides[current_user] = lambda: user
    return TestClient(app)


def test_auth_guard_matrix() -> None:
    candidate = make_user()
    staff = make_user(is_staff=True, permissions=["applications.review"])
    temporary = make_user(must_change_password=True)
    fresh = make_user(needs_profile=True)

    assert not needs_user("/login")
    assert needs_user("/test")
    assert needs_user("/cabinet/application")
    assert needs_user("/staff")

    assert auth_redirect("/", "/", candidate) is None
    assert auth_redirect("/cabinet", "/cabinet", None) == "/login?from=%2Fcabinet"
    assert auth_redirect("/cabinet", "/cabinet?tab=1", None) == "/login?from=%2Fcabinet%3Ftab%3D1"
    assert auth_redirect("/cabinet", "/cabinet", temporary) == "/password"
    assert auth_redirect("/staff", "/staff", candidate) == "/cabinet"
    assert auth_redirect("/staff", "/staff", staff) is None
    assert auth_redirect("/cabinet/application", "/cabinet/application", fresh) == (
        "/cabinet/welcome?next=%2Fcabinet%2Fapplication"
    )
    assert auth_redirect("/cabinet/welcome", "/cabinet/welcome", fresh) is None
    assert auth_redirect("/cabinet/welcome", "/cabinet/welcome", candidate) is None
    assert home_for(candidate) == "/cabinet"
    assert home_for(staff) == "/staff"
    assert home_for(None) == "/cabinet"
    assert login_redirect(None) is None
    assert login_redirect(candidate) == "/cabinet"
    assert login_redirect(staff) == "/staff"


def test_pages_require_session_and_redirect(monkeypatch: Any, tmp_path: Path) -> None:
    client = make_client(monkeypatch, tmp_path, None)
    response = client.get("/cabinet", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login?from=%2Fcabinet"

    response = client.get("/cabinet/application?step=2", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login?from=%2Fcabinet%2Fapplication%3Fstep%3D2"

    response = client.get("/password", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"

    login = client.get("/login?from=/cabinet/application")
    assert login.status_code == 200
    assert login.headers["X-Robots-Tag"] == "noindex"
    assert props_of(login.text, "login") == {"from": "/cabinet/application"}
    assert "/assets/entries/login.js" in login.text
    assert "/assets/main.css" in login.text
    assert "/assets/login.css" in login.text


def test_redirects_for_roles_states(monkeypatch: Any, tmp_path: Path) -> None:
    temporary = make_user(must_change_password=True)
    client = make_client(monkeypatch, tmp_path, temporary)
    response = client.get("/cabinet", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/password"
    assert client.get("/password").status_code == 200
    login = client.get("/login", follow_redirects=False)
    assert login.status_code == 303
    assert login.headers["location"] == "/cabinet"

    fresh = make_user(needs_profile=True)
    client = make_client(monkeypatch, tmp_path, fresh)
    response = client.get("/cabinet/application", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/cabinet/welcome?next=%2Fcabinet%2Fapplication"
    welcome = client.get("/cabinet/welcome?next=/cabinet/application")
    assert welcome.status_code == 200
    assert props_of(welcome.text, "welcome")["next"] == "/cabinet/application"

    # Кандидат с пройденным знакомством: старая ссылка на ДЗ ведёт в анкету.
    client = make_client(monkeypatch, tmp_path, make_user())
    homework = client.get("/cabinet/homework", follow_redirects=False)
    assert homework.status_code == 303
    assert homework.headers["location"] == "/cabinet/application"


def test_cabinet_pages_render_with_initial_data(monkeypatch: Any, tmp_path: Path) -> None:
    user = make_user()
    client = make_client(monkeypatch, tmp_path, user)
    checks = {
        "/cabinet": ("cabinet-index", {"season", "application", "assessment", "interview", "daily", "participation"}),
        "/cabinet/application": ("application", {"application"}),
        "/cabinet/assessment": ("assessment", {"assessment"}),
        "/cabinet/interview": ("interview", {"interview"}),
        "/cabinet/messages": ("messages", {"messages", "telegram"}),
        "/cabinet/participation": ("participation", {"form"}),
        "/cabinet/profile": ("profile", {"profile"}),
        "/cabinet/settings": ("settings", {"rows", "telegram", "pushDevices"}),
        "/cabinet/rating": ("rating", {"overall"}),
        "/cabinet/daily": ("daily", {"daily"}),
        "/cabinet/games": ("games", {"games", "test"}),
        "/cabinet/games/memory": ("game", {"game", "board"}),
        "/cabinet/arrival/n1": ("arrival", {"notificationId", "poll", "error"}),
    }
    for path, (island, keys) in checks.items():
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.headers["X-Robots-Tag"] == "noindex"
        assert "data-sha-config" in response.text
        assert "data-sha-user" in response.text
        props = props_of(response.text, island)
        assert keys <= set(props), path
        assert props["user"]["id"] == user.id

    game = client.get("/cabinet/games/memory")
    assert props_of(game.text, "game")["game"] == "MEMORY"
    assert client.get("/cabinet/games/unknown").status_code == 404


def test_invite_and_arrival_states(monkeypatch: Any, tmp_path: Path) -> None:
    client = make_client(monkeypatch, tmp_path, None)
    monkeypatch.setattr(
        pages, "check_invite", lambda session, token: SimpleNamespace(ok=True, email="staff@demo.local", name="Иван")
    )
    ok = client.get("/invite/token-1")
    assert ok.status_code == 200
    assert props_of(ok.text, "invite") == {
        "token": "token-1",
        "invite": {"ok": True, "email": "staff@demo.local", "name": "Иван"},
    }

    monkeypatch.setattr(
        pages, "check_invite", lambda session, token: SimpleNamespace(ok=False, email=None, name=None, reason="used")
    )
    bad = client.get("/invite/token-1")
    props = props_of(bad.text, "invite")
    assert props["invite"]["ok"] is False
    assert "пароль уже задан" in props["invite"]["message"]

    user = make_user()
    client = make_client(monkeypatch, tmp_path, user, _load_arrival_poll=lambda session, user, nid: None)
    arrival = client.get("/cabinet/arrival/n1")
    props = props_of(arrival.text, "arrival")
    assert props["poll"] is None
    assert props["error"] == "Опрос недоступен. Обратись к организаторам."
