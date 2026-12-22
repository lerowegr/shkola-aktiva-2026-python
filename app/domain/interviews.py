# ruff: noqa: E501
"""Собеседования: дедлайны, слоты, запись, перенос, напоминания и приглашения."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, exists, func, select, text
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.ids import new_cuid
from app.core.time import as_utc, msk_day_key, msk_format, utcnow
from app.domain.decisions.decisions import candidate_decision
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.permissions import can
from app.domain.stages import stage_state
from app.domain.users.actor import load_user
from app.models import (
    Applications,
    AssessmentInvites,
    InterviewBookings,
    InterviewSlots,
    Notifications,
    Reviews,
    Seasons,
    SlotInterviewers,
    StageDecisions,
    Stages,
    UserRoles,
    Users,
    Userstatus,
)

BOOKING_LOCK = 918274
INTERVIEW_BREAK = timedelta(minutes=5)
ASSESSMENT_REQUIRED = (
    "Запись на собеседование доступна после прохождения центра оценки. Если вы были на ЦО, "
    "обратитесь к организаторам, чтобы они проверили отметку явки."
)


def _val(item: Any) -> Any:
    return item.value if hasattr(item, "value") else item


def msk_date_of(value: datetime | str) -> str:
    return msk_day_key(value)


def change_deadline(starts_at: datetime | str) -> datetime:
    """Предыдущий календарный день, 18:00 по Москве, naive UTC."""
    day = msk_date_of(starts_at)
    base = datetime.fromisoformat(f"{day}T18:00:00+03:00")
    return (base - timedelta(days=1)).astimezone(__import__("datetime").timezone.utc).replace(tzinfo=None)


def booking_deadline(starts_at: datetime | str) -> datetime:
    """Первичная запись: на 02.11.2026 — до 02:00 того дня, иначе 20:00 накануне (МСК)."""
    day = msk_date_of(starts_at)
    base = datetime.fromisoformat(f"{day}T02:00:00+03:00" if day == "2026-11-02" else f"{day}T20:00:00+03:00")
    if day != "2026-11-02":
        base -= timedelta(days=1)
    return base.astimezone(__import__("datetime").timezone.utc).replace(tzinfo=None)


def can_book(starts_at: datetime | str, now: datetime | None = None) -> bool:
    now = now or utcnow()
    starts = as_utc(starts_at)
    return starts > as_utc(now) and as_utc(now) <= as_utc(booking_deadline(starts_at))


def can_reschedule(starts_at: datetime | str, used: int, now: datetime | None = None) -> bool:
    now = now or utcnow()
    return used < 1 and as_utc(now) <= as_utc(change_deadline(starts_at))


def interview_place(slot: Any) -> str:
    if slot.room:
        return f"{slot.location}, аудитория {slot.room}"
    return f"{slot.location} — аудиторию сообщим дополнительно"


def _normalized_name(name: str) -> str:
    return " ".join(name.lower().replace("ё", "е").split())


def valid_interval(row: dict[str, Any]) -> bool:
    date, start, end = str(row.get("date", "")), str(row.get("from", "")), str(row.get("to", ""))
    if (
        not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date)
        or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", start)
        or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", end)
    ):
        return False
    try:
        parsed = datetime.fromisoformat(date)
    except ValueError:
        return False
    return parsed.strftime("%Y-%m-%d") == date and end > start


def parse_interview_table(text_data: str, people: list[dict[str, str]]) -> dict[str, Any]:
    rows: list[dict[str, str]] = []
    errors: list[str] = []
    lines = text_data.lstrip("\ufeff").splitlines()
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        values = [part.strip() for part in line.split("\t")]
        if index == 0 and values and values[0].lower() == "дата":
            continue
        date, start, end, location, name = (values + ["", "", "", "", ""])[:5]
        matches = [person for person in people if _normalized_name(person["name"]) == _normalized_name(name)]
        row = {
            "date": date,
            "from": start,
            "to": end,
            "location": location,
            "interviewerId": matches[0]["id"] if len(matches) == 1 else "",
        }
        if len(values) != 5 or not valid_interval(row) or not location or len(location) > 300 or len(matches) != 1:
            errors.append(
                f"Строка {index + 1}: "
                + (
                    f"мастер «{name}» не найден однозначно"
                    if len(matches) != 1
                    else "проверьте дату, время, корпус и пять столбцов"
                )
                + "."
            )
        elif datetime.fromisoformat(f"{date}T{end}:00+03:00") - datetime.fromisoformat(
            f"{date}T{start}:00+03:00"
        ) < timedelta(minutes=45):
            errors.append(f"Строка {index + 1}: интервал короче 45 минут.")
        else:
            rows.append(row)
    if len(rows) > 500:
        errors.append("За один раз можно добавить не больше 500 интервалов.")
    return {"rows": rows, "errors": errors}


def cut_slots(date: str, start: str, end: str, duration: int, gap: int) -> list[tuple[datetime, datetime]]:
    if duration <= 0 or gap < 0:
        return []
    first = (
        datetime.fromisoformat(f"{date}T{start}:00+03:00")
        .astimezone(__import__("datetime").timezone.utc)
        .replace(tzinfo=None)
    )
    last = (
        datetime.fromisoformat(f"{date}T{end}:00+03:00")
        .astimezone(__import__("datetime").timezone.utc)
        .replace(tzinfo=None)
    )
    if last <= first:
        return []
    step = timedelta(minutes=duration + max(5, gap))
    length = timedelta(minutes=duration)
    result: list[tuple[datetime, datetime]] = []
    cursor = first
    while cursor + length <= last and len(result) < 40:
        result.append((cursor, cursor + length))
        cursor += step
    return result


def availability_slots(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    ordered = []
    for row in rows:
        if (
            not valid_interval(row)
            or not str(row.get("location", "")).strip()
            or len(str(row["location"])) > 300
            or not row.get("interviewerId")
        ):
            raise ValueError("Проверьте дату, время, корпус и мастера в каждой строке.")
        ordered.append(
            {
                **row,
                "location": str(row["location"]).strip(),
                "starts": datetime.fromisoformat(f"{row['date']}T{row['from']}:00+03:00")
                .astimezone(__import__("datetime").timezone.utc)
                .replace(tzinfo=None),
                "ends": datetime.fromisoformat(f"{row['date']}T{row['to']}:00+03:00")
                .astimezone(__import__("datetime").timezone.utc)
                .replace(tzinfo=None),
            }
        )
    ordered.sort(key=lambda item: (item["interviewerId"], item["starts"]))
    windows: list[dict[str, Any]] = []
    for item_row in ordered:
        prev = windows[-1] if windows else None
        if prev and prev["interviewerId"] == item_row["interviewerId"] and prev["ends"] > item_row["starts"]:
            raise ValueError(f"Пересекаются интервалы мастера ({item_row['date']}).")
        if (
            prev
            and prev["interviewerId"] == item_row["interviewerId"]
            and prev["date"] == item_row["date"]
            and prev["location"] == item_row["location"]
            and item_row["starts"] - prev["ends"] <= timedelta(minutes=10)
        ):
            prev["to"] = item_row["to"]
            prev["ends"] = item_row["ends"]
        else:
            windows.append(dict(item_row))
    result: list[dict[str, Any]] = []
    for window in windows:
        for starts, ends in cut_slots(window["date"], window["from"], window["to"], 45, 5):
            result.append(
                {
                    "startsAt": starts,
                    "endsAt": ends,
                    "location": window["location"],
                    "interviewerId": window["interviewerId"],
                    "date": window["date"],
                }
            )
    for index in range(1, len(result)):
        prev, current = result[index - 1], result[index]
        if prev["interviewerId"] == current["interviewerId"] and prev["endsAt"] + INTERVIEW_BREAK > current["startsAt"]:
            raise ValueError(f"Между встречами мастера должно быть хотя бы 5 минут ({current['date']}).")
    return result


def _lock(session: Session) -> None:
    session.execute(text(f"SELECT pg_advisory_xact_lock({BOOKING_LOCK})"))


def _stage_context(session: Session, user_id: str) -> dict[str, Any] | None:
    season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
    if season is None:
        return None
    stage = session.execute(
        select(Stages).where(Stages.seasonId == season.id, Stages.kind == "INTERVIEW").limit(1)
    ).scalar_one_or_none()
    application = session.execute(
        select(Applications).where(Applications.seasonId == season.id, Applications.userId == user_id)
    ).scalar_one_or_none()
    return {"season": season, "stage": stage, "application": application}


def sync_interview_reviews(session: Session, application_id: str, interviewer_ids: list[str]) -> None:
    existing = (
        session.execute(
            select(Reviews).where(Reviews.applicationId == application_id, Reviews.stageKind == "INTERVIEW")
        )
        .scalars()
        .all()
    )
    for review in existing:
        if review.reviewerId not in interviewer_ids and not review.comment:
            has_scores = (
                session.execute(select(func.count()).select_from(Reviews).where(Reviews.id == review.id)).scalar_one()
                > 0
            )
            if has_scores:
                session.delete(review)
    have = {review.reviewerId for review in existing}
    for reviewer_id in interviewer_ids:
        if reviewer_id not in have:
            session.add(
                Reviews(
                    id=new_cuid(),
                    applicationId=application_id,
                    stageKind="INTERVIEW",
                    reviewerId=reviewer_id,
                    updatedAt=utcnow(),
                )
            )


def load_interview(session: Session, user_id: str, now: datetime | None = None) -> dict[str, Any] | None:
    now = now or utcnow()
    ctx = _stage_context(session, user_id)
    if ctx is None or ctx["stage"] is None:
        return None
    application: Applications | None = ctx["application"]
    submitted = application is not None and _val(application.status) == "SUBMITTED"
    invite = (
        session.execute(
            select(AssessmentInvites).where(AssessmentInvites.applicationId == application.id)
        ).scalar_one_or_none()
        if application
        else None
    )
    allowed = submitted and invite is not None and invite.attended
    final = candidate_decision(session, user_id, ctx["season"].id, "INTERVIEW")
    state = stage_state(ctx["stage"], now)
    booking = None
    if application is not None:
        booking = session.execute(
            select(InterviewBookings).where(
                InterviewBookings.applicationId == application.id, InterviewBookings.cancelledAt.is_(None)
            )
        ).scalar_one_or_none()
    booking_slot = session.get(InterviewSlots, booking.slotId) if booking is not None else None
    used = application.interviewReschedulesUsed if application else 0
    slots: list[dict[str, Any]] = []
    can_choose = (
        allowed
        and state == "open"
        and application is not None
        and (
            (
                booking_slot is None
                and session.execute(
                    select(func.count())
                    .select_from(InterviewBookings)
                    .where(InterviewBookings.applicationId == application.id)
                ).scalar_one()
                == 0
            )
            or (booking_slot is not None and can_reschedule(booking_slot.startsAt, used, now))
        )
    )
    if can_choose and application is not None:
        candidates = (
            session.execute(
                select(InterviewSlots)
                .where(
                    InterviewSlots.seasonId == ctx["season"].id,
                    InterviewSlots.archivedAt.is_(None),
                    InterviewSlots.startsAt > now,
                )
                .order_by(InterviewSlots.startsAt)
            )
            .scalars()
            .all()
        )
        for slot in candidates:
            if slot.capacity != 1 or slot.id == (booking_slot.id if booking_slot else None):
                continue
            interviewers = (
                session.execute(select(SlotInterviewers).where(SlotInterviewers.slotId == slot.id)).scalars().all()
            )
            active = session.execute(
                select(func.count())
                .select_from(InterviewBookings)
                .where(InterviewBookings.slotId == slot.id, InterviewBookings.cancelledAt.is_(None))
            ).scalar_one()
            ok_time = (
                can_reschedule(slot.startsAt, 0, now) if booking_slot is not None else can_book(slot.startsAt, now)
            )
            if len(interviewers) == 1 and active < slot.capacity and ok_time:
                slots.append(
                    {
                        "id": slot.id,
                        "startsAt": slot.startsAt,
                        "endsAt": slot.endsAt,
                        "location": slot.location,
                        "room": slot.room,
                    }
                )
    return {
        "state": state,
        "allowed": allowed,
        "eligibilityMessage": None
        if allowed
        else (
            ASSESSMENT_REQUIRED
            if submitted
            else "Сначала отправьте анкету — после этого откроется запись на собеседование."
        ),
        "final": final,
        "reschedulesUsed": used,
        "bookingCancelled": booking_slot is None
        and application is not None
        and session.execute(
            select(func.count()).select_from(InterviewBookings).where(InterviewBookings.applicationId == application.id)
        ).scalar_one()
        > 0,
        "booking": None
        if booking_slot is None
        else {
            "slotId": booking_slot.id,
            "startsAt": booking_slot.startsAt,
            "endsAt": booking_slot.endsAt,
            "location": booking_slot.location,
            "room": booking_slot.room,
            "canChange": bool(allowed and state == "open" and can_reschedule(booking_slot.startsAt, used, now)),
            "changeDeadline": change_deadline(booking_slot.startsAt),
        },
        "slots": slots,
    }


def _attendance_locked(session: Session, application_id: str) -> bool:
    row = session.execute(
        text('SELECT attended FROM assessment_invites WHERE "applicationId" = :app FOR UPDATE'), {"app": application_id}
    ).first()
    return bool(row and row[0])


def book_slot(session: Session, user_id: str, slot_id: str, now: datetime | None = None) -> dict[str, Any]:
    """Первичная запись или самостоятельный перенос (если уже есть бронь)."""
    now = now or utcnow()
    ctx = _stage_context(session, user_id)
    if ctx is None or ctx["stage"] is None or ctx["application"] is None:
        return {"ok": False, "message": "Анкета не найдена."}
    application: Applications = ctx["application"]
    if _val(application.status) != "SUBMITTED":
        return {"ok": False, "message": "Сначала отправьте анкету — после этого откроется запись на собеседование."}
    if stage_state(ctx["stage"], now) != "open":
        return {"ok": False, "message": "Запись на собеседования сейчас закрыта."}

    _lock(session)
    if not _attendance_locked(session, application.id):
        session.commit()
        return {"ok": False, "message": ASSESSMENT_REQUIRED}
    slot = session.execute(
        select(InterviewSlots).where(
            InterviewSlots.id == slot_id,
            InterviewSlots.seasonId == ctx["season"].id,
            InterviewSlots.archivedAt.is_(None),
        )
    ).scalar_one_or_none()
    if slot is None:
        session.commit()
        return {"ok": False, "message": "Это время уже недоступно — выберите другое."}
    interviewers = session.execute(select(SlotInterviewers).where(SlotInterviewers.slotId == slot.id)).scalars().all()
    if len(interviewers) != 1 or slot.capacity != 1:
        session.commit()
        return {"ok": False, "message": "Это время недоступно для записи."}
    interviewer_ids = [item.userId for item in interviewers]

    current = session.execute(
        select(InterviewBookings).where(
            InterviewBookings.applicationId == application.id, InterviewBookings.cancelledAt.is_(None)
        )
    ).scalar_one_or_none()
    if current is not None:
        current_slot = session.get(InterviewSlots, current.slotId)
        if current_slot is not None and current_slot.id == slot.id:
            session.commit()
            return {"ok": True, "message": "Вы уже записаны на это время."}
        if current_slot is not None and not can_reschedule(
            current_slot.startsAt, application.interviewReschedulesUsed, now
        ):
            session.commit()
            return {
                "ok": False,
                "message": "Самостоятельно перенести запись уже нельзя: перезапись доступна один раз и не позднее 18:00 накануне.",
            }
        if not can_reschedule(slot.startsAt, 0, now):
            session.commit()
            return {"ok": False, "message": "На это время запись уже закрыта — выберите другое."}
        if application.interviewReschedulesUsed >= 1:
            session.commit()
            return {
                "ok": False,
                "message": "Вы уже использовали самостоятельную перезапись. Перенести встречу может только организатор.",
            }
    else:
        if not can_book(slot.startsAt, now):
            session.commit()
            return {"ok": False, "message": "Запись на этот слот закрыта. Выберите другое время."}
    if slot.startsAt <= now:
        session.commit()
        return {"ok": False, "message": "Это время уже прошло — выберите другое."}
    occupied = session.execute(
        select(func.count())
        .select_from(InterviewBookings)
        .where(InterviewBookings.slotId == slot.id, InterviewBookings.cancelledAt.is_(None))
    ).scalar_one()
    if occupied >= slot.capacity:
        session.commit()
        return {"ok": False, "message": "Это время уже занято — выберите другое."}

    if current is not None:
        current.cancelledAt = now
        application.interviewReschedulesUsed += 1
        message = "Вы перезаписаны на выбранное время."
    else:
        message = "Вы записаны на собеседование."
    session.add(InterviewBookings(id=new_cuid(), slotId=slot.id, applicationId=application.id, createdAt=now))
    sync_interview_reviews(session, application.id, interviewer_ids)
    session.commit()
    return {"ok": True, "message": message}


def cancel_booking(session: Session, user_id: str, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    ctx = _stage_context(session, user_id)
    if ctx is None or ctx["application"] is None:
        return {"ok": False, "message": "Анкета не найдена."}
    application: Applications = ctx["application"]
    _lock(session)
    current = session.execute(
        select(InterviewBookings).where(
            InterviewBookings.applicationId == application.id, InterviewBookings.cancelledAt.is_(None)
        )
    ).scalar_one_or_none()
    if current is None:
        session.commit()
        return {"ok": False, "message": "Активной записи нет."}
    slot = session.get(InterviewSlots, current.slotId)
    if slot is not None and not can_reschedule(slot.startsAt, application.interviewReschedulesUsed, now):
        session.commit()
        return {
            "ok": False,
            "message": "Отменить запись самостоятельно уже нельзя: до начала меньше времени, чем допускает правило, или перезапись использована. Напишите организаторам.",
        }
    current.cancelledAt = now
    session.commit()
    return {"ok": True, "message": "Запись отменена. Выберите другое время или напишите организаторам."}


def create_slots(
    session: Session,
    season_id: str,
    actor_id: str,
    *,
    starts: list[dict[str, Any]],
    location: str,
    interviewer_ids: list[str],
    capacity: int = 1,
) -> dict[str, Any]:
    if len(interviewer_ids) != 1 or capacity != 1:
        return {"ok": False, "message": "На собеседовании должны быть ровно один мастер и один кандидат."}
    if not location.strip() or len(location) > 300 or not starts or len(starts) > 40:
        return {"ok": False, "message": "Укажите корпус и корректный диапазон времени."}
    _lock(session)
    interviewer_id = interviewer_ids[0]
    interviewer = session.get(Users, interviewer_id)
    if interviewer is None or interviewer.status != Userstatus.ACTIVE:
        session.commit()
        return {"ok": False, "message": "Выберите действующего мастера отбора или ведущего собеседований."}
    ordered = sorted(starts, key=lambda item: item["startsAt"])
    for index, slot in enumerate(ordered):
        slot_start, slot_end = (
            as_utc(slot["startsAt"]).replace(tzinfo=None),
            as_utc(slot["endsAt"]).replace(tzinfo=None),
        )
        if slot_end <= slot_start or (
            index > 0 and as_utc(ordered[index - 1]["endsAt"]).replace(tzinfo=None) + INTERVIEW_BREAK > slot_start
        ):
            session.commit()
            return {"ok": False, "message": "Время некорректно или слоты пересекаются."}
    created: list[str] = []
    for slot in ordered:
        slot_start, slot_end = (
            as_utc(slot["startsAt"]).replace(tzinfo=None),
            as_utc(slot["endsAt"]).replace(tzinfo=None),
        )
        conflict = session.execute(
            select(func.count())
            .select_from(SlotInterviewers)
            .join(InterviewSlots, InterviewSlots.id == SlotInterviewers.slotId)
            .where(
                SlotInterviewers.userId == interviewer_id,
                InterviewSlots.archivedAt.is_(None),
                InterviewSlots.startsAt < slot_end + INTERVIEW_BREAK,
                InterviewSlots.endsAt > slot_start - INTERVIEW_BREAK,
            )
        ).scalar_one()
        if conflict:
            session.commit()
            return {
                "ok": False,
                "message": "У этого мастера уже есть собеседование в выбранное время или нет перерыва 5 минут. Выберите другое время или другого мастера.",
            }
        row = InterviewSlots(
            id=new_cuid(),
            seasonId=season_id,
            startsAt=slot_start,
            endsAt=slot_end,
            location=location.strip(),
            capacity=1,
            createdById=actor_id,
            createdAt=utcnow(),
        )
        session.add(row)
        session.flush()
        session.add(SlotInterviewers(id=new_cuid(), slotId=row.id, userId=interviewer_id))
        created.append(row.id)
    session.commit()
    return {"ok": True, "ids": created, "count": len(created), "message": f"Создано слотов: {len(created)}."}


def delete_slot(session: Session, slot_id: str) -> dict[str, Any]:
    _lock(session)
    active = session.execute(
        select(func.count())
        .select_from(InterviewBookings)
        .where(InterviewBookings.slotId == slot_id, InterviewBookings.cancelledAt.is_(None))
    ).scalar_one()
    if active:
        session.commit()
        return {"ok": False, "message": "На слот уже записан кандидат — сначала договоритесь с ним о переносе."}
    session.execute(delete(InterviewSlots).where(InterviewSlots.id == slot_id))
    session.commit()
    return {"ok": True}


def schedule(session: Session, season_id: str, viewer_id: str, archived: bool = False) -> list[dict[str, Any]]:
    viewer = session.get(Users, viewer_id)
    see_all = viewer is not None and viewer.isOwner
    query = (
        select(InterviewSlots)
        .where(
            InterviewSlots.seasonId == season_id,
            InterviewSlots.archivedAt.is_not(None) if archived else InterviewSlots.archivedAt.is_(None),
        )
        .order_by(InterviewSlots.startsAt)
    )
    slots = session.execute(query).scalars().all()
    result: list[dict[str, Any]] = []
    for slot in slots:
        interviewers = session.execute(
            select(SlotInterviewers, Users)
            .join(Users, Users.id == SlotInterviewers.userId)
            .where(SlotInterviewers.slotId == slot.id)
        ).all()
        mine = any(item[1].id == viewer_id for item in interviewers)
        if not see_all and not mine:
            continue
        bookings = session.execute(
            select(InterviewBookings, Applications, Users)
            .join(Applications, Applications.id == InterviewBookings.applicationId)
            .join(Users, Users.id == Applications.userId)
            .where(InterviewBookings.slotId == slot.id, InterviewBookings.cancelledAt.is_(None))
        ).all()
        result.append(
            {
                "id": slot.id,
                "archivedAt": slot.archivedAt,
                "startsAt": slot.startsAt,
                "endsAt": slot.endsAt,
                "location": slot.location,
                "room": slot.room,
                "capacity": slot.capacity,
                "interviewers": [
                    {"id": user.id, "name": " ".join(p for p in (user.firstName, user.lastName) if p) or "Без имени"}
                    for _item, user in interviewers
                ],
                "mine": mine,
                "bookings": [
                    {
                        "applicationId": app.id,
                        "name": " ".join(p for p in (app.lastName, app.firstName, app.middleName) if p) or "Без имени",
                        "telegramUsername": user.telegramUsername,
                        "faculty": user.faculty,
                        "hasTelegram": user.telegramId is not None,
                        "reschedulesUsed": app.interviewReschedulesUsed,
                        "scoreSummary": [],
                    }
                    for _booking, app, user in bookings
                ],
            }
        )
    return result


def interview_invitation_text(opens_at: datetime | None, state: str) -> str:
    opening = msk_format(opens_at, "d MMMM, HH:mm") if opens_at else None
    timing = (
        ""
        if state == "open"
        else (
            f"\n\nЗапись откроется {opening} по Москве."
            if state == "upcoming" and opening
            else "\n\nЗапись сейчас закрыта. О доступном времени сообщат организаторы."
        )
    )
    return (
        "Привет!\n\nОстался последний этап отбора — собеседование."
        + timing
        + "\n\nОтправь этому боту !собес и выбери удобный корпус, день и время кнопками. Можно записаться и в личном кабинете."
        "\nОграничений по факультетам нет — приходи туда, где тебе удобно."
        "\n\nУчти: перезаписаться (поменять время) можно только один раз и не позднее 18:00 по Москве накануне собеседования."
        "\n\nЗаписаться на 02.11 (понедельник) возможно до 02:00 ночи 2 ноября по Москве. На другие дни запись заканчивается в 20:00 по Москве за день до собеседования."
        "\n\nТочное место проведения собеседования (аудитория и подробности) тебе отпишут в личные сообщения за 5 минут до встречи!"
        "\n\nЖдём твою запись!"
    )


def _invitation_people(
    session: Session, season_id: str, now: datetime, extra_key: str | None = None
) -> list[dict[str, Any]]:
    del now  # выборка адресатов не зависит от текущего момента
    query = (
        select(Applications, Users)
        .join(Users, Users.id == Applications.userId)
        .join(AssessmentInvites, AssessmentInvites.applicationId == Applications.id)
        .where(
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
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
        )
    )
    if extra_key:
        query = query.where(~exists().where(Notifications.userId == Users.id, Notifications.key == extra_key))
    rows = session.execute(query).all()
    return [{"applicationId": application.id, "userId": user.id} for application, user in rows]


def interview_invite_context(session: Session, season_id: str, now: datetime | None = None) -> dict[str, Any] | None:
    now = now or utcnow()
    season = session.get(Seasons, season_id)
    if season is None:
        return None
    stage = session.execute(
        select(Stages).where(Stages.seasonId == season_id, Stages.kind == "INTERVIEW").limit(1)
    ).scalar_one_or_none()
    if stage is None:
        return None
    key = f"interview-invite:{season_id}"
    people = _invitation_people(session, season_id, now, key)
    slots = (
        session.execute(
            select(InterviewSlots).where(
                InterviewSlots.seasonId == season_id,
                InterviewSlots.archivedAt.is_(None),
                InterviewSlots.capacity == 1,
                InterviewSlots.startsAt > now,
            )
        )
        .scalars()
        .all()
    )
    available = 0
    for slot in slots:
        if not can_book(slot.startsAt, now):
            continue
        interviewers = session.execute(
            select(func.count()).select_from(SlotInterviewers).where(SlotInterviewers.slotId == slot.id)
        ).scalar_one()
        active = session.execute(
            select(func.count())
            .select_from(InterviewBookings)
            .where(InterviewBookings.slotId == slot.id, InterviewBookings.cancelledAt.is_(None))
        ).scalar_one()
        if interviewers == 1 and active == 0:
            available += 1
    state = stage_state(stage, now)
    return {
        "stageId": stage.id,
        "state": state,
        "opensAt": stage.opensAt,
        "people": people,
        "availableSlots": available,
        "text": interview_invitation_text(stage.opensAt, state),
    }


def preview_invitations(session: Session, season_id: str, now: datetime | None = None) -> dict[str, Any] | None:
    ctx = interview_invite_context(session, season_id, now)
    if ctx is None:
        return None
    return {
        "count": len(ctx["people"]),
        "availableSlots": ctx["availableSlots"],
        "state": ctx["state"],
        "opensAt": ctx["opensAt"],
        "text": ctx["text"],
    }


def send_interview_invitations(
    session: Session, season_id: str, actor_id: str, now: datetime | None = None
) -> dict[str, Any]:
    now = now or utcnow()
    actor = load_user(session, actor_id)
    if actor is None or actor.status != "ACTIVE" or not can(actor, "interviews.manage"):
        return {"ok": False, "message": "Нет права приглашать на собеседования."}
    ctx = interview_invite_context(session, season_id, now)
    if ctx is None:
        return {"ok": False, "message": "Этап собеседования не создан."}
    write_audit(
        session,
        actor_id=actor_id,
        action="interview.invites_send",
        entity_type="stage",
        entity_id=ctx["stageId"],
        meta={"requestedCount": len(ctx["people"]), "state": ctx["state"]},
    )
    # Аудит фиксируем до рассылки и отдельно: сбой notify не отменяет журнал.
    session.commit()
    count = notify(
        session,
        [
            NotifyInput(
                user_id=person["userId"],
                category="SELECTION",
                title="Приглашение на собеседование в Школу Актива",
                body=ctx["text"],
                url="/cabinet/interview",
                key=f"interview-invite:{season_id}",
            )
            for person in ctx["people"]
        ],
        NotifyOptions(now=now, urgent=True),
    )
    return {"ok": True, "count": count, "message": f"Создано приглашений: {count}."}


def due_reminders(bookings: list[Any], now: datetime) -> list[dict[str, str]]:
    """Пары «запись — вид напоминания»: 24 часа и час до начала."""
    now_utc = as_utc(now)
    result: list[dict[str, str]] = []
    for booking in bookings:
        if isinstance(booking, dict):
            booking_id = str(booking["id"])
            starts_at = booking["startsAt"]
        else:
            booking_id = str(booking.id)
            starts_at = booking.startsAt
        left = as_utc(starts_at) - now_utc
        if left <= timedelta(0):
            continue
        if left <= timedelta(hours=24):
            result.append({"bookingId": booking_id, "kind": "24h"})
        if left <= timedelta(hours=1):
            result.append({"bookingId": booking_id, "kind": "1h"})
    return result


def materialize_interview_reminders(session: Session, now: datetime | None = None) -> int:
    now = as_utc(now or utcnow()).replace(tzinfo=None)
    rows = session.execute(
        select(InterviewBookings, InterviewSlots, Applications, AssessmentInvites)
        .join(InterviewSlots, InterviewSlots.id == InterviewBookings.slotId)
        .join(Applications, Applications.id == InterviewBookings.applicationId)
        .outerjoin(AssessmentInvites, AssessmentInvites.applicationId == Applications.id)
        .where(
            InterviewBookings.cancelledAt.is_(None),
            InterviewSlots.archivedAt.is_(None),
            InterviewSlots.startsAt > now,
            InterviewSlots.startsAt <= now + timedelta(hours=36),
        )
    ).all()
    deadline_inputs: list[NotifyInput] = []
    meeting_inputs: list[NotifyInput] = []
    daily_inputs: list[NotifyInput] = []
    hourly_inputs: list[NotifyInput] = []
    for booking, slot, application, invite in rows:
        left = slot.startsAt - now
        place = interview_place(slot)
        deadline = change_deadline(slot.startsAt)
        if (
            invite is not None
            and invite.attended
            and application.interviewReschedulesUsed < 1
            and deadline - timedelta(hours=2) <= now < deadline
        ):
            deadline_inputs.append(
                NotifyInput(
                    user_id=application.userId,
                    category="SELECTION",
                    title="Перезапись на собеседование — до 18:00 сегодня",
                    body="Если хотите выбрать другое время, сделайте это в кабинете до 18:00 по Москве. Самостоятельная перезапись доступна один раз. После 18:00 перенос возможен только через организаторов.",
                    url="/cabinet/interview",
                    key=f"booking:{booking.id}:change-deadline",
                )
            )
        if timedelta(0) < left <= timedelta(minutes=5):
            interviewers = (
                session.execute(select(SlotInterviewers).where(SlotInterviewers.slotId == slot.id)).scalars().all()
            )
            for item in interviewers:
                meeting_inputs.append(
                    NotifyInput(
                        user_id=item.userId,
                        category="SYSTEM",
                        title="Собеседование через 5 минут — напишите участнику",
                        body=f"В {msk_format(slot.startsAt, 'HH:mm')}, {place}. Отправьте участнику точное место и подробности встречи в личные сообщения.",
                        url=f"/staff/applications/{application.id}?stage=INTERVIEW",
                        key=f"booking:{booking.id}:meeting-place",
                    )
                )
        if timedelta(0) < left <= timedelta(hours=24):
            daily_inputs.append(
                NotifyInput(
                    user_id=application.userId,
                    category="SELECTION",
                    title="Напоминание о собеседовании",
                    body=f"{msk_format(slot.startsAt, 'd MMMM')}, в {msk_format(slot.startsAt, 'HH:mm')}, {place}.",
                    url="/cabinet/interview",
                    key=f"booking:{booking.id}:24h",
                )
            )
        if timedelta(0) < left <= timedelta(hours=1):
            hourly_inputs.append(
                NotifyInput(
                    user_id=application.userId,
                    category="SELECTION",
                    title="Собеседование через час",
                    body=f"В {msk_format(slot.startsAt, 'HH:mm')}, {place}. Ждём вас!",
                    url="/cabinet/interview",
                    key=f"booking:{booking.id}:1h",
                )
            )
            interviewers = (
                session.execute(select(SlotInterviewers).where(SlotInterviewers.slotId == slot.id)).scalars().all()
            )
            for item in interviewers:
                hourly_inputs.append(
                    NotifyInput(
                        user_id=item.userId,
                        category="SYSTEM",
                        title="Собеседование через час",
                        body=f"В {msk_format(slot.startsAt, 'HH:mm')}, {place}",
                        url=f"/staff/applications/{application.id}?stage=INTERVIEW",
                        key=f"booking:{booking.id}:1h",
                    )
                )
    total = 0
    groups: list[tuple[list[NotifyInput], NotifyOptions]] = [
        (deadline_inputs, NotifyOptions(now=now, urgent=True)),
        (meeting_inputs, NotifyOptions(now=now, urgent=True)),
        (daily_inputs, NotifyOptions(now=now)),
        (hourly_inputs, NotifyOptions(now=now, urgent=True)),
    ]
    for inputs, options in groups:
        if inputs:
            total += notify(session, inputs, options)
    return total


def interview_reminder_is_current(session: Session, key: str | None, now: datetime | None = None) -> bool:
    match = re.match(r"^booking:([^:]+):(24h|1h|change-deadline|meeting-place)$", key or "")
    if not match:
        return True
    now = as_utc(now or utcnow()).replace(tzinfo=None)
    booking_id, kind = match.group(1), match.group(2)
    row = session.execute(
        select(InterviewBookings, InterviewSlots, Applications, AssessmentInvites)
        .join(InterviewSlots, InterviewSlots.id == InterviewBookings.slotId)
        .join(Applications, Applications.id == InterviewBookings.applicationId)
        .outerjoin(AssessmentInvites, AssessmentInvites.applicationId == Applications.id)
        .where(InterviewBookings.id == booking_id)
    ).first()
    if row is None:
        return False
    booking, slot, application, invite = row
    if booking.cancelledAt is not None or slot.startsAt <= now:
        return False
    if kind == "meeting-place":
        return slot.startsAt - now <= timedelta(minutes=5)
    if kind != "change-deadline":
        return True
    deadline = change_deadline(slot.startsAt)
    return bool(
        invite is not None
        and invite.attended
        and application.interviewReschedulesUsed < 1
        and deadline - timedelta(hours=2) <= now < deadline
    )


def interview_invite_is_current(session: Session, key: str | None, user_id: str, now: datetime | None = None) -> bool:
    del now
    match = re.match(r"^interview-invite:(.+)$", key or "")
    if not match:
        return True
    found = session.execute(
        select(Applications.id)
        .join(AssessmentInvites, AssessmentInvites.applicationId == Applications.id)
        .where(
            Applications.seasonId == match.group(1),
            Applications.userId == user_id,
            Applications.status == "SUBMITTED",
            AssessmentInvites.attended.is_(True),
            ~exists().where(
                InterviewBookings.applicationId == Applications.id, InterviewBookings.cancelledAt.is_(None)
            ),
            ~exists().where(
                StageDecisions.applicationId == Applications.id,
                StageDecisions.stageKind == "INTERVIEW",
                StageDecisions.publishedAt.is_not(None),
            ),
        )
        .limit(1)
    ).scalar_one_or_none()
    return found is not None
