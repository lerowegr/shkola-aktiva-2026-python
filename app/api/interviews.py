"""Собеседования: расписание, запись кандидата и приглашения."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission, require_profile, require_user
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.core.time import utcnow
from app.db.session import get_db
from app.domain import interviews
from app.domain.users.actor import CurrentUser

router = APIRouter()


class Empty(BaseModel):
    pass


class BookBody(BaseModel):
    slotId: str = Field(min_length=1)


class SlotBody(BaseModel):
    startsAt: datetime
    endsAt: datetime


class SlotsBody(BaseModel):
    location: str = Field(max_length=300)
    capacity: int = 1
    interviewerIds: list[str] = Field(min_length=1)
    slots: list[SlotBody] = Field(min_length=1, max_length=40)


class IdBody(BaseModel):
    id: str = Field(min_length=1)


def _naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


@router.get("/api/cabinet/interview")
def cabinet_interview(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    return JSONResponse(json_ready(interviews.load_interview(session, user.id, utcnow())))


@router.post("/api/cabinet/interview/book")
def cabinet_interview_book(
    payload: Annotated[ActionPayload[BookBody], Depends(action(BookBody))],
    user: Annotated[CurrentUser, Depends(require_profile)],
) -> dict[str, object]:
    result: dict[str, Any] = interviews.book_slot(payload.session, user.id, payload.body.slotId, utcnow())
    return result


@router.post("/api/cabinet/interview/cancel")
def cabinet_interview_cancel(
    payload: Annotated[ActionPayload[Empty], Depends(action(Empty))],
    user: Annotated[CurrentUser, Depends(require_profile)],
) -> dict[str, object]:
    return interviews.cancel_booking(payload.session, user.id, utcnow())


@router.get("/api/staff/interviews")
def staff_interviews(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.review"))],
    archived: Annotated[bool, Query()] = False,
) -> JSONResponse:
    rows = interviews.schedule(session, require_current_season_id(session), actor.id, archived)
    return JSONResponse(json_ready({"slots": rows}))


@router.post("/api/staff/interviews/slots")
def staff_interview_slots(
    payload: Annotated[ActionPayload[SlotsBody], Depends(action(SlotsBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("interviews.manage"))],
) -> dict[str, object]:
    data = [{"startsAt": _naive(item.startsAt), "endsAt": _naive(item.endsAt)} for item in payload.body.slots]
    return interviews.create_slots(
        payload.session,
        require_current_season_id(payload.session),
        actor.id,
        starts=data,
        location=payload.body.location,
        interviewer_ids=payload.body.interviewerIds,
        capacity=payload.body.capacity,
    )


@router.post("/api/staff/interviews/delete")
def staff_interview_delete(
    payload: Annotated[ActionPayload[IdBody], Depends(action(IdBody))],
    _actor: Annotated[CurrentUser, Depends(require_permission("interviews.manage"))],
) -> dict[str, object]:
    return interviews.delete_slot(payload.session, payload.body.id)


@router.get("/api/staff/interviews/invitations")
def staff_interview_invitations(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("interviews.manage"))],
) -> JSONResponse:
    ctx = interviews.interview_invite_context(session, require_current_season_id(session))
    if ctx is None:
        return JSONResponse({"statusCode": 404, "statusMessage": "Этап собеседования не создан."}, status_code=404)
    return JSONResponse(
        json_ready(
            {
                "count": len(ctx["people"]),
                "availableSlots": ctx["availableSlots"],
                "state": ctx["state"],
                "opensAt": ctx["opensAt"],
                "text": ctx["text"],
            }
        )
    )


@router.post("/api/staff/interviews/invite")
def staff_interview_invite(
    payload: Annotated[ActionPayload[Empty], Depends(action(Empty))],
    _actor: Annotated[CurrentUser, Depends(require_permission("interviews.manage"))],
) -> dict[str, object]:
    return interviews.send_interview_invitations(payload.session, require_current_season_id(payload.session), utcnow())
