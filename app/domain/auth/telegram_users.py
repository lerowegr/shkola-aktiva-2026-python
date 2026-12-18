"""Человек по его Telegram.

Незнакомый Telegram — новый кандидат: регистрация на ША и есть первый вход.
Имя берётся при создании и больше не затирается, ник обновляется всегда.
Upsert идёт по уникальному telegramId, а не «найти, потом создать».
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.auth.telegram_init_data import TelegramWebAppUser
from app.models import TelegramLinkCodes, TelegramLoginCodes, UserRoles, Users, Userstatus


def _upsert(session: Session, tg: TelegramWebAppUser) -> tuple[str, str]:
    now = utcnow()
    statement = (
        insert(Users)
        .values(
            id=new_cuid(),
            telegramId=tg.id,
            telegramUsername=tg.username,
            firstName=tg.first_name,
            lastName=tg.last_name,
            updatedAt=now,
        )
        .on_conflict_do_update(
            index_elements=[Users.telegramId],
            set_={"telegramUsername": tg.username},
        )
        .returning(Users.id, Users.status)
    )
    row = session.execute(statement).one()
    return str(row[0]), row[1].value if hasattr(row[1], "value") else str(row[1])


def _claim_invited_staff(session: Session, telegram_id: str, username: str | None) -> None:
    if not username:
        return
    already = session.execute(select(Users.id).where(Users.telegramId == telegram_id)).scalar_one_or_none()
    if already:
        return
    invited = session.execute(
        select(Users.id)
        .where(
            Users.telegramId.is_(None),
            func.lower(Users.telegramUsername) == username.lower(),
            exists().where(UserRoles.userId == Users.id),
        )
        .limit(1)
    ).scalar_one_or_none()
    if not invited:
        return
    try:
        with session.begin_nested():
            session.execute(
                update(Users).where(Users.id == invited, Users.telegramId.is_(None)).values(telegramId=telegram_id)
            )
    except Exception:
        # Одновременный вход уже занял этот Telegram — остаётся обычный upsert.
        pass


def upsert_telegram_user(session: Session, tg: TelegramWebAppUser) -> tuple[str, str]:
    _claim_invited_staff(session, tg.id, tg.username)
    return _upsert(session, tg)


@dataclass(frozen=True)
class ConfirmResult:
    ok: bool
    user_id: str = ""
    reason: str = ""


def confirm_login_code(session: Session, code: str, tg: TelegramWebAppUser) -> ConfirmResult:
    row = session.execute(
        select(TelegramLoginCodes.expiresAt, TelegramLoginCodes.consumedAt).where(TelegramLoginCodes.code == code)
    ).first()
    if row is None or row.consumedAt is not None or row.expiresAt < utcnow():
        return ConfirmResult(ok=False, reason="stale")

    user_id, status = upsert_telegram_user(session, tg)
    if status == "BLOCKED":
        return ConfirmResult(ok=False, reason="blocked")

    session.execute(
        update(TelegramLoginCodes).where(TelegramLoginCodes.code == code).values(telegramId=tg.id, userId=user_id)
    )
    return ConfirmResult(ok=True, user_id=user_id)


@dataclass(frozen=True)
class LinkResult:
    ok: bool
    name: str | None = None
    reason: str = ""


def link_telegram(session: Session, code: str, tg: TelegramWebAppUser) -> LinkResult:
    row = session.execute(
        select(TelegramLinkCodes, Users)
        .join(Users, Users.id == TelegramLinkCodes.userId)
        .where(TelegramLinkCodes.code == code)
    ).first()
    if row is None:
        return LinkResult(ok=False, reason="stale")
    link_code, user = row
    if link_code.consumedAt is not None or link_code.expiresAt < utcnow():
        return LinkResult(ok=False, reason="stale")
    if user.status == Userstatus.BLOCKED:
        return LinkResult(ok=False, reason="blocked")

    if user.telegramId != tg.id:
        owner = session.execute(select(Users.id).where(Users.telegramId == tg.id)).scalar_one_or_none()
        if owner and owner != link_code.userId:
            return LinkResult(ok=False, reason="taken")

    result = session.execute(
        update(TelegramLinkCodes)
        .where(TelegramLinkCodes.code == code, TelegramLinkCodes.consumedAt.is_(None))
        .values(consumedAt=utcnow())
    )
    changed = result.rowcount if isinstance(result, CursorResult) else 0
    if not changed:
        return LinkResult(ok=False, reason="stale")

    session.execute(
        update(Users).where(Users.id == link_code.userId).values(telegramId=tg.id, telegramUsername=tg.username)
    )
    return LinkResult(ok=True, name=user.firstName)
