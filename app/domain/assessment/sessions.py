"""Сборы центра оценки, приглашения, резервная очередь и напоминания.

Сбор видят кандидаты: где и когда собираются все. Подгруппы внутри — только
организаторы и эксперты. Приглашение одно на анкету; «свой день» кандидата
вычисляется: ответ «резервный день» переносит его на резервный сбор сезона.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import as_utc, msk_day_key, msk_format, utcnow
from app.domain.assessment.capacity import lock_assessment_capacity, used_assessment_places
from app.domain.assessment.rules import (
    as_naive,
    day_of,
    invites_faculty,
    place_changed,
    place_line,
    place_of,
    place_problem,
    read_place,
    slot_starts_at,
    value_of,
)
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.profile.onboarding import FACULTIES
from app.models import (
    Applications,
    AssessmentGroups,
    AssessmentInvites,
    AssessmentMembers,
    AssessmentSessions,
    Reviews,
    Seasons,
    Users,
    Userstatus,
    t_assessment_experts,
)

TITLE_MAX = 80
FIELD_MAX = 120
NOTE_MAX = 500
REMIND_EVERY = timedelta(hours=1)


@dataclass(frozen=True)
class Result:
    ok: bool
    message: str | None = None
    data: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        if not self.ok:
            return {"ok": False, "message": self.message}
        return {"ok": True, **(self.data or {})}


def _slot_starts(slot: AssessmentSessions) -> datetime:
    return as_naive(slot_starts_at(slot.startsAt, slot.invited))


def _when(date: datetime) -> str:
    return msk_format(date, "EEEE, d MMMM, HH:mm")


def _reserve_of(session: Session, season_id: str) -> AssessmentSessions | None:
    return session.execute(
        select(AssessmentSessions)
        .where(AssessmentSessions.seasonId == season_id, AssessmentSessions.reserve.is_(True))
        .order_by(AssessmentSessions.startsAt, AssessmentSessions.id)
        .limit(1)
    ).scalar_one_or_none()


def _slot_place(slot: AssessmentSessions) -> dict[str, str | None]:
    return read_place(slot.invited) or place_of(
        {
            "building": slot.building,
            "room": slot.room,
            "startsAt": slot.startsAt,
            "note": slot.note,
        }
    )


def _choose_text(place: dict[str, str | None], times: list[datetime], faculty: str | None) -> str:
    starts = place.get("startsAt") or utcnow()
    lines = [
        f"{msk_format(starts, 'EEEE, d MMMM')} — центр оценки" + (f", факультет {faculty}" if faculty else "") + ".",
    ]
    if times:
        labels = sorted({msk_format(moment, "HH:mm") for moment in times})
        lines.append(
            f"Время на выбор: {', '.join(labels)} (МСК). Места ограничены — "
            "место за вами, когда подтвердите время в кабинете."
        )
    else:
        lines.append("Открытых времён пока нет. Можно выбрать резервный день или отказаться в кабинете.")
    if place.get("note") and len({msk_format(moment, "HH:mm") for moment in times}) <= 1:
        lines.append(str(place["note"]))
    lines.append("Выберите время в кабинете. Если ни одно не подходит — «Приду в резервный день» или «Не получится».")
    return "\n".join(lines)


def _day_times(session: Session, session_id: str, now: datetime, faculty: str | None = None) -> list[datetime]:
    slot = session.get(AssessmentSessions, session_id)
    if slot is None:
        return []
    day = msk_day_key(_slot_starts(slot))
    siblings = (
        session.execute(
            select(AssessmentSessions)
            .where(AssessmentSessions.seasonId == slot.seasonId, AssessmentSessions.reserve == slot.reserve)
            .order_by(AssessmentSessions.startsAt)
        )
        .scalars()
        .all()
    )
    result = []
    for item in siblings:
        if faculty:
            if faculty not in (item.faculties or []) and not (item.reserve and not (item.faculties or [])):
                continue
        elif item.id != session_id:
            continue
        starts = _slot_starts(item)
        if msk_day_key(starts) == day and starts - now >= timedelta(hours=2):
            result.append(starts)
    return result


def _notify_invites(
    session: Session,
    invites: list[AssessmentInvites],
    place: dict[str, str | None],
    reserve: AssessmentSessions | None,
    session_id: str,
) -> int:
    if not invites:
        return 0
    now = utcnow()
    inputs: list[NotifyInput] = []
    for invite in invites:
        application = session.get(Applications, invite.applicationId)
        user = session.get(Users, application.userId) if application else None
        faculty = invite.invitedFaculty or (user.faculty if user else None)
        body = _choose_text(place, _day_times(session, session_id, now, faculty), faculty)
        if reserve is not None:
            body += "\nЕсли время не подходит, доступен резервный день."
        if application is not None:
            inputs.append(
                NotifyInput(
                    user_id=application.userId,
                    category="SELECTION",
                    title="Центр оценки — выберите время",
                    body=body,
                    url="/cabinet/assessment",
                    key=f"assessment-invite:{invite.id}",
                )
            )
    return notify(session, inputs, NotifyOptions(urgent=True))


def _current_event_applied(session: Session, application_id: str) -> bool:
    return (
        session.execute(
            select(func.count()).select_from(AssessmentInvites).where(AssessmentInvites.applicationId == application_id)
        ).scalar_one()
        > 0
    )


def save_session(session: Session, season_id: str, data: dict[str, Any]) -> Result:
    title = str(data.get("title") or "").strip()
    if not title:
        return Result(False, "Назовите сбор — например, «Понедельник: СНиМК и МЭО».")
    if len(title) > TITLE_MAX:
        return Result(False, f"Название — до {TITLE_MAX} знаков.")
    building = str(data.get("building") or "").strip()
    room = str(data.get("room") or "").strip()
    note = str(data.get("note") or "").strip()
    if len(building) > FIELD_MAX or len(room) > FIELD_MAX:
        return Result(False, f"Корпус и аудитория — до {FIELD_MAX} знаков.")
    if len(note) > NOTE_MAX:
        return Result(False, f"Заметка — до {NOTE_MAX} знаков.")
    capacity_input = data.get("capacity")
    if capacity_input is not None and (not isinstance(capacity_input, int) or not (1 <= capacity_input <= 10_000)):
        return Result(False, "Лимит приглашений — целое число от 1 до 10 000.")
    try:
        starts_at = as_naive(data.get("startsAt"))
    except Exception:
        return Result(False, "Укажите дату и время сбора.")

    raw_faculties = data.get("faculties") or []
    faculties = list(dict.fromkeys(f for f in raw_faculties if isinstance(f, str) and f in FACULTIES))
    reserve = bool(data.get("reserve")) or msk_day_key(starts_at).endswith("-10-31")
    if not reserve and not faculties:
        return Result(False, "Отметьте факультеты, которых приглашаете на этот сбор.")

    lock_assessment_capacity(session, season_id)
    session_id = data.get("id")
    if reserve:
        other = session.execute(
            select(AssessmentSessions)
            .where(
                AssessmentSessions.seasonId == season_id,
                AssessmentSessions.reserve.is_(True),
                *([AssessmentSessions.id != session_id] if session_id else []),
            )
            .limit(1)
        ).scalar_one_or_none()
        if other is not None and msk_day_key(_slot_starts(other)) != msk_day_key(starts_at):
            session.commit()
            return Result(False, f"Резервный день уже есть — «{other.title}». Добавляйте времена в тот же день.")

    if session_id:
        found = session.execute(
            select(AssessmentSessions).where(
                AssessmentSessions.id == session_id, AssessmentSessions.seasonId == season_id
            )
        ).scalar_one_or_none()
        if found is None:
            session.commit()
            return Result(False, "Сбор не найден — обновите страницу.")
        capacity = capacity_input if capacity_input is not None else found.capacity
        probe = AssessmentSessions(id=found.id, seasonId=found.seasonId, reserve=found.reserve or reserve)
        used = used_assessment_places(session, probe)
        if capacity < used:
            session.commit()
            return Result(False, f"Уже приглашено {used}. Лимит нельзя уменьшить ниже этого числа.")
        for key, value in {
            "title": title,
            "building": building or None,
            "room": room or None,
            "startsAt": starts_at,
            "note": note or None,
            "faculties": faculties,
            "reserve": reserve,
            "capacity": capacity,
            "updatedAt": utcnow(),
        }.items():
            setattr(found, key, value)
        session.commit()
        return Result(True, data={"id": found.id, "created": False})

    capacity = capacity_input if capacity_input is not None else 50
    row = AssessmentSessions(
        id=new_cuid(),
        seasonId=season_id,
        title=title,
        building=building or None,
        room=room or None,
        startsAt=starts_at,
        note=note or None,
        faculties=faculties,
        reserve=reserve,
        capacity=capacity,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    session.add(row)
    session.commit()
    return Result(True, data={"id": row.id, "created": True})


def delete_session(session: Session, season_id: str, session_id: str) -> Result:
    row = session.execute(
        select(AssessmentSessions).where(AssessmentSessions.id == session_id, AssessmentSessions.seasonId == season_id)
    ).scalar_one_or_none()
    if row is None:
        return Result(False, "Сбор не найден — обновите страницу.")
    invites = session.execute(
        select(func.count()).select_from(AssessmentInvites).where(AssessmentInvites.sessionId == session_id)
    ).scalar_one()
    groups = session.execute(select(AssessmentGroups).where(AssessmentGroups.sessionId == session_id)).scalars().all()
    for group in groups:
        members = (
            session.execute(select(AssessmentMembers.applicationId).where(AssessmentMembers.groupId == group.id))
            .scalars()
            .all()
        )
        experts = (
            session.execute(select(t_assessment_experts.c.userId).where(t_assessment_experts.c.groupId == group.id))
            .scalars()
            .all()
        )
        if members and experts:
            session.execute(
                delete(Reviews).where(
                    Reviews.applicationId.in_(members),
                    Reviews.stageKind == "ASSESSMENT",
                    Reviews.reviewerId.in_(experts),
                    ~Reviews.review_scores.any(),
                    ~Reviews.review_markers.any(),
                    (Reviews.comment.is_(None)) | (Reviews.comment == ""),
                )
            )
    session.execute(delete(AssessmentSessions).where(AssessmentSessions.id == session_id))
    session.commit()
    return Result(True, data={"title": row.title, "invites": int(invites), "groups": len(groups)})


def invite_session(
    session: Session,
    season_id: str,
    session_id: str,
    application_ids: list[str] | None = None,
    faculty: str | None = None,
    now: datetime | None = None,
) -> Result:
    now = now or utcnow()
    lock_assessment_capacity(session, season_id)
    slot = session.execute(
        select(AssessmentSessions).where(AssessmentSessions.id == session_id, AssessmentSessions.seasonId == season_id)
    ).scalar_one_or_none()
    if slot is None:
        session.commit()
        return Result(False, "Сбор не найден — обновите страницу.")
    place = place_of({"building": slot.building, "room": slot.room, "startsAt": slot.startsAt, "note": slot.note})
    if place_changed(slot.invited, place):
        session.commit()
        return Result(
            False,
            "Место или время сбора изменились после приглашения — "
            "сначала нажмите «Сообщить об изменении», потом приглашайте новых.",
        )
    problem = place_problem(place)
    if problem:
        session.commit()
        return Result(False, problem)
    if faculty and faculty not in (slot.faculties or []) and not (slot.reserve and not (slot.faculties or [])):
        session.commit()
        return Result(False, "Этот факультет не относится к выбранному дню/слоту.")

    query = (
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .where(
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
            Users.status == Userstatus.ACTIVE,
        )
        .order_by(Applications.submittedAt, Applications.createdAt, Applications.id)
    )
    if application_ids:
        query = query.where(Applications.id.in_(application_ids))
    candidates = session.execute(query).all()
    existing = set(
        session.execute(
            select(AssessmentInvites.applicationId).where(
                AssessmentInvites.applicationId.in_([app.id for app, _ in candidates] or [""])
            )
        )
        .scalars()
        .all()
    )

    wanted = [
        (app, user)
        for app, user in candidates
        if (application_ids is not None or invites_faculty(slot, user.faculty))
        and (not faculty or user.faculty == faculty)
    ]
    remaining = [(app, user) for app, user in wanted if app.id not in existing]
    skipped = len(wanted) - len(remaining)
    if not remaining:
        session.commit()
        return Result(True, data={"invited": 0, "skipped": skipped, "unplaced": 0, "overflow": 0})

    created: list[AssessmentInvites] = []
    for app, user in remaining:
        invite = AssessmentInvites(
            id=new_cuid(),
            sessionId=slot.id,
            applicationId=app.id,
            invitedAt=now,
            reserveQueued=False,
            reserveOffered=False,
            attended=False,
            invitedDay=msk_day_key(_slot_starts(slot)),
            invitedFaculty=user.faculty,
        )
        session.add(invite)
        created.append(invite)
    if slot.invited is None:
        slot.invited = place
        slot.invitedAt = now
    session.commit()
    reserve = None if slot.reserve else _reserve_of(session, season_id)
    _notify_invites(session, created, place, reserve, slot.id)
    return Result(True, data={"invited": len(created), "skipped": skipped, "unplaced": 0, "overflow": 0})


def auto_invite(session: Session, application_id: str, now: datetime | None = None) -> bool:
    """Поздняя анкета занимает ближайшее открытое время уже начавшегося дня факультета."""
    now = now or utcnow()
    season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
    if season is None:
        return False
    application = session.execute(
        select(Applications).where(
            Applications.id == application_id, Applications.status == "SUBMITTED", Applications.seasonId == season.id
        )
    ).scalar_one_or_none()
    if application is None:
        return False
    user = session.get(Users, application.userId)
    if user is None or user.status != Userstatus.ACTIVE or not user.faculty:
        return False
    lock_assessment_capacity(session, season.id)
    if _current_event_applied(session, application_id):
        session.commit()
        return False
    sessions = (
        session.execute(
            select(AssessmentSessions)
            .where(AssessmentSessions.seasonId == season.id, AssessmentSessions.reserve.is_(False))
            .order_by(AssessmentSessions.startsAt, AssessmentSessions.id)
        )
        .scalars()
        .all()
    )
    eligible = [slot for slot in sessions if invites_faculty(slot, user.faculty)]
    started_days = {msk_day_key(_slot_starts(slot)) for slot in eligible if slot.invitedAt is not None}
    chosen = next(
        (
            slot
            for slot in eligible
            if _slot_starts(slot) - now >= timedelta(hours=2) and msk_day_key(_slot_starts(slot)) in started_days
        ),
        None,
    )
    if chosen is None:
        session.commit()
        return False
    place = _slot_place(chosen)
    invite = AssessmentInvites(
        id=new_cuid(),
        sessionId=chosen.id,
        applicationId=application.id,
        invitedAt=now,
        reserveQueued=False,
        reserveOffered=False,
        attended=False,
        invitedDay=msk_day_key(_slot_starts(chosen)),
        invitedFaculty=user.faculty,
    )
    session.add(invite)
    session.commit()
    _notify_invites(session, [invite], place, _reserve_of(session, season.id), chosen.id)
    return True


def invite_reserve_queue(session: Session, season_id: str, now: datetime | None = None) -> Result:
    now = now or utcnow()
    lock_assessment_capacity(session, season_id)
    all_reserve = (
        session.execute(
            select(AssessmentSessions)
            .where(AssessmentSessions.seasonId == season_id, AssessmentSessions.reserve.is_(True))
            .order_by(AssessmentSessions.startsAt, AssessmentSessions.id)
        )
        .scalars()
        .all()
    )
    open_slots = [
        slot
        for slot in all_reserve
        if _slot_starts(slot) - now >= timedelta(hours=2) and place_problem(_slot_place(slot)) is None
    ]
    if not open_slots:
        session.commit()
        return Result(False, "Создайте открытые времена резервного дня с местом проведения. Очередь сохранена.")

    queued = session.execute(
        select(AssessmentInvites, Applications, Users)
        .join(Applications, Applications.id == AssessmentInvites.applicationId)
        .join(Users, Users.id == Applications.userId)
        .where(
            AssessmentInvites.answer == "RESERVE",
            AssessmentInvites.reserveQueued.is_(True),
            AssessmentInvites.reserveOffered.is_(False),
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
            Users.status == Userstatus.ACTIVE,
        )
        .order_by(AssessmentInvites.answeredAt, AssessmentInvites.id)
    ).all()
    offers: list[tuple[AssessmentInvites, str | None, list[AssessmentSessions]]] = []
    for invite, _application, user in queued:
        faculty = invite.invitedFaculty or user.faculty
        slots = [slot for slot in open_slots if invites_faculty(slot, faculty)]
        if slots:
            offers.append((invite, faculty, slots))

    if offers:
        session.execute(
            update(AssessmentInvites)
            .where(AssessmentInvites.id.in_([invite.id for invite, _, _ in offers]))
            .values(reserveOffered=True)
        )
        for slot in open_slots:
            if slot.invited is None:
                slot.invited = _slot_place(slot)
                slot.invitedAt = now
        session.commit()
    else:
        session.commit()

    if offers:
        key = new_cuid()
        inputs: list[NotifyInput] = []
        for invite, faculty, slots in offers:
            first = slots[0]
            place = read_place(first.invited) or _slot_place(first)
            body = _choose_text(place, [_slot_starts(slot) for slot in slots], faculty)
            inputs.append(
                NotifyInput(
                    user_id=_user_id(session, invite.applicationId),
                    category="SELECTION",
                    title="Резервный день ЦО — выберите время",
                    body=body,
                    url="/cabinet/assessment",
                    key=f"assessment-reserve-invite:{invite.id}:{key}",
                )
            )
        notify(session, inputs, NotifyOptions(urgent=True))
    return Result(
        True,
        data={
            "invited": len(offers),
            "waiting": len(queued) - len(offers),
            "sessionId": open_slots[0].id,
        },
    )


def _user_id(session: Session, application_id: str) -> str:
    return str(session.execute(select(Applications.userId).where(Applications.id == application_id)).scalar_one())


def remind_session(session: Session, season_id: str, session_id: str, now: datetime | None = None) -> Result:
    now = now or utcnow()
    slot = session.execute(
        select(AssessmentSessions).where(AssessmentSessions.id == session_id, AssessmentSessions.seasonId == season_id)
    ).scalar_one_or_none()
    if slot is None:
        return Result(False, "Сбор не найден — обновите страницу.")
    silent = session.execute(
        select(AssessmentInvites, Applications, Users)
        .join(Applications, Applications.id == AssessmentInvites.applicationId)
        .join(Users, Users.id == Applications.userId)
        .where(
            AssessmentInvites.sessionId == session_id,
            AssessmentInvites.answer.is_(None),
            (AssessmentInvites.remindedAt.is_(None)) | (AssessmentInvites.remindedAt < now - REMIND_EVERY),
        )
    ).all()
    if not silent:
        return Result(False, "Напоминать некому: все ответили или напоминание уже было в последний час.")
    session.execute(
        update(AssessmentInvites)
        .where(AssessmentInvites.id.in_([invite.id for invite, _, _ in silent]))
        .values(remindedAt=now)
    )
    session.commit()
    place = _slot_place(slot)
    inputs = []
    for invite, _application, user in silent:
        faculty = invite.invitedFaculty or user.faculty
        inputs.append(
            NotifyInput(
                user_id=_user_id(session, invite.applicationId),
                category="SELECTION",
                title="Центр оценки — выберите время",
                body=_choose_text(place, _day_times(session, session_id, now, faculty), faculty),
                url="/cabinet/assessment",
                key=f"assessment-remind:{invite.id}:{int(now.timestamp() * 1000)}",
            )
        )
    notify(session, inputs)
    return Result(True, data={"reminded": len(silent)})


def notify_change(session: Session, season_id: str, session_id: str, now: datetime | None = None) -> Result:
    now = now or utcnow()
    slot = session.execute(
        select(AssessmentSessions).where(AssessmentSessions.id == session_id, AssessmentSessions.seasonId == season_id)
    ).scalar_one_or_none()
    if slot is None:
        return Result(False, "Сбор не найден — обновите страницу.")
    place = place_of({"building": slot.building, "room": slot.room, "startsAt": slot.startsAt, "note": slot.note})
    problem = place_problem(place)
    if problem:
        return Result(False, problem)
    if not place_changed(slot.invited, place):
        return Result(False, "Место и время не менялись с приглашения — сообщать нечего.")
    slot.invited = place
    slot.invitedAt = now
    reserve = _reserve_of(session, season_id)
    reserve_id = reserve.id if reserve else None
    rows = session.execute(
        select(AssessmentInvites, Applications)
        .join(Applications, Applications.id == AssessmentInvites.applicationId)
        .where(
            AssessmentInvites.sessionId.in_(
                select(AssessmentSessions.id).where(AssessmentSessions.seasonId == season_id)
            )
        )
    ).all()
    people = [(invite, app) for invite, app in rows if day_of(_DayView(invite), reserve_id) == session_id]
    session.commit()
    body = f"{_when(as_naive(place['startsAt']))} (МСК), {place_line(place)}."
    if place.get("note"):
        body += f"\n{place['note']}"
    stamp = int(now.timestamp() * 1000)
    notify(
        session,
        [
            NotifyInput(
                user_id=app.userId,
                category="SELECTION",
                title="Центр оценки: изменилось место или время",
                body=body,
                url="/cabinet/assessment",
                key=f"assessment-change:{session_id}:{stamp}:{invite.id}",
            )
            for invite, app in people
        ],
        NotifyOptions(urgent=True),
    )
    return Result(True, data={"sent": len(people)})


class _DayView:
    """Мини-обёртка для day_of: enum ответа превращаем в строку."""

    def __init__(self, invite: AssessmentInvites) -> None:
        self.sessionId = invite.sessionId
        self.answer = value_of(invite.answer) if invite.answer is not None else None
        self.reserveQueued = invite.reserveQueued


def _unplaced_note(unplaced: int) -> str:
    if not unplaced:
        return ""
    return (
        f" Без приглашения из-за нехватки мест: {unplaced}. "
        "Создайте следующий слот подходящего факультета и повторите приглашение."
    )


def load_overview(session: Session, season_id: str) -> dict[str, Any]:
    sessions = (
        session.execute(
            select(AssessmentSessions)
            .where(AssessmentSessions.seasonId == season_id)
            .order_by(AssessmentSessions.startsAt)
        )
        .scalars()
        .all()
    )
    invite_rows = session.execute(
        select(AssessmentInvites, AssessmentSessions)
        .join(AssessmentSessions, AssessmentSessions.id == AssessmentInvites.sessionId)
        .where(AssessmentSessions.seasonId == season_id)
    ).all()
    reserve = _reserve_of(session, season_id)
    reserve_id = reserve.id if reserve else None
    rows = []
    for slot in sessions:
        own = [(inv, s) for inv, s in invite_rows if s.id == slot.id]
        moved_here = 0
        if slot.reserve and slot.id == reserve_id:
            moved_here = sum(1 for inv, _ in invite_rows if value_of(inv.answer) == "RESERVE" and not inv.reserveQueued)
        going = sum(1 for inv, _ in own if value_of(inv.answer) == "GOING" and not inv.reserveQueued) + moved_here
        counts = {
            "invited": len(own),
            "going": going,
            "reserve": sum(1 for inv, _ in own if value_of(inv.answer) == "RESERVE"),
            "cant": sum(1 for inv, _ in own if value_of(inv.answer) == "CANT"),
            "silent": sum(1 for inv, _ in own if inv.answer is None),
        }
        rows.append(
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
                "occupied": going,
                "invitedAt": slot.invitedAt,
                "stale": place_changed(
                    slot.invited,
                    place_of(
                        {
                            "building": slot.building,
                            "room": slot.room,
                            "startsAt": slot.startsAt,
                            "note": slot.note,
                        }
                    ),
                ),
                "counts": counts,
                "groups": [],
            }
        )

    queued = session.execute(
        select(AssessmentInvites, Applications, Users)
        .join(Applications, Applications.id == AssessmentInvites.applicationId)
        .join(Users, Users.id == Applications.userId)
        .where(
            AssessmentInvites.answer == "RESERVE",
            AssessmentInvites.reserveQueued.is_(True),
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
            Users.status == Userstatus.ACTIVE,
        )
        .order_by(AssessmentInvites.answeredAt, AssessmentInvites.id)
    ).all()
    reserve_queue = [
        {
            "applicationId": app.id,
            "name": " ".join(part for part in (app.lastName, app.firstName, app.middleName) if part) or "Без имени",
            "faculty": user.faculty,
            "queuedAt": invite.answeredAt,
            "offered": invite.reserveOffered,
        }
        for invite, app, user in queued
    ]
    free = session.execute(
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .where(Applications.seasonId == season_id, Applications.status == "SUBMITTED")
    ).all()
    invited_ids = set(session.execute(select(AssessmentInvites.applicationId)).scalars().all())
    not_invited = [(app, user) for app, user in free if app.id not in invited_ids]
    return {
        "sessions": rows,
        "reserveQueue": reserve_queue,
        "notInvited": len(not_invited),
        "noFaculty": sum(1 for _app, user in not_invited if not user.faculty),
        "hasReserve": reserve_id is not None,
    }


MESSAGE_MAX = 1000


def _attendees_of(
    session: Session, season_id: str, slot: AssessmentSessions
) -> list[tuple[AssessmentInvites, Applications]]:
    """Кто сейчас идёт на этот сбор: приглашённые на него и, для резервного, ответившие «резерв»."""
    reserve = _reserve_of(session, season_id)
    reserve_id = reserve.id if reserve is not None else None
    query = (
        select(AssessmentInvites, Applications)
        .join(Applications, Applications.id == AssessmentInvites.applicationId)
        .where(Applications.seasonId == season_id)
    )
    if not slot.reserve:
        query = query.where(AssessmentInvites.sessionId == slot.id)
    rows = session.execute(query).all()
    return [(inv, app) for inv, app in rows if day_of(_DayView(inv), reserve_id) == slot.id]


def move_candidate(
    session: Session,
    season_id: str,
    application_id: str,
    target: dict[str, Any],
    *,
    notify_candidate: bool = True,
    actor_id: str | None = None,
    now: datetime | None = None,
) -> Result:
    now = now or utcnow()
    row = session.execute(
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .where(
            Applications.id == application_id,
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
        )
    ).first()
    if row is None:
        return Result(False, "Кандидат не найден или анкета не отправлена — обновите страницу.")
    application, user = row
    invite = session.execute(
        select(AssessmentInvites).where(AssessmentInvites.applicationId == application_id)
    ).scalar_one_or_none()
    kind = str(target.get("kind") or "")
    slot: AssessmentSessions | None = None
    if kind == "session":
        target_id = target.get("sessionId") or target.get("session_id")
        slot = session.execute(
            select(AssessmentSessions).where(
                AssessmentSessions.id == target_id, AssessmentSessions.seasonId == season_id
            )
        ).scalar_one_or_none()
        if slot is None:
            return Result(False, "Сбор не найден — обновите страницу.")
    elif invite is None:
        return Result(False, "Кандидат ещё не приглашён — сначала перенесите его на какой-нибудь сбор.")

    lock_assessment_capacity(session, season_id)
    if kind == "session" and slot is not None:
        values: dict[str, Any] = {
            "sessionId": slot.id,
            "answer": "GOING",
            "reserveQueued": False,
            "reserveOffered": False,
            "invitedDay": msk_day_key(slot_starts_at(slot.startsAt, slot.invited)),
            "invitedFaculty": user.faculty,
            "answeredAt": now,
            "attended": False,
        }
    elif kind == "reserve":
        values = {
            "answer": "RESERVE",
            "reserveQueued": True,
            "reserveOffered": False,
            "answeredAt": now,
            "attended": False,
        }
    else:
        values = {
            "answer": "CANT",
            "reserveQueued": False,
            "reserveOffered": False,
            "answeredAt": now,
            "attended": False,
        }
    if invite is not None:
        session.execute(update(AssessmentInvites).where(AssessmentInvites.id == invite.id).values(**values))
    else:
        session.add(
            AssessmentInvites(
                id=new_cuid(),
                applicationId=application_id,
                invitedAt=now,
                **values,
            )
        )
    session.flush()
    over = False
    if slot is not None:
        going = session.execute(
            select(func.count())
            .select_from(AssessmentInvites)
            .where(
                AssessmentInvites.sessionId == slot.id,
                AssessmentInvites.answer == "GOING",
                AssessmentInvites.reserveQueued.is_(False),
            )
        ).scalar_one()
        over = int(going) > slot.capacity
    session.commit()

    group_session = session.execute(
        select(AssessmentGroups.sessionId)
        .join(AssessmentMembers, AssessmentMembers.groupId == AssessmentGroups.id)
        .where(AssessmentMembers.applicationId == application_id)
    ).scalar_one_or_none()
    from_group = bool(group_session and (kind != "session" or group_session != (slot.id if slot else None)))
    if from_group:
        session.execute(delete(AssessmentMembers).where(AssessmentMembers.applicationId == application_id))
        blank_ids = list(
            session.execute(
                select(Reviews.id).where(
                    Reviews.applicationId == application_id,
                    Reviews.stageKind == "ASSESSMENT",
                    ~Reviews.review_scores.any(),
                    ~Reviews.review_markers.any(),
                    (Reviews.comment.is_(None)) | (Reviews.comment == ""),
                )
            )
            .scalars()
            .all()
        )
        if blank_ids:
            session.execute(delete(Reviews).where(Reviews.id.in_(blank_ids)))
        session.commit()

    if slot is not None:
        label = f"{slot.title} ({_when(slot.startsAt)})"
    elif kind == "reserve":
        label = "очередь на резервный день"
    else:
        label = "не придёт"

    if notify_candidate and kind != "cant":
        place = _slot_place(slot) if slot is not None else None
        if slot is not None and place is not None:
            place_start = place.get("startsAt")
            starts = as_naive(place_start) if place_start else slot.startsAt
            line = f"Ждём вас: {_when(starts)} (МСК)"
            if place.get("building") or place.get("room"):
                line += f", {place_line(place)}"
            line += "."
            if place.get("note"):
                line += f"\n{place['note']}"
            title = "Центр оценки: ваше время изменено"
            body = line
        else:
            title = "Центр оценки: вы в очереди на резервный день"
            body = (
                "Организаторы перенесли вас в очередь на резервный день. "
                "Дату, время и место пришлём отдельным уведомлением."
            )
        stamp = int(as_utc(now).timestamp() * 1000)
        notify(
            session,
            [
                NotifyInput(
                    user_id=application.userId,
                    category="SELECTION",
                    title=title,
                    body=body,
                    url="/cabinet/assessment",
                    key=f"assessment-move:{application_id}:{stamp}",
                )
            ],
            NotifyOptions(urgent=True),
        )

    name = " ".join(part for part in (application.lastName, application.firstName, application.middleName) if part)
    return Result(
        True,
        data={"name": name or "Без имени", "label": label, "over": over, "fromGroup": from_group},
    )


def message_session(
    session: Session, season_id: str, session_id: str, text: str, *, now: datetime | None = None
) -> Result:
    body = text.strip()
    if not body:
        return Result(False, "Напишите текст сообщения.")
    if len(body) > MESSAGE_MAX:
        return Result(False, f"Сообщение — до {MESSAGE_MAX} знаков.")
    slot = session.execute(
        select(AssessmentSessions).where(AssessmentSessions.id == session_id, AssessmentSessions.seasonId == season_id)
    ).scalar_one_or_none()
    if slot is None:
        return Result(False, "Сбор не найден — обновите страницу.")
    people = _attendees_of(session, season_id, slot)
    if not people:
        return Result(False, "Писать некому: на этот сбор никто не идёт.")
    now = now or utcnow()
    stamp = int(as_utc(now).timestamp() * 1000)
    notify(
        session,
        [
            NotifyInput(
                user_id=application.userId,
                category="SELECTION",
                title="Центр оценки: сообщение от организаторов",
                body=body,
                url="/cabinet/assessment",
                key=f"assessment-message:{slot.id}:{stamp}:{invite.id}",
            )
            for invite, application in people
        ],
        NotifyOptions(urgent=True),
    )
    return Result(True, data={"sent": len(people), "title": slot.title})
