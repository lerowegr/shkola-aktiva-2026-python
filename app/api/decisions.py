"""Решения отбора: рейтинг, публикация, резерв, комментарии и выгрузка."""

from __future__ import annotations

from io import BytesIO
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse
from openpyxl import Workbook  # type: ignore[import-untyped]
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission
from app.core.audit import audit, write_audit
from app.core.config import get_settings
from app.core.ids import new_cuid
from app.core.season import require_current_season_id
from app.core.serialization import json_ready
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.decisions.decisions import (
    FINAL_STAGE,
    promote_reserve,
    rank_final,
    rank_for_stage,
    set_decision,
)
from app.domain.notifications.notify import NotifyInput, notify
from app.domain.users.actor import CurrentUser
from app.models import Applications, FinalDecisionComments, Users

router = APIRouter()

Stage = Literal["APPLICATION", "HOMEWORK", "INTERVIEW"]
Outcome = Literal["PASSED", "RESERVE", "REJECTED"]


class Empty(BaseModel):
    pass


class SetBody(BaseModel):
    applicationId: str = Field(min_length=1)
    outcome: Outcome | None


class BulkBody(BaseModel):
    threshold: float = Field(ge=0, le=1000)


class PromoteBody(BaseModel):
    applicationId: str = Field(min_length=1)


class CommentBody(BaseModel):
    applicationId: str = Field(min_length=1)
    body: str = Field(max_length=1200)

    @field_validator("body")
    @classmethod
    def _body(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Напишите комментарий перед сохранением.")
        return value


@router.get("/api/staff/decisions")
def decisions_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
) -> JSONResponse:
    season_id = require_current_season_id(session)
    rows = rank_final(session, season_id)
    return JSONResponse(json_ready({"rows": rows, "stage": FINAL_STAGE, "finalStage": FINAL_STAGE}))


@router.get("/api/staff/decisions/stage")
def decisions_stage(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
    stage: Annotated[Stage, Query()] = "APPLICATION",
) -> JSONResponse:
    return JSONResponse(
        json_ready({"rows": rank_for_stage(session, require_current_season_id(session), stage), "stage": stage})
    )


@router.post("/api/staff/decisions/set")
def decisions_set(
    payload: Annotated[ActionPayload[SetBody], Depends(action(SetBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
) -> dict[str, object]:
    result = set_decision(payload.session, payload.body.applicationId, FINAL_STAGE, payload.body.outcome, actor.id)
    if not result["ok"]:
        return result
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="decision.set",
        entity_type="application",
        entity_id=payload.body.applicationId,
        meta={"stage": FINAL_STAGE, "outcome": payload.body.outcome},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True}


@router.post("/api/staff/decisions/bulk")
def decisions_bulk(
    payload: Annotated[ActionPayload[BulkBody], Depends(action(BulkBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
) -> dict[str, object]:
    rows = rank_final(payload.session, require_current_season_id(payload.session))
    passed = rejected = 0
    for row in rows:
        if row["published"] or row["decision"] == "RESERVE" or row["average"] is None:
            continue
        outcome = "PASSED" if row["average"] >= payload.body.threshold else "REJECTED"
        result = set_decision(payload.session, row["id"], FINAL_STAGE, outcome, actor.id)
        if result["ok"]:
            if outcome == "PASSED":
                passed += 1
            else:
                rejected += 1
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="decision.bulk",
        meta={"stage": FINAL_STAGE, "threshold": payload.body.threshold, "passed": passed, "rejected": rejected},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {
        "ok": True,
        "message": (
            f"Проходят: {passed}, не проходят: {rejected}. Это ещё черновик — опубликуйте, когда будете готовы."
        ),
    }


@router.post("/api/staff/decisions/publish")
def decisions_publish(
    payload: Annotated[ActionPayload[Empty], Depends(action(Empty))],
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
) -> dict[str, object]:
    # Публикация временно закрыта, в том числе для прямого запроса.
    return {"ok": False, "message": "Публикация итогов временно отключена. Решения остаются черновиками."}


@router.post("/api/staff/decisions/promote")
def decisions_promote(
    payload: Annotated[ActionPayload[PromoteBody], Depends(action(PromoteBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    result = promote_reserve(payload.session, payload.body.applicationId, season_id, actor.id)
    if not result["ok"]:
        return result
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="decision.reserve_promoted",
        entity_type="application",
        entity_id=payload.body.applicationId,
        meta={"stage": FINAL_STAGE, "from": "RESERVE", "to": "PASSED"},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    notify(
        payload.session,
        [
            NotifyInput(
                user_id=result["userId"],
                category="SELECTION",
                title="Вы в Школе Актива!",
                body=(
                    "Для вас освободилось место — вы прошли в Школу Актива! "
                    "Подробности о старте пришлём в ближайшие дни."
                ),
                url="/cabinet/interview",
                key=f"decision:promoted:{result['decisionId']}",
            )
        ],
    )
    return {"ok": True, "message": "Кандидат переведён из резерва и получит уведомление."}


@router.post("/api/staff/decisions/comment")
def decision_comment(
    payload: Annotated[ActionPayload[CommentBody], Depends(action(CommentBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
) -> dict[str, object]:
    season_id = require_current_season_id(payload.session)
    application = payload.session.execute(
        select(Applications.id).where(
            Applications.id == payload.body.applicationId,
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
        )
    ).scalar_one_or_none()
    if application is None:
        return {"ok": False, "message": "Анкета не найдена в текущем наборе. Обновите страницу."}
    comment = FinalDecisionComments(
        id=new_cuid(),
        applicationId=application,
        authorId=actor.id,
        body=payload.body.body,
        createdAt=utcnow(),
    )
    payload.session.add(comment)
    payload.session.flush()
    audit(
        payload.request,
        payload.session,
        actor_id=actor.id,
        action="decision.comment_add",
        entity_type="application",
        entity_id=application,
        meta={"commentId": comment.id},
        trusted=get_settings().trusted_proxy_list,
    )
    payload.session.commit()
    return {"ok": True, "message": "Комментарий добавлен."}


@router.get("/api/staff/decisions/comments")
def decision_comments(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
    applicationId: Annotated[str, Query()] = "",
) -> JSONResponse:
    season_id = require_current_season_id(session)
    rows = session.execute(
        select(FinalDecisionComments, Users)
        .outerjoin(Users, Users.id == FinalDecisionComments.authorId)
        .join(Applications, Applications.id == FinalDecisionComments.applicationId)
        .where(
            FinalDecisionComments.applicationId == applicationId,
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
        )
        .order_by(FinalDecisionComments.createdAt, FinalDecisionComments.id)
    ).all()
    return JSONResponse(
        json_ready(
            {
                "comments": [
                    {
                        "id": comment.id,
                        "body": comment.body,
                        "createdAt": comment.createdAt,
                        "author": " ".join(
                            part
                            for part in (author.firstName if author else None, author.lastName if author else None)
                            if part
                        )
                        or "Организатор",
                    }
                    for comment, author in rows
                ]
            }
        )
    )


@router.get("/api/staff/decisions/export")
def decision_export(
    response: Response,
    session: Annotated[Session, Depends(get_db)],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.decide"))],
) -> Response:
    season_id = require_current_season_id(session)
    rows = rank_final(session, season_id)
    workbook = Workbook()
    passed = workbook.active
    passed.title = "Проходят"
    passed.append(["Фамилия и имя", "Факультет", "Средний балл", "Решение"])
    reserve_sheet = workbook.create_sheet("Резерв")
    reserve_sheet.append(["Фамилия и имя", "Факультет", "Средний балл", "Решение"])
    passed_count = reserve_count = 0
    for row in rows:
        if row["decision"] == "PASSED":
            passed.append([row["name"], row["faculty"] or "", row["average"], "Пройден"])
            passed_count += 1
        elif row["decision"] == "RESERVE":
            reserve_sheet.append([row["name"], row["faculty"] or "", row["average"], "Резерв"])
            reserve_count += 1
    buffer = BytesIO()
    workbook.save(buffer)

    write_audit(
        session,
        actor_id=actor.id,
        action="decision.export",
        entity_type="season",
        entity_id=season_id,
        meta={"passed": passed_count, "reserve": reserve_count},
    )
    session.commit()
    headers = {
        "Content-Disposition": 'attachment; filename="sha-final-lists.xlsx"',
        "Cache-Control": "private, no-store",
    }
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )
