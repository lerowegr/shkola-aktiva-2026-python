import io
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import update
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.core.ids import new_cuid
from app.core.security.passwords import hash_password
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.profile.avatar import delete_avatar_files, process_avatar
from app.domain.profile.display import display_name, fallback_code, nickname_error
from app.domain.profile.faculty import faculty_matches, parse_faculty_filter
from app.domain.profile.nickname import reset_nickname, set_nickname
from app.domain.profile.onboarding import CredentialsInput, OnboardingInput, check_credentials, check_onboarding
from app.domain.profile.onboarding_store import load_onboarding, save_onboarding
from app.main import create_app
from app.models import Seasons, Users, Userstatus

PASSWORD = "Надёжный-пароль-2026"


def make_user(db: Session, **fields: Any) -> Users:
    values: dict[str, Any] = {
        "id": new_cuid(),
        "firstName": "Анна",
        "lastName": "Смирнова",
        "status": Userstatus.ACTIVE,
        "isOwner": False,
        "mustChangePassword": False,
        "updatedAt": utcnow(),
    }
    values.update(fields)
    user = Users(**values)
    db.add(user)
    db.flush()
    return user


def make_season(db: Session) -> Seasons:
    db.execute(update(Seasons).values(isCurrent=False))
    season = Seasons(id=new_cuid(), slug=f"test-{new_cuid()[:8]}", title="Тестовый сезон", year=2026, isCurrent=True)
    db.add(season)
    db.flush()
    return season


def client_for(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def test_onboarding_rules() -> None:
    good = check_onboarding(
        OnboardingInput(
            last_name=" Смирнова ",
            first_name="Анна",
            middle_name="",
            course="1",
            faculty="ЮФ",
            student_id="190 1234",
            phone="8 999 123-45-67",
        )
    )
    assert good.ok and good.value
    assert good.value["lastName"] == "Смирнова"
    assert good.value["middleName"] is None
    assert good.value["phone"] == "+7 (999) 123-45-67"
    assert good.value["studentId"] == "1901234"

    bad = check_onboarding(OnboardingInput(first_name="А1", course="3", faculty="XX", student_id="12a", phone="123"))
    fields = {problem.field for problem in bad.problems}
    assert {"lastName", "firstName", "course", "faculty", "studentId", "phone"} <= fields


def test_credentials_rules() -> None:
    good = check_credentials(CredentialsInput("Anna.K", "Anna@Mail.ru", PASSWORD, PASSWORD))
    assert good.ok and good.value == {"login": "anna.k", "email": "anna@mail.ru", "password": PASSWORD}

    bad = check_credentials(CredentialsInput("1", "", "short", "другой"))
    fields = {problem.field for problem in bad.problems}
    assert {"login", "email", "password", "repeat"} <= fields


def test_nickname_and_display() -> None:
    assert nickname_error("") == "Придумайте ник."
    assert nickname_error("ab") == "Ник — от 3 до 20 символов."
    assert nickname_error("anna!") == "Только буквы, цифры и подчёркивание."
    assert nickname_error("Админ") == "Этот ник занят организаторами."
    assert nickname_error("Анна_1") is None

    # Значения сверены с JS-реализацией старого кода.
    assert [fallback_code(x) for x in (0, 1, 2, 3, 42, 1000, 123456)] == [
        "SDYE",
        "8000",
        "VP2K",
        "A552",
        "KN3X",
        "HP88",
        "SZNN",
    ]
    assert display_name(type("U", (), {"nickname": None, "seq": 42})()) == "Игрок KN3X"
    assert display_name(type("U", (), {"nickname": "Анна", "seq": 42})()) == "Анна"


def test_faculty_filter() -> None:
    assert parse_faculty_filter("ЮФ") == "ЮФ"
    assert parse_faculty_filter("XX") == ""
    assert parse_faculty_filter("none") == "none"
    assert faculty_matches(None, "none")
    assert faculty_matches("ЮФ", "ЮФ")
    assert not faculty_matches("ЮФ", "none")
    assert faculty_matches(None, "")


def test_onboarding_save_and_load(db: Session) -> None:
    make_season(db)
    user = make_user(db, telegramId=new_cuid())
    view = load_onboarding(db, user.id)
    assert view.done is False and view.needs_credentials is True

    login = f"u{new_cuid()[-8:]}"
    email = f"{new_cuid()}@example.com"
    result = save_onboarding(
        db,
        user.id,
        OnboardingInput("Смирнова", "Анна", "", "1", "ЮФ", "1901234", "9991234567"),
        CredentialsInput(login, email, PASSWORD, PASSWORD),
    )
    assert result.ok, result.problems
    db.flush()

    saved = load_onboarding(db, user.id)
    assert saved.done and not saved.needs_credentials
    assert saved.login == login and saved.email == email
    assert saved.phone == "+7 (999) 123-45-67"
    person = db.get(Users, user.id)
    assert person is not None
    onboarded_at = person.onboardedAt

    again = save_onboarding(
        db, user.id, OnboardingInput("Петрова", "Анна", "Игоревна", "2", "ФФ", "1909999", "9990001122")
    )
    assert again.ok
    db.flush()
    assert person.onboardedAt == onboarded_at


def test_login_taken(db: Session) -> None:
    make_season(db)
    taken = f"u{new_cuid()[-8:]}"
    make_user(db, login=taken, email=f"{new_cuid()}@example.com")
    user = make_user(db, telegramId=new_cuid())
    result = save_onboarding(
        db,
        user.id,
        OnboardingInput("Смирнова", "Анна", "", "1", "ЮФ", "1901234", "9991234567"),
        CredentialsInput(taken, f"{new_cuid()}@example.com", PASSWORD, PASSWORD),
    )
    assert not result.ok
    assert any(problem.field == "login" for problem in result.problems)


def test_nickname_db(db: Session) -> None:
    user = make_user(db)
    assert set_nickname(db, user.id, "Анна_1").ok
    assert not set_nickname(db, user.id, "Другой_2").ok
    assert set_nickname(db, user.id, "Анна_1").ok
    assert reset_nickname(db, user.id).ok
    assert not reset_nickname(db, user.id).ok


def test_avatar_processing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    buffer = io.BytesIO()
    Image.new("RGB", (400, 300), (200, 10, 10)).save(buffer, "PNG")

    result = process_avatar(buffer.getvalue())
    assert result.ok
    path = tmp_path / "avatars" / f"{result.storage_key}.webp"
    assert path.exists()
    with Image.open(path) as image:
        assert image.format == "WEBP"
        assert image.size == (256, 256)
        assert "exif" not in image.info
    delete_avatar_files(result.storage_key)
    assert not path.exists()

    assert not process_avatar(b"not an image").ok
    assert not process_avatar(b"x" * (5 * 1024 * 1024 + 1)).ok


def test_profile_api(db: Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UPLOADS_DIR", str(tmp_path))
    make_season(db)
    login = f"u{new_cuid()[-8:]}"
    user = make_user(db, login=login, email=f"{new_cuid()}@example.com", passwordHash=hash_password(PASSWORD))
    token = start_session(db, user.id, Response(), secure=False)
    client = client_for(db)
    client.cookies.set(COOKIE, token)

    onboarding = client.get("/api/cabinet/onboarding")
    assert onboarding.status_code == 200 and "needsCredentials" in onboarding.json()

    saved = client.post(
        "/api/cabinet/onboarding",
        json={
            "lastName": "Смирнова",
            "firstName": "Анна",
            "middleName": "",
            "course": "1",
            "faculty": "ЮФ",
            "studentId": "1901234",
            "phone": "9991234567",
        },
    )
    assert saved.json() == {"ok": True, "message": "Готово, добро пожаловать!"}

    invalid = client.post("/api/cabinet/onboarding", json={"lastName": "", "course": "9"})
    assert invalid.status_code == 200
    assert invalid.json()["ok"] is False and invalid.json()["problems"]

    profile = client.get("/api/cabinet/profile")
    assert profile.status_code == 200 and profile.json()["displayName"].startswith("Игрок ")

    nick = client.post("/api/cabinet/profile/nickname", json={"nickname": "Анна_1"})
    assert nick.json() == {"ok": True}
    assert client.get("/api/cabinet/profile").json()["nickname"] == "Анна_1"

    buffer = io.BytesIO()
    Image.new("RGB", (300, 300), (10, 200, 10)).save(buffer, "PNG")
    avatar = client.post("/api/cabinet/profile/avatar", files={"file": ("a.png", buffer.getvalue(), "image/png")})
    assert avatar.json()["ok"] is True
    assert avatar.json()["avatar"].startswith("/api/avatars/")

    assert client.post("/api/cabinet/profile/avatar-delete", json={}).json() == {"ok": True}
