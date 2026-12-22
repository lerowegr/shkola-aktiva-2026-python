"""Принятие сохранённой анкеты организатором и приглашение на ЦО."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.applications.assignment import assign_application, assign_follow_up
from app.domain.applications.candidate import application_questions, application_sections, suggest_answers
from app.domain.applications.form import normalize_url
from app.domain.applications.submission import homework_text
from app.domain.assessment.rules import (
    can_change_answer,
    invites_faculty,
    place_changed,
    place_of,
    place_problem,
    read_place,
    slot_starts_at,
)
from app.domain.assessment.sessions import invite_session
from app.domain.stages import stage_state
from app.models import (
    Answers,
    Applications,
    AssessmentInvites,
    AssessmentSessions,
    Stages,
    Submissions,
    UserRoles,
    Users,
    Userstatus,
)

logger = logging.getLogger("sha.applications.accept")


def accept_application_by_staff(
    session: Session,
    season_id: str,
    user_id: str,
    actor_id: str,
    session_id: str,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
    now: Any = None,
) -> dict[str, Any]:
    now = now or utcnow()
    row = session.execute(
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .where(
            Applications.seasonId == season_id,
            Applications.userId == user_id,
            Applications.status == "DRAFT",
            Users.status == Userstatus.ACTIVE,
            Users.isOwner.is_(False),
            ~exists().where(UserRoles.userId == Users.id),
        )
    ).first()
    if row is None:
        return {
            "ok": False,
            "message": "Активный кандидат с черновиком текущего сезона не найден или анкета уже принята.",
        }
    application, user = row
    has_invite = session.execute(
        select(func.count()).select_from(AssessmentInvites).where(AssessmentInvites.applicationId == application.id)
    ).scalar_one()
    if has_invite:
        return {"ok": False, "message": "У кандидата уже есть приглашение на ЦО. Обновите страницу."}

    slot = session.execute(
        select(AssessmentSessions).where(
            AssessmentSessions.id == session_id,
            AssessmentSessions.seasonId == season_id,
            AssessmentSessions.reserve.is_(False),
        )
    ).scalar_one_or_none()
    if slot is None or not invites_faculty(slot, user.faculty):
        return {"ok": False, "message": "Выберите сбор факультета кандидата."}
    snapshot = read_place(slot.invited)
    place = place_of({"building": slot.building, "room": slot.room, "startsAt": slot.startsAt, "note": slot.note})
    if not slot.invitedAt or snapshot is None or place_problem(snapshot) is not None or place_changed(snapshot, place):
        return {"ok": False, "message": "Выберите опубликованный сбор с актуальными местом и временем."}
    if not can_change_answer(now, slot_starts_at(slot.startsAt, slot.invited)):
        return {"ok": False, "message": "До начала выбранного времени осталось меньше двух часов."}

    questions = application_questions(session, season_id)
    sections = application_sections(session, season_id, questions)
    homework_titles = {section["title"] for section in sections if section.get("homework")}
    answer_rows = list(session.execute(select(Answers).where(Answers.applicationId == application.id)).scalars().all())
    saved = {answer.questionId: answer.value for answer in answer_rows}
    suggested = suggest_answers(
        questions,
        {"course": user.course, "faculty": user.faculty, "phone": user.phone},
    )
    filled = {qid: value for qid, value in suggested.items() if qid not in saved}
    homework_answers: dict[str, Any] = {}
    for question in questions:
        if question["section"] not in homework_titles or question["type"] != "URL":
            continue
        raw = saved.get(question["id"])
        url = normalize_url(raw) if isinstance(raw, str) else None
        if url:
            homework_answers[question["id"]] = url
    homework = homework_text(questions, homework_titles, homework_answers)
    existing_submissions = session.execute(
        select(func.count())
        .select_from(Submissions)
        .where(
            Submissions.applicationId == application.id,
            Submissions.stageKind == "HOMEWORK",
            Submissions.replacedAt.is_(None),
        )
    ).scalar_one()
    homework_present = bool(homework or existing_submissions)

    app_last = application.lastName if application.lastName is not None else user.lastName
    app_first = application.firstName if application.firstName is not None else user.firstName
    app_middle = application.middleName if application.middleName is not None else user.middleName
    app_student = application.studentId if application.studentId is not None else user.studentId
    display = " ".join(part for part in (app_last, app_first) if part)

    try:
        session.execute(
            select(Stages).where(Stages.seasonId == season_id, Stages.kind == "APPLICATION").with_for_update(read=True)
        ).scalar_one_or_none()
        stage = session.execute(
            select(Stages).where(Stages.seasonId == season_id, Stages.kind == "APPLICATION")
        ).scalar_one_or_none()
        if stage is None or stage_state(stage, now) != "closed":
            session.commit()
            return {"ok": False, "message": "Принятие организатором доступно только после закрытия приёма анкет."}
        changed = session.execute(
            update(Applications)
            .where(
                Applications.id == application.id, Applications.seasonId == season_id, Applications.status == "DRAFT"
            )
            .values(
                status="SUBMITTED",
                submittedAt=now,
                updatedAt=now,
                lastName=app_last,
                firstName=app_first,
                middleName=app_middle,
                studentId=app_student,
            )
        )
        if not getattr(changed, "rowcount", 0):
            session.rollback()
            return {"ok": False, "message": "Анкета уже принята — обновите страницу."}
        if filled:
            session.execute(
                insert(Answers)
                .values(
                    [
                        {
                            "id": new_cuid(),
                            "applicationId": application.id,
                            "questionId": qid,
                            "value": value,
                            "updatedAt": now,
                        }
                        for qid, value in filled.items()
                    ]
                )
                .on_conflict_do_nothing(index_elements=[Answers.applicationId, Answers.questionId])
            )
        if homework and not existing_submissions:
            session.add(
                Submissions(
                    id=new_cuid(),
                    applicationId=application.id,
                    stageKind="HOMEWORK",
                    text=homework,
                    via="SITE",
                    submittedAt=now,
                )
            )
        write_audit(
            session,
            actor_id=actor_id,
            action="application.accept_by_staff",
            entity_type="application",
            entity_id=application.id,
            meta={
                "name": display,
                "homeworkPresent": homework_present,
                "sessionId": slot.id,
                "session": slot.title,
            },
            ip=ip,
            user_agent=user_agent,
        )
        session.commit()
    except Exception:
        session.rollback()
        raise

    review_assigned = False
    try:
        review_assigned = assign_application(session, application.id, "APPLICATION", actor_id) is not None
        if homework_present:
            assign_follow_up(session, application.id, "HOMEWORK")
    except Exception:
        logger.exception("Не удалось назначить мастера принятой анкете")

    invited = False
    invite_audit_recorded = True
    try:
        result = invite_session(session, season_id, slot.id, [application.id], user.faculty or None)
        invited = result.ok and int((result.data or {}).get("invited") or 0) == 1
        if invited:
            try:
                write_audit(
                    session,
                    actor_id=actor_id,
                    action="assessment.session.invite",
                    entity_type="assessment_session",
                    entity_id=slot.id,
                    meta={
                        "invited": 1,
                        "faculty": user.faculty,
                        "manual": True,
                        "applicationId": application.id,
                    },
                    ip=ip,
                    user_agent=user_agent,
                )
                session.commit()
            except Exception:
                session.rollback()
                invite_audit_recorded = False
                logger.exception("Не удалось отдельно записать аудит приглашения на ЦО")
    except Exception:
        logger.exception("Не удалось пригласить принятую анкету на ЦО")

    homework_message = "Сдача ДЗ сохранена." if homework_present else "Ссылка на ДЗ отсутствует — сдача ДЗ не создана."
    invite_message = (
        "Приглашение на ЦО создано." if invited else "Приглашение на ЦО не создано — пригласите кандидата отдельно."
    )
    review_message = "" if review_assigned else " Мастер анкеты не назначен — распределите её вручную."
    audit_message = (
        "" if invite_audit_recorded else " Отдельная запись приглашения в журнале не создана; проверьте журнал."
    )
    return {
        "ok": True,
        "applicationId": application.id,
        "homeworkPresent": homework_present,
        "invited": invited,
        "reviewAssigned": review_assigned,
        "auditRecorded": invite_audit_recorded,
        "message": f"Анкета принята. {homework_message} {invite_message}{review_message}{audit_message}",
    }
