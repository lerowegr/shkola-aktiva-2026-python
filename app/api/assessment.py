"""Центр оценки: сборы, приглашения, резерв и ответы кандидата."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission, require_profile, require_user
from app.core.audit import audit
from app.core.config import get_settings
from app.core.errors import ForbiddenError
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.assessment.candidate import answer_invite, choose_slot, load_candidate_assessment
from app.domain.assessment.sessions import (
    MESSAGE_MAX,
    assessment_experts,
    delete_session,
    invite_reserve_queue,
    invite_session,
    load_overview,
    load_session_staff_page,
    message_session,
    move_candidate,
    notify_change,
    remind_session,
    save_session,
)
from app.domain.permissions import can
from app.domain.stages import current_season
from app.domain.users.actor import CurrentUser
from app.models import Criteria

router = APIRouter()

AnswerKind = Literal["GOING", "RESERVE", "CANT"]


class Empty(BaseModel):
    pass


class SessionBody(BaseModel):
    id: str | None = None
    title: str = Field(max_length=200)
    building: str = Field("", max_length=200)
    room: str = Field("", max_length=200)
    startsAt: str
    note: str = Field("", max_length=1000)
    faculties: list[str] = Field(default_factory=list, max_length=20)
    reserve: bool = False
    capacity: int | None = Field(None, ge=1, le=10_000)


class IdBody(BaseModel):
    id: str = Field(min_length=1)


class SessionIdBody(BaseModel):
    sessionId: str = Field(min_length=1)


class InviteBody(BaseModel):
    sessionId: str = Field(min_length=1)
    faculty: str | None = None
    applicationIds: list[str] | None = Field(None, max_length=500)


class AnswerBody(BaseModel):
    answer: AnswerKind
    sessionId: str | None = None


class MoveBody(BaseModel):
    applicationId: str = Field(min_length=1)
    to: str = Field(min_length=1)
    notify: bool = True


class MessageBody(BaseModel):
    sessionId: str = Field(min_length=1)
    text: str = Field(max_length=MESSAGE_MAX * 2)


def _staff_guard() -> Any:
    return require_permission("applications.assign")


@router.get("/api/staff/assessment")
def assessment_overview(
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    manage = can(actor, "applications.assign")
    if not manage and not can(actor, "applications.review"):
        raise ForbiddenError("Центр оценки — для мастеров отбора и распределяющих.")
    season = current_season(session)
    if season is None:
        return JSONResponse({"statusCode": 404, "statusMessage": "Сезон ещё не заведён."}, status_code=404)
    season_id = str(season["id"])
    view_all = manage or can(actor, "applications.view_all")
    overview = load_overview(session, season_id, None if view_all else actor.id)
    stage_info = None
    stages = season.get("stages")
    if isinstance(stages, list):
        for stage in stages:
            if not isinstance(stage, dict):
                continue
            kind = stage.get("kind")
            if getattr(kind, "value", kind) == "ASSESSMENT":
                stage_info = {
                    "title": stage.get("title"),
                    "state": stage.get("state"),
                    "opensAt": stage.get("opensAt"),
                    "closesAt": stage.get("closesAt"),
                }
                break
    criteria_count = session.execute(
        select(func.count())
        .select_from(Criteria)
        .where(Criteria.seasonId == season_id, Criteria.stageKind == "ASSESSMENT")
    ).scalar_one()
    return JSONResponse(
        json_ready(
            {
                "manage": manage,
                "year": season.get("year"),
                "viewAll": view_all,
                "me": actor.id,
                "stage": stage_info,
                "criteria": int(criteria_count),
                **overview,
                "experts": assessment_experts(session) if manage else [],
            }
        )
    )


@router.post("/api/staff/assessment/session")
def assessment_session_save(
    payload: Annotated[ActionPayload[SessionBody], Depends(action(SessionBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    body = payload.body
    data: dict[str, Any] = body.model_dump()
    result = save_session(payload.session, season_id, data)
    if not result.ok:
        return result.to_dict()
    info = result.data or {}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="assessment.session.create" if info.get("created") else "assessment.session.update",
        entity_type="assessment_session",
        entity_id=info.get("id"),
        meta={
            "title": body.title.strip(),
            "startsAt": body.startsAt,
            "building": body.building.strip(),
            "room": body.room.strip(),
            "faculties": body.faculties,
            "reserve": body.reserve,
            "capacity": body.capacity,
        },
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {
        "ok": True,
        "id": info.get("id"),
        "message": "Сбор создан. Теперь пригласите кандидатов." if info.get("created") else "Сохранено.",
    }


@router.post("/api/staff/assessment/session-delete")
def assessment_session_delete(
    payload: Annotated[ActionPayload[IdBody], Depends(action(IdBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    result = delete_session(payload.session, require_current_season_id(payload.session), payload.body.id)
    if not result.ok:
        return result.to_dict()
    info = result.data or {}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="assessment.session.delete",
        entity_type="assessment_session",
        entity_id=payload.body.id,
        meta={"title": info.get("title"), "invites": info.get("invites"), "groups": info.get("groups")},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    invites = int(info.get("invites") or 0)
    return {
        "ok": True,
        "message": (
            f"Сбор удалён. Приглашённые ({invites}) снова без приглашения — их можно пригласить на другой сбор."
            if invites
            else "Сбор удалён."
        ),
    }


@router.get("/api/staff/assessment/session/{session_id}")
def assessment_session_page(
    session_id: str,
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    manage = can(actor, "applications.assign")
    if not manage and not can(actor, "applications.view_all"):
        raise ForbiddenError("Страница сбора — для распределяющих. Ваши подгруппы — в «Центре оценки».")
    season_id = require_current_season_id(session)
    data = load_session_staff_page(session, season_id, session_id, manage)
    if data is None:
        return JSONResponse({"statusCode": 404, "statusMessage": "Сбор не найден."}, status_code=404)
    return JSONResponse(json_ready(data))


@router.post("/api/staff/assessment/invite")
def assessment_invite(
    payload: Annotated[ActionPayload[InviteBody], Depends(action(InviteBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    body = payload.body
    result = invite_session(payload.session, season_id, body.sessionId, body.applicationIds, body.faculty)
    if not result.ok:
        return result.to_dict()
    info = result.data or {}
    invited = int(info.get("invited") or 0)
    skipped = int(info.get("skipped") or 0)
    overflow = int(info.get("overflow") or 0)
    unplaced = int(info.get("unplaced") or 0)
    if invited:
        audit(
            payload.request,
            payload.session,
            actor_id=actor.id,
            action="assessment.session.invite",
            entity_type="assessment_session",
            entity_id=body.sessionId,
            meta={"invited": invited, "faculty": body.faculty, "manual": bool(body.applicationIds)},
            trusted=get_settings().trusted_proxy_list,
        )
        payload.session.commit()
    unplaced_note = (
        f" Без приглашения из-за нехватки мест: {unplaced}. "
        "Создайте следующий слот подходящего факультета и повторите приглашение."
        if unplaced
        else ""
    )
    message = (
        f"Приглашено на день: {invited}. Время кандидаты выбирают сами."
        f"{f' Из них в следующие слоты: {overflow}.' if overflow else ''}"
        f"{f' Уже приглашены раньше: {skipped}.' if skipped else ''}"
        f"{unplaced_note}"
        if invited
        else f"Новых кандидатов для приглашения нет.{f' Уже приглашены раньше: {skipped}.' if skipped else ''}"
    )
    return {"ok": True, "invited": invited, "unplaced": unplaced, "overflow": overflow, "message": message}


@router.post("/api/staff/assessment/reserve-invite")
def assessment_reserve_invite(
    payload: Annotated[ActionPayload[Empty], Depends(action(Empty))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    result = invite_reserve_queue(payload.session, season_id)
    if not result.ok:
        return result.to_dict()
    info = result.data or {}
    invited = int(info.get("invited") or 0)
    waiting = int(info.get("waiting") or 0)
    if invited:
        audit(
            payload.request,
            payload.session,
            actor_id=actor.id,
            action="assessment.reserve.invite",
            entity_type="assessment_session",
            entity_id=info.get("sessionId"),
            meta={"invited": invited, "waiting": waiting},
            trusted=get_settings().trusted_proxy_list,
        )
        payload.session.commit()
    return {
        "ok": True,
        "message": (
            f"Предложение выбрать резервное время отправлено: {invited}. Ещё ждут рассылки: {waiting}. "
            "Места закрепятся после выбора кандидатов."
        ),
    }


@router.post("/api/staff/assessment/remind")
def assessment_remind(
    payload: Annotated[ActionPayload[SessionIdBody], Depends(action(SessionIdBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    result = remind_session(payload.session, season_id, payload.body.sessionId)
    if not result.ok:
        return result.to_dict()
    reminded = int((result.data or {}).get("reminded") or 0)
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="assessment.session.remind",
        entity_type="assessment_session",
        entity_id=payload.body.sessionId,
        meta={"reminded": reminded},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": f"Напомнили: {reminded}."}


@router.post("/api/staff/assessment/notify-change")
def assessment_notify_change(
    payload: Annotated[ActionPayload[SessionIdBody], Depends(action(SessionIdBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    result = notify_change(payload.session, season_id, payload.body.sessionId)
    if not result.ok:
        return result.to_dict()
    sent = int((result.data or {}).get("sent") or 0)
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="assessment.session.notify_change",
        entity_type="assessment_session",
        entity_id=payload.body.sessionId,
        meta={"sent": sent},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": f"Сообщили об изменении: {sent}."}


@router.post("/api/staff/assessment/move")
def assessment_move(
    payload: Annotated[ActionPayload[MoveBody], Depends(action(MoveBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    body = payload.body
    if body.to == "reserve":
        target: dict[str, str] = {"kind": "reserve"}
    elif body.to == "cant":
        target = {"kind": "cant"}
    else:
        target = {"kind": "session", "sessionId": body.to}
    result = move_candidate(
        payload.session,
        season_id,
        body.applicationId,
        target,
        notify_candidate=body.notify,
        actor_id=actor.id,
    )
    if not result.ok:
        return result.to_dict()
    info = result.data or {}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="assessment.move",
        entity_type="application",
        entity_id=body.applicationId,
        meta={
            "to": info.get("label"),
            "notified": body.notify and target["kind"] != "cant",
            "leftGroup": info.get("fromGroup"),
        },
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    parts = [f"{info.get('name')}: {info.get('label')}."]
    if info.get("fromGroup"):
        parts.append("Из прежней подгруппы убран — положите в подгруппу нового дня.")
    if info.get("over"):
        parts.append("Внимание: на этом сборе «буду» уже больше, чем мест.")
    return {"ok": True, "message": " ".join(parts)}


@router.post("/api/staff/assessment/message")
def assessment_message(
    payload: Annotated[ActionPayload[MessageBody], Depends(action(MessageBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    body = payload.body
    result = message_session(payload.session, season_id, body.sessionId, body.text)
    if not result.ok:
        return result.to_dict()
    info = result.data or {}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="assessment.session.message",
        entity_type="assessment_session",
        entity_id=body.sessionId,
        meta={"sent": info.get("sent"), "text": body.text.strip()},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {
        "ok": True,
        "message": f"Отправили {info.get('sent')} кандидатам сбора «{info.get('title')}».",
    }


@router.get("/api/cabinet/assessment")
def cabinet_assessment(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    return JSONResponse(json_ready(load_candidate_assessment(session, user.id, utcnow())))


@router.post("/api/cabinet/assessment/answer")
def cabinet_assessment_answer(
    payload: Annotated[ActionPayload[AnswerBody], Depends(action(AnswerBody))],
    user: Annotated[CurrentUser, Depends(require_profile)],
) -> dict[str, object]:
    body = payload.body
    if body.answer == "GOING" and body.sessionId:
        result = choose_slot(payload.session, user.id, body.sessionId, utcnow())
    else:
        result = answer_invite(payload.session, user.id, body.answer, utcnow())
    return result.to_dict()
