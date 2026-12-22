"""Администрирование собеседований: импорт, пересчёт, слоты, запись, приглашения, экспорт, сценарий и заметки."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission, require_signed_in
from app.core.audit import audit
from app.core.config import get_settings
from app.core.errors import ForbiddenError
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.core.time import utcnow
from app.db.session import get_db
from app.domain import interview_admin as admin
from app.domain import interview_guide as guide
from app.domain.permissions import can
from app.domain.users.actor import CurrentUser
from app.models import Reviews

router = APIRouter()

Row = dict[str, str]


class Interval(BaseModel):
    date: str = Field(max_length=10)
    from_: str = Field(alias="from", max_length=5)
    to: str = Field(max_length=5)
    location: str = Field(max_length=300)
    interviewerId: str = Field(max_length=100)

    model_config = {"populate_by_name": True}


class ImportBody(BaseModel):
    preview: bool
    rows: list[Interval] = Field(min_length=1, max_length=500)


class ReflowBody(BaseModel):
    preview: bool
    version: str | None = Field(None, max_length=64)
    rows: list[Interval] = Field(min_length=1, max_length=500)


class SlotIdBody(BaseModel):
    slotId: str = Field(min_length=1)


class RestoreBody(BaseModel):
    slotId: str = Field(min_length=1)


class RoomBody(BaseModel):
    slotId: str = Field(min_length=1)
    room: str | None = Field(None, max_length=100)


class InterviewersBody(BaseModel):
    slotId: str = Field(min_length=1)
    interviewerIds: list[str] = Field(min_length=1, max_length=1)
    startsAt: datetime | None = None


class ManageBookingBody(BaseModel):
    applicationId: str = Field(min_length=1)
    slotId: str | None = None
    restoreChange: bool = False


class SendAtBody(BaseModel):
    sendAt: AwareDatetime

    @field_validator("sendAt", mode="before")
    @classmethod
    def _iso_with_offset(cls, value: Any) -> Any:
        if not isinstance(value, str) or not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})", value
        ):
            raise ValueError("Укажите дату в формате ISO 8601 с часовым поясом.")
        return value


class GuideQuestionBody(BaseModel):
    id: str | None = None
    block: str = Field(max_length=120)
    text: str = Field(max_length=2000)
    intro: bool = False


class GuideMoveBody(BaseModel):
    id: str = Field(min_length=1)
    dir: Literal["up", "down"]


class GuideIdBody(BaseModel):
    id: str = Field(min_length=1)


class NoteBody(BaseModel):
    applicationId: str = Field(min_length=1)
    questionId: str = Field(min_length=1)
    note: str = Field(max_length=4000)


def _naive(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(tzinfo=None) if value.tzinfo else value


def _rows(items: list[Interval]) -> list[dict[str, str]]:
    return [
        {
            "date": item.date,
            "from": item.from_,
            "to": item.to,
            "location": item.location,
            "interviewerId": item.interviewerId,
        }
        for item in items
    ]


@router.post("/api/staff/interviews/import")
def interviews_import(
    payload: Annotated[ActionPayload[ImportBody], Depends(action(ImportBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("interviews.manage"))],
) -> dict[str, object]:
    return admin.import_schedule(
        payload.session,
        require_current_season_id(payload.session),
        actor.id,
        _rows(payload.body.rows),
        payload.body.preview,
        utcnow(),
    )


@router.post("/api/staff/interviews/reflow")
def interviews_reflow(
    payload: Annotated[ActionPayload[ReflowBody], Depends(action(ReflowBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("interviews.manage"))],
) -> dict[str, object]:
    return admin.reflow_schedule(
        payload.session,
        require_current_season_id(payload.session),
        actor.id,
        _rows(payload.body.rows),
        payload.body.preview,
        payload.body.version,
        utcnow(),
    )


@router.post("/api/staff/interviews/restore")
def interviews_restore(
    payload: Annotated[ActionPayload[RestoreBody], Depends(action(RestoreBody))],
    _actor: Annotated[CurrentUser, Depends(require_permission("interviews.manage"))],
) -> dict[str, object]:
    return admin.restore_slot(
        payload.session, require_current_season_id(payload.session), payload.body.slotId, utcnow()
    )


@router.post("/api/staff/interviews/room")
def interviews_room(
    payload: Annotated[ActionPayload[RoomBody], Depends(action(RoomBody))],
    actor: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    if not (actor.is_owner or can(actor, "interviews.manage") or can(actor, "applications.review")):
        raise ForbiddenError("Нет доступа к изменению аудитории.")
    return admin.update_room(
        payload.session, actor.id, require_current_season_id(payload.session), payload.body.slotId, payload.body.room
    )


@router.post("/api/staff/interviews/slot-interviewers")
def interviews_slot_interviewers(
    payload: Annotated[ActionPayload[InterviewersBody], Depends(action(InterviewersBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("interviews.manage"))],
) -> dict[str, object]:
    starts = _naive(payload.body.startsAt) if payload.body.startsAt else None
    return admin.set_slot_interviewers(
        payload.session, payload.body.slotId, payload.body.interviewerIds, starts, utcnow()
    )


@router.get("/api/staff/interviewers")
def interviewers_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("interviews.manage"))],
) -> JSONResponse:
    return JSONResponse({"people": admin.interviewers_list(session)})


@router.post("/api/staff/interviews/booking")
def interviews_booking(
    payload: Annotated[ActionPayload[ManageBookingBody], Depends(action(ManageBookingBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("interviews.manage"))],
) -> dict[str, object]:
    return admin.manage_booking(
        payload.session,
        actor.id,
        require_current_season_id(payload.session),
        payload.body.applicationId,
        payload.body.slotId,
        payload.body.restoreChange,
        utcnow(),
    )


@router.get("/api/staff/interviews/export")
def interviews_export(
    request: Request,
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("interviews.manage"))],
) -> Response:
    season_id = require_current_season_id(session)
    file = admin.interview_export(session, season_id)
    audit(
        request,
        session,
        actor_id=actor.id,
        action="interview.export",
        entity_type="season",
        entity_id=season_id,
        meta={"days": file["days"], "slots": file["slots"]},
        trusted=get_settings().trusted_proxy_list,
    )
    session.commit()
    return Response(
        content=file["bytes"],
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="sha-interviews.xlsx"',
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/api/staff/interviews/reserve-invitations")
def reserve_invitations_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("interviews.manage"))],
) -> JSONResponse:
    return JSONResponse(json_ready(guide.preview_reserve_invitations(session, require_current_season_id(session))))


@router.post("/api/staff/interviews/reserve-invitations")
def reserve_invitations_post(
    payload: Annotated[ActionPayload[SendAtBody], Depends(action(SendAtBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("interviews.manage"))],
) -> dict[str, object]:
    return guide.schedule_reserve_invitations(
        payload.session, require_current_season_id(payload.session), actor.id, _naive(payload.body.sendAt), utcnow()
    )


@router.post("/api/staff/interviews/note")
def interview_note_save(
    payload: Annotated[ActionPayload[NoteBody], Depends(action(NoteBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.review"))],
) -> dict[str, object]:
    return guide.save_guide_note(
        payload.session, payload.body.applicationId, payload.body.questionId, actor.id, payload.body.note
    )


@router.get("/api/staff/interviews/notes")
def interview_notes_get(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_signed_in)],
    applicationId: Annotated[str, Query()] = "",
) -> JSONResponse:
    if not actor.is_owner and not can(actor, "applications.view_all"):
        assigned = session.execute(
            select(func.count())
            .select_from(Reviews)
            .where(Reviews.applicationId == applicationId, Reviews.reviewerId == actor.id, Reviews.releasedAt.is_(None))
        ).scalar_one()
        if not (can(actor, "applications.review") and assigned):
            raise ForbiddenError("Эта анкета вам недоступна.")
    return JSONResponse(json_ready(guide.load_guide_notes(session, applicationId, actor.id)))


@router.get("/api/staff/applications/{application_id}/guide")
def interview_guide_view(
    application_id: str,
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.review"))],
) -> JSONResponse:
    return JSONResponse(
        json_ready(guide.load_guide(session, require_current_season_id(session), application_id, actor.id))
    )


@router.get("/api/admin/interview-guide")
def admin_guide_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> JSONResponse:
    return JSONResponse(
        json_ready({"questions": guide.load_guide_questions(session, require_current_season_id(session))})
    )


@router.post("/api/admin/interview-guide/save")
def admin_guide_save(
    payload: Annotated[ActionPayload[GuideQuestionBody], Depends(action(GuideQuestionBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    try:
        question_id = guide.save_guide_question(
            payload.session, require_current_season_id(payload.session), payload.body.model_dump()
        )
    except guide.GuideError as error:
        return {"ok": False, "message": error.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="interview.question",
        entity_type="interview_question",
        entity_id=question_id,
        meta={"block": payload.body.block},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "id": question_id, "message": "Вопрос сохранён."}


@router.post("/api/admin/interview-guide/move")
def admin_guide_move(
    payload: Annotated[ActionPayload[GuideMoveBody], Depends(action(GuideMoveBody))],
    _actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    guide.move_guide_question(
        payload.session, require_current_season_id(payload.session), payload.body.id, payload.body.dir
    )
    return {"ok": True}


@router.post("/api/admin/interview-guide/delete")
def admin_guide_delete(
    payload: Annotated[ActionPayload[GuideIdBody], Depends(action(GuideIdBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    try:
        guide.delete_guide_question(payload.session, require_current_season_id(payload.session), payload.body.id)
    except guide.GuideError as error:
        return {"ok": False, "message": error.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="interview.question_delete",
        entity_type="interview_question",
        entity_id=payload.body.id,
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Вопрос удалён."}
