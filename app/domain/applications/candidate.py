"""Анкета глазами кандидата: вопросы, ответы, разделы и черновик.

Баллов, маркеров и комментариев здесь нет и быть не должно.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.serialization import js_iso
from app.core.time import utcnow
from app.domain.stages import stage_state
from app.models import Answers, Applications, FormQuestions, FormSections, Seasons, Stages, Users


def value_of(item: Any) -> str:
    return str(item.value) if hasattr(item, "value") else str(item)


def current_application_stage(session: Session) -> dict[str, Any] | None:
    season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
    if season is None:
        return None
    stage = session.execute(
        select(Stages).where(Stages.seasonId == season.id, Stages.kind == "APPLICATION").limit(1)
    ).scalar_one_or_none()
    if stage is None:
        return {
            "seasonId": season.id,
            "seasonTitle": season.title,
            "stage": {"state": "closed", "opensAt": None, "closesAt": None},
        }
    return {
        "seasonId": season.id,
        "seasonTitle": season.title,
        "stage": {
            "state": stage_state(stage),
            "opensAt": stage.opensAt,
            "closesAt": stage.closesAt,
        },
    }


def application_questions(session: Session, season_id: str) -> list[dict[str, Any]]:
    rows = (
        session.execute(
            select(FormQuestions)
            .where(FormQuestions.seasonId == season_id, FormQuestions.stageKind == "APPLICATION")
            .order_by(FormQuestions.order)
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": q.id,
            "section": q.section,
            "type": value_of(q.type),
            "label": q.label,
            "help": q.help,
            "required": q.required,
            "options": q.options or [],
            "maxLength": q.maxLength,
            "minLength": q.minLength,
            "format": value_of(q.format) if q.format else None,
        }
        for q in rows
    ]


def application_sections(session: Session, season_id: str, questions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = (
        session.execute(
            select(FormSections)
            .where(FormSections.seasonId == season_id, FormSections.stageKind == "APPLICATION")
            .order_by(FormSections.order)
        )
        .scalars()
        .all()
    )
    used = {question["section"] for question in questions}
    sections = [
        {"title": row.title, "description": row.description, "homework": row.homework}
        for row in rows
        if row.title in used
    ]
    for title in used:
        if not any(section["title"] == title for section in sections):
            sections.append({"title": title, "description": None, "homework": False})
    return sections


def suggest_answers(
    questions: list[dict[str, Any]],
    profile: dict[str, str | None],
) -> dict[str, Any]:
    """Ответы, которые можно взять из знакомства: курс, факультет, телефон."""
    result: dict[str, Any] = {}
    for question in questions:
        if question.get("format") == "PHONE" and profile.get("phone"):
            result[question["id"]] = profile["phone"]
            continue
        if question["type"] != "SINGLE_CHOICE":
            continue
        options = question.get("options") or []
        if "курс" in question["label"].lower() and profile.get("course"):
            digit = re.compile(rf"(^|\D){re.escape(str(profile['course']))}(\D|$)")
            option = next((item for item in options if digit.search(item)), None)
            if option:
                result[question["id"]] = option
        elif "факультет" in question["label"].lower() and profile.get("faculty"):
            wanted = str(profile["faculty"]).lower()
            option = next((item for item in options if item.strip().lower() == wanted), None)
            option = option or next((item for item in options if wanted in item.lower()), None)
            if option:
                result[question["id"]] = option
    return result


def load_candidate_application(session: Session, user_id: str) -> dict[str, Any] | None:
    current = current_application_stage(session)
    if current is None:
        return None
    season_id = current["seasonId"]
    questions = application_questions(session, season_id)
    application = session.execute(
        select(Applications).where(Applications.seasonId == season_id, Applications.userId == user_id)
    ).scalar_one_or_none()
    user = session.get(Users, user_id)

    status = value_of(application.status) if application else "DRAFT"
    answers: dict[str, Any] = {}
    if status == "DRAFT" and user is not None:
        answers.update(
            suggest_answers(
                questions,
                {
                    "course": user.course,
                    "faculty": user.faculty,
                    "phone": user.phone,
                },
            )
        )
    if application is not None:
        rows = session.execute(select(Answers).where(Answers.applicationId == application.id)).scalars().all()
        for answer in rows:
            answers[answer.questionId] = answer.value

    return {
        "seasonTitle": current["seasonTitle"],
        "stage": current["stage"],
        "questions": questions,
        "sections": application_sections(session, season_id, questions),
        "application": {
            "id": application.id if application else None,
            "status": status,
            "submittedAt": application.submittedAt if application else None,
            "profile": {
                "lastName": (application.lastName if application else None) or (user.lastName if user else None) or "",
                "firstName": (application.firstName if application else None)
                or (user.firstName if user else None)
                or "",
                "middleName": (application.middleName if application else None)
                or (user.middleName if user else None)
                or "",
                "studentId": (application.studentId if application else None)
                or (user.studentId if user else None)
                or "",
            },
            "answers": answers,
        },
        "editable": status == "DRAFT" and current["stage"]["state"] == "open",
    }


def draft_for(session: Session, user_id: str, season_id: str) -> Applications:
    """Черновик создаётся при первом сохранении; гонка двух upsert не теряет ответ."""
    statement = (
        insert(Applications)
        .values(id=new_cuid(), seasonId=season_id, userId=user_id, updatedAt=utcnow())
        .on_conflict_do_nothing(index_elements=[Applications.seasonId, Applications.userId])
    )
    session.execute(statement)
    session.flush()
    return session.execute(
        select(Applications).where(Applications.seasonId == season_id, Applications.userId == user_id)
    ).scalar_one()


def editable_draft(session: Session, user_id: str) -> dict[str, Any]:
    """Можно ли кандидату сейчас менять анкету: общая проверка для ответов, профиля и отправки."""
    current = current_application_stage(session)
    if current is None:
        return {"ok": False, "message": "Отбор ещё не начался."}
    state = current["stage"]["state"]
    if state == "upcoming":
        return {"ok": False, "message": "Приём анкет ещё не открыт."}
    if state == "closed":
        return {"ok": False, "message": "Приём анкет закрыт — изменения не сохранятся."}
    draft = draft_for(session, user_id, current["seasonId"])
    if value_of(draft.status) != "DRAFT":
        return {"ok": False, "message": "Анкета уже отправлена — менять её нельзя."}
    return {"ok": True, "applicationId": draft.id, "seasonId": current["seasonId"]}


def iso_or_none(value: Any) -> str | None:
    return js_iso(value) if value else None
