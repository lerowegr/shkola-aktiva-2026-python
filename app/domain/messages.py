"""Переписка кандидата с организаторами, входящие бота и пуши."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, exists, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.auth.telegram_init_data import TelegramWebAppUser
from app.domain.auth.telegram_users import upsert_telegram_user
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.users.actor import display_name
from app.models import (
    Applications,
    InterviewBookings,
    InterviewSlots,
    Messages,
    MessageThreads,
    Notifications,
    PushSubscriptions,
    Roles,
    Seasons,
    SlotInterviewers,
    UserRoles,
    Users,
    Userstatus,
)

MESSAGE_MAX = 4000
PREVIEW_MAX = 140
ACK_EVERY = timedelta(minutes=30)
ACK_TEXT = "Спасибо, сообщение получили — организаторы ответят здесь же."
NAMED_RECIPIENTS = {"мария новоселова", "катерина кизяева", "лера полякова"}


def preview(text: str) -> str:
    return f"{text[:PREVIEW_MAX]}…" if len(text) > PREVIEW_MAX else text


def _current_season(session: Session) -> Seasons | None:
    return session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()


def thread_for(session: Session, season_id: str, candidate_id: str) -> MessageThreads:
    thread = session.execute(
        select(MessageThreads).where(MessageThreads.seasonId == season_id, MessageThreads.candidateId == candidate_id)
    ).scalar_one_or_none()
    if thread is not None:
        return thread
    now = utcnow()
    session.execute(
        insert(MessageThreads)
        .values(
            id=new_cuid(),
            seasonId=season_id,
            candidateId=candidate_id,
            lastMessageAt=now,
            createdAt=now,
        )
        .on_conflict_do_nothing(index_elements=[MessageThreads.seasonId, MessageThreads.candidateId])
    )
    session.flush()
    return session.execute(
        select(MessageThreads).where(MessageThreads.seasonId == season_id, MessageThreads.candidateId == candidate_id)
    ).scalar_one()


def _notify_candidate(session: Session, thread_id: str, text: str) -> None:
    thread = session.get(MessageThreads, thread_id)
    if thread is None:
        return
    notify(
        session,
        [
            NotifyInput(
                user_id=thread.candidateId,
                category="MESSAGES",
                title="Сообщение от Школы Актива",
                body=text[:1500],
                url="/cabinet/messages",
            )
        ],
    )


def _notify_staff_recipients(session: Session, thread_id: str, text: str, now: datetime) -> None:
    row = session.execute(
        select(MessageThreads, Users)
        .join(Users, Users.id == MessageThreads.candidateId)
        .where(MessageThreads.id == thread_id)
    ).first()
    if row is None:
        return
    thread, candidate = row
    booking_rows = session.execute(
        select(SlotInterviewers.userId, InterviewBookings.slotId)
        .join(InterviewBookings, InterviewBookings.slotId == SlotInterviewers.slotId)
        .join(InterviewSlots, InterviewSlots.id == InterviewBookings.slotId)
        .join(Applications, Applications.id == InterviewBookings.applicationId)
        .where(
            Applications.userId == thread.candidateId,
            Applications.seasonId == thread.seasonId,
            InterviewBookings.cancelledAt.is_(None),
            InterviewSlots.archivedAt.is_(None),
        )
        .order_by(InterviewBookings.createdAt)
    ).all()
    interview_slots: dict[str, str] = {}
    for user_id, slot_id in booking_rows:
        interview_slots[str(user_id)] = str(slot_id)

    staff_rows = session.execute(
        select(Users.id, Users.firstName, Users.lastName, Users.isOwner).where(
            Users.status == Userstatus.ACTIVE,
            or_(
                Users.isOwner.is_(True),
                exists().where(
                    UserRoles.userId == Users.id,
                    Roles.id == UserRoles.roleId,
                    Roles.permissions.contains(["messages.reply"]),
                ),
            ),
        )
    ).all()
    staff_ids = [str(item.id) for item in staff_rows]
    slug_rows = (
        session.execute(
            select(UserRoles.userId, Roles.slug)
            .join(Roles, Roles.id == UserRoles.roleId)
            .where(UserRoles.userId.in_(staff_ids or [""]))
        ).all()
        if staff_ids
        else []
    )
    slugs: dict[str, set[str]] = {}
    for user_id, slug in slug_rows:
        slugs.setdefault(str(user_id), set()).add(str(slug))

    recipients = set(interview_slots)
    for staff_id, first_name, last_name, is_owner in staff_rows:
        sid = str(staff_id)
        normalized = f"{first_name or ''} {last_name or ''}".strip().lower().replace("ё", "е")
        if is_owner or "admin" in slugs.get(sid, set()) or normalized in NAMED_RECIPIENTS:
            recipients.add(sid)
    if not recipients:
        return
    candidate_name = display_name(candidate)
    inputs = [
        NotifyInput(
            user_id=recipient,
            category="MESSAGES",
            title=f"{candidate_name} написал(а)",
            body=text[:3500] if recipient in interview_slots else preview(text),
            url=(
                f"/staff/interviews?botSlot={interview_slots[recipient]}"
                if recipient in interview_slots
                else f"/staff/messages?thread={thread_id}"
            ),
        )
        for recipient in sorted(recipients)
    ]
    options = NotifyOptions(urgent=True, now=now, deliver_at=now) if interview_slots else NotifyOptions()
    notify(session, inputs, options)


def post_message(
    session: Session,
    *,
    thread_id: str,
    author: str,
    author_id: str | None,
    text: str,
    via: str,
    now: datetime | None = None,
) -> Messages:
    clean = text.strip()[:MESSAGE_MAX]
    now = now or utcnow()
    message = Messages(
        id=new_cuid(),
        threadId=thread_id,
        author=author,
        authorId=author_id,
        text=clean,
        via=via,
        createdAt=now,
    )
    session.add(message)
    thread = session.get(MessageThreads, thread_id)
    if thread is not None:
        thread.lastMessageAt = now
        if author == "STAFF":
            thread.staffReadAt = now
        elif author == "CANDIDATE":
            thread.candidateReadAt = now
    session.commit()
    if author == "STAFF":
        _notify_candidate(session, thread_id, clean)
    elif author == "CANDIDATE":
        _notify_staff_recipients(session, thread_id, clean, now)
    return message


def mark_thread_read(session: Session, thread_id: str, side: str, now: datetime | None = None) -> None:
    thread = session.get(MessageThreads, thread_id)
    if thread is None:
        return
    now = now or utcnow()
    if side == "staff":
        thread.staffReadAt = now
    else:
        thread.candidateReadAt = now
    session.flush()


def is_unread(thread: MessageThreads, side: str) -> bool:
    read_at = thread.staffReadAt if side == "staff" else thread.candidateReadAt
    return read_at is None or thread.lastMessageAt > read_at


def load_messages(session: Session, thread_id: str) -> list[dict[str, Any]]:
    rows = (
        session.execute(select(Messages).where(Messages.threadId == thread_id).order_by(Messages.createdAt).limit(500))
        .scalars()
        .all()
    )
    author_ids = {row.authorId for row in rows if row.authorId}
    authors = (
        {user.id: user for user in session.execute(select(Users).where(Users.id.in_(author_ids))).scalars().all()}
        if author_ids
        else {}
    )
    return [
        {
            "id": row.id,
            "author": getattr(row.author, "value", row.author),
            "authorName": display_name(authors[row.authorId]) if row.authorId in authors else None,
            "text": row.text,
            "via": getattr(row.via, "value", row.via),
            "createdAt": row.createdAt,
        }
        for row in rows
    ]


def _application_for(session: Session, season_id: str, user_id: str) -> Applications | None:
    return session.execute(
        select(Applications).where(Applications.seasonId == season_id, Applications.userId == user_id).limit(1)
    ).scalar_one_or_none()


def _candidate_name(application: Applications | None, user: Users) -> str:
    if application is not None and application.lastName:
        return (
            " ".join(part for part in (application.lastName, application.firstName, application.middleName) if part)
            or "Без имени"
        )
    return display_name(user)


def _initials(application: Applications | None, name: str) -> str:
    if application is not None and application.lastName:
        value = ((application.lastName or "")[:1] + (application.firstName or "")[:1]).upper()
        return value or "?"
    return name[:2].upper() or "?"


def list_threads(session: Session, season_id: str, query: str = "") -> dict[str, Any]:
    rows = session.execute(
        select(MessageThreads, Users)
        .join(Users, Users.id == MessageThreads.candidateId)
        .where(
            MessageThreads.seasonId == season_id,
            exists().where(Messages.threadId == MessageThreads.id),
        )
        .order_by(MessageThreads.lastMessageAt.desc())
    ).all()
    result: list[dict[str, Any]] = []
    for thread, user in rows:
        application = _application_for(session, season_id, user.id)
        last = session.execute(
            select(Messages)
            .where(Messages.threadId == thread.id, Messages.author != "BOT")
            .order_by(Messages.createdAt.desc())
            .limit(1)
        ).scalar_one_or_none()
        last_author = getattr(last.author, "value", last.author) if last is not None else "CANDIDATE"
        last_text = preview(last.text) if last is not None else ""
        status = "none"
        if application is not None:
            status = "submitted" if getattr(application.status, "value", application.status) == "SUBMITTED" else "draft"
        name = _candidate_name(application, user)
        unread = bool(
            last is not None
            and last_author == "CANDIDATE"
            and (thread.staffReadAt is None or last.createdAt > thread.staffReadAt)
        )
        result.append(
            {
                "id": thread.id,
                "name": name,
                "initials": _initials(application, name),
                "telegramUsername": user.telegramUsername,
                "applicationStatus": status,
                "lastText": last_text,
                "lastAuthor": last_author,
                "lastMessageAt": thread.lastMessageAt,
                "unread": unread,
            }
        )
    unread_count = sum(1 for row in result if row["unread"])
    needle = query.strip().lower().lstrip("@")
    filtered = (
        [
            row
            for row in result
            if needle in str(row["name"]).lower() or needle in str(row["telegramUsername"] or "").lower()
        ]
        if needle
        else result
    )
    return {"rows": filtered, "unread": unread_count}


def staff_thread(session: Session, thread_id: str, viewer_id: str | None = None) -> dict[str, Any] | None:
    row = session.execute(
        select(MessageThreads, Users)
        .join(Users, Users.id == MessageThreads.candidateId)
        .where(MessageThreads.id == thread_id)
    ).first()
    if row is None:
        return None
    thread, user = row
    now = utcnow()
    if viewer_id is not None:
        mark_thread_read(session, thread.id, "staff", now)
        session.execute(
            update(Notifications)
            .where(
                Notifications.userId == viewer_id,
                Notifications.url == f"/staff/messages?thread={thread.id}",
                Notifications.readAt.is_(None),
            )
            .values(readAt=now)
        )
        session.commit()
    application = _application_for(session, thread.seasonId, user.id)
    return {
        "id": thread.id,
        "name": _candidate_name(application, user),
        "telegramUsername": user.telegramUsername,
        "hasTelegram": user.telegramId is not None,
        "application": (
            {
                "id": application.id,
                "status": getattr(application.status, "value", application.status),
            }
            if application is not None
            else None
        ),
        "messages": load_messages(session, thread.id),
    }


def open_thread_for_application(session: Session, season_id: str, application_id: str) -> dict[str, Any]:
    application = session.execute(
        select(Applications).where(Applications.id == application_id, Applications.seasonId == season_id)
    ).scalar_one_or_none()
    if application is None:
        return {"ok": False, "message": "Анкета не найдена — обновите страницу."}
    thread = thread_for(session, season_id, application.userId)
    session.commit()
    return {"ok": True, "threadId": thread.id}


def send_staff_message(session: Session, thread_id: str, author_id: str, text: str) -> dict[str, Any]:
    clean = text.strip()
    if not clean:
        return {"ok": False, "message": "Напишите сообщение."}
    if len(clean) > MESSAGE_MAX:
        return {"ok": False, "message": f"Не длиннее {MESSAGE_MAX} знаков."}
    thread = session.get(MessageThreads, thread_id)
    if thread is None:
        return {"ok": False, "message": "Переписка не найдена — обновите страницу."}
    post_message(
        session,
        thread_id=thread.id,
        author="STAFF",
        author_id=author_id,
        text=clean,
        via="SITE",
    )
    return {"ok": True}


def send_cabinet_message(session: Session, season_id: str, user_id: str, text: str) -> dict[str, Any]:
    clean = text.strip()
    if not clean:
        return {"ok": False, "message": "Напишите сообщение."}
    if len(clean) > MESSAGE_MAX:
        return {"ok": False, "message": f"Не длиннее {MESSAGE_MAX} знаков."}
    thread = thread_for(session, season_id, user_id)
    post_message(
        session,
        thread_id=thread.id,
        author="CANDIDATE",
        author_id=user_id,
        text=clean,
        via="SITE",
    )
    return {"ok": True}


def cabinet_messages(session: Session, user_id: str, has_telegram: bool) -> dict[str, Any]:
    season = _current_season(session)
    if season is None:
        return {"messages": [], "telegram": has_telegram}
    thread = session.execute(
        select(MessageThreads).where(MessageThreads.seasonId == season.id, MessageThreads.candidateId == user_id)
    ).scalar_one_or_none()
    if thread is None:
        return {"messages": [], "telegram": has_telegram}
    now = utcnow()
    mark_thread_read(session, thread.id, "candidate", now)
    session.execute(
        update(Notifications)
        .where(
            Notifications.userId == user_id,
            Notifications.category == "MESSAGES",
            Notifications.readAt.is_(None),
        )
        .values(readAt=now)
    )
    session.commit()
    return {"messages": load_messages(session, thread.id), "telegram": has_telegram}


def receive_from_telegram(
    session: Session, tg: TelegramWebAppUser, text: str, now: datetime | None = None
) -> dict[str, Any]:
    now = now or utcnow()
    season = _current_season(session)
    if season is None:
        return {"ok": False, "reply": "Отбор ещё не начался — напишите чуть позже."}
    user_id, status = upsert_telegram_user(session, tg)
    if status == "BLOCKED":
        session.rollback()
        return {"ok": False, "reply": "Доступ закрыт. Если это ошибка — напишите организаторам."}
    thread = thread_for(session, season.id, user_id)
    post_message(
        session,
        thread_id=thread.id,
        author="CANDIDATE",
        author_id=user_id,
        text=text,
        via="TELEGRAM",
        now=now,
    )
    recent = session.execute(
        select(Messages.id)
        .where(
            Messages.threadId == thread.id,
            Messages.author == "BOT",
            Messages.createdAt > now - ACK_EVERY,
        )
        .limit(1)
    ).scalar_one_or_none()
    if recent is not None:
        return {"ok": True, "reply": None}
    post_message(
        session,
        thread_id=thread.id,
        author="BOT",
        author_id=None,
        text=ACK_TEXT,
        via="TELEGRAM",
        now=now,
    )
    return {"ok": True, "reply": ACK_TEXT}


def subscribe_push(
    session: Session,
    user_id: str,
    endpoint: str,
    p256dh: str,
    auth_key: str,
    user_agent: str | None,
) -> dict[str, Any]:
    agent = (user_agent or "").strip()[:300] or None
    row = session.execute(select(PushSubscriptions).where(PushSubscriptions.endpoint == endpoint)).scalar_one_or_none()
    if row is None:
        session.add(
            PushSubscriptions(
                id=new_cuid(),
                userId=user_id,
                endpoint=endpoint,
                p256dh=p256dh,
                auth=auth_key,
                userAgent=agent,
                createdAt=utcnow(),
            )
        )
    else:
        row.userId, row.p256dh, row.auth = user_id, p256dh, auth_key
    session.commit()
    return {"ok": True, "message": "Уведомления на этом устройстве включены."}


def unsubscribe_push(session: Session, user_id: str, endpoint: str) -> dict[str, Any]:
    session.execute(
        delete(PushSubscriptions).where(PushSubscriptions.endpoint == endpoint, PushSubscriptions.userId == user_id)
    )
    session.commit()
    return {"ok": True, "message": "Уведомления на этом устройстве выключены."}
