# ruff: noqa: E501
"""Сценарий собеседования, заметки мастеров и отложенные резервные приглашения."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, exists, func, select, text
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.ids import new_cuid
from app.core.serialization import js_iso
from app.core.time import as_utc, utcnow
from app.domain.interviews import BOOKING_LOCK
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.permissions import can
from app.domain.stages import stage_state
from app.domain.users.actor import display_name, load_user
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
    StageDecisions,
    Stages,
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


_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")
RESERVE_LEASE = timedelta(milliseconds=120_000)


def _parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not _ISO_RE.fullmatch(value):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC).replace(tzinfo=None)


def _valid_job(data: Any) -> dict[str, Any] | None:
    if not isinstance(data, dict):
        return None
    if not isinstance(data.get("seasonId"), str) or not isinstance(data.get("actorId"), str):
        return None
    ids = data.get("applicationIds")
    if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
        return None
    if _parse_iso(data.get("sendAt")) is None:
        return None
    if data.get("status") not in ("PENDING", "RUNNING", "DONE"):
        return None
    lease = data.get("leaseUntil")
    if lease is not None and _parse_iso(lease) is None:
        return None
    sent = data.get("sent")
    if sent is not None and (isinstance(sent, bool) or not isinstance(sent, int) or sent < 0):
        return None
    return dict(data)


def _load_job(
    session: Session, season_id: str, *, refresh: bool = False
) -> tuple[Settings | None, dict[str, Any] | None]:
    query = select(Settings).where(Settings.id == _job_id(season_id))
    if refresh:
        query = query.execution_options(populate_existing=True)
    setting = session.execute(query).scalar_one_or_none()
    if setting is None:
        return None, None
    return setting, _valid_job(setting.data)


def _reserve_eligible(
    session: Session, season_id: str, application_ids: list[str] | None = None
) -> list[dict[str, Any]]:
    """Прошедшие ЦО из резервных подгрупп без записи, роли и приглашения."""
    reserve_members = (
        select(AssessmentMembers.applicationId)
        .join(AssessmentGroups, AssessmentGroups.id == AssessmentMembers.groupId)
        .join(AssessmentSessions, AssessmentSessions.id == AssessmentGroups.sessionId)
        .where(AssessmentGroups.seasonId == season_id, AssessmentSessions.reserve.is_(True))
    )
    query = (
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
            ~exists().where(
                StageDecisions.applicationId == Applications.id,
                StageDecisions.stageKind == "INTERVIEW",
                StageDecisions.publishedAt.is_not(None),
            ),
            ~exists().where(UserRoles.userId == Users.id),
            ~exists().where(Notifications.userId == Users.id, Notifications.key == f"interview-invite:{season_id}"),
        )
        .order_by(Applications.lastName.asc(), Applications.firstName.asc())
    )
    if application_ids is not None:
        query = query.where(Applications.id.in_(application_ids))
    rows = session.execute(query).all()
    return [
        {
            "applicationId": app.id,
            "userId": user.id,
            "name": " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part) or "Без имени",
            "faculty": user.faculty,
        }
        for app, user in rows
    ]


def preview_reserve_invitations(session: Session, season_id: str) -> dict[str, Any]:
    _setting, job = _load_job(session, season_id)
    people = _reserve_eligible(session, season_id)
    return {
        "people": [{"applicationId": p["applicationId"], "name": p["name"], "faculty": p["faculty"]} for p in people],
        "scheduled": None
        if job is None
        else {
            "sendAt": job["sendAt"],
            "status": job["status"],
            "count": len(job["applicationIds"]),
            "sent": job.get("sent") or 0,
        },
    }


def schedule_reserve_invitations(
    session: Session, season_id: str, actor_id: str, send_at: datetime, now: datetime | None = None
) -> dict[str, Any]:
    now = as_utc(now or utcnow()).replace(tzinfo=None)
    send_at = as_utc(send_at).replace(tzinfo=None)
    actor = load_user(session, actor_id)
    if actor is None or actor.status != "ACTIVE" or not can(actor, "interviews.manage"):
        return {"ok": False, "message": "Нет права приглашать на собеседования."}
    local = send_at + timedelta(hours=3)
    if send_at <= now or send_at - now > timedelta(days=7) or local.hour != 8 or local.minute != 0 or local.second != 0:
        return {"ok": False, "message": "Выберите будущую дату в 08:00 по Москве в пределах недели."}

    session.execute(text(f"SELECT pg_advisory_xact_lock({BOOKING_LOCK})"))
    setting, existing = _load_job(session, season_id, refresh=True)
    if existing is not None and existing["status"] != "DONE":
        session.commit()
        return {"ok": False, "message": "Рассылка резерву уже запланирована. Дождитесь её выполнения."}
    people = _reserve_eligible(session, season_id)
    if not people:
        session.commit()
        return {"ok": False, "message": "Нет новых участников резервного ЦО без записи и приглашения."}
    data: dict[str, Any] = {
        "seasonId": season_id,
        "actorId": actor_id,
        "applicationIds": [p["applicationId"] for p in people],
        "sendAt": js_iso(send_at),
        "status": "PENDING",
    }
    if setting is None:
        session.add(Settings(id=_job_id(season_id), data=data, updatedAt=utcnow()))
    else:
        setting.data, setting.updatedAt = data, utcnow()
    write_audit(
        session,
        actor_id=actor_id,
        action="interview.reserve_invites_schedule",
        entity_type="season",
        entity_id=season_id,
        meta={"count": len(people), "sendAt": data["sendAt"], "applicationIds": data["applicationIds"]},
    )
    session.commit()
    return {
        "ok": True,
        "count": len(people),
        "message": f"На 08:00 МСК запланировано приглашений: {len(people)}. Перед отправкой допуск и запись проверятся повторно.",
    }


def materialize_reserve_invitations(session: Session, now: datetime | None = None) -> int:
    now = as_utc(now or utcnow()).replace(tzinfo=None)
    season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
    if season is None:
        return 0
    stage = session.execute(
        select(Stages).where(Stages.seasonId == season.id, Stages.kind == "INTERVIEW").limit(1)
    ).scalar_one_or_none()
    if stage is None or stage_state(stage, now) != "open":
        return 0
    _setting, initial = _load_job(session, season.id)
    if initial is None or initial["status"] == "DONE":
        return 0
    initial_send = _parse_iso(initial["sendAt"])
    if initial_send is None or initial_send > now:
        return 0

    session.execute(text(f"SELECT pg_advisory_xact_lock({BOOKING_LOCK})"))
    setting, parsed = _load_job(session, season.id, refresh=True)
    if setting is None or parsed is None:
        session.commit()
        return 0
    send_at = _parse_iso(parsed["sendAt"])
    if send_at is None or send_at > now or parsed["status"] == "DONE":
        session.commit()
        return 0
    if parsed["status"] == "RUNNING":
        lease = _parse_iso(parsed.get("leaseUntil"))
        if lease is not None and lease > now:
            session.commit()
            return 0
    job = dict(parsed)
    job["status"] = "RUNNING"
    job["leaseUntil"] = js_iso(now + RESERVE_LEASE)
    setting.data = job
    setting.updatedAt = utcnow()
    session.commit()

    job_season_id = str(job["seasonId"])
    application_ids = [str(item) for item in job["applicationIds"]]
    people = _reserve_eligible(session, job_season_id, application_ids)
    sent = notify(
        session,
        [
            NotifyInput(
                user_id=person["userId"],
                category="SELECTION",
                title="Приглашение на собеседование в Школе Актива",
                body=(
                    "Привет!\n\nТы прошёл центр оценки — приглашаем на последний этап отбора, собеседование. "
                    "Выбери в личном кабинете удобный корпус, день и время на этой неделе, с 3 по 8 ноября. "
                    "Ограничений по факультетам нет.\n\nЗапись на каждый день закрывается в 20:00 по Москве накануне. "
                    "Перезаписаться можно только 1 раз и не позднее 18:00 по Москве накануне собеседования.\n\n"
                    "Точное место встречи и подробности тебе напишут в личные сообщения за 5 минут до начала.\n\n"
                    "Ждём твою запись!"
                ),
                url="/cabinet/interview",
                key=f"interview-invite:{job_season_id}",
            )
            for person in people
        ],
        NotifyOptions(now=now, urgent=True, deliver_at=now),
    )
    remaining = _reserve_eligible(session, job_season_id, application_ids)
    final = dict(job)
    final["sent"] = int(job.get("sent") or 0) + sent
    final["status"] = "PENDING" if remaining else "DONE"
    final["leaseUntil"] = None
    setting, _ = _load_job(session, job_season_id, refresh=True)
    if setting is not None:
        setting.data = final
        setting.updatedAt = utcnow()
    write_audit(
        session,
        actor_id=str(job["actorId"]),
        action="interview.reserve_invites_send",
        entity_type="season",
        entity_id=job_season_id,
        meta={"sent": sent, "remaining": len(remaining), "scheduledAt": job["sendAt"]},
    )
    session.commit()
    return sent
