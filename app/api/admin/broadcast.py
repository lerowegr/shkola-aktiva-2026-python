"""Админка рассылок: предпросмотр числа адресатов и отправка."""

from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission
from app.core.audit import audit
from app.core.config import get_settings
from app.core.season import require_current_season_id
from app.db.session import get_db
from app.domain.admin.broadcast import SEGMENTS, segment_user_ids, send_broadcast
from app.domain.participation import MAX_ARRIVAL_OPTIONS, QUESTIONS, invite_to_participation
from app.domain.users.actor import CurrentUser

router = APIRouter()

QUESTION_KEYS = tuple(QUESTIONS)
MAX_ARRIVAL_OPTION_LENGTH = 120


class BroadcastBody(BaseModel):
    model_config = ConfigDict(extra="ignore")

    segment: str
    title: str
    body: str | None
    url: str | None
    questions: dict[str, str] | None = None
    arrivalOptions: list[str] | None = None

    @field_validator("segment")
    @classmethod
    def _check_segment(cls, value: str) -> str:
        value = value.strip()
        if value not in SEGMENTS:
            raise ValueError("Недопустимое значение.")
        return value

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Напишите заголовок.")
        if len(value) > 120:
            raise ValueError("Слишком длинно: до 120 знаков.")
        return value

    @field_validator("body")
    @classmethod
    def _check_body(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if len(value) > 1500:
            raise ValueError("Слишком длинно: до 1500 знаков.")
        return value

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not re.fullmatch(r"/[^/].*", value):
            raise ValueError("Ссылка — путь на сайте, например /cabinet.")
        return value

    @field_validator("questions")
    @classmethod
    def _check_questions(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value is None:
            return None
        normalized: dict[str, str] = {}
        for key in QUESTION_KEYS:
            if key not in value:
                raise ValueError("Заполните все вопросы анкеты.")
            text = value[key].strip()
            if not text:
                raise ValueError("Заполните обязательное поле.")
            if len(text) > 1500:
                raise ValueError("Слишком длинно: до 1500 знаков.")
            normalized[key] = text
        if set(value) - set(QUESTION_KEYS):
            raise ValueError("Недопустимое значение.")
        return normalized

    @field_validator("arrivalOptions")
    @classmethod
    def _check_arrival_options(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        normalized = []
        for item in value:
            text = item.strip()
            if not text:
                raise ValueError("Впиши текст каждого варианта.")
            if len(text) > MAX_ARRIVAL_OPTION_LENGTH:
                raise ValueError(f"Слишком длинно: до {MAX_ARRIVAL_OPTION_LENGTH} знаков.")
            normalized.append(text)
        if len(normalized) < 2:
            raise ValueError("Добавь хотя бы два варианта ответа.")
        if len(normalized) > MAX_ARRIVAL_OPTIONS:
            raise ValueError(f"В опросе может быть до {MAX_ARRIVAL_OPTIONS} вариантов.")
        lowered = [item.lower() for item in normalized]
        if len(set(lowered)) != len(lowered):
            raise ValueError("Варианты ответа должны различаться.")
        return normalized


@router.get("/api/admin/broadcast/preview")
def broadcast_preview(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("notifications.broadcast"))],
    segment: Annotated[str, Query()] = "",
) -> JSONResponse:
    if segment not in SEGMENTS:
        raise HTTPException(status_code=400, detail="Неизвестный сегмент.")
    season_id = require_current_season_id(session)
    return JSONResponse({"count": len(segment_user_ids(session, season_id, segment))})


@router.post("/api/admin/broadcast/send")
def broadcast_send(
    payload: Annotated[ActionPayload[BroadcastBody], Depends(action(BroadcastBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("notifications.broadcast"))],
) -> dict[str, object]:
    body = payload.body
    session = payload.session
    season_id = require_current_season_id(session)

    if body.segment == "sha_participation":
        if not body.questions:
            return {"ok": False, "message": "Проверьте формулировки вопросов анкеты."}
        count = invite_to_participation(
            session,
            season_id,
            body.title,
            body.body or None,
            body.questions,
        )
    else:
        if body.segment == "sha_arrival" and not body.arrivalOptions:
            return {"ok": False, "message": "Добавь варианты ответа."}
        count = send_broadcast(
            session,
            season_id,
            body.segment,
            body.title,
            body.body or None,
            body.url or None,
            body.arrivalOptions,
        )

    audit(
        payload.request,
        session,
        actor_id=actor.id,
        action="broadcast.send",
        meta={"segment": body.segment, "title": body.title, "count": count},
        trusted=get_settings().trusted_proxy_list,
    )
    session.commit()
    message = f"Поставлено в очередь: {count}." if count else "В сегменте никого нет — никому не ушло."
    return {"ok": True, "message": message}
