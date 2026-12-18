"""Вход через Telegram и Mini App, привязка Telegram."""

from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_signed_in
from app.core.audit import audit
from app.core.config import get_settings
from app.core.security.sessions import start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.auth.telegram_init_data import check_init_data
from app.domain.auth.telegram_users import upsert_telegram_user
from app.domain.users.actor import CurrentUser
from app.models import TelegramLinkCodes, TelegramLoginCodes, Users

router = APIRouter()

LOGIN_CODE_TTL = timedelta(minutes=5)
LINK_CODE_TTL = timedelta(minutes=10)


class Empty(BaseModel):
    pass


class CodeBody(BaseModel):
    code: str

    @field_validator("code")
    @classmethod
    def _code(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Код не указан.")
        return value


class InitDataBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    init_data: str = Field(alias="initData")

    @field_validator("init_data")
    @classmethod
    def _init_data(cls, value: str) -> str:
        if not value:
            raise ValueError("Telegram не передал данные входа.")
        return value


@router.post("/api/auth/telegram-code")
def telegram_code(session: Annotated[Session, Depends(get_db)]) -> dict[str, object]:
    session.execute(delete(TelegramLoginCodes).where(TelegramLoginCodes.expiresAt < utcnow()))
    code = secrets.token_urlsafe(24)
    session.add(TelegramLoginCodes(code=code, expiresAt=utcnow() + LOGIN_CODE_TTL))
    session.commit()
    return {"code": code, "expiresIn": int(LOGIN_CODE_TTL.total_seconds())}


@router.get("/api/auth/telegram-status")
def telegram_status(
    session: Annotated[Session, Depends(get_db)],
    code: Annotated[str | None, Query()] = None,
) -> dict[str, object]:
    if not code:
        return {"done": False, "expired": True}
    row = session.execute(
        select(TelegramLoginCodes.userId, TelegramLoginCodes.expiresAt, TelegramLoginCodes.consumedAt).where(
            TelegramLoginCodes.code == code
        )
    ).first()
    if row is None or row.consumedAt is not None or row.expiresAt < utcnow():
        return {"done": False, "expired": True}
    return {"done": row.userId is not None, "expired": False}


@router.post("/api/auth/telegram-login")
def telegram_login(
    response: Response,
    payload: Annotated[ActionPayload[CodeBody], Depends(action(CodeBody))],
) -> dict[str, object]:
    settings = get_settings()
    session = payload.session
    row = session.execute(
        select(TelegramLoginCodes.userId, TelegramLoginCodes.expiresAt, TelegramLoginCodes.consumedAt).where(
            TelegramLoginCodes.code == payload.body.code
        )
    ).first()

    if row is None or row.consumedAt is not None or row.expiresAt < utcnow() or not row.userId:
        return {"ok": False, "message": "Код устарел. Получите новый."}

    user = session.get(Users, row.userId)
    if user is None or user.status.value == "BLOCKED":
        return {"ok": False, "message": "Доступ закрыт. Если это ошибка — напишите организаторам."}

    # Условное гашение: два одновременных запроса не заведут две сессии.
    result = session.execute(
        update(TelegramLoginCodes)
        .where(TelegramLoginCodes.code == payload.body.code, TelegramLoginCodes.consumedAt.is_(None))
        .values(consumedAt=utcnow())
    )
    if not (result.rowcount if hasattr(result, "rowcount") else 0):
        return {"ok": False, "message": "Код устарел. Получите новый."}

    start_session(session, user.id, response, secure=settings.secure_cookies)
    audit(
        payload.request,
        session,
        actor_id=user.id,
        action="auth.telegram_login",
        entity_type="user",
        entity_id=user.id,
        trusted=settings.trusted_proxy_list,
    )
    session.commit()
    return {"ok": True, "message": "Здравствуйте!"}


@router.post("/api/auth/telegram-miniapp")
def telegram_miniapp(
    response: Response,
    payload: Annotated[ActionPayload[InitDataBody], Depends(action(InitDataBody))],
) -> dict[str, object]:
    settings = get_settings()
    token = (settings.telegram_bot_token or "").strip()
    if not token:
        return {"ok": False, "message": "Вход через Telegram сейчас недоступен."}

    checked = check_init_data(payload.body.init_data, token)
    if not checked.ok or checked.user is None:
        return {
            "ok": False,
            "message": (
                "Telegram передал устаревшие данные. Закройте приложение и откройте заново."
                if checked.reason == "expired"
                else "Telegram не подтвердил, кто вы. Откройте приложение заново из бота."
            ),
        }

    user_id, status = upsert_telegram_user(payload.session, checked.user)
    if status == "BLOCKED":
        return {"ok": False, "message": "Доступ закрыт. Если это ошибка — напишите организаторам."}

    start_session(payload.session, user_id, response, secure=settings.secure_cookies)
    audit(
        payload.request,
        payload.session,
        actor_id=user_id,
        action="auth.telegram_miniapp",
        entity_type="user",
        entity_id=user_id,
        trusted=settings.trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Здравствуйте!"}


@router.post("/api/telegram/link")
def telegram_link(
    payload: Annotated[ActionPayload[Empty], Depends(action(Empty))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    bot = get_settings().telegram_bot_username.strip().removeprefix("@")
    if not bot:
        return {"ok": False, "message": "Бот ещё не подключён — привязка заработает, когда его настроят."}
    if user.has_telegram:
        return {"ok": False, "message": "Telegram уже привязан."}

    payload.session.execute(delete(TelegramLinkCodes).where(TelegramLinkCodes.expiresAt < utcnow()))
    code = secrets.token_urlsafe(24)
    payload.session.add(TelegramLinkCodes(code=code, userId=user.id, expiresAt=utcnow() + LINK_CODE_TTL))
    payload.session.commit()
    return {"ok": True, "link": f"https://t.me/{bot}?start=link_{code}"}
