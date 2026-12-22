"""Бот мастера: слоты, черновики, подтверждение, история, выгрузки и анонс."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, exists, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.core.ids import new_cuid
from app.core.time import as_utc, msk_day_key, msk_time, utcnow
from app.domain.applications.review_store import load_review_history
from app.domain.interviews import _lock
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.users.actor import CurrentUser, display_name, load_user
from app.models import (
    Applications,
    AssessmentInvites,
    InterviewBookings,
    InterviewSlots,
    Messages,
    MessageThreads,
    Notifications,
    Roles,
    Seasons,
    Settings,
    SlotInterviewers,
    StageDecisions,
    UserRoles,
    Users,
    Userstatus,
)
from app.services.reporting.timefmt import bot_when

DRAFT_TTL = timedelta(minutes=15)
DRAFT_KINDS = {"message", "room", "time", "location", "day"}
BOT_ANNOUNCEMENT = (
    "Привет! На собеседование теперь можно записаться прямо здесь, без сайта. "
    "Отправь боту !собес и выбери корпус, день и время кнопками. "
    "Если ты уже записан, в том же меню можно один раз изменить время до 18:00 по Москве накануне встречи. "
    "Новая запись закрывается в 20:00 накануне. Факультет не ограничивает выбор корпуса. "
    "Аудиторию сообщим отдельно перед встречей."
)
ACK_PAGE = 3400


def bot_day(now: datetime | None = None, offset: int = 0) -> str:
    base = as_utc(now or utcnow()) + timedelta(days=offset)
    return msk_day_key(base)


def valid_bot_day(value: str) -> bool:
    if not re.fullmatch(r"20\d{2}-\d{2}-\d{2}", value):
        return False
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return False
    return parsed.isoformat() == value


def parse_bot_day(value: str) -> str | None:
    raw = value.strip()
    match = re.fullmatch(r"(\d{2})\.(\d{2})\.(20\d{2})", raw)
    day = f"{match.group(3)}-{match.group(2)}-{match.group(1)}" if match else raw
    return day if valid_bot_day(day) else None


def parse_bot_time(value: str) -> datetime | None:
    match = re.fullmatch(r"(\d{2}\.\d{2}\.20\d{2})\s+([01]\d|2[0-3]):([0-5]\d)", value.strip())
    if not match:
        return None
    day = parse_bot_day(match.group(1))
    if not day:
        return None
    return (
        datetime.fromisoformat(f"{day}T{match.group(2)}:{match.group(3)}:00+03:00").astimezone(UTC).replace(tzinfo=None)
    )


def bot_time(value: datetime | str) -> str:
    return msk_time(value)


def _when(value: datetime | str) -> str:
    return bot_when(value)


def _full_name(application: dict[str, Any] | Applications) -> str:
    if isinstance(application, dict):
        parts = (application.get("lastName"), application.get("firstName"), application.get("middleName"))
    else:
        parts = (application.lastName, application.firstName, application.middleName)
    return " ".join(str(part) for part in parts if part) or "Без имени"


def _bot_actor(session: Session, telegram_id: str) -> CurrentUser | None:
    user = session.execute(select(Users).where(Users.telegramId == telegram_id)).scalar_one_or_none()
    if user is None:
        return None
    actor = load_user(session, user.id)
    if actor is None or not actor.is_active:
        return None
    if not (actor.is_owner or "interviews.manage" in actor.permissions or "applications.review" in actor.permissions):
        return None
    return actor


def bot_can_manage_all(actor: CurrentUser) -> bool:
    return actor.is_owner or "interviews.manage" in actor.permissions


def _slot_dict(session: Session, slot: InterviewSlots) -> dict[str, Any]:
    interviewer_rows = session.execute(
        select(SlotInterviewers, Users)
        .join(Users, Users.id == SlotInterviewers.userId)
        .where(SlotInterviewers.slotId == slot.id)
        .order_by(SlotInterviewers.userId)
    ).all()
    booking_rows = session.execute(
        select(InterviewBookings, Applications, Users)
        .join(Applications, Applications.id == InterviewBookings.applicationId)
        .join(Users, Users.id == Applications.userId)
        .where(InterviewBookings.slotId == slot.id, InterviewBookings.cancelledAt.is_(None))
        .order_by(InterviewBookings.id)
    ).all()
    return {
        "id": slot.id,
        "seasonId": slot.seasonId,
        "startsAt": slot.startsAt,
        "endsAt": slot.endsAt,
        "location": slot.location,
        "room": slot.room,
        "capacity": slot.capacity,
        "interviewers": [
            {"id": interviewer.userId, "name": display_name(user)} for interviewer, user in interviewer_rows
        ],
        "bookings": [
            {
                "id": booking.id,
                "application": {
                    "id": app.id,
                    "userId": app.userId,
                    "firstName": app.firstName,
                    "lastName": app.lastName,
                    "middleName": app.middleName,
                    "user": {
                        "telegramId": user.telegramId,
                        "status": getattr(user.status, "value", user.status),
                    },
                },
            }
            for booking, app, user in booking_rows
        ],
    }


def bot_slot_version(slot: dict[str, Any]) -> str:
    def normalize(value: Any) -> Any:
        if isinstance(value, datetime):
            value = as_utc(value)
            return f"{value:%Y-%m-%dT%H:%M:%S}.{value.microsecond // 1000:03d}Z"
        if isinstance(value, dict):
            return {key: normalize(item) for key, item in value.items()}
        if isinstance(value, list):
            return [normalize(item) for item in value]
        return value

    raw = json.dumps(normalize(slot), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _current_season_id(session: Session) -> str | None:
    return session.execute(select(Seasons.id).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()


def load_bot_slot(session: Session, telegram_id: str, slot_id: str) -> dict[str, Any] | None:
    actor = _bot_actor(session, telegram_id)
    if actor is None:
        return None
    season_id = _current_season_id(session)
    if season_id is None:
        return None
    query = select(InterviewSlots).where(
        InterviewSlots.id == slot_id,
        InterviewSlots.seasonId == season_id,
        InterviewSlots.archivedAt.is_(None),
    )
    if not bot_can_manage_all(actor):
        query = query.where(
            exists().where(
                SlotInterviewers.slotId == InterviewSlots.id,
                SlotInterviewers.userId == actor.id,
            )
        )
    slot = session.execute(query).scalar_one_or_none()
    return _slot_dict(session, slot) if slot is not None else None


def list_bot_slots(session: Session, telegram_id: str, day: str, page: int = 0) -> dict[str, Any] | None:
    actor = _bot_actor(session, telegram_id)
    if actor is None or not valid_bot_day(day) or page < 0 or page > 1000:
        return None
    season_id = _current_season_id(session)
    if season_id is None:
        return None
    start = datetime.fromisoformat(f"{day}T00:00:00+03:00").astimezone(UTC).replace(tzinfo=None)
    query = select(InterviewSlots).where(
        InterviewSlots.seasonId == season_id,
        InterviewSlots.archivedAt.is_(None),
        InterviewSlots.startsAt >= start,
        InterviewSlots.startsAt < start + timedelta(days=1),
    )
    if not bot_can_manage_all(actor):
        query = query.where(
            exists().where(
                SlotInterviewers.slotId == InterviewSlots.id,
                SlotInterviewers.userId == actor.id,
            )
        )
    all_rows = session.execute(query.order_by(InterviewSlots.startsAt, InterviewSlots.id)).scalars().all()
    chunk = all_rows[page * 8 : (page + 1) * 8]
    return {
        "actor": actor,
        "total": len(all_rows),
        "slots": [_slot_dict(session, slot) for slot in chunk],
    }


def bot_slot_title(slot: dict[str, Any]) -> str:
    masters = ", ".join(item["name"] for item in slot["interviewers"]) or "не назначен"
    candidates = ", ".join(_full_name(booking["application"]) for booking in slot["bookings"]) or "Свободно"
    place = (
        f"{slot['location']}, аудитория {slot['room']}"
        if slot.get("room")
        else f"{slot['location']} — аудиторию сообщим дополнительно"
    )
    return f"{_when(slot['startsAt'])}–{bot_time(slot['endsAt'])} МСК\n{place}\nМастер: {masters}\n{candidates}"


def bot_conversation(session: Session, telegram_id: str, slot_id: str) -> list[dict[str, Any]] | None:
    actor = _bot_actor(session, telegram_id)
    slot = load_bot_slot(session, telegram_id, slot_id)
    if actor is None or slot is None or not (actor.is_owner or "messages.reply" in actor.permissions):
        return None
    if not slot["bookings"]:
        return []
    candidate = slot["bookings"][0]["application"]
    thread = session.execute(
        select(MessageThreads).where(
            MessageThreads.seasonId == slot["seasonId"],
            MessageThreads.candidateId == candidate["userId"],
        )
    ).scalar_one_or_none()
    if thread is None:
        return []
    rows = (
        session.execute(
            select(Messages)
            .where(Messages.threadId == thread.id, Messages.author != "BOT")
            .order_by(Messages.createdAt.desc())
            .limit(5)
        )
        .scalars()
        .all()
    )
    return [
        {
            "author": getattr(row.author, "value", row.author),
            "text": row.text,
            "createdAt": row.createdAt,
        }
        for row in reversed(rows)
    ]


# --- История оценок ---------------------------------------------------------


def review_history_text(history: dict[str, Any]) -> str:
    blocks: list[str] = []
    for stage in history.get("stages", []):
        lines = [str(stage["label"]).upper()]
        reviews = stage.get("reviews", [])
        if not reviews:
            lines.append("Оценок пока нет.")
        for review in reviews:
            lines.append("")
            lines.append(f"Мастер: {review['reviewer']}")
            percent = review.get("percent")
            percent_text = f" · {percent}%" if percent is not None else " · оценка не завершена"
            total = review.get("total")
            lines.append(f"Итог: {total if total is not None else '—'}/{review['max']}{percent_text}")
            for criterion in review.get("criteria", []):
                score = criterion.get("score")
                lines.append(f"• {criterion['title']}: {score if score is not None else '—'}/{criterion['max']}")
                if criterion.get("comment"):
                    lines.append(f"Комментарий к критерию: {criterion['comment']}")
            for marker in review.get("markers", []):
                lines.append(f"Маркер «{marker['title']}»: {marker['note']}")
            if review.get("comment"):
                lines.append(f"Общий комментарий: {review['comment']}")
        blocks.append("\n".join(lines))
    return "\n\n────────────────\n\n".join(blocks)


def bot_text_pages(text: str) -> list[str]:
    if not text:
        return ["Данных пока нет."]
    return [text[index : index + ACK_PAGE] for index in range(0, len(text), ACK_PAGE)] or ["Данных пока нет."]


def bot_review_history(session: Session, telegram_id: str, slot_id: str) -> dict[str, Any] | None:
    actor = _bot_actor(session, telegram_id)
    slot = load_bot_slot(session, telegram_id, slot_id)
    if actor is None or slot is None or not slot["bookings"]:
        return None
    application = slot["bookings"][0]["application"]
    history = load_review_history(session, application["id"], slot["seasonId"], actor)
    if not isinstance(history, dict):
        return None
    return {
        "name": _full_name(application),
        "pages": bot_text_pages(review_history_text(history)),
    }


# --- Черновики -------------------------------------------------------------


def draft_id(actor_id: str) -> str:
    return f"bot-interview:{actor_id}"


def _parse_expires(value: Any) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value
        return value.astimezone(UTC).replace(tzinfo=None)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed
    return parsed.astimezone(UTC).replace(tzinfo=None)


def get_bot_draft(session: Session, telegram_id: str, now: datetime | None = None) -> dict[str, Any] | None:
    actor = _bot_actor(session, telegram_id)
    if actor is None:
        return None
    row = session.get(Settings, draft_id(actor.id))
    if row is None or not isinstance(row.data, dict):
        return None
    draft = dict(row.data)
    if draft.get("kind") not in DRAFT_KINDS or not draft.get("token"):
        return None
    try:
        expires = _parse_expires(draft.get("expiresAt"))
    except Exception:
        return None
    if expires <= (now or utcnow()):
        return None
    return draft


def begin_bot_draft(
    session: Session,
    telegram_id: str,
    kind: str,
    slot_id: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    actor = _bot_actor(session, telegram_id)
    if actor is None or kind not in DRAFT_KINDS:
        return None
    now = now or utcnow()
    slot: dict[str, Any] | None = None
    if kind != "day":
        if not slot_id:
            return None
        slot = load_bot_slot(session, telegram_id, slot_id)
        if slot is None:
            return None
    if kind == "day" and not bot_can_manage_all(actor):
        return None
    if kind == "message":
        if not (actor.is_owner or "messages.reply" in actor.permissions):
            return None
        if not slot or not slot["bookings"]:
            return None
        if not slot["bookings"][0]["application"]["user"].get("telegramId"):
            return None
    data: dict[str, Any] = {
        "kind": kind,
        "token": secrets.token_hex(6),
        "expiresAt": (now + DRAFT_TTL).replace(microsecond=0, tzinfo=UTC).isoformat().replace("+00:00", "Z"),
    }
    if slot is not None:
        data["slotId"] = slot["id"]
        data["version"] = bot_slot_version(slot)
    row = session.get(Settings, draft_id(actor.id))
    if row is None:
        session.add(Settings(id=draft_id(actor.id), data=data, updatedAt=now))
    else:
        row.data, row.updatedAt = data, now
    session.commit()
    return data


def fill_bot_draft(
    session: Session, telegram_id: str, value: str, now: datetime | None = None
) -> dict[str, Any] | None:
    actor = _bot_actor(session, telegram_id)
    draft = get_bot_draft(session, telegram_id, now)
    if actor is None or draft is None:
        return None
    data = {**draft, "value": value, "token": secrets.token_hex(6)}
    result = session.execute(
        update(Settings)
        .where(
            Settings.id == draft_id(actor.id),
            Settings.data["token"].astext == str(draft["token"]),
        )
        .values(data=data, updatedAt=now or utcnow())
    )
    session.commit()
    return data if getattr(result, "rowcount", 0) else None


def clear_bot_draft(session: Session, telegram_id: str) -> None:
    actor = _bot_actor(session, telegram_id)
    if actor is not None:
        session.execute(delete(Settings).where(Settings.id == draft_id(actor.id)))
        session.commit()


def _fail(session: Session, message: str) -> dict[str, Any]:
    session.rollback()
    return {"ok": False, "message": message}


def confirm_bot_draft(session: Session, telegram_id: str, token: str, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    actor = _bot_actor(session, telegram_id)
    if actor is None:
        return {"ok": False, "message": "Доступ закрыт или нет права работать с собеседованиями."}
    _lock(session)
    row = session.get(Settings, draft_id(actor.id))
    if row is None or not isinstance(row.data, dict):
        return _fail(session, "Подтверждение устарело. Откройте карточку и начните заново.")
    draft = dict(row.data)
    if (
        draft.get("token") != token
        or draft.get("kind") not in DRAFT_KINDS
        or draft.get("kind") == "day"
        or not str(draft.get("value") or "").strip()
    ):
        return _fail(session, "Подтверждение устарело. Откройте карточку и начните заново.")
    try:
        expires = _parse_expires(draft.get("expiresAt"))
    except Exception:
        return _fail(session, "Подтверждение устарело. Откройте карточку и начните заново.")
    if expires <= now:
        return _fail(session, "Подтверждение устарело. Откройте карточку и начните заново.")
    value = str(draft.get("value") or "").strip()
    slot = load_bot_slot(session, telegram_id, str(draft.get("slotId") or ""))
    if slot is None or bot_slot_version(slot) != draft.get("version"):
        return _fail(session, "Собеседование или участник изменились. Откройте карточку заново.")
    notices: list[NotifyInput] = []
    if draft["kind"] == "message":
        if not (actor.is_owner or "messages.reply" in actor.permissions):
            return _fail(session, "Нет права писать участникам.")
        if not slot["bookings"]:
            return _fail(session, "Нет доступного участника или сообщение длиннее 3500 символов.")
        candidate = slot["bookings"][0]["application"]
        candidate_user = candidate["user"]
        if candidate_user.get("status") != "ACTIVE" or not candidate_user.get("telegramId") or len(value) > 3500:
            return _fail(session, "Нет доступного участника или сообщение длиннее 3500 символов.")
        thread = session.execute(
            select(MessageThreads).where(
                MessageThreads.seasonId == slot["seasonId"],
                MessageThreads.candidateId == candidate["userId"],
            )
        ).scalar_one_or_none()
        if thread is None:
            thread = MessageThreads(
                id=new_cuid(),
                seasonId=slot["seasonId"],
                candidateId=candidate["userId"],
                lastMessageAt=now,
                staffReadAt=now,
                createdAt=now,
            )
            session.add(thread)
            session.flush()
        message = Messages(
            id=new_cuid(),
            threadId=thread.id,
            author="STAFF",
            authorId=actor.id,
            via="TELEGRAM",
            text=value,
            createdAt=now,
        )
        session.add(message)
        thread.lastMessageAt, thread.staffReadAt = now, now
        write_audit(
            session,
            actor_id=actor.id,
            action="message.reply",
            entity_type="application",
            entity_id=candidate["id"],
            meta={"via": "TELEGRAM", "slotId": slot["id"], "messageId": message.id},
        )
        session.execute(delete(Settings).where(Settings.id == draft_id(actor.id)))
        notices.append(
            NotifyInput(
                user_id=candidate["userId"],
                category="MESSAGES",
                title="Сообщение от Школы Актива",
                body=value,
                url="/cabinet/messages",
                key=f"bot-interview-message:{message.id}",
            )
        )
        session.commit()
        notify(session, notices, NotifyOptions(urgent=True, now=now, deliver_at=now))
        return {
            "ok": True,
            "slotId": slot["id"],
            "message": "Сообщение сохранено. Доставка участнику поставлена в очередь Telegram.",
        }
    if slot["capacity"] != 1 or len(slot["interviewers"]) != 1:
        return _fail(session, "Изменять можно только слот с одним мастером и одним местом.")
    if as_utc(slot["startsAt"]) <= as_utc(now):
        return _fail(session, "Встреча уже началась. Её время и место не меняются; можно написать участнику.")
    slot_row = session.get(InterviewSlots, slot["id"])
    if slot_row is None:
        return _fail(session, "Собеседование или участник изменились. Откройте карточку заново.")
    master_id = slot["interviewers"][0]["id"]
    before = {
        "startsAt": slot_row.startsAt,
        "endsAt": slot_row.endsAt,
        "location": slot_row.location,
        "room": slot_row.room,
    }
    after: dict[str, Any] = {}
    if draft["kind"] == "time":
        try:
            start = as_utc(value).replace(tzinfo=None)
        except Exception:
            return _fail(session, "Выберите будущее время по Москве.")
        if start <= now:
            return _fail(session, "Выберите будущее время по Москве.")
        end = start + timedelta(minutes=45)
        master = session.get(Users, master_id)
        active_master = bool(
            master is not None
            and master.status == Userstatus.ACTIVE
            and (
                master.isOwner
                or session.execute(
                    select(func.count())
                    .select_from(UserRoles)
                    .join(Roles, Roles.id == UserRoles.roleId)
                    .where(
                        UserRoles.userId == master.id,
                        or_(
                            Roles.permissions.contains(["applications.review"]),
                            Roles.permissions.contains(["interviews.manage"]),
                        ),
                    )
                ).scalar_one()
                > 0
            )
        )
        if not active_master:
            return _fail(session, "Выберите действующего мастера отбора или ведущего собеседований.")
        conflict = session.execute(
            select(func.count())
            .select_from(SlotInterviewers)
            .join(InterviewSlots, InterviewSlots.id == SlotInterviewers.slotId)
            .where(
                SlotInterviewers.userId == master_id,
                InterviewSlots.id != slot["id"],
                InterviewSlots.archivedAt.is_(None),
                InterviewSlots.startsAt < end + timedelta(minutes=5),
                InterviewSlots.endsAt > start - timedelta(minutes=5),
            )
        ).scalar_one()
        if conflict:
            return _fail(
                session,
                "У этого мастера уже есть собеседование в выбранное время или нет перерыва 5 минут. "
                "Выберите другое время или другого мастера.",
            )
        if start == slot_row.startsAt:
            return _fail(session, "Значение не изменилось.")
        slot_row.startsAt, slot_row.endsAt = start, end
        after = {"startsAt": start, "endsAt": end}
        active_bookings = list(
            session.execute(
                select(InterviewBookings).where(
                    InterviewBookings.slotId == slot_row.id,
                    InterviewBookings.cancelledAt.is_(None),
                )
            )
            .scalars()
            .all()
        )
        if active_bookings:
            for booking in active_bookings:
                booking.cancelledAt = now
            for booking in active_bookings:
                session.add(
                    InterviewBookings(
                        id=new_cuid(),
                        slotId=slot_row.id,
                        applicationId=booking.applicationId,
                        createdAt=now,
                    )
                )
    elif draft["kind"] == "room":
        if len(value) > 100:
            return _fail(session, "Аудитория — не длиннее 100 символов.")
        room = None if value == "-" else value
        if room == slot_row.room:
            return _fail(session, "Значение не изменилось.")
        slot_row.room = room
        after = {"room": room}
    else:
        if not value or len(value) > 300:
            return _fail(session, "Корпус — от 1 до 300 символов.")
        if value == slot_row.location:
            return _fail(session, "Значение не изменилось.")
        slot_row.location = value
        after = {"location": value}
    participants = [_full_name(booking["application"]) for booking in slot["bookings"]]
    application_ids = [booking["application"]["id"] for booking in slot["bookings"]]
    write_audit(
        session,
        actor_id=actor.id,
        action="interview.bot_update",
        entity_type="slot",
        entity_id=slot_row.id,
        meta={
            "via": "TELEGRAM",
            "kind": draft["kind"],
            "before": before,
            "after": after,
            "applicationIds": application_ids,
            "participants": participants,
            "masters": [item["name"] for item in slot["interviewers"]],
        },
    )
    next_start = slot_row.startsAt
    next_end = slot_row.endsAt
    next_room = slot_row.room
    next_location = slot_row.location
    place_old = (
        f"{slot['location']}, аудитория {slot['room']}"
        if slot.get("room")
        else f"{slot['location']} — аудиторию сообщим дополнительно"
    )
    place_new = (
        f"{next_location}, аудитория {next_room}" if next_room else f"{next_location} — аудиторию сообщим дополнительно"
    )
    body = (
        f"Было: {_when(slot['startsAt'])}, {place_old}.\n"
        f"Теперь: {_when(next_start)}–{bot_time(next_end)}, {place_new}. "
        "Время московское. Лимит самостоятельной перезаписи не изменился."
    )
    for booking in slot["bookings"]:
        notices.append(
            NotifyInput(
                user_id=booking["application"]["userId"],
                category="SELECTION",
                title="Организатор изменил собеседование",
                body=body,
                url="/cabinet/interview",
                key=f"bot-interview-update:{token}:{booking['id']}",
            )
        )
    for interviewer in slot["interviewers"]:
        notices.append(
            NotifyInput(
                user_id=interviewer["id"],
                category="SYSTEM",
                title="Изменено собеседование",
                body=f"{', '.join(participants) or 'Свободный слот'}\n{body}",
                url=f"/staff/interviews?botSlot={slot['id']}",
                key=f"bot-interview-update:{token}:{slot['id']}",
            )
        )
    session.execute(delete(Settings).where(Settings.id == draft_id(actor.id)))
    session.commit()
    notify(session, notices, NotifyOptions(urgent=True, now=now, deliver_at=now))
    return {
        "ok": True,
        "slotId": slot["id"],
        "message": "Изменение сохранено в журнале. Уведомления поставлены в очередь.",
    }


# --- Анонс записи через бота ------------------------------------------------


def _announcement_audience(session: Session, season_id: str, now: datetime) -> list[str]:
    key = f"interview-bot-access:{season_id}"
    active_future = exists().where(
        InterviewBookings.applicationId == Applications.id,
        InterviewBookings.cancelledAt.is_(None),
        InterviewSlots.id == InterviewBookings.slotId,
        InterviewSlots.startsAt > now,
    )
    rows = (
        session.execute(
            select(Applications.userId)
            .join(Users, Users.id == Applications.userId)
            .join(AssessmentInvites, AssessmentInvites.applicationId == Applications.id)
            .where(
                Applications.seasonId == season_id,
                Applications.status == "SUBMITTED",
                AssessmentInvites.attended.is_(True),
                ~exists().where(
                    StageDecisions.applicationId == Applications.id,
                    StageDecisions.stageKind == "INTERVIEW",
                    StageDecisions.publishedAt.is_not(None),
                ),
                Users.status == Userstatus.ACTIVE,
                Users.telegramId.is_not(None),
                ~exists().where(UserRoles.userId == Users.id),
                ~exists().where(Notifications.userId == Users.id, Notifications.key == key),
                or_(
                    ~exists().where(InterviewBookings.applicationId == Applications.id),
                    active_future,
                ),
            )
        )
        .scalars()
        .all()
    )
    return [str(user_id) for user_id in rows]


def preview_bot_announcement(session: Session, season_id: str, now: datetime | None = None) -> int:
    return len(_announcement_audience(session, season_id, now or utcnow()))


def send_bot_announcement(session: Session, season_id: str, actor_id: str, now: datetime | None = None) -> int:
    now = now or utcnow()
    people = _announcement_audience(session, season_id, now)
    key = f"interview-bot-access:{season_id}"
    created = notify(
        session,
        [
            NotifyInput(
                user_id=user_id,
                category="SELECTION",
                title="Запись на собеседование в боте",
                body=BOT_ANNOUNCEMENT,
                url="/cabinet/interview",
                key=key,
            )
            for user_id in people
        ],
        NotifyOptions(urgent=True, now=now, deliver_at=now),
    )
    write_audit(
        session,
        actor_id=actor_id,
        action="interview.bot_announcement",
        entity_type="season",
        entity_id=season_id,
        meta={"requested": len(people), "created": created},
    )
    session.commit()
    return created
