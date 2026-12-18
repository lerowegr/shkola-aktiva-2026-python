import hashlib
import hmac
import json
from datetime import UTC, datetime
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.auth.miniapp_entry import EntryUser, mini_app_site_path, mini_app_target
from app.domain.auth.miniapp_entry import test_next_action as next_action_for
from app.domain.auth.telegram_init_data import check_init_data
from app.main import create_app
from app.models import Users, Userstatus

TOKEN = "123456:test-token"


def signed_init_data(token: str = TOKEN, *, age: int = 0, user: dict[str, object] | None = None) -> str:
    user = user or {"id": 42, "first_name": "Анна", "last_name": "Смирнова", "username": "anna"}
    fields = {
        "auth_date": str(int(datetime.now(UTC).timestamp()) - age),
        "query_id": "AAH",
        "user": json.dumps(user, ensure_ascii=False),
    }
    check_string = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def test_init_data_check() -> None:
    good = check_init_data(signed_init_data(), TOKEN)
    assert good.ok and good.user and good.user.id == "42" and good.user.username == "anna"

    assert check_init_data(signed_init_data(token="другой"), TOKEN).reason == "bad_signature"
    assert check_init_data(signed_init_data(age=90000), TOKEN).reason == "expired"
    assert check_init_data(signed_init_data(user={"first_name": "без id"}), TOKEN).reason == "no_user"
    assert check_init_data("", TOKEN).reason == "no_signature"


def test_miniapp_entry() -> None:
    assert mini_app_site_path(None) == "/"
    assert mini_app_site_path(EntryUser(True, True)) == "/"
    assert mini_app_site_path(EntryUser(True, False)) == "/staff"
    assert mini_app_site_path(EntryUser(False, False)) == "/cabinet"
    assert mini_app_target("test", None, None) == "/test"
    assert mini_app_target(None, "/cabinet/messages", None) == "/cabinet/messages"
    assert mini_app_target(None, "//evil", None) is None
    assert mini_app_target(None, "/tg?to=/x", None) is None
    assert mini_app_target(None, "/a\\b", None) is None
    assert next_action_for(None)["href"] == "/"
    assert next_action_for(EntryUser(False, True))["href"] == "/cabinet/welcome"


def client_for(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def test_code_status_login(db: Session) -> None:
    client = client_for(db)
    issued = client.post("/api/auth/telegram-code").json()
    assert issued["expiresIn"] == 300 and len(issued["code"]) == 32
    code = issued["code"]

    assert client.get("/api/auth/telegram-status", params={"code": code}).json() == {"done": False, "expired": False}
    assert client.get("/api/auth/telegram-status", params={"code": "нет"}).json() == {"done": False, "expired": True}

    # Подтверждение в боте записывает userId.
    from sqlalchemy import update

    from app.models import TelegramLoginCodes

    user = Users(
        id=new_cuid(),
        telegramId="42",
        firstName="Анна",
        status=Userstatus.ACTIVE,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    db.add(user)
    db.flush()
    db.execute(
        update(TelegramLoginCodes).where(TelegramLoginCodes.code == code).values(userId=user.id, telegramId="42")
    )
    db.flush()

    assert client.get("/api/auth/telegram-status", params={"code": code}).json() == {"done": True, "expired": False}
    assert client.post("/api/auth/telegram-login", json={"code": code}).json() == {
        "ok": True,
        "message": "Здравствуйте!",
    }
    assert client.post("/api/auth/telegram-login", json={"code": code}).json() == {
        "ok": False,
        "message": "Код устарел. Получите новый.",
    }


def test_link_requires_bot_username(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("TELEGRAM_BOT_USERNAME", "sha_test_bot")
    get_settings.cache_clear()
    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName="Полина",
        status=Userstatus.ACTIVE,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    db.add(user)
    db.flush()

    from starlette.responses import Response

    from app.core.security.sessions import COOKIE, start_session

    token = start_session(db, user.id, Response(), secure=False)
    client = client_for(db)
    client.cookies.set(COOKIE, token)
    linked = client.post("/api/telegram/link", json={}).json()
    assert linked["ok"] is True
    assert linked["link"].startswith("https://t.me/sha_test_bot?start=link_")
    get_settings.cache_clear()
