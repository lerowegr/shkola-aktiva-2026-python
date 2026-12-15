"""Вход по паролю, смена пароля и выход."""

from __future__ import annotations

import base64

from fastapi import Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.config import get_settings
from app.core.errors import ThrottledError
from app.core.request import client_ip
from app.core.security.passwords import hash_password, needs_rehash, verify_password
from app.core.security.sessions import end_session, start_session
from app.core.security.throttle import check_throttle, clear_misses, forget_old_attempts, record_miss
from app.core.time import utcnow
from app.domain.auth.login import login_kind, normalize_login
from app.domain.auth.password_rules import password_problem
from app.domain.auth.temp_password import temp_password_matches
from app.models import Users

MISS = "Логин или пароль не подходят. Организаторам пароль задаётся по ссылке-приглашению."

# Хеш пароля, который никому не принадлежит: проверка несуществующего адреса
# должна занимать столько же времени, сколько существующего.
ABSENT = "$".join(
    [
        "scrypt",
        "14",
        "8",
        "1",
        base64.b64encode(b"\x00" * 16).decode(),
        base64.b64encode(b"\x00" * 64).decode(),
    ]
)


def password_login(
    session: Session, request: Request, response: Response, email_raw: str, password: str
) -> dict[str, object]:
    settings = get_settings()
    kind = login_kind(email_raw)
    email = email_raw.strip().lower() if kind == "email" else f"login:{normalize_login(email_raw)}"
    ip = client_ip(request, settings.trusted_proxy_list)

    forget_old_attempts(session)
    session.commit()

    throttle = check_throttle(session, email)
    if throttle.blocked:
        raise ThrottledError(f"Слишком много попыток. Попробуйте через {throttle.minutes} мин.")

    user = session.execute(
        select(Users).where(Users.email == email)
        if kind == "email"
        else select(Users).where(Users.login == normalize_login(email_raw))
    ).scalar_one_or_none()

    ok = verify_password(password, user.passwordHash if user else ABSENT)
    temporary = bool(not ok and user and temp_password_matches(user, password))

    if (not ok and not temporary) or user is None:
        record_miss(session, email, ip)
        session.commit()
        after = check_throttle(session, email)
        if after.left == 0:
            return {
                "ok": False,
                "message": (
                    "Логин или пароль не подходят, и попытки закончились. "
                    "Подождите 15 минут или войдите через Telegram."
                ),
            }
        message = f"{MISS} Осталось попыток: {after.left}." if after.left <= 2 else MISS
        return {"ok": False, "message": message}

    if user.status.value == "BLOCKED":
        return {"ok": False, "message": "Доступ закрыт. Если это ошибка — напишите главному организатору."}

    clear_misses(session, email)
    if ok and needs_rehash(user.passwordHash):
        user.passwordHash = hash_password(password)
    if temporary:
        user.mustChangePassword = True
    start_session(session, user.id, response, secure=settings.secure_cookies)
    audit(
        request,
        session,
        actor_id=user.id,
        action="auth.password_login",
        entity_type="user",
        entity_id=user.id,
        meta={"temporary": temporary},
        trusted=settings.trusted_proxy_list,
    )
    session.commit()
    return {"ok": True, "message": "Здравствуйте!"}


def password_change(session: Session, request: Request, user_id: str, password: str, repeat: str) -> dict[str, object]:
    row = session.execute(select(Users.login, Users.email).where(Users.id == user_id)).one()

    problem = password_problem(password, {"email": row.email})
    if problem:
        return {"ok": False, "field": "password", "message": problem}
    if row.login and row.login in password.lower():
        return {"ok": False, "field": "password", "message": "Пароль повторяет логин — его угадают с первой попытки."}
    if repeat != password:
        return {"ok": False, "field": "repeat", "message": "Пароли не совпадают."}

    user = session.get(Users, user_id)
    assert user is not None
    user.passwordHash = hash_password(password)
    user.passwordSetAt = utcnow()
    user.tempPasswordHash = None
    user.tempPasswordExpiresAt = None
    user.mustChangePassword = False
    audit(
        request,
        session,
        actor_id=user_id,
        action="auth.password_change",
        entity_type="user",
        entity_id=user_id,
        trusted=get_settings().trusted_proxy_list,
    )
    session.commit()
    return {"ok": True, "message": "Пароль сохранён."}


def logout(session: Session, request: Request, response: Response) -> dict[str, object]:
    end_session(request, session, response)
    session.commit()
    return {"ok": True}
