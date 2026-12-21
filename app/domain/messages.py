"""Переписка кандидатов с организаторами и пуши."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.auth.telegram_init_data import TelegramWebAppUser
from app.domain.auth.telegram_users import upsert_telegram_user
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.users.actor import display_name
from app.models import (
    Messages,
    MessageThreads,
    PushSubscriptions,
    Roles,
    Seasons,
    UserRoles,
    Users,
    Userstatus,
)


def _current_season(session: Session) -> Seasons | None:
    return session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()


def receive_from_telegram(session: Session, tg: TelegramWebAppUser, text: str) -> dict[str, Any]:
    user_id, status = upsert_telegram_user(session, tg)
    if status == "BLOCKED":
        session.rollback()
        return {"reply": "Доступ закрыт. Если это ошибка — напишите организаторам."}
    season = _current_season(session)
    if season is None:
        session.rollback()
        return {"reply": "Приём сообщений пока не открыт."}
    clean = text.strip()[:4000]
    if not clean:
        session.rollback()
        return {"reply": ""}
    thread = session.execute(
        select(MessageThreads).where(MessageThreads.seasonId == season.id, MessageThreads.candidateId == user_id)
    ).scalar_one_or_none()
    if thread is None:
        thread = MessageThreads(
            id=new_cuid(), seasonId=season.id, candidateId=user_id, lastMessageAt=utcnow(), createdAt=utcnow()
        )
        session.add(thread)
        session.flush()
    message = Messages(
        id=new_cuid(),
        threadId=thread.id,
        author="CANDIDATE",
        authorId=user_id,
        via="TELEGRAM",
        text=clean,
        createdAt=utcnow(),
    )
    session.add(message)
    thread.lastMessageAt = utcnow()
    thread.candidateReadAt = utcnow()
    session.flush()

    staff_ids = set(
        session.execute(
            select(UserRoles.userId)
            .join(Roles, Roles.id == UserRoles.roleId)
            .join(Users, Users.id == UserRoles.userId)
            .where(Users.status == Userstatus.ACTIVE, Roles.permissions.contains(["messages.reply"]))
        )
        .scalars()
        .all()
    )
    notify(
        session,
        [
            NotifyInput(
                user_id=staff_id,
                category="MESSAGES",
                title="Новое сообщение кандидата",
                body=clean[:500],
                url="/staff/messages",
                key=f"message:{message.id}:{staff_id}",
            )
            for staff_id in staff_ids
        ],
        NotifyOptions(urgent=True),
    )
    session.commit()
    return {"reply": ""}


def _thread_for_candidate(session: Session, season_id: str, user_id: str) -> MessageThreads:
    thread = session.execute(
        select(MessageThreads).where(MessageThreads.seasonId == season_id, MessageThreads.candidateId == user_id)
    ).scalar_one_or_none()
    if thread is None:
        thread = MessageThreads(
            id=new_cuid(), seasonId=season_id, candidateId=user_id, lastMessageAt=utcnow(), createdAt=utcnow()
        )
        session.add(thread)
        session.flush()
    return thread


def cabinet_messages(session: Session, season_id: str, user_id: str) -> dict[str, Any]:
    thread = _thread_for_candidate(session, season_id, user_id)
    rows = (
        session.execute(select(Messages).where(Messages.threadId == thread.id).order_by(Messages.createdAt))
        .scalars()
        .all()
    )
    thread.candidateReadAt = utcnow()
    session.commit()
    return {
        "messages": [
            {
                "id": m.id,
                "author": getattr(m.author, "value", m.author),
                "text": m.text,
                "via": getattr(m.via, "value", m.via),
                "createdAt": m.createdAt,
            }
            for m in rows
        ]
    }


def send_cabinet_message(session: Session, season_id: str, user_id: str, text: str) -> dict[str, Any]:
    clean = text.strip()[:4000]
    if not clean:
        return {"ok": False, "message": "Напишите сообщение."}
    thread = _thread_for_candidate(session, season_id, user_id)
    message = Messages(
        id=new_cuid(),
        threadId=thread.id,
        author="CANDIDATE",
        authorId=user_id,
        via="SITE",
        text=clean,
        createdAt=utcnow(),
    )
    session.add(message)
    thread.lastMessageAt, thread.candidateReadAt = utcnow(), utcnow()
    session.commit()
    staff_ids = set(
        session.execute(
            select(UserRoles.userId)
            .join(Roles, Roles.id == UserRoles.roleId)
            .where(Roles.permissions.contains(["messages.reply"]))
        )
        .scalars()
        .all()
    )
    notify(
        session,
        [
            NotifyInput(
                user_id=staff_id,
                category="MESSAGES",
                title="Новое сообщение кандидата",
                body=clean[:500],
                url="/staff/messages",
                key=f"message:{message.id}:{staff_id}",
            )
            for staff_id in staff_ids
        ],
        NotifyOptions(urgent=True),
    )
    return {"ok": True, "message": "Сообщение отправлено."}


def staff_threads(session: Session, season_id: str) -> list[dict[str, Any]]:
    rows = session.execute(
        select(MessageThreads, Users)
        .join(Users, Users.id == MessageThreads.candidateId)
        .where(MessageThreads.seasonId == season_id)
        .order_by(MessageThreads.lastMessageAt.desc())
    ).all()
    result: list[dict[str, Any]] = []
    for thread, user in rows:
        last = session.execute(
            select(Messages).where(Messages.threadId == thread.id).order_by(Messages.createdAt.desc()).limit(1)
        ).scalar_one_or_none()
        unread = bool(
            last is not None
            and getattr(last.author, "value", last.author) != "STAFF"
            and (thread.staffReadAt is None or thread.lastMessageAt > thread.staffReadAt)
        )
        result.append(
            {
                "id": thread.id,
                "candidateId": user.id,
                "name": display_name(user),
                "lastMessage": last.text if last is not None else "",
                "lastMessageAt": thread.lastMessageAt,
                "unread": unread,
            }
        )
    return result


def staff_thread(session: Session, season_id: str, thread_id: str) -> dict[str, Any] | None:
    row = session.execute(
        select(MessageThreads, Users)
        .join(Users, Users.id == MessageThreads.candidateId)
        .where(MessageThreads.id == thread_id, MessageThreads.seasonId == season_id)
    ).first()
    if row is None:
        return None
    thread, user = row
    rows = (
        session.execute(select(Messages).where(Messages.threadId == thread.id).order_by(Messages.createdAt))
        .scalars()
        .all()
    )
    return {
        "id": thread.id,
        "candidate": {
            "id": user.id,
            "name": display_name(user),
            "faculty": user.faculty,
            "telegramUsername": user.telegramUsername,
        },
        "messages": [
            {
                "id": m.id,
                "author": getattr(m.author, "value", m.author),
                "text": m.text,
                "via": getattr(m.via, "value", m.via),
                "createdAt": m.createdAt,
            }
            for m in rows
        ],
    }


def open_thread(session: Session, season_id: str, thread_id: str) -> bool:
    thread = session.execute(
        select(MessageThreads).where(MessageThreads.id == thread_id, MessageThreads.seasonId == season_id)
    ).scalar_one_or_none()
    if thread is None:
        return False
    thread.staffReadAt = utcnow()
    session.commit()
    return True


def send_staff_message(session: Session, season_id: str, thread_id: str, author_id: str, text: str) -> dict[str, Any]:
    clean = text.strip()[:4000]
    if not clean:
        return {"ok": False, "message": "Напишите сообщение."}
    thread = session.execute(
        select(MessageThreads).where(MessageThreads.id == thread_id, MessageThreads.seasonId == season_id)
    ).scalar_one_or_none()
    if thread is None:
        return {"ok": False, "message": "Диалог не найден."}
    message = Messages(
        id=new_cuid(),
        threadId=thread.id,
        author="STAFF",
        authorId=author_id,
        via="SITE",
        text=clean,
        createdAt=utcnow(),
    )
    session.add(message)
    thread.lastMessageAt, thread.staffReadAt = utcnow(), utcnow()
    session.flush()
    notify(
        session,
        [
            NotifyInput(
                user_id=thread.candidateId,
                category="MESSAGES",
                title="Сообщение от Школы Актива",
                body=clean[:500],
                url="/cabinet/messages",
                key=f"message:{message.id}",
            )
        ],
        NotifyOptions(urgent=True),
    )
    return {"ok": True, "message": "Сообщение отправлено."}


def subscribe_push(
    session: Session, user_id: str, endpoint: str, p256dh: str, auth_key: str, user_agent: str | None
) -> None:
    row = session.execute(select(PushSubscriptions).where(PushSubscriptions.endpoint == endpoint)).scalar_one_or_none()
    if row is None:
        session.add(
            PushSubscriptions(
                id=new_cuid(),
                userId=user_id,
                endpoint=endpoint,
                p256dh=p256dh,
                auth=auth_key,
                userAgent=user_agent,
                createdAt=utcnow(),
            )
        )
    else:
        row.userId, row.p256dh, row.auth, row.userAgent = user_id, p256dh, auth_key, user_agent
    session.commit()


def unsubscribe_push(session: Session, user_id: str, endpoint: str) -> None:
    row = session.execute(
        select(PushSubscriptions).where(PushSubscriptions.endpoint == endpoint, PushSubscriptions.userId == user_id)
    ).scalar_one_or_none()
    if row is not None:
        session.delete(row)
        session.commit()
