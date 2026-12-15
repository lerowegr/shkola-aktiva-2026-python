from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.security.passwords import hash_password
from app.core.time import utcnow
from app.db.session import get_db
from app.main import create_app
from app.models import Users, Userstatus


def make_user(
    db: Session,
    *,
    password: str = "Надёжный-пароль-2026",
    status: Userstatus = Userstatus.ACTIVE,
    temporary: str | None = None,
) -> Users:
    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        login=new_cuid(),
        firstName="Анна",
        lastName="Смирнова",
        status=status,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
        passwordHash=hash_password(password),
    )
    if temporary:
        user.tempPasswordHash = hash_password(temporary)
        user.tempPasswordExpiresAt = utcnow() + timedelta(hours=1)
    db.add(user)
    db.flush()
    return user


def client_for(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def test_password_login_and_logout(db: Session) -> None:
    user = make_user(db)
    client = client_for(db)

    bad = client.post("/api/auth/password-login", json={"email": user.email, "password": "неверный"})
    assert bad.status_code == 200
    assert bad.json()["ok"] is False
    assert "не подходят" in bad.json()["message"]

    good = client.post("/api/auth/password-login", json={"email": user.email, "password": "Надёжный-пароль-2026"})
    assert good.json() == {"ok": True, "message": "Здравствуйте!"}
    assert client.cookies.get("sha_session")

    session = client.get("/api/session").json()
    assert session["user"]["id"] == user.id

    assert client.post("/api/auth/logout", json={}).json() == {"ok": True}
    assert client.get("/api/session").json() == {"user": None}


def test_login_by_login_and_validation(db: Session) -> None:
    user = make_user(db)
    client = client_for(db)
    response = client.post("/api/auth/password-login", json={"email": user.login, "password": "Надёжный-пароль-2026"})
    assert response.json()["ok"] is True

    empty = client.post("/api/auth/password-login", json={"email": "  ", "password": ""})
    assert empty.status_code == 200
    assert empty.json() == {"ok": False, "message": "Введите почту или логин."}


def test_blocked_and_temporary(db: Session) -> None:
    blocked = make_user(db, status=Userstatus.BLOCKED)
    client = client_for(db)
    response = client.post(
        "/api/auth/password-login", json={"email": blocked.email, "password": "Надёжный-пароль-2026"}
    )
    assert response.json()["message"].startswith("Доступ закрыт")

    temporary = make_user(db, temporary="временный-пароль")
    response = client.post("/api/auth/password-login", json={"email": temporary.email, "password": "временный-пароль"})
    assert response.json()["ok"] is True
    db.refresh(temporary)
    assert temporary.mustChangePassword is True


def test_five_misses_then_429(db: Session) -> None:
    user = make_user(db)
    client = client_for(db)
    last = None
    for _ in range(5):
        last = client.post("/api/auth/password-login", json={"email": user.email, "password": "неверный"})
    assert last is not None and "попытки закончились" in last.json()["message"]

    blocked = client.post("/api/auth/password-login", json={"email": user.email, "password": "неверный"})
    assert blocked.status_code == 429
    assert blocked.json()["ok"] is False
    assert "Слишком много попыток" in blocked.json()["message"]


def test_password_change(db: Session) -> None:
    user = make_user(db)
    client = client_for(db)
    client.post("/api/auth/password-login", json={"email": user.email, "password": "Надёжный-пароль-2026"})

    weak = client.post("/api/auth/password-change", json={"password": "12345678", "repeat": "12345678"})
    assert weak.json()["ok"] is False and weak.json()["field"] == "password"

    mismatch = client.post("/api/auth/password-change", json={"password": "Новый-пароль-2026", "repeat": "другой"})
    assert mismatch.json()["field"] == "repeat"

    ok = client.post("/api/auth/password-change", json={"password": "Новый-пароль-2026", "repeat": "Новый-пароль-2026"})
    assert ok.json() == {"ok": True, "message": "Пароль сохранён."}
