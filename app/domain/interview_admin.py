"""Администрирование собеседований: импорт, пересчёт, слоты, запись, резерв и экспорт."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook  # type: ignore[import-untyped]
from openpyxl.styles import Alignment, Font, PatternFill  # type: ignore[import-untyped]
from openpyxl.utils import get_column_letter  # type: ignore[import-untyped]
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.ids import new_cuid
from app.core.time import msk_day_key, msk_format, msk_time, utcnow
from app.domain.interviews import (
    INTERVIEW_BREAK,
    _lock,
    availability_slots,
    interview_place,
    sync_interview_reviews,
)
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.users.actor import display_name
from app.models import (
    Applications,
    InterviewBookings,
    InterviewSlots,
    SlotInterviewers,
    Users,
    Userstatus,
)
from app.services.reporting.timefmt import ru_sort_key

DAY = 86400


def _next_slot_id() -> str:
    return new_cuid()


def _validate_master(session: Session, user_id: str) -> bool:
    user = session.get(Users, user_id)
    return user is not None and user.status == Userstatus.ACTIVE


def import_schedule(
    session: Session,
    season_id: str,
    actor_id: str,
    rows: list[dict[str, str]],
    preview: bool,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or utcnow()
    try:
        wanted = availability_slots(rows)
    except ValueError as error:
        return {"ok": False, "message": str(error)}
    if not wanted or len(wanted) > 2000:
        return {"ok": False, "message": "Проверьте будущие интервалы: слотов нет или их слишком много."}
    if any(slot["startsAt"] <= now for slot in wanted):
        return {"ok": False, "message": "Проверьте будущие интервалы: слотов нет или время уже прошло."}
    _lock(session)
    for master in {slot["interviewerId"] for slot in wanted}:
        if not _validate_master(session, master):
            session.commit()
            return {"ok": False, "message": "Выберите действующего мастера отбора или ведущего собеседований."}
    created = updated = unchanged = 0
    for slot in wanted:
        existing = session.execute(
            select(InterviewSlots)
            .join(SlotInterviewers, SlotInterviewers.slotId == InterviewSlots.id)
            .where(
                InterviewSlots.seasonId == season_id,
                InterviewSlots.archivedAt.is_(None),
                SlotInterviewers.userId == slot["interviewerId"],
                InterviewSlots.startsAt == slot["startsAt"],
                InterviewSlots.endsAt == slot["endsAt"],
            )
        ).scalar_one_or_none()
        if existing is not None:
            unchanged += 1
            continue
        conflict = session.execute(
            select(func.count())
            .select_from(InterviewSlots)
            .join(SlotInterviewers, SlotInterviewers.slotId == InterviewSlots.id)
            .where(
                SlotInterviewers.userId == slot["interviewerId"],
                InterviewSlots.archivedAt.is_(None),
                InterviewSlots.startsAt < slot["endsAt"] + INTERVIEW_BREAK,
                InterviewSlots.endsAt > slot["startsAt"] - INTERVIEW_BREAK,
            )
        ).scalar_one()
        if conflict:
            session.commit()
            return {"ok": False, "message": f"У мастера уже есть пересекающееся собеседование ({slot['date']})."}
        if not preview:
            row = InterviewSlots(
                id=_next_slot_id(),
                seasonId=season_id,
                startsAt=slot["startsAt"],
                endsAt=slot["endsAt"],
                location=slot["location"],
                capacity=1,
                createdById=actor_id,
                createdAt=now,
            )
            session.add(row)
            session.flush()
            session.add(SlotInterviewers(id=new_cuid(), slotId=row.id, userId=slot["interviewerId"]))
        created += 1
    if not preview:
        write_audit(
            session,
            actor_id=actor_id,
            action="interview.schedule_import",
            entity_type="season",
            entity_id=season_id,
            meta={"created": created, "updated": updated, "unchanged": unchanged, "rows": rows},
        )
    session.commit()
    return {
        "ok": True,
        "created": created,
        "updated": updated,
        "unchanged": unchanged,
        "total": len(wanted),
        "preview": preview,
        "message": (
            f"Проверено слотов: {len(wanted)}. Новых: {created}, без изменений: {unchanged}."
            if preview
            else f"Расписание сохранено. Новых слотов: {created}, без изменений: {unchanged}."
        ),
    }


def reflow_schedule(
    session: Session,
    season_id: str,
    actor_id: str,
    rows: list[dict[str, str]],
    preview: bool,
    version: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Пересчёт: существующие слоты в затронутых группах заменяются новыми, записи переносятся на ближайшие."""
    now = now or utcnow()
    try:
        wanted = availability_slots(rows)
    except ValueError as error:
        return {"ok": False, "message": str(error)}
    if not wanted or any(slot["startsAt"] <= now for slot in wanted):
        return {"ok": False, "message": "Проверьте будущие интервалы: слотов нет или время уже прошло."}
    _lock(session)
    scope = {(row["interviewerId"], row["date"]) for row in rows}
    existing = list(
        session.execute(
            select(InterviewSlots).where(
                InterviewSlots.seasonId == season_id, InterviewSlots.archivedAt.is_(None), InterviewSlots.startsAt > now
            )
        )
        .scalars()
        .all()
    )
    scoped: list[tuple[InterviewSlots, list[str]]] = []
    for existing_slot in existing:
        interviewers = [
            item.userId
            for item in session.execute(select(SlotInterviewers).where(SlotInterviewers.slotId == existing_slot.id))
            .scalars()
            .all()
        ]
        if any((uid, msk_format(existing_slot.startsAt, "yyyy-MM-dd")) in scope for uid in interviewers):
            scoped.append((existing_slot, interviewers))
    digest_source = json.dumps(
        {
            "wanted": [
                (s["interviewerId"], s["startsAt"].isoformat(), s["endsAt"].isoformat(), s["location"]) for s in wanted
            ],
            "existing": [(s.id, s.startsAt.isoformat(), s.endsAt.isoformat()) for s, _ in scoped],
        },
        sort_keys=True,
    ).encode()
    digest = hashlib.sha256(digest_source).hexdigest()
    if not preview and version and version != digest:
        session.commit()
        return {
            "ok": False,
            "message": "После предпросмотра появились записи или изменилось расписание. Проверьте таблицу ещё раз.",
        }

    used: set[str] = set()
    targets: list[dict[str, Any]] = []
    for wanted_slot in wanted:
        matched = next(
            (
                (candidate_slot, _)
                for candidate_slot, _ in scoped
                if candidate_slot.id not in used
                and candidate_slot.startsAt == wanted_slot["startsAt"]
                and candidate_slot.endsAt == wanted_slot["endsAt"]
                and candidate_slot.location == wanted_slot["location"]
            ),
            None,
        )
        if matched is not None:
            used.add(matched[0].id)
        targets.append(
            {
                **wanted_slot,
                "id": matched[0].id if matched else _next_slot_id(),
                "create": matched is None,
            }
        )

    groups: dict[tuple[str, str, str], list[tuple[InterviewSlots, int]]] = {}
    for scoped_slot, interviewers in scoped:
        if not interviewers:
            continue
        bookings = list(
            session.execute(
                select(InterviewBookings).where(
                    InterviewBookings.slotId == scoped_slot.id, InterviewBookings.cancelledAt.is_(None)
                )
            )
            .scalars()
            .all()
        )
        if bookings:
            key = (interviewers[0], msk_format(scoped_slot.startsAt, "yyyy-MM-dd"), scoped_slot.location)
            groups.setdefault(key, []).append((scoped_slot, len(bookings)))

    moves: list[dict[str, Any]] = []
    for (master, day, location), olds in groups.items():
        options = sorted(
            [t for t in targets if t["interviewerId"] == master and t["date"] == day and t["location"] == location],
            key=lambda t: t["startsAt"],
        )
        if len(options) < len(olds):
            session.commit()
            return {
                "ok": False,
                "message": (
                    f"В корпусе «{location}» на {day} недостаточно новых слотов для уже записанных. Ничего не изменено."
                ),
            }
        for index, (old_slot, _count) in enumerate(sorted(olds, key=lambda item: item[0].startsAt)):
            booking = (
                session.execute(
                    select(InterviewBookings).where(
                        InterviewBookings.slotId == old_slot.id, InterviewBookings.cancelledAt.is_(None)
                    )
                )
                .scalars()
                .first()
            )
            target = options[index]
            if booking is not None and old_slot.id != target["id"]:
                moves.append({"booking": booking, "from": old_slot, "to": target})

    removed = [slot for slot, _ in scoped if slot.id not in used]
    created = [t for t in targets if t["create"]]
    counts = {
        "total": len(targets),
        "created": len(created),
        "archived": len(removed),
        "moved": len(moves),
        "maxShiftMinutes": round(
            max((abs((m["from"].startsAt - m["to"]["startsAt"]).total_seconds()) / 60 for m in moves), default=0)
        ),
    }
    if not preview:
        for move in moves:
            move["booking"].cancelledAt = now
        for removed_slot in removed:
            removed_slot.archivedAt = now
        for target in created:
            row = InterviewSlots(
                id=target["id"],
                seasonId=season_id,
                startsAt=target["startsAt"],
                endsAt=target["endsAt"],
                location=target["location"],
                capacity=1,
                createdById=actor_id,
                createdAt=now,
            )
            session.add(row)
            session.flush()
            session.add(SlotInterviewers(id=new_cuid(), slotId=row.id, userId=target["interviewerId"]))
        for move in moves:
            session.add(
                InterviewBookings(
                    id=new_cuid(), slotId=move["to"]["id"], applicationId=move["booking"].applicationId, createdAt=now
                )
            )
        write_audit(
            session,
            actor_id=actor_id,
            action="interview.schedule_reflow",
            entity_type="season",
            entity_id=season_id,
            meta={**counts, "version": digest, "rows": rows},
        )
    session.commit()
    if not preview and moves:
        notify(
            session,
            [
                NotifyInput(
                    user_id=application_user_id(session, move["booking"].applicationId),
                    category="SELECTION",
                    title="Изменилось время собеседования",
                    body=(
                        "Добавили перерывы между встречами. Ваша запись перенесена с "
                        f"{msk_format(move['from'].startsAt, 'd MMMM, HH:mm')} на "
                        f"{msk_format(move['to']['startsAt'], 'd MMMM, HH:mm')} (МСК). "
                        "Лимит самостоятельной перезаписи не изменился."
                    ),
                    url="/cabinet/interview",
                    key=f"interview-reflow:{move['booking'].id}",
                )
                for move in moves
            ],
            NotifyOptions(urgent=True),
        )
    return {
        "ok": True,
        "version": digest,
        **counts,
        "message": (
            f"{'Проверено' if preview else 'Сохранено'} слотов: {counts['total']}. "
            f"Новых: {counts['created']}, снято: {counts['archived']}, переносов: {counts['moved']}. "
            f"Максимальный сдвиг: {counts['maxShiftMinutes']} мин."
        ),
    }


def application_user_id(session: Session, application_id: str) -> str:
    return str(session.execute(select(Applications.userId).where(Applications.id == application_id)).scalar_one())


def restore_slot(session: Session, season_id: str, slot_id: str, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    _lock(session)
    slot = session.execute(
        select(InterviewSlots).where(
            InterviewSlots.id == slot_id, InterviewSlots.seasonId == season_id, InterviewSlots.archivedAt.is_not(None)
        )
    ).scalar_one_or_none()
    if slot is None or slot.startsAt <= now:
        session.commit()
        return {"ok": False, "message": "Можно восстановить только будущий свободный слот с одним мастером."}
    interviewers = session.execute(select(SlotInterviewers).where(SlotInterviewers.slotId == slot.id)).scalars().all()
    active = session.execute(
        select(func.count())
        .select_from(InterviewBookings)
        .where(InterviewBookings.slotId == slot.id, InterviewBookings.cancelledAt.is_(None))
    ).scalar_one()
    if len(interviewers) != 1 or slot.capacity != 1 or active:
        session.commit()
        return {"ok": False, "message": "Можно восстановить только будущий свободный слот с одним мастером."}
    conflict = session.execute(
        select(func.count())
        .select_from(InterviewSlots)
        .join(SlotInterviewers, SlotInterviewers.slotId == InterviewSlots.id)
        .where(
            SlotInterviewers.userId == interviewers[0].userId,
            InterviewSlots.id != slot.id,
            InterviewSlots.archivedAt.is_(None),
            InterviewSlots.startsAt < slot.endsAt + INTERVIEW_BREAK,
            InterviewSlots.endsAt > slot.startsAt - INTERVIEW_BREAK,
        )
    ).scalar_one()
    if conflict:
        session.commit()
        return {
            "ok": False,
            "message": "У этого мастера уже есть собеседование в выбранное время или нет перерыва 5 минут.",
        }
    slot.archivedAt = None
    write_audit(session, actor_id=None, action="interview.slot_restore", entity_type="slot", entity_id=slot.id)
    session.commit()
    return {"ok": True, "message": "Слот восстановлен."}


def update_room(session: Session, actor_id: str, season_id: str, slot_id: str, room: str | None) -> dict[str, Any]:
    value = (room or "").strip() or None
    if value and len(value) > 100:
        return {"ok": False, "message": "Аудитория — не длиннее 100 символов."}
    _lock(session)
    slot = session.execute(
        select(InterviewSlots).where(
            InterviewSlots.id == slot_id, InterviewSlots.seasonId == season_id, InterviewSlots.archivedAt.is_(None)
        )
    ).scalar_one_or_none()
    if slot is None:
        session.commit()
        return {"ok": False, "message": "Слот не найден."}
    if slot.room == value:
        session.commit()
        return {"ok": True, "message": "Аудитория не изменилась."}
    slot.room = value
    write_audit(
        session,
        actor_id=actor_id,
        action="interview.room_update",
        entity_type="slot",
        entity_id=slot.id,
        meta={"room": value},
    )
    bookings = (
        session.execute(
            select(InterviewBookings).where(
                InterviewBookings.slotId == slot.id, InterviewBookings.cancelledAt.is_(None)
            )
        )
        .scalars()
        .all()
    )
    session.commit()
    if bookings:
        notify(
            session,
            [
                NotifyInput(
                    user_id=application_user_id(session, booking.applicationId),
                    category="SELECTION",
                    title="Уточнена аудитория собеседования",
                    body=f"{msk_format(slot.startsAt, 'd MMMM, HH:mm')}. {interview_place(slot)}.",
                    url="/cabinet/interview",
                )
                for booking in bookings
            ],
            NotifyOptions(urgent=True),
        )
    return {"ok": True, "message": "Аудитория сохранена. Участники уведомлены."}


def set_slot_interviewers(
    session: Session,
    slot_id: str,
    interviewer_ids: list[str],
    starts_at: datetime | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or utcnow()
    wanted = list(dict.fromkeys(interviewer_ids))
    if len(wanted) != 1:
        return {"ok": False, "message": "На собеседовании должен быть ровно один мастер."}
    _lock(session)
    slot = session.get(InterviewSlots, slot_id)
    if slot is None or slot.archivedAt is not None:
        session.commit()
        return {"ok": False, "message": "Слот не найден или снят с записи — обновите страницу."}
    current = [
        item.userId
        for item in session.execute(select(SlotInterviewers).where(SlotInterviewers.slotId == slot.id)).scalars().all()
    ]
    next_start = starts_at or slot.startsAt
    if next_start.tzinfo is not None:
        next_start = next_start.astimezone(__import__("datetime").timezone.utc).replace(tzinfo=None)
    next_end = next_start + (slot.endsAt - slot.startsAt)
    if starts_at is not None and next_start <= now:
        session.commit()
        return {"ok": False, "message": "Новое время должно быть в будущем."}
    if not _validate_master(session, wanted[0]):
        session.commit()
        return {"ok": False, "message": "Выберите действующего мастера отбора или ведущего собеседований."}
    conflict = session.execute(
        select(func.count())
        .select_from(InterviewSlots)
        .join(SlotInterviewers, SlotInterviewers.slotId == InterviewSlots.id)
        .where(
            SlotInterviewers.userId == wanted[0],
            InterviewSlots.id != slot.id,
            InterviewSlots.archivedAt.is_(None),
            InterviewSlots.startsAt < next_end + INTERVIEW_BREAK,
            InterviewSlots.endsAt > next_start - INTERVIEW_BREAK,
        )
    ).scalar_one()
    if conflict:
        session.commit()
        return {
            "ok": False,
            "message": "У этого мастера уже есть собеседование в выбранное время или нет перерыва 5 минут.",
        }
    bookings = list(
        session.execute(
            select(InterviewBookings).where(
                InterviewBookings.slotId == slot.id, InterviewBookings.cancelledAt.is_(None)
            )
        )
        .scalars()
        .all()
    )
    old_start = slot.startsAt
    slot.startsAt, slot.endsAt = next_start, next_end
    added = [uid for uid in wanted if uid not in current]
    removed = [uid for uid in current if uid not in wanted]
    for uid in removed:
        session.execute(
            delete(SlotInterviewers).where(SlotInterviewers.slotId == slot.id, SlotInterviewers.userId == uid)
        )
    for uid in added:
        session.add(SlotInterviewers(id=new_cuid(), slotId=slot.id, userId=uid))
    for booking in bookings:
        sync_interview_reviews(session, booking.applicationId, wanted)
    if next_start != old_start and bookings:
        for booking in bookings:
            booking.cancelledAt = now
        for booking in bookings:
            session.add(
                InterviewBookings(id=new_cuid(), slotId=slot.id, applicationId=booking.applicationId, createdAt=now)
            )
    write_audit(
        session,
        actor_id=None,
        action="interview.slot_interviewers",
        entity_type="slot",
        entity_id=slot.id,
        meta={"added": added, "removed": removed},
    )
    session.commit()
    return {
        "ok": True,
        "added": added,
        "removed": removed,
        "timeChanged": next_start != old_start,
        "message": "Слот обновлён.",
    }


def interviewers_list(session: Session) -> list[dict[str, str]]:
    rows = session.execute(select(Users).where(Users.status == Userstatus.ACTIVE)).scalars().all()
    return sorted(
        [
            {"id": user.id, "name": " ".join(p for p in (user.firstName, user.lastName) if p) or "Без имени"}
            for user in rows
        ],
        key=lambda item: item["name"].casefold(),
    )


def manage_booking(
    session: Session,
    actor_id: str,
    season_id: str,
    application_id: str,
    slot_id: str | None,
    restore_change: bool,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or utcnow()
    if not slot_id and restore_change:
        return {"ok": False, "message": "Для восстановления перезаписи выберите новое время."}
    _lock(session)
    application = session.execute(
        select(Applications).where(
            Applications.id == application_id, Applications.seasonId == season_id, Applications.status == "SUBMITTED"
        )
    ).scalar_one_or_none()
    if application is None:
        session.commit()
        return {"ok": False, "message": "Отправленная анкета не найдена."}
    current = session.execute(
        select(InterviewBookings).where(
            InterviewBookings.applicationId == application_id, InterviewBookings.cancelledAt.is_(None)
        )
    ).scalar_one_or_none()
    slot = session.get(InterviewSlots, slot_id) if slot_id else None
    if slot_id and (slot is None or slot.seasonId != season_id or slot.archivedAt is not None or slot.startsAt <= now):
        session.commit()
        return {"ok": False, "message": "Выберите будущий слот с одним мастером и одним местом."}
    if slot is not None:
        occupied = session.execute(
            select(func.count())
            .select_from(InterviewBookings)
            .where(InterviewBookings.slotId == slot.id, InterviewBookings.cancelledAt.is_(None))
        ).scalar_one()
        if occupied and (current is None or current.slotId != slot.id):
            session.commit()
            return {"ok": False, "message": "Это время занято — выберите другое."}
    if current is None and slot is None:
        session.commit()
        return {"ok": False, "message": "Активной записи нет."}
    same = current is not None and slot is not None and current.slotId == slot.id
    if not same:
        if current is not None:
            current.cancelledAt = now
        if slot is not None:
            session.add(InterviewBookings(id=new_cuid(), slotId=slot.id, applicationId=application_id, createdAt=now))
            interviewers = [
                item.userId
                for item in session.execute(select(SlotInterviewers).where(SlotInterviewers.slotId == slot.id))
                .scalars()
                .all()
            ]
            sync_interview_reviews(session, application_id, interviewers)
    changed = not same
    if restore_change and application.interviewReschedulesUsed:
        application.interviewReschedulesUsed = 0
        changed = True
    if changed:
        write_audit(
            session,
            actor_id=actor_id,
            action="interview.booking_manage",
            entity_type="application",
            entity_id=application_id,
            meta={"slotId": slot.id if slot else None, "restoreChange": restore_change},
        )
    session.commit()
    if changed:
        notify(
            session,
            [
                NotifyInput(
                    user_id=application.userId,
                    category="SELECTION",
                    title="Организатор изменил запись на собеседование"
                    if slot
                    else "Запись на собеседование отменена организатором",
                    body=(
                        f"{msk_format(slot.startsAt, 'd MMMM, HH:mm')}, {interview_place(slot)}."
                        if slot
                        else "Для выбора нового времени свяжитесь с организаторами."
                    ),
                    url="/cabinet/interview",
                )
            ],
            NotifyOptions(urgent=True),
        )
    return {"ok": True, "message": "Запись обновлена. Изменение сохранено в журнале."}


@dataclass(frozen=True)
class InterviewExportSlot:
    starts_at: datetime
    ends_at: datetime
    location: str
    room: str | None
    master: str
    candidate: str | None


@dataclass(frozen=True)
class InterviewExportDay:
    date: str
    name: str
    times: list[str]
    masters: list[str]
    cells: dict[str, str]


_WEEKDAYS_SHORT = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
_HEADER_FILL = "FF242424"
_STRIPE_FILL = "FFF6F7FA"


def build_interview_export(slots: list[InterviewExportSlot]) -> list[InterviewExportDay]:
    """Раскладывает слоты по московским дням, мастерам и времени (порт export.ts)."""
    groups: dict[str, list[InterviewExportSlot]] = {}
    for slot in slots:
        day_key = msk_day_key(slot.starts_at)
        groups.setdefault(day_key, []).append(slot)

    days: list[InterviewExportDay] = []
    for day_key in sorted(groups):
        day_slots = groups[day_key]
        times = sorted({f"{msk_time(slot.starts_at)}–{msk_time(slot.ends_at)}" for slot in day_slots})
        masters = sorted({slot.master for slot in day_slots}, key=ru_sort_key)
        cells: dict[str, str] = {}
        for slot in day_slots:
            time = f"{msk_time(slot.starts_at)}–{msk_time(slot.ends_at)}"
            key = f"{slot.master}\0{time}"
            candidate = slot.candidate if slot.candidate is not None else "Свободно"
            placement = f"{slot.location}{f' · {slot.room}' if slot.room else ''}"
            value = f"{candidate}\n{placement}"
            cells[key] = f"{cells[key]}\n\n{value}" if key in cells else value
        parsed = date.fromisoformat(day_key)
        name = f"{_WEEKDAYS_SHORT[parsed.weekday()]} {day_key[8:10]}.{day_key[5:7]}"
        days.append(InterviewExportDay(date=day_key, name=name, times=times, masters=masters, cells=cells))
    return days


def _styled_sheet(workbook: Workbook, day: InterviewExportDay) -> None:
    sheet = workbook.create_sheet(day.name)
    sheet.freeze_panes = "B2"
    sheet.append(["Мастер отбора / время", *day.times])
    sheet.row_dimensions[1].height = 30
    for column in range(1, len(day.times) + 2):
        cell = sheet.cell(row=1, column=column)
        cell.font = Font(bold=True, color="FFFFFFFF")
        cell.fill = PatternFill(fill_type="solid", start_color=_HEADER_FILL, end_color=_HEADER_FILL)
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.column_dimensions["A"].width = 29
    for column in range(2, len(day.times) + 2):
        sheet.column_dimensions[get_column_letter(column)].width = 42
    for index, master in enumerate(day.masters):
        row_number = index + 2
        values: list[str] = [master]
        heights: list[int] = []
        for time in day.times:
            value = day.cells.get(f"{master}\0{time}")
            values.append(value if value is not None else "")
            lines = len(value.split("\n")) if value is not None else 1
            heights.append(min(110, 15 * lines))
        sheet.append(values)
        sheet.row_dimensions[row_number].height = max([46, *heights])
        for column in range(1, len(day.times) + 2):
            cell = sheet.cell(row=row_number, column=column)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if column == 1:
                cell.font = Font(bold=True)
            if index % 2 == 1:
                cell.fill = PatternFill(fill_type="solid", start_color=_STRIPE_FILL, end_color=_STRIPE_FILL)
    last_row = max(1, len(day.masters) + 1)
    last_column = max(1, len(day.times) + 1)
    sheet.auto_filter.ref = f"A1:{get_column_letter(last_column)}{last_row}"


def create_interview_workbook(days: list[InterviewExportDay]) -> Workbook:
    """Книга расписания: лист на день, мастера строками, время столбцами."""
    workbook = Workbook()
    workbook.remove(workbook.active)
    workbook.properties.creator = "Школа Актива"
    export_days = days or [InterviewExportDay(date="", name="Нет слотов", times=[], masters=[], cells={})]
    for day in export_days:
        _styled_sheet(workbook, day)
    return workbook


def _full_name(application: Applications) -> str:
    return (
        " ".join(part for part in (application.lastName, application.firstName, application.middleName) if part)
        or "Без имени"
    )


def interview_export(session: Session, season_id: str) -> dict[str, Any]:
    slots = list(
        session.execute(
            select(InterviewSlots)
            .where(InterviewSlots.seasonId == season_id, InterviewSlots.archivedAt.is_(None))
            .order_by(InterviewSlots.startsAt.asc(), InterviewSlots.id.asc())
        )
        .scalars()
        .all()
    )
    slot_ids = [slot.id for slot in slots]
    masters: dict[str, list[str]] = {slot_id: [] for slot_id in slot_ids}
    candidates: dict[str, list[str]] = {slot_id: [] for slot_id in slot_ids}
    if slot_ids:
        for slot_id, user in session.execute(
            select(SlotInterviewers.slotId, Users)
            .join(Users, Users.id == SlotInterviewers.userId)
            .where(SlotInterviewers.slotId.in_(slot_ids))
            .order_by(SlotInterviewers.slotId.asc(), SlotInterviewers.id.asc())
        ).all():
            masters[slot_id].append(display_name(user))
        for slot_id, application in session.execute(
            select(InterviewBookings.slotId, Applications)
            .join(Applications, Applications.id == InterviewBookings.applicationId)
            .where(
                InterviewBookings.slotId.in_(slot_ids),
                InterviewBookings.cancelledAt.is_(None),
            )
            .order_by(
                InterviewBookings.slotId.asc(),
                InterviewBookings.createdAt.asc(),
                InterviewBookings.id.asc(),
            )
        ).all():
            candidates[slot_id].append(_full_name(application))
    rows: list[InterviewExportSlot] = []
    for slot in slots:
        slot_candidates: list[str | None] = list(candidates[slot.id]) if candidates[slot.id] else [None]
        for master in masters[slot.id]:
            for candidate in slot_candidates:
                rows.append(
                    InterviewExportSlot(
                        starts_at=slot.startsAt,
                        ends_at=slot.endsAt,
                        location=slot.location,
                        room=slot.room,
                        master=master,
                        candidate=candidate,
                    )
                )
    days = build_interview_export(rows)
    workbook = create_interview_workbook(days)
    buffer = BytesIO()
    workbook.save(buffer)
    return {"bytes": buffer.getvalue(), "slots": len(slots), "days": len(days)}
