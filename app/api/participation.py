"""Анкета участия, опросы явки и выгрузки."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission, require_profile, require_signed_in, require_user
from app.core.audit import write_audit
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain.participation import (
    latest_arrival_poll,
    load_participation,
    read_arrival_poll,
    save_arrival_choice,
    selection_csv,
    submit_participation,
)
from app.domain.users.actor import CurrentUser
from app.models import Applications, Participation

router = APIRouter()


class ParticipationBody(BaseModel):
    model_config = ConfigDict(extra="allow")

    consent: Any = None
    attending: Any = None
    minor: Any = None


class ArrivalBody(BaseModel):
    notificationId: str = Field(min_length=1, max_length=40)
    choice: int | None = Field(None, ge=0)
    attending: bool | None = None

    @model_validator(mode="after")
    def _one(self) -> ArrivalBody:
        if self.choice is None and self.attending is None:
            raise ValueError("Выберите вариант ответа.")
        return self


@router.get("/api/cabinet/participation")
def participation_get(
    response: Response,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    response.headers["Cache-Control"] = "private, no-store"
    data = (
        None if user.must_change_password else load_participation(session, require_current_season_id(session), user.id)
    )
    return JSONResponse(json_ready({"form": data}))


@router.post("/api/cabinet/participation/submit")
def participation_submit(
    payload: Annotated[ActionPayload[ParticipationBody], Depends(action(ParticipationBody))],
    user: Annotated[CurrentUser, Depends(require_profile)],
) -> dict[str, object]:
    body = payload.body.model_dump()
    return submit_participation(payload.session, require_current_season_id(payload.session), user.id, body)


@router.get("/api/cabinet/arrival/{notification_id}")
def arrival_get(
    notification_id: str,
    response: Response,
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    poll = read_arrival_poll(session, notification_id, user.id)
    if poll is None:
        raise HTTPException(status_code=404, detail="Опрос недоступен.")
    response.headers["Cache-Control"] = "private, no-store"
    return JSONResponse(json_ready({"poll": poll}))


@router.post("/api/notifications/arrival")
def arrival_post(
    payload: Annotated[ActionPayload[ArrivalBody], Depends(action(ArrivalBody))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    body = payload.body
    if body.choice is not None:
        status = save_arrival_choice(payload.session, body.notificationId, body.choice, user.id)
    else:
        status = save_arrival_choice(
            payload.session, body.notificationId, 0 if body.attending else 1, user.id, legacy=True
        )
    ok = status != "unavailable"
    return {"ok": ok, "message": "Спасибо за твой ответ" if ok else "Опрос недоступен. Обратись к организаторам."}


@router.get("/api/staff/decisions/selection.csv")
def selection_csv_get(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
    kind: Annotated[str, Query()] = "",
) -> Response:
    if kind not in ("completed", "participation"):
        raise HTTPException(status_code=400, detail="Выберите тип выгрузки.")
    season_id = require_current_season_id(session)
    file = selection_csv(session, season_id, kind)
    write_audit(
        session,
        actor_id=actor.id,
        action="decision.export",
        entity_type="season",
        entity_id=season_id,
        meta={"kind": kind, "count": file["count"]},
    )
    session.commit()
    return Response(
        content=file["text"],
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="sha-{kind}.csv"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/api/admin/participation/invite")
def participation_invite(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("notifications.broadcast"))],
) -> dict[str, object]:
    from app.domain.participation import QUESTIONS, invite_to_participation

    season_id = require_current_season_id(session)
    # Текст приглашения и вопросы по умолчанию; рассылка сохраняет снимок вопросов.
    count = invite_to_participation(
        session,
        season_id,
        "Ты прошёл отбор в Школу Актива!",
        "Поздравляем! Заполни анкету участника и сообщи, сможешь ли ты быть с нами все три дня, 27–29 ноября.",
        QUESTIONS,
    )
    return {"ok": True, "invited": count, "message": f"Приглашения отправлены: {count}."}


@router.get("/api/staff/decisions/participation-scan")
def participation_scan_get(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
    applicationId: Annotated[str | None, Query()] = None,
) -> Response:
    if not applicationId:
        raise HTTPException(status_code=400, detail="Укажите анкету.")
    season_id = require_current_season_id(session)
    row = session.execute(
        select(Participation, Applications)
        .join(Applications, Applications.id == Participation.applicationId)
        .where(
            Participation.applicationId == applicationId,
            Applications.seasonId == season_id,
            Participation.submittedAt.is_not(None),
        )
    ).first()
    record = row[0] if row is not None else None
    if record is None or not record.consentScan or not record.scanMime:
        raise HTTPException(status_code=404, detail="Заявление не найдено.")
    scan_bytes = bytes(record.consentScan)
    scan_mime = record.scanMime
    extensions = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png"}
    write_audit(
        session,
        actor_id=actor.id,
        action="participation.scan.download",
        entity_type="application",
        entity_id=applicationId,
    )
    session.commit()
    return Response(
        content=scan_bytes,
        media_type=scan_mime,
        headers={
            "Content-Disposition": f'attachment; filename="parent-consent.{extensions.get(scan_mime, "bin")}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/api/admin/broadcast/arrival-results")
def arrival_results(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("notifications.broadcast"))],
) -> JSONResponse:
    return JSONResponse(json_ready({"poll": latest_arrival_poll(session, require_current_season_id(session))}))
