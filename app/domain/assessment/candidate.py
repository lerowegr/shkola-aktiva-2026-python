"""Центр оценки глазами кандидата: приглашение, ответ и выбор времени.

Кандидат видит только свой сбор, свои варианты времени и факт занятости мест.
Подгруппы, эксперты, баллы и заметки ему не выдаются.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.serialization import js_iso
from app.core.time import msk_day_key, utcnow
from app.domain.assessment.capacity import lock_assessment_capacity, used_assessment_places
from app.domain.assessment.rules import (
    ASSESSMENT_CHANGE,
    as_naive,
    can_change_answer,
    place_of,
    place_problem,
    read_place,
    slot_starts_at,
    value_of,
)
from app.domain.stages import stage_state
from app.models import (
    Applications,
    AssessmentInvites,
    AssessmentMembers,
    AssessmentSessions,
    Reviews,
    Seasons,
    Stages,
    Users,
)


@dataclass(frozen=True)
class AnswerResult:
    ok: bool
    message: str
    moved_from: str | None = None

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {"ok": self.ok, "message": self.message}
        if self.moved_from is not None:
            payload["movedFrom"] = self.moved_from
        return payload


NO_INVITE = "Приглашения на центр оценки пока нет — пришлём уведомление."
TOO_LATE = (
    "До начала записанного времени осталось меньше 2 часов. "
    "Перезапись или отказ — только через организаторов в «Сообщениях»."
)


def _slot_starts(session_row: AssessmentSessions) -> datetime:
    return as_naive(slot_starts_at(session_row.startsAt, session_row.invited))


def _as_day(session_row: AssessmentSessions) -> dict[str, Any]:
    place = read_place(session_row.invited) or place_of(
        {
            "building": session_row.building,
            "room": session_row.room,
            "startsAt": session_row.startsAt,
            "note": session_row.note,
        }
    )
    return {**place, "title": session_row.title, "reserve": session_row.reserve}


def _context(session: Session, user_id: str) -> dict[str, Any] | None:
    season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
    if season is None:
        return None
    application = session.execute(
        select(Applications).where(
            Applications.userId == user_id,
            Applications.seasonId == season.id,
            Applications.status == "SUBMITTED",
        )
    ).scalar_one_or_none()
    if application is None:
        return None
    user = session.get(Users, user_id)
    stage = session.execute(
        select(Stages).where(Stages.seasonId == season.id, Stages.kind == "ASSESSMENT").limit(1)
    ).scalar_one_or_none()
    invite = session.execute(
        select(AssessmentInvites).where(AssessmentInvites.applicationId == application.id)
    ).scalar_one_or_none()
    return {
        "season": season,
        "application": application,
        "user": user,
        "stage": stage,
        "invite": invite,
    }


def _sessions(session: Session, season_id: str) -> list[AssessmentSessions]:
    return list(
        session.execute(
            select(AssessmentSessions)
            .where(AssessmentSessions.seasonId == season_id)
            .order_by(AssessmentSessions.startsAt, AssessmentSessions.id)
        )
        .scalars()
        .all()
    )


def _booked(ctx: dict[str, Any], sessions: list[AssessmentSessions]) -> AssessmentSessions | None:
    invite: AssessmentInvites | None = ctx["invite"]
    if invite is None or invite.reserveQueued:
        return None
    answer = value_of(invite.answer) if invite.answer is not None else None
    invite_session = next((slot for slot in sessions if slot.id == invite.sessionId), None)
    if answer == "GOING":
        return invite_session
    if answer == "RESERVE":
        return next((slot for slot in sessions if slot.reserve), None)
    return None


def _slots_for(
    db: Session, ctx: dict[str, Any], all_sessions: list[AssessmentSessions], now: datetime
) -> list[dict[str, Any]]:
    invite: AssessmentInvites | None = ctx["invite"]
    if invite is None:
        return []
    faculty = invite.invitedFaculty or (ctx["user"].faculty if ctx["user"] else None)
    invite_session = next((slot for slot in all_sessions if slot.id == invite.sessionId), None)
    if invite_session is None:
        return []
    day = invite.invitedDay or msk_day_key(_slot_starts(invite_session))

    def eligible(slot: AssessmentSessions) -> bool:
        if slot.reserve:
            return not (slot.faculties or []) or (faculty is not None and faculty in (slot.faculties or []))
        return msk_day_key(_slot_starts(slot)) == day and (
            slot.id == invite.sessionId or (faculty is not None and faculty in (slot.faculties or []))
        )

    sessions = [slot for slot in all_sessions if eligible(slot)]
    ids = [slot.id for slot in sessions]
    taken = dict(_count_going(db, ids)) if ids else {}
    first_reserve = next((slot for slot in all_sessions if slot.reserve), None)
    legacy = session_count_legacy(db, ctx["season"].id) if first_reserve is not None else 0
    current = _booked(ctx, all_sessions)
    current_id = current.id if current else None
    result: list[dict[str, Any]] = []
    for slot in sessions:
        if place_problem(_as_day(slot)) is not None:
            continue
        own = slot.id == current_id
        count = taken.get(slot.id, 0) + (legacy if first_reserve is not None and slot.id == first_reserve.id else 0)
        result.append(
            {
                **_as_day(slot),
                "id": slot.id,
                "current": own,
                "full": count - (1 if own else 0) >= slot.capacity,
                "closed": not can_change_answer(now, _slot_starts(slot)),
            }
        )
    return result


# Вспомогательные функции вынесены отдельно, чтобы не тащить в запросы лишние поля.
def _count_going(session: Session, slot_ids: list[str]) -> list[tuple[str, int]]:
    return list(
        session.execute(
            select(AssessmentInvites.sessionId, func.count())
            .where(
                AssessmentInvites.sessionId.in_(slot_ids),
                AssessmentInvites.answer == "GOING",
                AssessmentInvites.reserveQueued.is_(False),
            )
            .group_by(AssessmentInvites.sessionId)
        ).all()
    )


def session_count_legacy(session: Session, season_id: str) -> int:
    return int(
        session.execute(
            select(func.count())
            .select_from(AssessmentInvites)
            .join(AssessmentSessions, AssessmentSessions.id == AssessmentInvites.sessionId)
            .where(
                AssessmentInvites.answer == "RESERVE",
                AssessmentInvites.reserveQueued.is_(False),
                AssessmentSessions.seasonId == season_id,
            )
        ).scalar_one()
    )


def load_candidate_assessment(session: Session, user_id: str, now: datetime | None = None) -> dict[str, Any] | None:
    now = now or utcnow()
    ctx = _context(session, user_id)
    if ctx is None or ctx["stage"] is None:
        return None
    stage: Stages = ctx["stage"]
    all_sessions = _sessions(session, ctx["season"].id)
    invite: AssessmentInvites | None = ctx["invite"]
    view: dict[str, Any] | None = None
    if invite is not None:
        current = _booked(ctx, all_sessions)
        choices = _slots_for(session, ctx, all_sessions, now)
        invite_session = next((slot for slot in all_sessions if slot.id == invite.sessionId), None)
        reserve = next((slot for slot in all_sessions if slot.reserve), None)
        user_faculty = ctx["user"].faculty if ctx["user"] else None
        session_day = _as_day(invite_session) if invite_session is not None else None
        closes_at = None
        if current is not None:
            closes_at = js_iso(_slot_starts(current) - ASSESSMENT_CHANGE)
        view = {
            "answer": value_of(invite.answer) if invite.answer is not None else None,
            "reserveQueued": invite.reserveQueued,
            "reserveOffered": invite.reserveOffered,
            "invitedDay": invite.invitedDay or (msk_day_key(_slot_starts(invite_session)) if invite_session else ""),
            "faculty": invite.invitedFaculty or user_faculty,
            "session": session_day,
            "reserve": _as_day(reserve) if reserve is not None else None,
            "day": _as_day(current) if current is not None else None,
            "canChange": can_change_answer(now, _slot_starts(current) if current is not None else None),
            "changeClosesAt": closes_at,
            "slots": [slot for slot in choices if not slot["reserve"]],
            "reserveSlots": [slot for slot in choices if slot["reserve"]],
        }
    description = stage.description.strip() if stage.description and stage.description.strip() else None
    return {
        "title": stage.title,
        "description": description,
        "state": stage_state(stage, now),
        "opensAt": stage.opensAt,
        "closesAt": stage.closesAt,
        "invite": view,
    }


def _detach(session: Session, application_id: str) -> None:
    """Снятие прежней подгруппы атомарно с записью; начатые оценки не удаляются."""
    session.execute(delete(AssessmentMembers).where(AssessmentMembers.applicationId == application_id))
    blank_reviews = select(Reviews.id).where(
        Reviews.applicationId == application_id,
        Reviews.stageKind == "ASSESSMENT",
        ~Reviews.review_scores.any(),
        ~Reviews.review_markers.any(),
        (Reviews.comment.is_(None)) | (Reviews.comment == ""),
    )
    for review_id in session.execute(blank_reviews).scalars().all():
        session.execute(delete(Reviews).where(Reviews.id == review_id))


def _find_target(
    ctx: dict[str, Any], all_sessions: list[AssessmentSessions], choices: list[dict[str, Any]], session_id: str
) -> dict[str, Any] | None:
    return next((slot for slot in choices if slot["id"] == session_id), None)


def choose_slot(session: Session, user_id: str, session_id: str, now: datetime | None = None) -> AnswerResult:
    now = now or utcnow()
    ctx = _context(session, user_id)
    if ctx is None or ctx["invite"] is None:
        return AnswerResult(False, NO_INVITE)
    season_id = ctx["season"].id
    lock_assessment_capacity(session, season_id)
    all_sessions = _sessions(session, season_id)
    invite: AssessmentInvites = ctx["invite"]
    if value_of(invite.answer) == "GOING" and invite.sessionId == session_id and not invite.reserveQueued:
        session.commit()
        return AnswerResult(True, "Вы уже записаны на это время.")

    current = _booked(ctx, all_sessions)
    if current is not None and not can_change_answer(now, _slot_starts(current)):
        session.commit()
        return AnswerResult(False, TOO_LATE)

    target_session = next((slot for slot in all_sessions if slot.id == session_id), None)
    choices = _slots_for(session, ctx, all_sessions, now)
    target = _find_target(ctx, all_sessions, choices, session_id)
    if target_session is None or target is None:
        session.commit()
        return AnswerResult(False, "Этот слот недоступен для дня и факультета вашего приглашения. Обновите страницу.")
    if target["closed"]:
        session.commit()
        return AnswerResult(
            False, "Запись на это время закрыта: до начала меньше 2 часов. Выберите другое время или резервный день."
        )
    if target["full"]:
        session.commit()
        return AnswerResult(False, "На это время все места заняты — выберите другое время или резервный день.")
    if used_assessment_places(session, target_session) >= target_session.capacity:
        session.commit()
        return AnswerResult(False, "Место уже заняли. Выберите другое время или резервный день.")

    if not target_session.invited:
        place = place_of(
            {
                "building": target_session.building,
                "room": target_session.room,
                "startsAt": target_session.startsAt,
                "note": target_session.note,
            }
        )
        target_session.invited = place

    application: Applications = ctx["application"]
    _detach(session, application.id)
    user_faculty = ctx["user"].faculty if ctx["user"] else None
    old_session = next((slot for slot in all_sessions if slot.id == invite.sessionId), None)
    invite_fields: dict[str, Any] = {
        "sessionId": session_id,
        "answer": "GOING",
        "reserveQueued": False,
        "answeredAt": now,
        "attended": False,
    }
    if invite.invitedDay is None and old_session is not None:
        invite_fields["invitedDay"] = msk_day_key(_slot_starts(old_session))
    if invite.invitedFaculty is None:
        invite_fields["invitedFaculty"] = user_faculty
    previous_session_id = invite.sessionId
    session.execute(update(AssessmentInvites).where(AssessmentInvites.id == invite.id).values(**invite_fields))
    session.commit()
    return AnswerResult(
        True,
        "Вы записаны на выбранное время. Перезаписаться или отказаться можно не позже чем за 2 часа до начала.",
        moved_from=previous_session_id,
    )


def answer_invite(session: Session, user_id: str, answer: str, now: datetime | None = None) -> AnswerResult:
    now = now or utcnow()
    ctx = _context(session, user_id)
    if ctx is None or ctx["invite"] is None:
        return AnswerResult(False, NO_INVITE)
    if answer == "GOING":
        all_sessions = _sessions(session, ctx["season"].id)
        current = _booked(ctx, all_sessions)
        if current is not None:
            return choose_slot(session, user_id, current.id, now)
        slots = [slot for slot in _slots_for(session, ctx, all_sessions, now) if not slot["reserve"]]
        if len(slots) != 1:
            return AnswerResult(False, "Выберите конкретное время в списке слотов.")
        return choose_slot(session, user_id, slots[0]["id"], now)

    season_id = ctx["season"].id
    lock_assessment_capacity(session, season_id)
    all_sessions = _sessions(session, season_id)
    invite: AssessmentInvites = ctx["invite"]
    answer_now = value_of(invite.answer) if invite.answer is not None else None
    if answer_now == answer:
        session.commit()
        message = (
            "Вы в очереди на резервный день. Выберите время резерва, когда оно появится."
            if answer == "RESERVE"
            else "Ваш отказ сохранён."
        )
        return AnswerResult(True, message)
    current = _booked(ctx, all_sessions)
    if current is not None and not can_change_answer(now, _slot_starts(current)):
        session.commit()
        return AnswerResult(False, TOO_LATE)
    application: Applications = ctx["application"]
    _detach(session, application.id)
    user_faculty = ctx["user"].faculty if ctx["user"] else None
    old_session = next((slot for slot in all_sessions if slot.id == invite.sessionId), None)
    values: dict[str, Any] = {
        "answer": answer,
        "reserveQueued": answer == "RESERVE",
        "reserveOffered": False,
        "answeredAt": now,
        "attended": False,
    }
    if invite.invitedDay is None and old_session is not None:
        values["invitedDay"] = msk_day_key(_slot_starts(old_session))
    if invite.invitedFaculty is None:
        values["invitedFaculty"] = user_faculty
    session.execute(update(AssessmentInvites).where(AssessmentInvites.id == invite.id).values(**values))
    session.commit()
    return AnswerResult(
        True,
        "Вы в очереди на резервный день. Выберите подходящее резервное время или ждите отдельного приглашения, "
        "если слоты ещё не созданы."
        if answer == "RESERVE"
        else "Вы отказались от записи. Место освобождено; организаторы с вами свяжутся.",
    )
