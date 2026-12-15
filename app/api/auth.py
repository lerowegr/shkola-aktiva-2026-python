"""Вход без Telegram, приглашения, смена пароля и выход."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_signed_in
from app.core.audit import audit
from app.core.config import get_settings
from app.core.security.sessions import start_session
from app.db.session import get_db
from app.domain.auth.invites import accept_invite, check_invite
from app.domain.auth.login_service import logout, password_change, password_login
from app.domain.users.actor import CurrentUser

router = APIRouter()

INVITE_REASONS = {
    "not_found": "Приглашение не найдено. Проверьте, что ссылка скопирована целиком.",
    "used": "По этой ссылке пароль уже задан. Войдите на странице входа или попросите новое приглашение.",
    "expired": "Приглашение устарело — оно действует неделю. Попросите новое у главного организатора.",
}
ACCEPT_REASONS = {
    "not_found": "Приглашение не найдено. Проверьте, что ссылка скопирована целиком.",
    "used": "По этой ссылке пароль уже задан. Войдите на странице входа.",
    "expired": "Приглашение устарело. Попросите новое у главного организатора.",
}


class Empty(BaseModel):
    pass


class LoginBody(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Введите почту или логин.")
        return value

    @field_validator("password")
    @classmethod
    def _password(cls, value: str) -> str:
        if not value:
            raise ValueError("Введите пароль.")
        return value


class ChangeBody(BaseModel):
    password: str
    repeat: str

    @field_validator("password", "repeat")
    @classmethod
    def _max(cls, value: str) -> str:
        if len(value) > 256:
            raise ValueError("Пароль слишком длинный.")
        return value


class AcceptBody(BaseModel):
    token: str
    password: str

    @field_validator("token")
    @classmethod
    def _token(cls, value: str) -> str:
        if not value:
            raise ValueError("Ссылка приглашения неполная.")
        return value

    @field_validator("password")
    @classmethod
    def _password(cls, value: str) -> str:
        if not value:
            raise ValueError("Придумайте пароль.")
        return value


@router.post("/api/auth/password-login")
def password_login_route(
    response: Response,
    payload: Annotated[ActionPayload[LoginBody], Depends(action(LoginBody))],
) -> dict[str, object]:
    return password_login(payload.session, payload.request, response, payload.body.email, payload.body.password)


@router.post("/api/auth/password-change")
def password_change_route(
    payload: Annotated[ActionPayload[ChangeBody], Depends(action(ChangeBody))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    return password_change(payload.session, payload.request, user.id, payload.body.password, payload.body.repeat)


@router.get("/api/auth/invite-check")
def invite_check(
    session: Annotated[Session, Depends(get_db)],
    token: Annotated[str | None, Query()] = None,
) -> dict[str, object]:
    if not token:
        return {"ok": False, "message": INVITE_REASONS["not_found"]}
    check = check_invite(session, token)
    if not check.ok:
        return {"ok": False, "message": INVITE_REASONS[check.reason or "not_found"]}
    return {"ok": True, "email": check.email, "name": check.name}


@router.post("/api/auth/invite-accept")
def invite_accept_route(
    response: Response,
    payload: Annotated[ActionPayload[AcceptBody], Depends(action(AcceptBody))],
) -> dict[str, object]:
    result = accept_invite(payload.session, payload.body.token, payload.body.password)
    if not result.ok:
        message = result.message if result.reason == "weak" else ACCEPT_REASONS[result.reason or "not_found"]
        return {"ok": False, "message": message}

    start_session(payload.session, result.user_id, response, secure=get_settings().secure_cookies)
    audit(
        payload.request,
        payload.session,
        actor_id=result.user_id,
        action="invite.accept",
        entity_type="user",
        entity_id=result.user_id,
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Пароль задан. Добро пожаловать!"}


@router.post("/api/auth/logout")
def logout_route(
    response: Response,
    payload: Annotated[ActionPayload[Empty], Depends(action(Empty))],
) -> dict[str, object]:
    return logout(payload.session, payload.request, response)
