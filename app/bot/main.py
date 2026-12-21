# ruff: noqa
# mypy: ignore-errors
"""Telegram-бот: вход, пароль, приём скана, сообщения, мастер и кандидат."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ids import new_cuid
from app.core.time import msk_day_key, msk_format, utcnow
from app.db.session import get_session_factory
from app.domain.auth.telegram_init_data import TelegramWebAppUser
from app.domain.auth.telegram_users import confirm_login_code, link_telegram
from app.domain.auth.temp_password import issue_temp_password
from app.domain.interviews import _lock, book_slot, interview_place, load_interview
from app.domain.messages import receive_from_telegram
from app.domain.notifications.notify import NotifyInput, NotifyOptions, notify
from app.domain.participation import can_receive_scan, save_consent_scan
from app.domain.permissions import can
from app.domain.users.actor import CurrentUser, load_user
from app.models import (
    Applications,
    InterviewBookings,
    InterviewSlots,
    Settings,
    SlotInterviewers,
    Users,
    Userstatus,
)

logger = logging.getLogger("sha.bot")
router = Router()

DRAFT_TTL = timedelta(minutes=15)


def _user(tg: Any) -> TelegramWebAppUser:
    return TelegramWebAppUser(
        id=str(tg.id),
        first_name=getattr(tg, "first_name", None),
        last_name=getattr(tg, "last_name", None),
        username=getattr(tg, "username", None),
    )


def _session() -> Session:
    return get_session_factory()()


async def _run(func: Any, *args: Any, **kwargs: Any) -> Any:
    return await asyncio.to_thread(func, *args, **kwargs)


def _db_user(session: Session, telegram_id: str) -> Users | None:
    return session.execute(select(Users).where(Users.telegramId == telegram_id)).scalar_one_or_none()


def _actor(session: Session, telegram_id: str) -> CurrentUser | None:
    user = _db_user(session, telegram_id)
    actor = load_user(session, user.id) if user else None
    return actor if actor and actor.is_active else None


def _is_staff(actor: CurrentUser | None) -> bool:
    return bool(actor and (actor.is_owner or can(actor, "applications.review") or can(actor, "interviews.manage")))


def _can_manage(actor: CurrentUser | None) -> bool:
    return bool(actor and (actor.is_owner or can(actor, "interviews.manage")))


def _when(value: datetime) -> str:
    return msk_format(value, "dd.MM.yyyy HH:mm")


def _short(value: datetime) -> str:
    return msk_format(value, "HH:mm")


def _keyboard(rows: list[list[tuple[str, str]]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=label, callback_data=data) for label, data in row] for row in rows]
    )


# --- Вход, пароль, привязка ---------------------------------------------------------


@router.message(Command("start"))
async def cmd_start(message: Message, bot: Bot) -> None:
    payload = (message.text or "").partition(" ")[2].strip()
    if not message.from_user or message.chat.type != "private":
        return
    if payload.startswith("login_"):
        code = payload[6:]
        await message.answer(
            "На сайте Школы Актива нажали «Войти через Telegram». Это вы?\n\n"
            "Если вы сейчас не входили на сайт — нажмите «Нет».",
            reply_markup=_keyboard([[("Да, это я", f"login:{code}"), ("Нет", "login_no")]]),
        )
        return
    if payload.startswith("link_"):
        code = payload[5:]
        reply = await _run(_link, code, _user(message.from_user))
        await message.answer(reply)
        return
    if payload in ("reset", "parent_consent"):
        if payload == "reset":
            await cmd_password(message)
        else:
            app_url = get_settings().app_url
            await message.answer(
                "Подпиши заявление у родителя или законного представителя и пришли сюда фото или PDF. "
                f"Оригинал привези на встречу. Анкета: {app_url}/cabinet/participation"
            )
        return
    app_url = get_settings().app_url
    staff = await _run(_staff_flag, str(message.from_user.id))
    rows: list[list[tuple[str, str]]] = [[("Открыть сайт", "open_site")]] if False else []
    keyboard = None
    if staff:
        keyboard = _keyboard([[("Собеседования — меню мастера", "iv:menu")]])
    text = (
        "Школа Актива 2026.\n\n"
        "Это бот входа, сообщений и собеседований. Вопрос организаторам — обычным сообщением.\n"
        "!собес — записаться на собеседование." + ("\n\n/help — собеседования прямо здесь." if staff else "")
    )
    await message.answer(text, reply_markup=keyboard)


def _link(code: str, tg: TelegramWebAppUser) -> str:
    with _session() as session:
        result = link_telegram(session, code, tg)
        if result.ok:
            session.commit()
            return f"{result.name + ', готово' if result.name else 'Готово'}! Теперь новости отбора и ответы организаторов будут приходить сюда."
        session.rollback()
        return {
            "stale": "Ссылка устарела. Нажмите «Привязать Telegram» на сайте ещё раз.",
            "taken": "Этот Telegram уже привязан к другому аккаунту Школы Актива. Напишите организаторам — они объединят аккаунты.",
            "blocked": "Доступ закрыт. Если это ошибка — напишите организаторам.",
        }.get(result.reason, "Не получилось привязать Telegram.")


def _staff_flag(telegram_id: str) -> bool:
    with _session() as session:
        return _is_staff(_actor(session, telegram_id))


@router.message(Command("password"))
async def cmd_password(message: Message) -> None:
    if not message.from_user or message.chat.type != "private":
        return
    result = await _run(_issue_temp, str(message.from_user.id))
    await message.answer(result)


def _issue_temp(telegram_id: str) -> str:
    with _session() as session:
        result = issue_temp_password(session, telegram_id)
        if not result.ok:
            return {
                "no_account": "Аккаунта с этим Telegram пока нет. Зарегистрируйтесь через Telegram на сайте.",
                "no_credentials": "У вас ещё нет логина и пароля — их задают при знакомстве на сайте.",
                "blocked": "Доступ закрыт. Если это ошибка — напишите организаторам.",
            }.get(result.reason, "Не получилось выдать пароль.")
        session.commit()
        until = _when(result.expires_at or utcnow())
        return (
            f"Временный пароль: {result.password}\n"
            f"{'Почта' if '@' in result.sign_in else 'Логин'}: {result.sign_in}\n\n"
            f"Действует до {until} (МСК). Войдите на сайте — сразу после входа сайт попросит придумать новый пароль.\n\n"
            "Если пароль просили не вы — ничего не делайте: старый пароль продолжает работать."
        )


@router.callback_query(F.data.startswith("login:"))
async def cb_login(callback: CallbackQuery) -> None:
    if not callback.data or not callback.from_user:
        return
    code = callback.data[6:]
    result = await _run(_confirm_code, code, _user(callback.from_user))
    await callback.answer()
    if callback.message:
        await callback.message.edit_text(result)


def _confirm_code(code: str, tg: TelegramWebAppUser) -> str:
    with _session() as session:
        result = confirm_login_code(session, code, tg)
        session.commit()
        if result.ok:
            return "Готово — возвращайтесь на сайт, вход произойдёт сам."
        return (
            "Доступ закрыт. Если это ошибка — напишите организаторам."
            if result.reason == "blocked"
            else "Ссылка устарела. Нажмите «Войти через Telegram» на сайте ещё раз."
        )


@router.callback_query(F.data == "login_no")
async def cb_login_no(callback: CallbackQuery) -> None:
    await callback.answer()
    if callback.message:
        await callback.message.edit_text("Хорошо, вход отменён. Никто не вошёл под вашим Telegram.")


# --- Мастер: меню, список, карточка, сообщение -------------------------------------


def _list_text(telegram_id: str, day: str, page: int = 0) -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        actor = _actor(session, telegram_id)
        if not _is_staff(actor):
            return "Раздел доступен мастерам с привязанным Telegram.", _keyboard([])
        assert actor is not None
        manage = _can_manage(actor)
        start = datetime.fromisoformat(f"{day}T00:00:00+03:00").astimezone(UTC).replace(tzinfo=None)
        rows = (
            session.execute(
                select(InterviewSlots)
                .join(SlotInterviewers, SlotInterviewers.slotId == InterviewSlots.id)
                .where(
                    SlotInterviewers.userId == actor.id if not manage else SlotInterviewers.userId.is_not(None),
                    InterviewSlots.archivedAt.is_(None),
                    InterviewSlots.startsAt >= start,
                    InterviewSlots.startsAt < start + timedelta(days=1),
                    InterviewSlots.seasonId.in_(select(Applications.seasonId).where(Applications.userId == actor.id))
                    if False
                    else InterviewSlots.seasonId.is_not(None),
                )
                .order_by(InterviewSlots.startsAt)
            )
            .scalars()
            .all()
        )
        # Для управляющего — все слоты дня, для мастера — только свои.
        if manage:
            rows = (
                session.execute(
                    select(InterviewSlots)
                    .where(
                        InterviewSlots.archivedAt.is_(None),
                        InterviewSlots.startsAt >= start,
                        InterviewSlots.startsAt < start + timedelta(days=1),
                    )
                    .order_by(InterviewSlots.startsAt)
                )
                .scalars()
                .all()
            )
        total = len(rows)
        chunk = rows[page * 8 : (page + 1) * 8]
        buttons: list[list[tuple[str, str]]] = []
        for slot in chunk:
            booking = session.execute(
                select(InterviewBookings, Applications)
                .join(Applications, Applications.id == InterviewBookings.applicationId)
                .where(InterviewBookings.slotId == slot.id, InterviewBookings.cancelledAt.is_(None))
            ).first()
            name = "Свободно"
            if booking:
                app = booking[1]
                name = " ".join(p for p in (app.lastName, app.firstName) if p) or "Кандидат"
            buttons.append([(f"{_short(slot.startsAt)} · {name}"[:60], f"iv:slot:{slot.id}")])
        nav: list[tuple[str, str]] = []
        if page > 0:
            nav.append(("← Назад", f"iv:list:{day}:{page - 1}"))
        if (page + 1) * 8 < total:
            nav.append(("Далее →", f"iv:list:{day}:{page + 1}"))
        if nav:
            buttons.append(nav)
        buttons.append([("Меню", "iv:menu")])
        return f"Собеседования на {day.split('-')[2]}.{day.split('-')[1]}\nСлотов: {total}", _keyboard(buttons)


def _slot_card(telegram_id: str, slot_id: str) -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        actor = _actor(session, telegram_id)
        if not _is_staff(actor):
            return "Доступ закрыт.", _keyboard([])
        assert actor is not None
        slot = session.get(InterviewSlots, slot_id)
        if slot is None:
            return "Слот не найден.", _keyboard([[("Меню", "iv:menu")]])
        manage = _can_manage(actor)
        mine = (
            session.execute(
                select(func.count())
                .select_from(SlotInterviewers)
                .where(SlotInterviewers.slotId == slot_id, SlotInterviewers.userId == actor.id)
            ).scalar_one()
            > 0
        )
        if not manage and not mine:
            return "Это собеседование другого мастера.", _keyboard([[("Меню", "iv:menu")]])
        booking = session.execute(
            select(InterviewBookings, Applications, Users)
            .join(Applications, Applications.id == InterviewBookings.applicationId)
            .join(Users, Users.id == Applications.userId)
            .where(InterviewBookings.slotId == slot_id, InterviewBookings.cancelledAt.is_(None))
        ).first()
        lines = [f"{_when(slot.startsAt)}–{_short(slot.endsAt)}", interview_place(slot)]
        buttons: list[list[tuple[str, str]]] = []
        if booking:
            _b, app, user = booking
            name = " ".join(p for p in (app.lastName, app.firstName, app.middleName) if p) or "Без имени"
            lines += ["", f"Кандидат: {name}", f"Факультет: {user.faculty or '—'}"]
            if user.telegramId:
                buttons.append([("Написать участнику", f"iv:message:{slot_id}")])
            buttons.append([("Оценки: анкета, ДЗ, ЦО", f"iv:slot:{slot_id}")])
        else:
            lines += ["", "Свободно"]
        if slot.startsAt > utcnow():
            buttons.append([("Указать аудиторию", f"iv:room:{slot_id}"), ("Изменить корпус", f"iv:location:{slot_id}")])
        buttons += [[("Обновить", f"iv:slot:{slot_id}")], [("Меню", "iv:menu")]]
        return "\n".join(lines), _keyboard(buttons)


def _draft_id(actor_id: str) -> str:
    return f"bot-interview:{actor_id}"


def _begin_draft(telegram_id: str, kind: str, slot_id: str) -> str:
    with _session() as session:
        actor = _actor(session, telegram_id)
        if not _is_staff(actor):
            return "Доступ закрыт."
        assert actor is not None
        slot = session.get(InterviewSlots, slot_id)
        if slot is None:
            return "Слот не найден."
        data = {
            "kind": kind,
            "slotId": slot_id,
            "token": secrets.token_hex(6),
            "expiresAt": (utcnow() + DRAFT_TTL).isoformat(),
            "value": "",
        }
        row = session.get(Settings, _draft_id(actor.id))
        if row is None:
            session.add(Settings(id=_draft_id(actor.id), data=data, updatedAt=utcnow()))
        else:
            row.data, row.updatedAt = data, utcnow()
        session.commit()
        return (
            "Пришлите текст сообщения участнику. /cancel — отмена."
            if kind == "message"
            else "Пришлите аудиторию. /cancel — отмена."
        )


def _clear_draft(telegram_id: str) -> str:
    with _session() as session:
        actor = _actor(session, telegram_id)
        if actor:
            row = session.get(Settings, _draft_id(actor.id))
            if row is not None:
                session.delete(row)
                session.commit()
    return "Ввод отменён. Сообщение участнику не отправлено. /help — меню."


def _fill_and_confirm(telegram_id: str, text: str) -> tuple[str, InlineKeyboardMarkup] | None:
    with _session() as session:
        actor = _actor(session, telegram_id)
        if not _is_staff(actor):
            return None
        assert actor is not None
        row = session.get(Settings, _draft_id(actor.id))
        if row is None or not isinstance(row.data, dict):
            return None
        draft = dict(row.data)
        if datetime.fromisoformat(str(draft["expiresAt"])) <= utcnow():
            session.delete(row)
            session.commit()
            return "Черновик истёк. Откройте карточку заново.", _keyboard([[("Меню", "iv:menu")]])
        limit = 3500 if draft["kind"] == "message" else 100
        if not text.strip() or len(text) > limit:
            return f"Введите текст длиной от 1 до {limit} символов или /cancel.", _keyboard([])
        draft["value"] = text.strip()
        draft["token"] = secrets.token_hex(6)
        row.data, row.updatedAt = draft, utcnow()
        session.commit()
        slot = session.get(InterviewSlots, str(draft["slotId"]))
        label = "Отправить сообщение" if draft["kind"] == "message" else "Подтвердить изменение"
        return (
            f"{label}\n{_when(slot.startsAt) if slot else ''}\n\n{text[:3500]}",
            _keyboard([[("Подтвердить", f"iv:ok:{draft['token']}"), ("Отмена", "iv:cancel")]]),
        )


def _confirm_draft(telegram_id: str, token: str) -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        _lock(session)
        actor = _actor(session, telegram_id)
        if not _is_staff(actor):
            session.commit()
            return "Доступ закрыт.", _keyboard([])
        assert actor is not None
        row = session.get(Settings, _draft_id(actor.id))
        if (
            row is None
            or not isinstance(row.data, dict)
            or row.data.get("token") != token
            or datetime.fromisoformat(str(row.data["expiresAt"])) <= utcnow()
        ):
            session.commit()
            return "Подтверждение устарело. Откройте карточку и начните заново.", _keyboard([[("Меню", "iv:menu")]])
        draft = dict(row.data)
        value = str(draft.get("value", "")).strip()
        slot = session.get(InterviewSlots, str(draft.get("slotId")))
        if slot is None or not value:
            session.commit()
            return "Собеседование изменилось. Откройте карточку заново.", _keyboard([[("Меню", "iv:menu")]])
        booking = session.execute(
            select(InterviewBookings, Applications, Users)
            .join(Applications, Applications.id == InterviewBookings.applicationId)
            .join(Users, Users.id == Applications.userId)
            .where(InterviewBookings.slotId == slot.id, InterviewBookings.cancelledAt.is_(None))
        ).first()
        if draft["kind"] == "message":
            if not (actor.is_owner or can(actor, "messages.reply")) or booking is None:
                session.commit()
                return "Нет доступного участника или права писать.", _keyboard([[("Меню", "iv:menu")]])
            _b, app, user = booking
            if not user.telegramId or user.status != Userstatus.ACTIVE:
                session.commit()
                return "У участника нет активного Telegram.", _keyboard([[("Меню", "iv:menu")]])
            from app.core.audit import write_audit
            from app.models import Messages, MessageThreads

            season_id = app.seasonId
            thread = session.execute(
                select(MessageThreads).where(
                    MessageThreads.seasonId == season_id, MessageThreads.candidateId == user.id
                )
            ).scalar_one_or_none()
            if thread is None:
                thread = MessageThreads(
                    id=new_cuid(),
                    seasonId=season_id,
                    candidateId=user.id,
                    lastMessageAt=utcnow(),
                    staffReadAt=utcnow(),
                    createdAt=utcnow(),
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
                createdAt=utcnow(),
            )
            session.add(message)
            thread.lastMessageAt, thread.staffReadAt = utcnow(), utcnow()
            write_audit(
                session,
                actor_id=actor.id,
                action="message.reply",
                entity_type="application",
                entity_id=app.id,
                meta={"via": "TELEGRAM", "slotId": slot.id, "messageId": message.id},
            )
            session.delete(row)
            session.commit()
            notify(
                session,
                [
                    NotifyInput(
                        user_id=user.id,
                        category="MESSAGES",
                        title="Сообщение от Школы Актива",
                        body=value,
                        url="/cabinet/messages",
                        key=f"bot-interview-message:{message.id}",
                    )
                ],
                NotifyOptions(urgent=True),
            )
            return "Сообщение отправлено. Участник получит его в Telegram и увидит в кабинете.", _keyboard(
                [[("К встрече", f"iv:slot:{slot.id}")], [("Меню", "iv:menu")]]
            )
        if draft["kind"] == "room":
            if len(value) > 100:
                session.commit()
                return "Аудитория — не длиннее 100 символов.", _keyboard([[("Меню", "iv:menu")]])
            slot.room = value
            session.delete(row)
            write_audit(
                session,
                actor_id=actor.id,
                action="interview.room_update",
                entity_type="slot",
                entity_id=slot.id,
                meta={"room": value},
            )
            session.commit()
            if booking:
                notify(
                    session,
                    [
                        NotifyInput(
                            user_id=booking[2].id,
                            category="SELECTION",
                            title="Уточнена аудитория собеседования",
                            body=f"{_when(slot.startsAt)}. {interview_place(slot)}.",
                            url="/cabinet/interview",
                            key=f"room:{slot.id}:{int(utcnow().timestamp())}",
                        )
                    ],
                    NotifyOptions(urgent=True),
                )
            return "Аудитория сохранена. Участник уведомлён.", _keyboard(
                [[("К встрече", f"iv:slot:{slot.id}")], [("Меню", "iv:menu")]]
            )
        session.commit()
        return "Это действие пока не поддерживается в боте — откройте сайт.", _keyboard([[("Меню", "iv:menu")]])


@router.message(Command("help", "interviews"))
async def cmd_help(message: Message) -> None:
    if not message.from_user or message.chat.type != "private":
        return
    staff = await _run(_staff_flag, str(message.from_user.id))
    if not staff:
        await message.answer("Раздел доступен действующим мастерам и администраторам с привязанным Telegram.")
        return
    await message.answer(
        "Собеседования · Школа Актива\nВремя московское.",
        reply_markup=_keyboard(
            [
                [
                    ("Сегодня", f"iv:list:{msk_day_key(utcnow())}:0"),
                    ("Завтра", f"iv:list:{msk_day_key(utcnow() + timedelta(days=1))}:0"),
                ],
                *(
                    [[("Выбрать дату — все мастера", "iv:day")]]
                    if await _run(_can_manage_flag, str(message.from_user.id))
                    else []
                ),
                [("Меню", "iv:menu")],
            ]
        ),
    )


def _can_manage_flag(telegram_id: str) -> bool:
    with _session() as session:
        return _can_manage(_actor(session, telegram_id))


@router.message(Command("today"))
async def cmd_today(message: Message) -> None:
    if message.from_user and message.chat.type == "private":
        text_value, markup = await _run(_list_text, str(message.from_user.id), msk_day_key(utcnow()), 0)
        await message.answer(text_value, reply_markup=markup)


@router.message(Command("tomorrow"))
async def cmd_tomorrow(message: Message) -> None:
    if message.from_user and message.chat.type == "private":
        text_value, markup = await _run(
            _list_text, str(message.from_user.id), msk_day_key(utcnow() + timedelta(days=1)), 0
        )
        await message.answer(text_value, reply_markup=markup)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message) -> None:
    if message.from_user and message.chat.type == "private":
        await message.answer(await _run(_clear_draft, str(message.from_user.id)))


@router.callback_query(F.data.startswith("iv:"))
async def cb_staff(callback: CallbackQuery) -> None:
    if not callback.data or not callback.from_user or not callback.message:
        return
    await callback.answer()
    if callback.message.chat.type != "private":
        return
    uid = str(callback.from_user.id)
    data = callback.data
    if data in ("iv:menu", "iv:cancel"):
        staff = await _run(_staff_flag, uid)
        if not staff:
            await callback.message.answer(
                "Раздел доступен действующим мастерам и администраторам с привязанным Telegram."
            )
            return
        await callback.message.answer(
            "Собеседования · меню",
            reply_markup=_keyboard(
                [
                    [
                        ("Сегодня", f"iv:list:{msk_day_key(utcnow())}:0"),
                        ("Завтра", f"iv:list:{msk_day_key(utcnow() + timedelta(days=1))}:0"),
                    ],
                    [("Меню", "iv:menu")],
                ]
            ),
        )
        return
    match = re.match(r"^iv:list:(20\d{2}-\d{2}-\d{2}):(\d{1,4})$", data)
    if match:
        text_value, markup = await _run(_list_text, uid, match.group(1), int(match.group(2)))
        await callback.message.answer(text_value, reply_markup=markup)
        return
    match = re.match(r"^iv:slot:([a-zA-Z0-9-]{1,40})$", data)
    if match:
        text_value, markup = await _run(_slot_card, uid, match.group(1))
        await callback.message.answer(text_value, reply_markup=markup)
        return
    match = re.match(r"^iv:(message|room):([a-zA-Z0-9-]{1,40})$", data)
    if match:
        kind, slot_id = match.group(1), match.group(2)
        if kind == "message":
            with _session() as session:
                actor = _actor(session, uid)
                if not actor or not (actor.is_owner or can(actor, "messages.reply")):
                    await callback.message.answer("Нет права писать участникам.")
                    return
                booking = session.execute(
                    select(InterviewBookings).where(
                        InterviewBookings.slotId == slot_id, InterviewBookings.cancelledAt.is_(None)
                    )
                ).first()
                if booking is None:
                    await callback.message.answer("На слот никто не записан.")
                    return
        await callback.message.answer(await _run(_begin_draft, uid, kind, slot_id))
        return
    match = re.match(r"^iv:ok:([a-f0-9]{12})$", data)
    if match:
        text_value, markup = await _run(_confirm_draft, uid, match.group(1))
        await callback.message.answer(text_value, reply_markup=markup)
        return
    match = re.match(r"^iv:day$", data)
    if match:
        if not await _run(_can_manage_flag, uid):
            await callback.message.answer("Рассылка доступна только администраторам.")
            return
        await callback.message.answer("Введите дату в формате ДД.ММ.ГГГГ или /cancel.")
        with _session() as session:
            actor = _actor(session, uid)
            if actor:
                row = session.get(Settings, _draft_id(actor.id))
                payload = {
                    "kind": "day",
                    "slotId": "",
                    "token": secrets.token_hex(6),
                    "expiresAt": (utcnow() + DRAFT_TTL).isoformat(),
                    "value": "",
                }
                if row is None:
                    session.add(Settings(id=_draft_id(actor.id), data=payload, updatedAt=utcnow()))
                else:
                    row.data, row.updatedAt = payload, utcnow()
                session.commit()
        return
    await callback.message.answer("Кнопка устарела. /help — открыть меню заново.")


# --- Кандидат: запись на собеседование ----------------------------------------------


def _place_key(place: str) -> str:
    return hashlib.sha256(place.encode()).hexdigest()[:12]


def _candidate_menu(telegram_id: str, notice: str = "") -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        user = _db_user(session, telegram_id)
        if user is None or user.status != Userstatus.ACTIVE:
            return "Чтобы записаться, сначала откройте /start и войдите через свой Telegram.", _keyboard([])
        view = load_interview(session, user.id, utcnow())
        if view is None:
            return "Этап собеседований пока не открыт. Проверьте позже.", _keyboard([])
        lines = ["Собеседование · Школа Актива", "Время указано по Москве."]
        if notice:
            lines += ["", notice]
        if view["final"]:
            return "\n".join(lines + ["", "Итоги отбора уже опубликованы. Запись закрыта."]), _keyboard([])
        booking = view["booking"]
        if booking:
            lines += [
                "",
                f"Ваша запись: {_when(booking['startsAt'])}–{_short(booking['endsAt'])}",
                booking["location"],
                f"Аудитория {booking['room']}" if booking["room"] else "Аудиторию сообщат дополнительно.",
                f"Самостоятельных перезаписей осталось: {max(0, 1 - view['reschedulesUsed'])} из 1.",
            ]
            if booking["canChange"]:
                lines.append(f"Перезапись доступна до {_when(booking['changeDeadline'])}.")
        if not view["allowed"]:
            lines += ["", view["eligibilityMessage"] or "Запись недоступна."]
        elif view["bookingCancelled"]:
            lines += ["", "Предыдущая запись отменена. Для новой записи обратитесь к организаторам."]
        elif view["state"] != "open":
            lines += [
                "",
                "Запись пока не открыта."
                if view["state"] == "upcoming"
                else "Запись закрыта. Если нужна помощь, напишите организаторам.",
            ]
        elif booking and not booking["canChange"]:
            lines += [
                "",
                "Срок или единственная возможность перезаписи истекли. Для изменений обратитесь к организаторам.",
            ]
        elif not view["slots"]:
            lines += ["", "Свободных слотов сейчас нет. Проверьте позже или напишите организаторам."]
        else:
            lines += [
                "",
                "Перезаписаться можно только один раз. Выберите новый корпус, день и время."
                if booking
                else "Выберите удобный корпус, затем день и время.",
                "Первичная запись — до 20:00 накануне; перенос — один раз до 18:00 накануне.",
            ]
        rows: list[list[tuple[str, str]]] = []
        if (
            view["allowed"]
            and not view["bookingCancelled"]
            and view["state"] == "open"
            and view["slots"]
            and (not booking or booking["canChange"])
        ):
            rows.append([("Перезаписаться (1 раз)" if booking else "Выбрать собеседование", "ivc:places")])
        rows.append([("Обновить", "ivc:menu")])
        return "\n".join(lines), _keyboard(rows)


def _candidate_view(telegram_id: str) -> dict[str, Any] | None:
    with _session() as session:
        user = _db_user(session, telegram_id)
        if user is None or user.status != Userstatus.ACTIVE:
            return None
        return load_interview(session, user.id, utcnow())


def _candidate_places(telegram_id: str) -> tuple[str, InlineKeyboardMarkup]:
    view = _candidate_view(telegram_id)
    if (
        not view
        or not view["allowed"]
        or view["final"]
        or view["state"] != "open"
        or view["bookingCancelled"]
        or (view["booking"] and not view["booking"]["canChange"])
    ):
        return _candidate_menu(telegram_id)
    places = sorted({slot["location"] for slot in view["slots"]})
    rows = [[(place[:60], f"ivc:place:{_place_key(place)}")] for place in places]
    rows.append([("Назад", "ivc:menu")])
    return (
        "Выберите удобный корпус. Факультет не ограничивает выбор." if places else "Свободных мест сейчас нет."
    ), _keyboard(rows)


def _candidate_days(telegram_id: str, key: str) -> tuple[str, InlineKeyboardMarkup]:
    view = _candidate_view(telegram_id)
    if not view or not view["allowed"] or view["final"] or view["state"] != "open" or view["bookingCancelled"]:
        return _candidate_menu(telegram_id)
    place = next((value for value in {slot["location"] for slot in view["slots"]} if _place_key(value) == key), None)
    if place is None:
        return _candidate_places(telegram_id)
    dates = sorted({msk_day_key(slot["startsAt"]) for slot in view["slots"] if slot["location"] == place})
    rows = [
        [(date.split("-")[2] + "." + date.split("-")[1] + "." + date.split("-")[0], f"ivc:day:{key}:{date}")]
        for date in dates
    ]
    rows.append([("К корпусам", "ivc:places")])
    return f"{place}\nВыберите день. Время — московское.", _keyboard(rows)


def _candidate_times(telegram_id: str, key: str, day: str, page: int) -> tuple[str, InlineKeyboardMarkup]:
    view = _candidate_view(telegram_id)
    if not view or not view["allowed"] or view["final"] or view["state"] != "open" or view["bookingCancelled"]:
        return _candidate_menu(telegram_id)
    place = next((value for value in {slot["location"] for slot in view["slots"]} if _place_key(value) == key), None)
    if place is None:
        return _candidate_places(telegram_id)
    slots = [slot for slot in view["slots"] if slot["location"] == place and msk_day_key(slot["startsAt"]) == day]
    rows = [
        [(f"{_short(slot['startsAt'])}–{_short(slot['endsAt'])}", f"ivc:slot:{slot['id']}")]
        for slot in slots[page * 8 : (page + 1) * 8]
    ]
    nav: list[tuple[str, str]] = []
    if page > 0:
        nav.append(("← Назад", f"ivc:time:{key}:{day}:{page - 1}"))
    if (page + 1) * 8 < len(slots):
        nav.append(("Далее →", f"ivc:time:{key}:{day}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([("К дням", f"ivc:place:{key}")])
    return f"{place} · {day.split('-')[2]}.{day.split('-')[1]}\nВыберите свободное время.", _keyboard(rows)


def _candidate_confirm(telegram_id: str, slot_id: str) -> tuple[str, InlineKeyboardMarkup]:
    view = _candidate_view(telegram_id)
    slot = next((item for item in (view["slots"] if view else []) if item["id"] == slot_id), None)
    if not view or not view["allowed"] or view["final"] or slot is None:
        return _candidate_menu(telegram_id, "Это время уже недоступно. Выберите другое.")
    room = f", аудитория {slot['room']}" if slot["room"] else " — аудиторию сообщат дополнительно"
    action = "Перезаписаться" if view["booking"] else "Записаться"
    return (
        f"{action} на {_when(slot['startsAt'])}–{_short(slot['endsAt'])}?\n{slot['location']}{room}.\n\n"
        + (
            "Это израсходует единственную самостоятельную перезапись."
            if view["booking"]
            else "Запись подтвердится после нажатия кнопки."
        ),
        _keyboard(
            [
                [
                    ("Подтвердить перезапись" if view["booking"] else "Записаться", f"ivc:book:{slot_id}"),
                    ("Назад", "ivc:places"),
                ]
            ]
        ),
    )


def _candidate_book(telegram_id: str, slot_id: str) -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        user = _db_user(session, telegram_id)
        if user is None or user.status != Userstatus.ACTIVE:
            return _candidate_menu(telegram_id)
        result = book_slot(session, user.id, slot_id, utcnow())
    return _candidate_menu(telegram_id, str(result.get("message", "")))


@router.message(F.text.regexp(r"^!\s*собес$", flags=re.IGNORECASE))
async def candidate_besed(message: Message) -> None:
    if not message.from_user or message.chat.type != "private":
        return
    text_value, markup = await _run(_candidate_menu, str(message.from_user.id))
    await message.answer(text_value, reply_markup=markup)


@router.callback_query(F.data.startswith("ivc:"))
async def cb_candidate(callback: CallbackQuery) -> None:
    if not callback.data or not callback.from_user or not callback.message or callback.message.chat.type != "private":
        return
    await callback.answer()
    uid, data = str(callback.from_user.id), callback.data
    if data == "ivc:menu":
        text_value, markup = await _run(_candidate_menu, uid)
    elif data == "ivc:places":
        text_value, markup = await _run(_candidate_places, uid)
    else:
        match = re.match(r"^ivc:place:([a-f0-9]{12})$", data)
        if match:
            text_value, markup = await _run(_candidate_days, uid, match.group(1))
        else:
            match = re.match(r"^ivc:day:([a-f0-9]{12}):(20\d{2}-\d{2}-\d{2})$", data)
            if match:
                text_value, markup = await _run(_candidate_times, uid, match.group(1), match.group(2), 0)
            else:
                match = re.match(r"^ivc:time:([a-f0-9]{12}):(20\d{2}-\d{2}-\d{2}):(\d{1,3})$", data)
                if match:
                    text_value, markup = await _run(
                        _candidate_times, uid, match.group(1), match.group(2), min(int(match.group(3)), 100)
                    )
                else:
                    match = re.match(r"^ivc:(slot|book):([a-zA-Z0-9-]{1,40})$", data)
                    if match:
                        func = _candidate_book if match.group(1) == "book" else _candidate_confirm
                        text_value, markup = await _run(func, uid, match.group(2))
                    else:
                        text_value, markup = await _run(_candidate_menu, uid, "Кнопка устарела. Выберите время заново.")
    await callback.message.answer(text_value, reply_markup=markup)


@router.callback_query(F.data.regexp(r"^arrive:(yes|no):[a-z0-9-]{1,40}$"))
async def cb_arrive(callback: CallbackQuery) -> None:
    if not callback.data or not callback.from_user:
        return
    parts = callback.data.split(":")
    answer = 0 if parts[1] == "yes" else 1
    notification_id = parts[2]

    def save() -> str:
        with _session() as session:
            user = _db_user(session, str(callback.from_user.id)) if callback.from_user else None
            if user is None:
                return "unavailable"
            from app.domain.participation import save_arrival_choice

            return save_arrival_choice(session, notification_id, answer, user.id)

    status = await _run(save)
    await callback.answer()
    if callback.message:
        await callback.message.answer(
            "Спасибо, ответ сохранён."
            if status in ("saved", "answered")
            else "Опрос недоступен. Обратитесь к организаторам."
        )


# --- Тексты и документы ---------------------------------------------------------------


@router.message(F.text)
async def on_text(message: Message) -> None:
    if not message.from_user or message.chat.type != "private" or not message.text:
        return
    uid = str(message.from_user.id)
    text_value = message.text.strip()
    if re.match(r"^(?:!\s*)?(?:помощь|help)$|^!$", text_value, re.IGNORECASE):
        await cmd_help(message)
        return
    if text_value.startswith("/"):
        await message.answer("Такой команды нет. Есть вопрос — напишите его обычным сообщением.")
        return
    if await _run(_staff_flag, uid):
        with _session() as session:
            actor = _actor(session, uid)
            has_draft = actor is not None and session.get(Settings, _draft_id(actor.id)) is not None
        if has_draft:
            if re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", text_value):
                day = datetime.strptime(text_value, "%d.%m.%Y").strftime("%Y-%m-%d")
                await _run(_clear_draft, uid)
                result = await _run(_list_text, uid, day, 0)
                await message.answer(result[0], reply_markup=result[1])
                return
            result = await _run(_fill_and_confirm, uid, text_value)
            if result is not None:
                await message.answer(result[0], reply_markup=result[1])
                return
        await message.answer(
            "Выберите собеседование и действие через /help. Чтобы написать участнику, сначала нажмите «Написать участнику» в его карточке."
        )
        return
    reply_text = await _run(_receive_text, _user(message.from_user), text_value)
    if reply_text:
        await message.answer(reply_text)


def _receive_text(tg: TelegramWebAppUser, text: str) -> str:
    with _session() as session:
        result = receive_from_telegram(session, tg, text)
        session.commit()
        return str(result.get("reply") or "")


@router.message(F.document | F.photo)
async def on_file(message: Message, bot: Bot) -> None:
    if not message.from_user or message.chat.type != "private":
        return
    uid = str(message.from_user.id)
    file_id = message.document.file_id if message.document else message.photo[-1].file_id if message.photo else None
    if file_id is None:
        return
    can_scan = await _run(_can_scan, uid)
    if not can_scan:
        await message.answer(
            "Домашнее задание сдаётся ссылкой в анкете на сайте. Подписанное заявление сейчас не ожидается."
        )
        return
    buffer = await bot.download(file_id)
    data = buffer.read() if buffer is not None else b""
    reply = await _run(_accept_scan, uid, data)
    await message.answer(reply)


def _can_scan(telegram_id: str) -> bool:
    with _session() as session:
        return can_receive_scan(session, telegram_id)


def _accept_scan(telegram_id: str, data: bytes) -> str:
    with _session() as session:
        return save_consent_scan(session, telegram_id, data)


async def _set_commands(bot: Bot) -> None:
    from aiogram.types import BotCommand

    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Открыть Школу Актива"),
            BotCommand(command="help", description="Помощь и меню собеседований"),
            BotCommand(command="today", description="Собеседования на сегодня"),
            BotCommand(command="tomorrow", description="Собеседования на завтра"),
            BotCommand(command="interviews", description="Меню собеседований"),
            BotCommand(command="cancel", description="Отменить ввод сообщения или изменения"),
            BotCommand(command="password", description="Забыли пароль — временный на 24 часа"),
        ]
    )


def create_dispatcher() -> Dispatcher:
    dispatcher = Dispatcher()
    dispatcher.include_router(router)
    return dispatcher


async def main() -> None:
    token = (get_settings().telegram_bot_token or "").strip()
    if not token:
        logger.error("Не задан TELEGRAM_BOT_TOKEN — бот не запущен.")
        return
    bot = Bot(token)
    await _set_commands(bot)
    dispatcher = create_dispatcher()
    logger.info("Бот запущен.")
    await dispatcher.start_polling(bot)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
