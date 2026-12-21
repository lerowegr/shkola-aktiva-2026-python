"""Переписка, пуши и сообщения."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission, require_profile, require_signed_in, require_user
from app.core.config import get_settings
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain import messages as service
from app.domain.users.actor import CurrentUser

router = APIRouter()


class SendBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class OpenBody(BaseModel):
    id: str | None = None
    threadId: str | None = None


class StaffSendBody(BaseModel):
    threadId: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=4000)


class PushSubscribeBody(BaseModel):
    endpoint: str
    keys: dict[str, str]


class PushUnsubscribeBody(BaseModel):
    endpoint: str


@router.get("/api/cabinet/messages")
def cabinet_messages(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    return JSONResponse(json_ready(service.cabinet_messages(session, require_current_season_id(session), user.id)))


@router.post("/api/cabinet/messages/send")
def cabinet_send(
    payload: Annotated[ActionPayload[SendBody], Depends(action(SendBody))],
    user: Annotated[CurrentUser, Depends(require_profile)],
) -> dict[str, object]:
    return service.send_cabinet_message(
        payload.session, require_current_season_id(payload.session), user.id, payload.body.text
    )


@router.get("/api/staff/messages")
def staff_messages(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("messages.reply"))],
) -> JSONResponse:
    return JSONResponse(json_ready({"threads": service.staff_threads(session, require_current_season_id(session))}))


@router.get("/api/staff/messages/{thread_id}")
def staff_message_thread(
    thread_id: str,
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("messages.reply"))],
) -> JSONResponse:
    data = service.staff_thread(session, require_current_season_id(session), thread_id)
    if data is None:
        return JSONResponse({"statusCode": 404, "statusMessage": "Диалог не найден."}, status_code=404)
    return JSONResponse(json_ready(data))


@router.post("/api/staff/messages/open")
def staff_message_open(
    payload: Annotated[ActionPayload[OpenBody], Depends(action(OpenBody))],
    _actor: Annotated[CurrentUser, Depends(require_permission("messages.reply"))],
) -> dict[str, object]:
    thread_id = payload.body.id or payload.body.threadId or ""
    return {"ok": service.open_thread(payload.session, require_current_season_id(payload.session), thread_id)}


@router.post("/api/staff/messages/send")
def staff_message_send(
    payload: Annotated[ActionPayload[SendBody], Depends(action(SendBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("messages.reply"))],
) -> dict[str, object]:
    body = payload.body.model_dump()
    thread_id = str(body.pop("threadId", "") or body.pop("id", ""))
    return service.send_staff_message(
        payload.session, require_current_season_id(payload.session), thread_id, actor.id, payload.body.text
    )


@router.post("/api/push/subscribe")
def push_subscribe(
    payload: Annotated[ActionPayload[PushSubscribeBody], Depends(action(PushSubscribeBody))],
    request: Request,
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    keys = payload.body.keys
    service.subscribe_push(
        payload.session,
        user.id,
        payload.body.endpoint,
        keys.get("p256dh", ""),
        keys.get("auth", ""),
        request.headers.get("user-agent"),
    )
    return {"ok": True}


@router.post("/api/push/unsubscribe")
def push_unsubscribe(
    payload: Annotated[ActionPayload[PushUnsubscribeBody], Depends(action(PushUnsubscribeBody))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    service.unsubscribe_push(payload.session, user.id, payload.body.endpoint)
    return {"ok": True}


@router.get("/api/push/public-key")
def push_public_key() -> dict[str, object]:
    return {"key": get_settings().vapid_public_key or ""}
