"""Анкета кандидата и распределение мастеров."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_permission, require_profile, require_user
from app.core.audit import audit
from app.core.config import get_settings
from app.core.ids import new_cuid
from app.core.serialization import js_iso, json_ready
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.applications.assignment import (
    assign_application,
    assign_follow_up,
    assign_unassigned,
    reassign_application,
)
from app.domain.applications.candidate import (
    editable_draft,
    load_candidate_application,
)
from app.domain.applications.form import is_empty_answer, normalize_answer
from app.domain.applications.notifications import notify_assigned, notify_submitted
from app.domain.applications.submission import perform_submit
from app.domain.users.actor import CurrentUser, display_name
from app.models import (
    Answers,
    Applications,
    FormQuestions,
    Reviews,
    Roles,
    UserRoles,
    Users,
    Userstatus,
)

router = APIRouter()

EVALUATED_STAGES = ("APPLICATION", "HOMEWORK", "INTERVIEW")


class Empty(BaseModel):
    pass


class AnswerBody(BaseModel):
    questionId: str = Field(min_length=1)
    value: str | list[str]


class ProfileBody(BaseModel):
    lastName: str | None = Field(None, max_length=60)
    firstName: str | None = Field(None, max_length=60)
    middleName: str | None = Field(None, max_length=60)
    studentId: str | None = Field(None, max_length=30)


class AssignAllBody(BaseModel):
    stage: Literal["APPLICATION", "HOMEWORK", "INTERVIEW"] = "APPLICATION"


class ReassignBody(BaseModel):
    applicationId: str = Field(min_length=1)
    reviewerId: str = Field(min_length=1)
    stage: Literal["APPLICATION", "HOMEWORK", "INTERVIEW"] = "APPLICATION"
    notify: bool = True

    @field_validator("applicationId", "reviewerId")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        if not value:
            raise ValueError("Поле обязательно.")
        return value


@router.get("/api/cabinet/application")
def application_get(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    data = load_candidate_application(session, user.id)
    return JSONResponse(json_ready({"data": data}))


@router.post("/api/cabinet/application/answer")
def application_answer(
    payload: Annotated[ActionPayload[AnswerBody], Depends(action(AnswerBody))],
    user: Annotated[CurrentUser, Depends(require_profile)],
) -> dict[str, object]:
    session = payload.session
    draft = editable_draft(session, user.id)
    if not draft["ok"]:
        return {"ok": False, "message": draft["message"]}

    question = session.execute(
        select(FormQuestions).where(
            FormQuestions.id == payload.body.questionId,
            FormQuestions.seasonId == draft["seasonId"],
            FormQuestions.stageKind == "APPLICATION",
        )
    ).scalar_one_or_none()
    if question is None:
        return {"ok": False, "message": "Вопрос не найден — обновите страницу."}

    qdict: dict[str, Any] = {
        "type": question.type.value if hasattr(question.type, "value") else str(question.type),
        "options": question.options or [],
        "maxLength": question.maxLength,
        "format": (question.format.value if hasattr(question.format, "value") else str(question.format))
        if question.format
        else None,
    }
    normalized = normalize_answer(qdict, payload.body.value)
    if not normalized.ok:
        return {"ok": False, "message": normalized.message}

    now = utcnow()
    if is_empty_answer(normalized.value):
        session.execute(
            delete(Answers).where(Answers.applicationId == draft["applicationId"], Answers.questionId == question.id)
        )
    else:
        session.execute(
            insert(Answers)
            .values(
                id=new_cuid(),
                applicationId=draft["applicationId"],
                questionId=question.id,
                value=normalized.value,
                updatedAt=now,
            )
            .on_conflict_do_update(
                index_elements=[Answers.applicationId, Answers.questionId],
                set_={"value": normalized.value, "updatedAt": now},
            )
        )
    session.commit()
    return {"ok": True, "savedAt": js_iso(now)}


@router.post("/api/cabinet/application/profile")
def application_profile(
    payload: Annotated[ActionPayload[ProfileBody], Depends(action(ProfileBody))],
    user: Annotated[CurrentUser, Depends(require_profile)],
) -> dict[str, object]:
    session = payload.session
    draft = editable_draft(session, user.id)
    if not draft["ok"]:
        return {"ok": False, "message": draft["message"]}

    fields = payload.body.model_dump(exclude_unset=True)
    data = {key: (value or "").strip() or None for key, value in fields.items()}
    if data:
        session.execute(
            update(Applications).where(Applications.id == draft["applicationId"]).values(**data, updatedAt=utcnow())
        )
        person: dict[str, str] = {}
        first_name = data.get("firstName")
        last_name = data.get("lastName")
        if isinstance(first_name, str) and first_name:
            person["firstName"] = first_name
        if isinstance(last_name, str) and last_name:
            person["lastName"] = last_name
        if person:
            session.execute(update(Users).where(Users.id == user.id).values(**person))
    now = utcnow()
    session.commit()
    return {"ok": True, "savedAt": js_iso(now)}


@router.post("/api/cabinet/application/submit")
def application_submit(
    payload: Annotated[ActionPayload[Empty], Depends(action(Empty))],
    user: Annotated[CurrentUser, Depends(require_profile)],
) -> dict[str, object]:
    session = payload.session
    draft = editable_draft(session, user.id)
    if not draft["ok"]:
        return {"ok": False, "message": draft["message"]}

    outcome = perform_submit(session, user.id, draft["seasonId"], draft["applicationId"])
    if not outcome.ok:
        return (
            {"ok": False, "message": outcome.message, "problems": outcome.problems}
            if outcome.problems
            else {
                "ok": False,
                "message": outcome.message,
            }
        )

    audit(
        payload.request,
        session,
        actor_id=user.id,
        action="application.submit",
        entity_type="application",
        entity_id=outcome.application_id,
        trusted=get_settings().trusted_proxy_list,
    )
    session.commit()

    review = assign_application(session, outcome.application_id, "APPLICATION", None)
    homework_review = assign_follow_up(session, outcome.application_id, "HOMEWORK") if outcome.homework else None
    notify_submitted(session, outcome.application_id, user.id)
    if review:
        notify_assigned(session, [review.id])
    if homework_review:
        notify_assigned(session, [homework_review.id], "HOMEWORK")
    try:
        from app.domain.assessment.sessions import auto_invite

        auto_invite(session, outcome.application_id)
    except Exception:
        session.rollback()
    return {"ok": True, "message": "Анкета отправлена!"}


@router.post("/api/staff/applications/assign-all")
def assign_all(
    payload: Annotated[ActionPayload[AssignAllBody], Depends(action(AssignAllBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    from app.core.season import require_current_season_id

    session = payload.session
    season_id = require_current_season_id(session)
    review_ids = assign_unassigned(session, season_id, payload.body.stage, actor.id)
    count = len(review_ids)
    if count == 0:
        return {"ok": False, "message": "Распределять некого: нераспределённых анкет нет или нет ни одного мастера."}
    audit(
        payload.request,
        session,
        actor_id=actor.id,
        action="application.assign_all",
        meta={"count": count, "stage": payload.body.stage},
        trusted=get_settings().trusted_proxy_list,
    )
    session.commit()
    notify_assigned(session, review_ids, payload.body.stage)
    return {"ok": True, "message": f"Распределено анкет: {count}."}


@router.post("/api/staff/applications/reassign")
def reassign(
    payload: Annotated[ActionPayload[ReassignBody], Depends(action(ReassignBody))],
    actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> dict[str, object]:
    session = payload.session
    body = payload.body
    reviewer = session.execute(
        select(Users).where(
            Users.id == body.reviewerId,
            Users.status == Userstatus.ACTIVE,
            Users.id.in_(
                select(UserRoles.userId)
                .join(Roles, Roles.id == UserRoles.roleId)
                .where(Roles.permissions.contains(["applications.review"]))
            ),
        )
    ).scalar_one_or_none()
    if reviewer is None:
        return {"ok": False, "message": "Этот человек не мастер отбора — выберите другого."}

    application = session.execute(
        select(Applications).where(Applications.id == body.applicationId, Applications.status == "SUBMITTED")
    ).scalar_one_or_none()
    if application is None:
        return {"ok": False, "message": "Анкета не найдена."}

    review = reassign_application(session, application.id, body.stage, reviewer.id)
    reviewer_name = " ".join(part for part in (reviewer.firstName, reviewer.lastName) if part)
    audit(
        payload.request,
        session,
        actor_id=actor.id,
        action="application.reassign",
        entity_type="application",
        entity_id=application.id,
        meta={"stage": body.stage, "reviewerId": reviewer.id, "reviewer": reviewer_name, "notify": body.notify},
        trusted=get_settings().trusted_proxy_list,
    )
    session.commit()
    if body.notify:
        notify_assigned(session, [review.id], body.stage)
    return {"ok": True, "message": "Анкета передана.", "reviewId": review.id}


@router.get("/api/staff/reviewers")
def reviewers_get(
    session: Annotated[Session, Depends(get_db)],
    _actor: Annotated[CurrentUser, Depends(require_permission("applications.assign"))],
) -> JSONResponse:
    from app.core.season import require_current_season_id

    season_id = require_current_season_id(session)
    people = (
        session.execute(
            select(Users).where(
                Users.status == Userstatus.ACTIVE,
                Users.id.in_(
                    select(UserRoles.userId)
                    .join(Roles, Roles.id == UserRoles.roleId)
                    .where(Roles.permissions.contains(["applications.review"]))
                ),
            )
        )
        .scalars()
        .all()
    )
    counts = dict(
        session.execute(
            select(Reviews.reviewerId, func.count())
            .join(Applications, Applications.id == Reviews.applicationId)
            .where(Reviews.stageKind == "APPLICATION", Applications.seasonId == season_id)
            .group_by(Reviews.reviewerId)
        ).all()
    )
    rows = [{"id": person.id, "name": display_name(person), "load": int(counts.get(person.id, 0))} for person in people]
    rows.sort(key=lambda row: str(row["name"]).casefold())
    return JSONResponse({"reviewers": rows})
