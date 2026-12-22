"""Подгруппы ЦО, эксперты, задания, заметки и явка."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission, require_user
from app.core.config import get_settings
from app.core.errors import ForbiddenError
from app.core.request import request_meta
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain.assessment.groups import (
    GROUP_NOTE_MAX,
    TASK_NOTE_MAX,
    GroupError,
    delete_group,
    delete_task,
    load_notes,
    load_tasks,
    non_attendance,
    note_access,
    place_member,
    remove_member,
    save_group,
    save_group_note,
    save_task,
    save_task_note,
    set_attended,
    set_experts,
)
from app.domain.assessment.sheet import load_sheet
from app.domain.permissions import can
from app.domain.users.actor import CurrentUser
from app.models import AssessmentGroups, t_assessment_experts

router = APIRouter()


class GroupBody(BaseModel):
    id: str | None = None
    title: str = Field(max_length=200)
    faculty: str | None = None
    building: str | None = None
    room: str | None = None
    startsAt: str | None = None
    note: str | None = None
    sessionId: str | None = None


class IdBody(BaseModel):
    id: str = Field(min_length=1)


class ExpertsBody(BaseModel):
    groupId: str = Field(min_length=1)
    userIds: list[str] = Field(default_factory=list)


class MemberBody(BaseModel):
    groupId: str = Field(min_length=1)
    applicationId: str = Field(min_length=1)
    remove: bool = False


class TaskNoteBody(BaseModel):
    taskId: str = Field(min_length=1)
    applicationId: str = Field(min_length=1)
    text: str = Field(max_length=TASK_NOTE_MAX * 2)


class GroupNoteBody(BaseModel):
    groupId: str = Field(min_length=1)
    text: str = Field(max_length=GROUP_NOTE_MAX * 2)


class AttendBody(BaseModel):
    applicationId: str = Field(min_length=1)
    attended: bool = True


class TaskBody(BaseModel):
    id: str | None = None
    title: str = Field(max_length=200)
    order: int | None = Field(None, ge=0, le=1000)
    active: bool | None = None


@router.post("/api/staff/assessment/group")
def group_save(
    payload: Annotated[ActionPayload[GroupBody], Depends(action(GroupBody))],
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    try:
        group_id = save_group(payload.session, require_current_season_id(payload.session), payload.body.model_dump())
    except GroupError as error:
        return {"ok": False, "message": error.message}
    return {"ok": True, "id": group_id, "message": "Подгруппа сохранена."}


@router.post("/api/staff/assessment/group-delete")
def group_delete(
    payload: Annotated[ActionPayload[IdBody], Depends(action(IdBody))],
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    try:
        title = delete_group(payload.session, payload.body.id)
    except GroupError as error:
        return {"ok": False, "message": error.message}
    return {"ok": True, "message": f"Подгруппа «{title}» удалена."}


@router.post("/api/staff/assessment/experts")
def group_experts(
    payload: Annotated[ActionPayload[ExpertsBody], Depends(action(ExpertsBody))],
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    try:
        count = set_experts(payload.session, payload.body.groupId, payload.body.userIds)
    except GroupError as error:
        return {"ok": False, "message": error.message}
    return {"ok": True, "count": count, "message": "Эксперты сохранены."}


@router.post("/api/staff/assessment/member")
def group_member(
    payload: Annotated[ActionPayload[MemberBody], Depends(action(MemberBody))],
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    try:
        if payload.body.remove:
            remove_member(payload.session, payload.body.groupId, payload.body.applicationId)
        else:
            place_member(payload.session, payload.body.groupId, payload.body.applicationId)
    except GroupError as error:
        return {"ok": False, "message": error.message}
    return {"ok": True, "message": "Участник обновлён."}


@router.get("/api/staff/assessment/notes")
def group_notes_get(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_user)],
    groupId: Annotated[str, Query()] = "",
) -> JSONResponse:
    season_id = require_current_season_id(session)
    access = note_access(session, actor, groupId)
    if not access["read"]:
        raise ForbiddenError("Эта подгруппа не ваша.")
    try:
        data = load_notes(session, season_id, groupId, viewer_id=actor.id)
    except GroupError as error:
        if error.message == "Подгруппа не найдена.":
            return JSONResponse({"statusCode": 404, "statusMessage": "Подгруппа не найдена."}, status_code=404)
        raise ForbiddenError(error.message) from error
    return JSONResponse(json_ready(data))


@router.post("/api/staff/assessment/task-note")
def task_note_save(
    payload: Annotated[ActionPayload[TaskNoteBody], Depends(action(TaskNoteBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.review"))],
) -> dict[str, object]:
    meta = request_meta(payload.request, get_settings().trusted_proxy_list)
    return save_task_note(
        payload.session,
        task_id=payload.body.taskId,
        application_id=payload.body.applicationId,
        author_id=actor.id,
        text=payload.body.text,
        season_id=require_current_season_id(payload.session),
        context={"ip": meta.ip, "userAgent": meta.user_agent},
    )


@router.post("/api/staff/assessment/group-note")
def group_note_save(
    payload: Annotated[ActionPayload[GroupNoteBody], Depends(action(GroupNoteBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.review"))],
) -> dict[str, object]:
    meta = request_meta(payload.request, get_settings().trusted_proxy_list)
    return save_group_note(
        payload.session,
        group_id=payload.body.groupId,
        author_id=actor.id,
        text=payload.body.text,
        season_id=require_current_season_id(payload.session),
        context={"ip": meta.ip, "userAgent": meta.user_agent},
    )


@router.post("/api/staff/assessment/attend")
def assessment_attend(
    payload: Annotated[ActionPayload[AttendBody], Depends(action(AttendBody))],
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    try:
        set_attended(payload.session, payload.body.applicationId, payload.body.attended)
    except GroupError as error:
        return {"ok": False, "message": error.message}
    return {"ok": True, "message": "Явка сохранена."}


@router.get("/api/staff/assessment/non-attendance")
def assessment_non_attendance(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> JSONResponse:
    rows = non_attendance(session, require_current_season_id(session))
    return JSONResponse(json_ready({"rows": rows}))


@router.get("/api/admin/assessment-tasks")
def admin_tasks_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> JSONResponse:
    return JSONResponse(json_ready({"tasks": load_tasks(session, require_current_season_id(session), all_items=True)}))


@router.post("/api/admin/assessment-tasks/save")
def admin_tasks_save(
    payload: Annotated[ActionPayload[TaskBody], Depends(action(TaskBody))],
    _actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    created = payload.body.id is None
    try:
        task_id = save_task(payload.session, require_current_season_id(payload.session), payload.body.model_dump())
    except GroupError as error:
        return {"ok": False, "message": error.message}
    return {
        "ok": True,
        "id": task_id,
        "message": "Задание добавлено." if created else "Сохранено.",
    }


@router.post("/api/admin/assessment-tasks/delete")
def admin_tasks_delete(
    payload: Annotated[ActionPayload[IdBody], Depends(action(IdBody))],
    _actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    try:
        delete_task(payload.session, require_current_season_id(payload.session), payload.body.id)
    except GroupError as error:
        return {"ok": False, "message": error.message}
    return {"ok": True, "message": "Задание удалено."}


@router.get("/api/staff/assessment/group/{group_id}")
def group_card(
    group_id: str,
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> JSONResponse:
    group = session.get(AssessmentGroups, group_id)
    if group is None:
        return JSONResponse({"statusCode": 404, "statusMessage": "Подгруппа не найдена."}, status_code=404)
    return JSONResponse(
        json_ready(
            {
                "id": group.id,
                "title": group.title,
                "faculty": group.faculty,
                "building": group.building,
                "room": group.room,
                "startsAt": group.startsAt,
                "note": group.note,
                "sessionId": group.sessionId,
                "notes": load_notes(session, group.seasonId, group.id, viewer_id=actor.id),
            }
        )
    )


@router.get("/api/staff/assessment/{group_id}")
def staff_assessment_sheet(
    group_id: str,
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    season_id = require_current_season_id(session)
    expert = (
        session.execute(
            select(t_assessment_experts.c.userId).where(
                t_assessment_experts.c.groupId == group_id,
                t_assessment_experts.c.userId == actor.id,
            )
        ).scalar_one_or_none()
        is not None
    )
    viewer = can(actor, "applications.assign") or can(actor, "applications.view_all")
    if not ((expert and can(actor, "applications.review")) or viewer):
        raise ForbiddenError("Эта подгруппа не ваша — её оценивают другие эксперты.")
    sheet = load_sheet(session, season_id, group_id, actor.id)
    if sheet is None:
        return JSONResponse({"statusCode": 404, "statusMessage": "Подгруппа не найдена."}, status_code=404)
    return JSONResponse(
        json_ready(
            {
                "sheet": sheet,
                "isExpert": expert,
                "manage": can(actor, "applications.assign"),
                "me": actor.id,
            }
        )
    )
