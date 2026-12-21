"""Колокольчик, прочитанность и настройки каналов."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_signed_in, require_user
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain.notifications.inbox import (
    mark_read,
    push_device_count,
    read_inbox,
    read_preferences,
    set_preference,
)
from app.domain.users.actor import CurrentUser

router = APIRouter()


class ReadBody(BaseModel):
    ids: list[str] | None = Field(None, max_length=100)


class PreferenceBody(BaseModel):
    channel: Literal["TELEGRAM", "PUSH"]
    category: Literal["SELECTION", "MESSAGES", "REVIEW", "SYSTEM"]
    enabled: bool


@router.get("/api/notifications")
def notifications_get(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    return JSONResponse(json_ready(read_inbox(session, user.id)))


@router.post("/api/notifications/read")
def notifications_read(
    payload: Annotated[ActionPayload[ReadBody], Depends(action(ReadBody))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    mark_read(payload.session, user.id, payload.body.ids)
    payload.session.commit()
    return {"ok": True}


@router.get("/api/notifications/preferences")
def preferences_get(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    return JSONResponse(
        json_ready(
            {
                "rows": read_preferences(session, user.id, user.is_staff),
                "telegram": {"linked": user.has_telegram, "username": user.telegram_username},
                "pushDevices": push_device_count(session, user.id),
            }
        )
    )


@router.post("/api/notifications/preferences")
def preferences_post(
    payload: Annotated[ActionPayload[PreferenceBody], Depends(action(PreferenceBody))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    set_preference(payload.session, user.id, payload.body.channel, payload.body.category, payload.body.enabled)
    payload.session.commit()
    return {"ok": True}
