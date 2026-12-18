"""Редактор анкеты, критериев и маркеров; этапы сезона."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission
from app.core.audit import audit
from app.core.config import get_settings
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain.admin.forms import (
    CriterionInput,
    MarkerInput,
    QuestionInput,
    SectionInput,
    delete_criterion,
    delete_marker,
    delete_question,
    delete_section,
    item_title,
    load_editor,
    move,
    save_criterion,
    save_marker,
    save_question,
    save_section,
)
from app.domain.stages import current_season
from app.domain.users.actor import CurrentUser
from app.models import Stagemode, Stages

router = APIRouter()

StageKind = Literal["APPLICATION", "HOMEWORK", "ASSESSMENT", "INTERVIEW"]
QuestionType = Literal["SHORT_TEXT", "LONG_TEXT", "SINGLE_CHOICE", "MULTI_CHOICE", "URL"]
QuestionFormat = Literal["DIGITS", "GROUP", "PHONE", "VK", "TELEGRAM"]
ItemKind = Literal["question", "criterion", "marker", "section"]


class SectionBody(BaseModel):
    id: str | None = None
    title: str = Field(max_length=60)
    description: str | None = Field(None, max_length=1000)
    homework: bool = False


class QuestionBody(BaseModel):
    id: str | None = None
    section: str = Field(max_length=60)
    type: QuestionType
    label: str = Field(max_length=300)
    help: str | None = Field(None, max_length=5000)
    required: bool
    options: list[str] = Field(default_factory=list, max_length=20)
    maxLength: int | None = Field(None, ge=10, le=10000)
    minLength: int | None = Field(None, ge=1, le=10000)
    format: QuestionFormat | None = None

    @field_validator("options")
    @classmethod
    def _options(cls, values: list[str]) -> list[str]:
        for value in values:
            if len(value) > 100:
                raise ValueError("Вариант ответа — не длиннее 100 знаков.")
        return values


class DeleteBody(BaseModel):
    kind: ItemKind
    id: str


class MoveBody(BaseModel):
    kind: ItemKind
    id: str
    direction: Literal[-1, 1]


class CriterionBody(BaseModel):
    id: str | None = None
    stage: StageKind
    title: str = Field(max_length=100)
    badge: str | None = Field(None, max_length=40)
    description: str | None = Field(None, max_length=1000)
    indicators: str | None = Field(None, max_length=3000)
    examples: str | None = Field(None, max_length=5000)
    maxScore: int
    levels: list[dict[str, object]] = Field(default_factory=list, max_length=11)


class MarkerBody(BaseModel):
    id: str | None = None
    stage: StageKind
    title: str = Field(max_length=100)
    example: str | None = Field(None, max_length=500)


class StageUpdateBody(BaseModel):
    stageId: str
    opensAt: str | None
    closesAt: str | None
    mode: Literal["AUTO", "OPEN", "CLOSED"]
    description: str | None = Field(None, max_length=5000)

    @field_validator("opensAt", "closesAt")
    @classmethod
    def _date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError("Дата указана неверно.") from error
        if parsed.tzinfo is None:
            raise ValueError("Дата указана неверно.")
        return value


def _to_naive_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC).replace(tzinfo=None)


@router.get("/api/admin/forms")
def forms_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> JSONResponse:
    return JSONResponse(json_ready(load_editor(session, require_current_season_id(session))))


@router.post("/api/admin/forms/section")
def section_save(
    payload: Annotated[ActionPayload[SectionBody], Depends(action(SectionBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    body = payload.body
    result = save_section(
        payload.session,
        require_current_season_id(payload.session),
        SectionInput(title=body.title, description=body.description, homework=body.homework, id=body.id),
    )
    if not result.ok:
        return {"ok": False, "message": result.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="form.section",
        entity_type="section",
        entity_id=body.id,
        meta={"title": body.title, "homework": body.homework},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Раздел сохранён."}


@router.post("/api/admin/forms/question")
def question_save(
    payload: Annotated[ActionPayload[QuestionBody], Depends(action(QuestionBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    body = payload.body
    result = save_question(
        payload.session,
        require_current_season_id(payload.session),
        QuestionInput(
            id=body.id,
            section=body.section,
            type=body.type,
            label=body.label,
            help=body.help,
            required=body.required,
            options=body.options,
            maxLength=body.maxLength,
            minLength=body.minLength,
            format=body.format,
        ),
    )
    if not result.ok:
        return {"ok": False, "message": result.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="form.question",
        entity_type="question",
        entity_id=body.id,
        meta={"label": body.label, "format": body.format, "minLength": body.minLength},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Вопрос сохранён."}


@router.post("/api/admin/forms/delete")
def forms_delete(
    payload: Annotated[ActionPayload[DeleteBody], Depends(action(DeleteBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    body = payload.body
    session = payload.session
    title = item_title(session, body.kind, body.id)
    if body.kind == "section":
        result = delete_section(session, require_current_season_id(session), body.id)
    elif body.kind == "question":
        result = delete_question(session, require_current_season_id(session), body.id)
    elif body.kind == "criterion":
        result = delete_criterion(session, body.id)
    else:
        result = delete_marker(session, body.id)
    if not result.ok:
        return {"ok": False, "message": result.message}
    audit(
        payload.request,
        session,
        actor_id=actor.id,
        action=f"form.{body.kind}_delete",
        entity_type=body.kind,
        entity_id=body.id,
        meta={"title": title},
        trusted=get_settings().trusted_proxy_list,
    )
    session.commit()
    return {"ok": True}


@router.post("/api/admin/forms/move")
def forms_move(
    payload: Annotated[ActionPayload[MoveBody], Depends(action(MoveBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    body = payload.body
    result = move(payload.session, body.kind, body.id, body.direction)
    if not result.ok:
        return {"ok": False, "message": result.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="form.move",
        entity_type=body.kind,
        entity_id=body.id,
        meta={"title": item_title(payload.session, body.kind, body.id), "direction": body.direction},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True}


@router.post("/api/admin/forms/criterion")
def criterion_save(
    payload: Annotated[ActionPayload[CriterionBody], Depends(action(CriterionBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    body = payload.body
    result = save_criterion(
        payload.session,
        require_current_season_id(payload.session),
        CriterionInput(
            id=body.id,
            stage=body.stage,
            title=body.title,
            badge=body.badge,
            description=body.description,
            indicators=body.indicators,
            examples=body.examples,
            maxScore=body.maxScore,
            levels=body.levels,
        ),
    )
    if not result.ok:
        return {"ok": False, "message": result.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="form.criterion",
        entity_type="criterion",
        entity_id=body.id,
        meta={"stage": body.stage, "title": body.title, "maxScore": body.maxScore},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Критерий сохранён."}


@router.post("/api/admin/forms/marker")
def marker_save(
    payload: Annotated[ActionPayload[MarkerBody], Depends(action(MarkerBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("forms.manage"))],
) -> dict[str, object]:
    body = payload.body
    result = save_marker(
        payload.session,
        require_current_season_id(payload.session),
        MarkerInput(id=body.id, stage=body.stage, title=body.title, example=body.example),
    )
    if not result.ok:
        return {"ok": False, "message": result.message}
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="form.marker",
        entity_type="marker",
        entity_id=body.id,
        meta={"stage": body.stage, "title": body.title},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Маркер сохранён."}


@router.get("/api/staff/stages")
def stages_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("stages.manage"))],
) -> JSONResponse:
    season = current_season(session)
    if season is None:
        return JSONResponse({"season": None})
    return JSONResponse(json_ready({"season": {"title": season["title"], "stages": season["stages"]}}))


@router.post("/api/staff/stages/update")
def stage_update(
    payload: Annotated[ActionPayload[StageUpdateBody], Depends(action(StageUpdateBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("stages.manage"))],
) -> dict[str, object]:
    body = payload.body
    opens_at = _to_naive_utc(body.opensAt)
    closes_at = _to_naive_utc(body.closesAt)

    if opens_at and closes_at and closes_at <= opens_at:
        return {"ok": False, "message": "Этап должен закрываться позже, чем открывается."}

    stage = payload.session.get(Stages, body.stageId)
    if stage is None:
        return {"ok": False, "message": "Этап не найден — обновите страницу."}

    before = {
        "title": stage.title,
        "opensAt": stage.opensAt,
        "closesAt": stage.closesAt,
        "mode": stage.mode,
        "description": stage.description,
    }
    stage.opensAt = opens_at
    stage.closesAt = closes_at
    stage.mode = Stagemode(body.mode)
    if "description" in body.model_fields_set:
        stage.description = (body.description or "").strip() or None
    payload.session.flush()

    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="stage.update",
        entity_type="stage",
        entity_id=stage.id,
        meta={
            "title": before["title"],
            "before": before,
            "after": {
                "opensAt": opens_at,
                "closesAt": closes_at,
                "mode": body.mode,
                "description": stage.description,
            },
        },
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": f"«{before['title']}» сохранён."}
