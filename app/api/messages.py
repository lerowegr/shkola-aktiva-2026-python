"""Переписка, пуши и сообщения."""

from __future__ import annotations

from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission, require_signed_in, require_user
from app.core.config import get_settings
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain import messages as service
from app.domain.users.actor import CurrentUser

router = APIRouter()


class SendBody(BaseModel):
    text: str


class OpenBody(BaseModel):
    applicationId: str = Field(min_length=1)


class StaffSendBody(BaseModel):
    threadId: str = Field(min_length=1)
    text: str


class PushSubscribeBody(BaseModel):
    endpoint: str = Field(min_length=1, max_length=1000)
    keys: dict[str, str]

    @field_validator("endpoint")
    @classmethod
    def _valid_endpoint(cls, value: str) -> str:
        parsed = urlsplit(value.strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Проверьте адрес подписки.")
        return value.strip()

    @field_validator("keys")
    @classmethod
    def _valid_keys(cls, value: dict[str, str]) -> dict[str, str]:
        p256dh = value.get("p256dh", "")
        auth_key = value.get("auth", "")
        if not p256dh or len(p256dh) > 200:
            raise ValueError("Проверьте ключи подписки.")
        if not auth_key or len(auth_key) > 100:
            raise ValueError("Проверьте ключи подписки.")
        return value


class PushUnsubscribeBody(BaseModel):
    endpoint: str = Field(min_length=1, max_length=1000)


@router.get("/api/cabinet/messages")
def cabinet_messages(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    return JSONResponse(json_ready(service.cabinet_messages(session, user.id, user.has_telegram)))


@router.post("/api/cabinet/messages/send")
def cabinet_send(
    payload: Annotated[ActionPayload[SendBody], Depends(action(SendBody))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    return service.send_cabinet_message(
        payload.session, require_current_season_id(payload.session), user.id, payload.body.text
    )


@router.get("/api/staff/messages")
def staff_messages(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("messages.reply"))],
    q: Annotated[str, Query(max_length=100)] = "",
) -> JSONResponse:
    return JSONResponse(json_ready(service.list_threads(session, require_current_season_id(session), q)))


@router.get("/api/staff/messages/{thread_id}")
def staff_message_thread(
    thread_id: str,
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("messages.reply"))],
) -> JSONResponse:
    data = service.staff_thread(session, thread_id, actor.id)
    if data is None:
        return JSONResponse({"statusCode": 404, "statusMessage": "Переписка не найдена."}, status_code=404)
    return JSONResponse(json_ready(data))


@router.post("/api/staff/messages/open")
def staff_message_open(
    payload: Annotated[ActionPayload[OpenBody], Depends(action(OpenBody))],
    _actor: Annotated[CurrentUser, Depends(require_permission("messages.reply"))],
) -> dict[str, object]:
    return service.open_thread_for_application(
        payload.session,
        require_current_season_id(payload.session),
        payload.body.applicationId,
    )


@router.post("/api/staff/messages/send")
def staff_message_send(
    payload: Annotated[ActionPayload[StaffSendBody], Depends(action(StaffSendBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("messages.reply"))],
) -> dict[str, object]:
    return service.send_staff_message(payload.session, payload.body.threadId, actor.id, payload.body.text)


@router.post("/api/push/subscribe")
def push_subscribe(
    payload: Annotated[ActionPayload[PushSubscribeBody], Depends(action(PushSubscribeBody))],
    request: Request,
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    keys = payload.body.keys
    return service.subscribe_push(
        payload.session,
        user.id,
        payload.body.endpoint,
        keys.get("p256dh", ""),
        keys.get("auth", ""),
        request.headers.get("user-agent"),
    )


@router.post("/api/push/unsubscribe")
def push_unsubscribe(
    payload: Annotated[ActionPayload[PushUnsubscribeBody], Depends(action(PushUnsubscribeBody))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    return service.unsubscribe_push(payload.session, user.id, payload.body.endpoint)


@router.get("/api/push/public-key")
def push_public_key() -> dict[str, object]:
    return {"key": get_settings().vapid_public_key or ""}
