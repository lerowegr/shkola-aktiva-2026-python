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
from app.core.audit import audit
from app.core.config import get_settings
from app.core.errors import ForbiddenError
from app.core.request import request_meta
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain.applications.notifications import notify_assigned
from app.domain.assessment.groups import (
    GROUP_NOTE_MAX,
    TASK_NOTE_MAX,
    GroupError,
    delete_group_info,
    delete_task,
    load_notes,
    load_tasks,
    non_attendance,
    note_access,
    place_member,
    save_group,
    save_group_note,
    save_task,
    save_task_note,
    set_attended,
    set_experts_details,
)
from app.domain.assessment.sheet import load_sheet
from app.domain.permissions import can
from app.domain.users.actor import CurrentUser
from app.models import AssessmentGroups, AssessmentMembers, Reviews, t_assessment_experts

router = APIRouter()


class GroupBody(BaseModel):
    id: str | None = Field(None, min_length=1)
    sessionId: str = Field(min_length=1)
    title: str = Field(max_length=200)
    faculty: str | None = None
    building: str | None = None
    room: str | None = None
    startsAt: str | None = None
    note: str | None = None


class IdBody(BaseModel):
    id: str = Field(min_length=1)


class ExpertsBody(BaseModel):
    groupId: str = Field(min_length=1)
    userIds: list[str] = Field(default_factory=list, max_length=30)


class MemberBody(BaseModel):
    groupId: str | None = Field(None, min_length=1)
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
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    created = payload.body.id is None
    data = payload.body.model_dump(exclude_unset=True)
    try:
        group_id = save_group(payload.session, season_id, data, actor_id=actor.id)
    except GroupError as error:
        return {"ok": False, "message": error.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="assessment.group.create" if created else "assessment.group.update",
        entity_type="assessment_group",
        entity_id=group_id,
        meta={
            "title": payload.body.title.strip(),
            "sessionId": payload.body.sessionId,
            "faculty": payload.body.faculty,
        },
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {
        "ok": True,
        "id": group_id,
        "message": "Подгруппа создана." if created else "Сохранено.",
    }


@router.post("/api/staff/assessment/group-delete")
def group_delete(
    payload: Annotated[ActionPayload[IdBody], Depends(action(IdBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    try:
        info = delete_group_info(payload.session, payload.body.id, season_id=season_id)
    except GroupError as error:
        return {"ok": False, "message": error.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="assessment.group.delete",
        entity_type="assessment_group",
        entity_id=payload.body.id,
        meta={"title": info["title"], "members": info["members"], "kept": info["kept"]},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    parts = ["Подгруппа удалена."]
    if info["members"]:
        parts.append(f"Кандидаты ({info['members']}) — снова нераспределённые.")
    if info["kept"]:
        parts.append(f"Начатые оценки ({info['kept']}) сохранены.")
    return {"ok": True, "message": " ".join(parts)}


@router.post("/api/staff/assessment/experts")
def group_experts(
    payload: Annotated[ActionPayload[ExpertsBody], Depends(action(ExpertsBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    try:
        info = set_experts_details(
            payload.session,
            payload.body.groupId,
            payload.body.userIds,
            actor_id=actor.id,
            season_id=season_id,
        )
    except GroupError as error:
        return {"ok": False, "message": error.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="assessment.experts",
        entity_type="assessment_group",
        entity_id=payload.body.groupId,
        meta={"added": info["added"], "removed": info["removed"]},
        trusted=get_settings().trusted_proxy_list,
    )
    if info["added"]:
        rows = payload.session.execute(
            select(Reviews.id, Reviews.reviewerId)
            .join(AssessmentMembers, AssessmentMembers.applicationId == Reviews.applicationId)
            .where(
                Reviews.stageKind == "ASSESSMENT",
                Reviews.reviewerId.in_(info["added"]),
                AssessmentMembers.groupId == payload.body.groupId,
            )
        ).all()
        seen: set[str] = set()
        one_per_reviewer: list[str] = []
        for review_id, reviewer_id in rows:
            if reviewer_id in seen:
                continue
            seen.add(reviewer_id)
            one_per_reviewer.append(review_id)
        notify_assigned(payload.session, one_per_reviewer, "ASSESSMENT")
    payload.session.commit()
    return {
        "ok": True,
        "count": info["count"],
        "message": "Эксперты сохранены.",
    }


@router.post("/api/staff/assessment/member")
def group_member(
    payload: Annotated[ActionPayload[MemberBody], Depends(action(MemberBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    group_id = None if payload.body.remove else payload.body.groupId
    try:
        result = place_member(
            payload.session,
            season_id,
            payload.body.applicationId,
            group_id,
            actor.id,
        )
    except GroupError as error:
        return {"ok": False, "message": error.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="assessment.member",
        entity_type="application",
        entity_id=payload.body.applicationId,
        meta={
            "from": result["from"],
            "to": result["to"],
            "keptReviews": result["kept"],
        },
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    if not result["to"]:
        message = "Кандидат убран из групп."
    elif int(result["kept"]) > 0:
        message = f"Перенесли в «{result['to']}». Начатые оценки прежних экспертов сохранены."
    else:
        message = f"Кандидат в группе «{result['to']}»."
    return {"ok": True, "message": message}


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
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    try:
        set_attended(
            payload.session,
            season_id,
            payload.body.applicationId,
            payload.body.attended,
        )
    except GroupError as error:
        return {"ok": False, "message": error.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="assessment.attend",
        entity_type="application",
        entity_id=payload.body.applicationId,
        meta={"attended": payload.body.attended},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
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
    actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    created = payload.body.id is None
    try:
        task_id = save_task(payload.session, season_id, payload.body.model_dump())
    except GroupError as error:
        return {"ok": False, "message": error.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="assessment.task.create" if created else "assessment.task.update",
        entity_type="assessment_task",
        entity_id=task_id,
        meta={
            "title": payload.body.title.strip(),
            "order": payload.body.order,
            "active": payload.body.active,
        },
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {
        "ok": True,
        "id": task_id,
        "message": "Задание добавлено." if created else "Сохранено.",
    }


@router.post("/api/admin/assessment-tasks/delete")
def admin_tasks_delete(
    payload: Annotated[ActionPayload[IdBody], Depends(action(IdBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    try:
        title = delete_task(payload.session, require_current_season_id(payload.session), payload.body.id)
    except GroupError as error:
        return {"ok": False, "message": error.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="assessment.task.delete",
        entity_type="assessment_task",
        entity_id=payload.body.id,
        meta={"title": title},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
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
