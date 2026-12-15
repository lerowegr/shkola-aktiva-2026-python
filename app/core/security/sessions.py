"""Сессии в базе и cookie.

Сессии хранятся в таблице sessions, а не в подписанной куке: заблокировать
человека нужно сейчас, а не когда истечёт токен. Имена и атрибуты cookie
совпадают со старой платформой, чтобы уже выданные сессии продолжили работать.
"""

from __future__ import annotations

import secrets
from datetime import UTC, timedelta

from fastapi import Request, Response
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.models import Sessions

COOKIE = "sha_session"
SECURE_COOKIE = "__Secure-sha_session"
SESSION_DAYS = 30


def read_token(request: Request) -> str | None:
    return request.cookies.get(SECURE_COOKIE) or request.cookies.get(COOKIE)


def start_session(session: Session, user_id: str, response: Response, *, secure: bool) -> str:
    token = secrets.token_urlsafe(32)
    expires = utcnow() + timedelta(days=SESSION_DAYS)
    session.add(Sessions(id=new_cuid(), sessionToken=token, userId=user_id, expires=expires))
    session.flush()
    response.set_cookie(
        key=SECURE_COOKIE if secure else COOKIE,
        value=token,
        expires=expires.replace(tzinfo=UTC),
        httponly=True,
        samesite="none" if secure else "lax",
        secure=secure,
        path="/",
    )
    return token


def end_session(request: Request, session: Session, response: Response) -> None:
    token = read_token(request)
    if token:
        session.execute(delete(Sessions).where(Sessions.sessionToken == token))
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(SECURE_COOKIE, path="/", secure=True)
