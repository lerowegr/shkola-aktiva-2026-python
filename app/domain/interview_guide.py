# ruff: noqa: E501
"""Сценарий собеседования, заметки мастеров и отложенные резервные приглашения."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, exists, func, select
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.users.actor import display_name
from app.models import (
    Applications,
    AssessmentGroups,
    AssessmentInvites,
    AssessmentMembers,
    AssessmentSessions,
    AuditLogs,
    InterviewBookings,
    InterviewNotes,
    InterviewQuestions,
    Notifications,
    Reviews,
    Seasons,
    Settings,
    UserRoles,
    Users,
    Userstatus,
)

NOTE_MAX = 2000


def _val(item: Any) -> Any:
    return item.value if hasattr(item, "value") else item


class GuideError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def load_guide_questions(session: Session, season_id: str) -> list[dict[str, Any]]:
    rows = (
        session.execute(
            select(InterviewQuestions)
            .where(InterviewQuestions.seasonId == season_id)
            .order_by(InterviewQuestions.order)
        )
        .scalars()
        .all()
    )
    return [{"id": q.id, "block": q.block, "text": q.text, "intro": q.intro, "order": q.order} for q in rows]


def save_guide_question(session: Session, season_id: str, data: dict[str, Any]) -> str:
    block = str(data.get("block") or "").strip()
    text = str(data.get("text") or "").strip()
    if not block or not text:
        raise GuideError("Заполните блок и текст вопроса.")
    question_id = data.get("id")
    if question_id:
        row = session.get(InterviewQuestions, question_id)
        if row is None or row.seasonId != season_id:
            raise GuideError("Вопрос не найден.")
        row.block, row.text, row.intro = block, text, bool(data.get("intro"))
    else:
        last = (
            session.execute(
                select(func.max(InterviewQuestions.order)).where(InterviewQuestions.seasonId == season_id)
            ).scalar()
            or 0
        )
        row = InterviewQuestions(
            id=new_cuid(),
            seasonId=season_id,
            order=int(last) + 1,
            block=block,
            text=text,
            intro=bool(data.get("intro")),
        )
        session.add(row)
    session.commit()
    return row.id


def move_guide_question(session: Session, season_id: str, question_id: str, direction: str) -> None:
    rows = list(
        session.execute(
            select(InterviewQuestions)
            .where(InterviewQuestions.seasonId == season_id)
            .order_by(InterviewQuestions.order)
        )
        .scalars()
        .all()
    )
    index = next((i for i, row in enumerate(rows) if row.id == question_id), -1)
    other = index + (-1 if direction == "up" else 1)
    if index < 0 or other < 0 or other >= len(rows):
        return
    rows[index].order, rows[other].order = rows[other].order, rows[index].order
    session.commit()


def delete_guide_question(session: Session, season_id: str, question_id: str) -> None:
    row = session.get(InterviewQuestions, question_id)
    if row is None or row.seasonId != season_id:
        raise GuideError("Вопрос не найден.")
    session.execute(delete(InterviewQuestions).where(InterviewQuestions.id == question_id))
    session.commit()


def load_guide_notes(session: Session, application_id: str, viewer_id: str) -> dict[str, Any]:
    review_rows = session.execute(
        select(Reviews, Users)
        .join(Users, Users.id == Reviews.reviewerId)
        .where(Reviews.applicationId == application_id, Reviews.stageKind == "INTERVIEW", Reviews.releasedAt.is_(None))
    ).all()
    note_rows = session.execute(
        select(InterviewNotes, Users)
        .join(Users, Users.id == InterviewNotes.authorId)
        .where(InterviewNotes.applicationId == application_id)
    ).all()
    columns = [
        {"id": user.id, "name": display_name(user), "isMine": user.id == viewer_id, "assigned": True}
        for _review, user in review_rows
    ]
    known = {col["id"] for col in columns}
    for _note, user in note_rows:
        if user.id not in known:
            columns.append(
                {"id": user.id, "name": display_name(user), "isMine": user.id == viewer_id, "assigned": False}
            )
            known.add(user.id)
    columns.sort(key=lambda col: (not col["assigned"], str(col["name"]).casefold()))
    return {
        "columns": columns,
        "notes": [
            {"questionId": note.questionId, "authorId": note.authorId, "note": note.note, "updatedAt": note.updatedAt}
            for note, _user in note_rows
        ],
    }


def load_guide(session: Session, season_id: str, application_id: str, viewer_id: str) -> dict[str, Any]:
    questions = (
        session.execute(
            select(InterviewQuestions)
            .where(InterviewQuestions.seasonId == season_id)
            .order_by(InterviewQuestions.order)
        )
        .scalars()
        .all()
    )
    blocks: list[dict[str, Any]] = []
    for question in questions:
        item = {"id": question.id, "text": question.text, "intro": question.intro}
        if blocks and blocks[-1]["block"] == question.block:
            blocks[-1]["items"].append(item)
        else:
            blocks.append({"block": question.block, "items": [item]})
    return {"blocks": blocks, **load_guide_notes(session, application_id, viewer_id)}


def save_guide_note(
    session: Session, application_id: str, question_id: str, author_id: str, note: str
) -> dict[str, Any]:
    question = session.get(InterviewQuestions, question_id)
    if question is None:
        return {"ok": False, "message": "Вопрос не найден — обновите страницу."}
    application = session.get(Applications, application_id)
    if application is None or application.seasonId != question.seasonId:
        return {"ok": False, "message": "Анкета не найдена — обновите страницу."}
    text_value = note[:NOTE_MAX]
    row = session.execute(
        select(InterviewNotes).where(
            InterviewNotes.applicationId == application_id,
            InterviewNotes.questionId == question_id,
            InterviewNotes.authorId == author_id,
        )
    ).scalar_one_or_none()
    if text_value.strip() == "":
        if row is not None:
            session.delete(row)
    elif row is None:
        session.add(
            InterviewNotes(
                id=new_cuid(),
                applicationId=application_id,
                questionId=question_id,
                authorId=author_id,
                note=text_value,
                updatedAt=utcnow(),
            )
        )
    else:
        row.note = text_value
        row.updatedAt = utcnow()
    now = utcnow()
    recent = session.execute(
        select(AuditLogs.id)
        .where(
            AuditLogs.actorId == author_id,
            AuditLogs.action == "interview.note",
            AuditLogs.entityId == question_id,
            AuditLogs.createdAt > now - timedelta(minutes=5),
        )
        .limit(1)
    ).scalar_one_or_none()
    if recent is None:
        write_audit(
            session,
            actor_id=author_id,
            action="interview.note",
            entity_type="interview_question",
            entity_id=question_id,
            meta={"block": question.block, "applicationId": application_id},
        )
    session.commit()
    return {"ok": True}


# --- Резервные приглашения ----------------------------------------------------


def _job_id(season_id: str) -> str:
    return f"interview-reserve-invites:{season_id}"


def _reserve_eligible(session: Session, season_id: str) -> list[dict[str, Any]]:
    """Прошедшие ЦО из резервных подгрупп без записи, роли и приглашения."""
    reserve_members = (
        select(AssessmentMembers.applicationId)
        .join(AssessmentGroups, AssessmentGroups.id == AssessmentMembers.groupId)
        .join(AssessmentSessions, AssessmentSessions.id == AssessmentGroups.sessionId)
        .where(AssessmentGroups.seasonId == season_id, AssessmentSessions.reserve.is_(True))
    )
    rows = session.execute(
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .join(AssessmentInvites, AssessmentInvites.applicationId == Applications.id)
        .where(
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
            Applications.id.in_(reserve_members),
            AssessmentInvites.attended.is_(True),
            Users.status == Userstatus.ACTIVE,
            Users.isOwner.is_(False),
            ~exists().where(
                InterviewBookings.applicationId == Applications.id, InterviewBookings.cancelledAt.is_(None)
            ),
            ~exists().where(UserRoles.userId == Users.id),
            ~exists().where(Notifications.userId == Users.id, Notifications.key == f"interview-invite:{season_id}"),
        )
    ).all()
    result = [
        {
            "applicationId": app.id,
            "userId": user.id,
            "name": " ".join(p for p in (app.lastName, app.firstName, app.middleName) if p) or "Без имени",
            "faculty": user.faculty,
        }
        for app, user in rows
    ]
    result.sort(key=lambda item: str(item["name"]).casefold())
    return result


def preview_reserve_invitations(session: Session, season_id: str) -> dict[str, Any]:
    setting = session.get(Settings, _job_id(season_id))
    data = setting.data if setting is not None and isinstance(setting.data, dict) else None
    return {
        "people": [
            {"applicationId": p["applicationId"], "name": p["name"], "faculty": p["faculty"]}
            for p in _reserve_eligible(session, season_id)
        ],
        "scheduled": None
        if not data
        else {
            "sendAt": data.get("sendAt"),
            "status": data.get("status"),
            "count": len(data.get("applicationIds", [])),
            "sent": data.get("sent", 0),
        },
    }


def schedule_reserve_invitations(
    session: Session, season_id: str, actor_id: str, send_at: datetime, now: datetime | None = None
) -> dict[str, Any]:
    now = now or utcnow()
    if send_at.tzinfo is not None:
        send_at = send_at.astimezone(__import__("datetime").timezone.utc).replace(tzinfo=None)
    msk_hour = (send_at + timedelta(hours=3)).hour
    msk_minute = (send_at + timedelta(hours=3)).minute
    if send_at <= now or send_at - now > timedelta(days=7) or msk_hour != 8 or msk_minute != 0:
        return {"ok": False, "message": "Выберите будущую дату в 08:00 по Москве в пределах недели."}
    existing = session.get(Settings, _job_id(season_id))
    if existing is not None and isinstance(existing.data, dict) and existing.data.get("status") != "DONE":
        return {"ok": False, "message": "Рассылка резерву уже запланирована. Дождитесь её выполнения."}
    people = _reserve_eligible(session, season_id)
    if not people:
        return {"ok": False, "message": "Нет новых участников резервного ЦО без записи и приглашения."}
    data = {
        "seasonId": season_id,
        "actorId": actor_id,
        "applicationIds": [p["applicationId"] for p in people],
        "sendAt": send_at.isoformat(),
        "status": "PENDING",
    }
    if existing is None:
        session.add(Settings(id=_job_id(season_id), data=data, updatedAt=utcnow()))
    else:
        existing.data, existing.updatedAt = data, utcnow()
    write_audit(
        session,
        actor_id=actor_id,
        action="interview.reserve_invites_schedule",
        entity_type="season",
        entity_id=season_id,
        meta={"count": len(people), "sendAt": send_at.isoformat()},
    )
    session.commit()
    return {
        "ok": True,
        "count": len(people),
        "message": f"На 08:00 МСК запланировано приглашений: {len(people)}. Перед отправкой допуск и запись проверятся повторно.",
    }


def materialize_reserve_invitations(session: Session, now: datetime | None = None) -> int:
    now = now or utcnow()
    season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
    if season is None:
        return 0
    setting = session.get(Settings, _job_id(season.id))
    if setting is None or not isinstance(setting.data, dict):
        return 0
    data = dict(setting.data)
    if data.get("status") != "PENDING" or datetime.fromisoformat(str(data["sendAt"])) > now:
        return 0
    ids = set(data.get("applicationIds", []))
    people = [p for p in _reserve_eligible(session, season.id) if p["applicationId"] in ids]
    sent = notify(
        session,
        [
            NotifyInput(
                user_id=p["userId"],
                category="SELECTION",
                title="Приглашение на собеседование в Школу Актива",
                body="Привет!\n\nТы прошёл центр оценки — приглашаем на последний этап отбора, собеседование. Выбери в личном кабинете удобный корпус, день и время.",
                url="/cabinet/interview",
                key=f"interview-invite:{season.id}",
            )
            for p in people
        ],
        NotifyOptions(now=now, urgent=True, deliver_at=now),
    )
    data["sent"] = int(data.get("sent", 0)) + sent
    data["status"] = "DONE" if sent >= len(people) else "PENDING"
    setting.data, setting.updatedAt = data, utcnow()
    write_audit(
        session,
        actor_id=data.get("actorId"),
        action="interview.reserve_invites_send",
        entity_type="season",
        entity_id=season.id,
        meta={"sent": sent, "remaining": len(people) - sent},
    )
    session.commit()
    return sent
