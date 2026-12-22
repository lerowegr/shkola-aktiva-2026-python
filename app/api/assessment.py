"""Центр оценки: сборы, приглашения, резерв и ответы кандидата."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission, require_profile, require_user
from app.core.audit import audit
from app.core.config import get_settings
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.assessment.candidate import answer_invite, choose_slot, load_candidate_assessment
from app.domain.assessment.sessions import (
    MESSAGE_MAX,
    delete_session,
    invite_reserve_queue,
    invite_session,
    load_overview,
    message_session,
    move_candidate,
    notify_change,
    remind_session,
    save_session,
)
from app.domain.users.actor import CurrentUser
from app.models import (
    Applications,
    AssessmentInvites,
    AssessmentSessions,
    Users,
)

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
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> JSONResponse:
    return JSONResponse(json_ready(load_overview(session, require_current_season_id(session))))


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
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> JSONResponse:
    season_id = require_current_season_id(session)
    slot = session.execute(
        select(AssessmentSessions).where(AssessmentSessions.id == session_id, AssessmentSessions.seasonId == season_id)
    ).scalar_one_or_none()
    if slot is None:
        return JSONResponse({"statusCode": 404, "statusMessage": "Сбор не найден."}, status_code=404)
    people = session.execute(
        select(AssessmentInvites, Applications, Users)
        .join(Applications, Applications.id == AssessmentInvites.applicationId)
        .join(Users, Users.id == Applications.userId)
        .where(AssessmentInvites.sessionId == slot.id)
        .order_by(Users.lastName, Users.firstName)
    ).all()
    return JSONResponse(
        json_ready(
            {
                "id": slot.id,
                "title": slot.title,
                "building": slot.building,
                "room": slot.room,
                "startsAt": slot.startsAt,
                "note": slot.note,
                "faculties": slot.faculties or [],
                "reserve": slot.reserve,
                "capacity": slot.capacity,
                "invites": [
                    {
                        "id": invite.id,
                        "applicationId": app.id,
                        "userId": user.id,
                        "name": " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part)
                        or "Без имени",
                        "faculty": user.faculty,
                        "answer": invite.answer,
                        "reserveQueued": invite.reserveQueued,
                        "attended": invite.attended,
                        "phone": user.phone,
                    }
                    for invite, app, user in people
                ],
            }
        )
    )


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
