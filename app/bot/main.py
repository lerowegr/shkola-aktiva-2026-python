"""Telegram-бот: вход, пароль, приём скана, сообщения, мастер и кандидат."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    TelegramObject,
    WebAppInfo,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.bot.panel import candidate_interview_panel, interview_panel
from app.core.config import get_settings
from app.core.time import msk_day_key, msk_format, utcnow
from app.db.session import get_session_factory
from app.domain.auth.telegram_init_data import TelegramWebAppUser
from app.domain.auth.telegram_users import confirm_login_code, link_telegram
from app.domain.auth.temp_password import issue_temp_password
from app.domain.bot_panel import (
    DEDUP_MAX_SIZE,
    DEDUP_TTL,
    UpdateDeduplicator,
    claim_incoming_message,
    incoming_message_seen,
)
from app.domain.interview_admin import interview_export
from app.domain.interview_bot import (
    begin_bot_draft,
    bot_can_manage_all,
    bot_conversation,
    bot_day,
    bot_review_history,
    bot_slot_title,
    bot_time,
    clear_bot_draft,
    confirm_bot_draft,
    fill_bot_draft,
    get_bot_draft,
    list_bot_slots,
    load_bot_slot,
    parse_bot_day,
    parse_bot_time,
    preview_bot_announcement,
    send_bot_announcement,
)
from app.domain.interviews import book_slot, load_interview
from app.domain.messages import receive_from_telegram
from app.domain.participation import can_receive_scan, save_arrival_choice, save_consent_scan
from app.domain.permissions import can
from app.domain.users.actor import CurrentUser, load_user
from app.models import Seasons, Users, Userstatus
from app.services.exports.candidate_export import candidate_export_file
from app.services.reporting.timefmt import ru_sort_key

logger = logging.getLogger("sha.bot")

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


async def _run[T](func: Callable[..., T], *args: Any, **kwargs: Any) -> T:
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
    return msk_format(value, "dd.MM.yyyy, HH:mm")


def _short(value: datetime) -> str:
    return msk_format(value, "HH:mm")


def _keyboard(rows: list[list[tuple[str, str]]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=label, callback_data=data) for label, data in row] for row in rows]
    )


def _bot_of(obj: Message | CallbackQuery, bot: Bot | None) -> Bot:
    resolved = bot or obj.bot
    if resolved is None:
        raise RuntimeError("Telegram bot недоступен в контексте обработчика.")
    return resolved


async def _staff_panel(
    bot: Bot,
    chat_id: int,
    telegram_id: str,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    await interview_panel(
        bot,
        chat_id,
        telegram_id,
        text,
        reply_markup=reply_markup,
        session_factory=_session,
        runner=_run,
    )


async def _candidate_panel(
    bot: Bot,
    chat_id: int,
    telegram_id: str,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    await candidate_interview_panel(
        bot,
        chat_id,
        telegram_id,
        text,
        reply_markup=reply_markup,
        session_factory=_session,
        runner=_run,
    )


async def _answer_callback(
    bot: Bot,
    callback: CallbackQuery,
    text: str | None = None,
    show_alert: bool | None = None,
) -> None:
    kwargs: dict[str, Any] = {"callback_query_id": callback.id}
    if text is not None:
        kwargs["text"] = text
    if show_alert is not None:
        kwargs["show_alert"] = show_alert
    await bot.answer_callback_query(**kwargs)


async def _send_plain(bot: Bot, chat_id: int, text: str) -> None:
    await bot.send_message(chat_id=chat_id, text=text)


# --- Вход, пароль, привязка ---------------------------------------------------------


def _clear_silent(telegram_id: str) -> None:
    with _session() as session:
        clear_bot_draft(session, telegram_id)


def _entry_keyboard(app_url: str, staff: bool) -> InlineKeyboardMarkup | None:
    if not app_url.startswith("https://"):
        return None
    rows = [
        [InlineKeyboardButton(text="Пройти тест про ША", web_app=WebAppInfo(url=f"{app_url}/tg?screen=test"))],
        [InlineKeyboardButton(text="Сайт / личный кабинет", web_app=WebAppInfo(url=f"{app_url}/tg?screen=site"))],
    ]
    if staff:
        rows.append([InlineKeyboardButton(text="Собеседования — меню мастера", callback_data="iv:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _entry_greeting(app_url: str) -> str:
    greeting = (
        "Привет! Это бот Школы Актива 2026.\n\n"
        "Что хочешь открыть?\n"
        "• Тест про ША — проверь, насколько хорошо ты знаешь Школу Актива.\n"
        "• Сайт / личный кабинет — узнай о ША, зарегистрируйся или продолжи участие в отборе.\n\n"
        "Здесь также приходят новости отбора и ответы организаторов. Есть вопрос — просто напиши его сюда."
    )
    if not app_url.startswith("https://"):
        greeting += f"\n\nТест: {app_url}/tg?screen=test\nСайт: {app_url}/tg?screen=site"
    return greeting


def _can_scan_now(telegram_id: str) -> bool:
    with _session() as session:
        return can_receive_scan(session, telegram_id)


def _consent_path() -> Path | None:
    root = Path(__file__).resolve().parents[2]
    for candidate in (
        root / "frontend" / "public" / "participation" / "parent-consent.docx",
        root / ".frontend-dist" / "participation" / "parent-consent.docx",
    ):
        if candidate.is_file():
            return candidate
    return None


async def _explain_consent(message: Message, app_url: str, bot: Bot) -> None:
    if not message.from_user or message.chat.type != "private":
        return
    can_scan = await _run(_can_scan_now, str(message.from_user.id))
    chat_id = message.chat.id
    if not can_scan:
        await _send_plain(bot, chat_id, "Прислать заявление можно после приглашения и до отправки анкеты участника.")
        return
    caption = (
        "Пришли подписанное заявление фото или файлом PDF, JPG или PNG до 8 МБ. "
        "К фото или файлу добавь подпись «заявление». Затем вернись в анкету: "
        f"{app_url}/cabinet/participation"
    )
    path = _consent_path()
    if path is not None:
        await bot.send_document(
            chat_id=chat_id,
            document=BufferedInputFile(path.read_bytes(), filename="Заявление для несовершеннолетних.docx"),
            caption=caption,
        )
    else:
        await _send_plain(bot, chat_id, caption)


async def cmd_start(message: Message, bot: Bot | None = None) -> None:
    active_bot = _bot_of(message, bot)
    if not message.from_user or message.chat.type != "private":
        return
    payload = (message.text or "").partition(" ")[2].strip()
    chat_id = message.chat.id
    await _run(_clear_silent, str(message.from_user.id))
    if payload.startswith("login_"):
        code = payload[6:]
        await active_bot.send_message(
            chat_id=chat_id,
            text=(
                "На сайте Школы Актива нажали «Войти через Telegram». Это вы?\n\n"
                "Если вы сейчас не входили на сайт — нажмите «Нет»: кто-то пытается войти под вашим Telegram."
            ),
            reply_markup=_keyboard([[("Да, это я", f"login:{code}"), ("Нет", "login_no")]]),
        )
        return
    if payload.startswith("link_"):
        code = payload[5:]
        reply = await _run(_link, code, _user(message.from_user))
        await _send_plain(active_bot, chat_id, reply)
        return
    if payload == "reset":
        await cmd_password(message, active_bot)
        return
    if payload == "parent_consent":
        await _explain_consent(message, get_settings().app_url, active_bot)
        return
    app_url = get_settings().app_url
    staff = await _run(_staff_flag, str(message.from_user.id))
    keyboard = _entry_keyboard(app_url, staff)
    text = _entry_greeting(app_url) + (
        "\n\n/help — собеседования прямо здесь, без сайта."
        if staff
        else "\n\n!собес — записаться или один раз перезаписаться на собеседование прямо в боте."
    )
    await active_bot.send_message(chat_id=chat_id, text=text, reply_markup=keyboard)


def _link(code: str, tg: TelegramWebAppUser) -> str:
    with _session() as session:
        result = link_telegram(session, code, tg)
        if result.ok:
            session.commit()
            return (
                f"{result.name + ', готово' if result.name else 'Готово'}! "
                "Теперь новости отбора и ответы организаторов будут приходить сюда."
            )
        session.rollback()
        return {
            "stale": "Ссылка устарела. Нажмите «Привязать Telegram» на сайте ещё раз.",
            "taken": (
                "Этот Telegram уже привязан к другому аккаунту Школы Актива. "
                "Напишите организаторам — они объединят аккаунты."
            ),
            "blocked": "Доступ закрыт. Если это ошибка — напишите организаторам.",
        }.get(result.reason, "Не получилось привязать Telegram.")


def _staff_flag(telegram_id: str) -> bool:
    with _session() as session:
        return _is_staff(_actor(session, telegram_id))


async def cmd_password(message: Message, bot: Bot | None = None) -> None:
    if not message.from_user or message.chat.type != "private":
        return
    active_bot = _bot_of(message, bot)
    await _run(_clear_silent, str(message.from_user.id))
    result = await _run(_issue_temp, str(message.from_user.id), get_settings().app_url)
    markup = None
    app_url = get_settings().app_url
    if app_url.startswith("https://") and result.startswith("Временный пароль:"):
        markup = InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="Открыть сайт", url=f"{app_url}/login")]]
        )
    await active_bot.send_message(chat_id=message.chat.id, text=result, reply_markup=markup)


def _issue_temp(telegram_id: str, app_url: str = "") -> str:
    app_url = app_url or get_settings().app_url
    with _session() as session:
        result = issue_temp_password(session, telegram_id)
        if not result.ok:
            return {
                "no_account": (
                    f"Аккаунта с этим Telegram пока нет. Зарегистрируйтесь через Telegram на сайте: {app_url}/login"
                ),
                "no_credentials": (
                    "У вас ещё нет логина и пароля — их задают при знакомстве на сайте. "
                    f"Войдите через Telegram: {app_url}/login"
                ),
                "blocked": "Доступ закрыт. Если это ошибка — напишите организаторам.",
            }.get(result.reason, "Не получилось выдать пароль.")
        session.commit()
        expires = result.expires_at or utcnow()
        until = f"{msk_format(expires, 'd MMMM')} в {msk_format(expires, 'HH:mm')}"
        tab = "Организаторам" if result.staff else "Участникам"
        return (
            f"Временный пароль: {result.password}\n"
            f"{'Почта' if '@' in result.sign_in else 'Логин'}: {result.sign_in}\n\n"
            f"Действует до {until} (МСК). Войдите на сайте во вкладке «{tab}» — "
            "сразу после входа сайт попросит придумать новый пароль.\n\n"
            "Если пароль просили не вы — ничего не делайте: старый пароль продолжает работать."
        )


async def cb_login(callback: CallbackQuery, bot: Bot | None = None) -> None:
    if not callback.data or not callback.from_user:
        return
    active_bot = _bot_of(callback, bot)
    code = callback.data[6:]
    result = await _run(_confirm_code, code, _user(callback.from_user))
    await _answer_callback(active_bot, callback)
    if callback.message is not None:
        await active_bot.edit_message_text(
            chat_id=callback.message.chat.id,
            message_id=callback.message.message_id,
            text=result,
        )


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


async def cb_login_no(callback: CallbackQuery, bot: Bot | None = None) -> None:
    active_bot = _bot_of(callback, bot)
    await _answer_callback(active_bot, callback)
    if callback.message is not None:
        await active_bot.edit_message_text(
            chat_id=callback.message.chat.id,
            message_id=callback.message.message_id,
            text="Хорошо, вход отменён. Никто не вошёл под вашим Telegram.",
        )


# --- Мастер: меню, список, карточка, сообщение -------------------------------------


def _full_name_app(app: dict[str, Any]) -> str:
    return (
        " ".join(str(part) for part in (app.get("lastName"), app.get("firstName"), app.get("middleName")) if part)
        or "Без имени"
    )


def _season_id(session: Session) -> str | None:
    return session.execute(select(Seasons.id).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()


def _menu_view(telegram_id: str) -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        actor = _actor(session, telegram_id)
        if not _is_staff(actor):
            return (
                "Есть вопрос организаторам — напишите его сюда. Сайт и личный кабинет доступны через /start.",
                _keyboard([]),
            )
        assert actor is not None
        clear_bot_draft(session, telegram_id)
        manage = bot_can_manage_all(actor)
        rows: list[list[tuple[str, str]]] = [
            [("Сегодня", f"iv:list:{bot_day()}:0"), ("Завтра", f"iv:list:{bot_day(offset=1)}:0")]
        ]
        if manage:
            rows.append([("Выбрать дату — все мастера", "iv:day")])
            rows.append([("Выгрузить всех кандидатов", "iv:export-candidates")])
            rows.append([("Сообщить о записи через бот", "iv:announce-preview")])
        text = (
            f"{'Собеседования всех мастеров' if manage else 'Мои собеседования'}\n\n"
            "Выберите день. В карточке можно написать участнику и изменить время или место. "
            "Всё время — московское. /cancel — отменить ввод."
            + ("\n!выгрузка — Excel всех собеседований." if manage else "")
        )
        return text, _keyboard(rows)


def _list_text(telegram_id: str, day: str, page: int = 0) -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        result = list_bot_slots(session, telegram_id, day, page)
        if result is None:
            return "Расписание недоступно. Проверьте дату и доступ в кабинете организатора.", _keyboard(
                [[("Меню", "iv:menu")]]
            )
        actor = result["actor"]
        clear_bot_draft(session, telegram_id)
        rows: list[list[tuple[str, str]]] = []
        for slot in result["slots"]:
            candidate = _full_name_app(slot["bookings"][0]["application"]) if slot["bookings"] else "Свободно"
            rows.append([(f"{bot_time(slot['startsAt'])} · {candidate}"[:55], f"iv:slot:{slot['id']}")])
        nav: list[tuple[str, str]] = []
        if page > 0:
            nav.append(("← Назад", f"iv:list:{day}:{page - 1}"))
        if (page + 1) * 8 < result["total"]:
            nav.append(("Далее →", f"iv:list:{day}:{page + 1}"))
        if nav:
            rows.append(nav)
        rows.append([("Меню", "iv:menu")])
        day_parts = day.split("-")
        title = (
            f"{'Все собеседования' if bot_can_manage_all(actor) else 'Мои собеседования'} "
            f"на {day_parts[2]}.{day_parts[1]}.{day_parts[0]}"
        )
        text = f"{title}\nВсего: {result['total']}. Страница {page + 1}. Время — МСК." + (
            "\nНа этот день слотов нет." if not result["total"] else "\nВыберите встречу:"
        )
        return text, _keyboard(rows)


def _slot_card(telegram_id: str, slot_id: str) -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        actor = _actor(session, telegram_id)
        slot = load_bot_slot(session, telegram_id, slot_id)
        if not _is_staff(actor) or slot is None:
            return "Собеседование недоступно: оно снято или ведёт другой мастер.", _keyboard([[("Меню", "iv:menu")]])
        assert actor is not None
        clear_bot_draft(session, telegram_id)
        rows: list[list[tuple[str, str]]] = []
        if slot["bookings"]:
            rows.append([("Оценки: анкета, ДЗ, ЦО", f"iv:reviews:{slot['id']}:0")])
            if actor.is_owner or "messages.reply" in actor.permissions:
                if slot["bookings"][0]["application"]["user"].get("telegramId"):
                    rows.append([("Написать участнику", f"iv:message:{slot['id']}")])
                rows.append([("Последние сообщения", f"iv:chat:{slot['id']}")])
        if slot["startsAt"] > utcnow():
            rows.append([("Изменить время", f"iv:time:{slot['id']}")])
            rows.append(
                [("Указать аудиторию", f"iv:room:{slot['id']}"), ("Изменить корпус", f"iv:location:{slot['id']}")]
            )
        rows.append([("Обновить карточку", f"iv:slot:{slot['id']}")])
        rows.append([("Меню", "iv:menu")])
        return bot_slot_title(slot)[:3800], _keyboard(rows)


def _begin_draft_message(telegram_id: str, kind: str, slot_id: str | None = None) -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        draft = begin_bot_draft(session, telegram_id, kind, slot_id)
        if draft is None:
            return "Действие недоступно. Проверьте права и актуальность записи.", _keyboard([])
        slot = load_bot_slot(session, telegram_id, slot_id) if slot_id else None
    prompts = {
        "message": (
            f"Участник: {', '.join(_full_name_app(b['application']) for b in (slot['bookings'] if slot else []))}\n"
            "Следующее текстовое сообщение станет черновиком этому участнику. До 3500 символов. "
            "Затем подтвердите отправку."
        ),
        "time": (
            "Введите новое начало: ДД.ММ.ГГГГ ЧЧ:ММ, например 05.11.2026 17:25. "
            "Время московское; встреча длится 45 минут. Проверим перерывы и занятость. "
            "Участник получит уведомление."
        ),
        "room": (
            "Введите аудиторию или подробности места (до 100 символов). Дефис - убирает аудиторию. "
            "Участник получит уведомление."
        ),
        "location": "Введите новый корпус/адрес (до 300 символов). Участник получит уведомление.",
        "day": "Введите дату: ДД.ММ.ГГГГ, например 05.11.2026. Покажу собеседования всех мастеров.",
    }
    return prompts[kind], _keyboard([[("Отмена", "iv:cancel")]])


def _clear_draft(telegram_id: str) -> str:
    with _session() as session:
        clear_bot_draft(session, telegram_id)
    return "Ввод отменён. Сообщение участнику не отправлено. /help — меню."


def _fill_and_confirm(telegram_id: str, text: str) -> tuple[str, InlineKeyboardMarkup] | None:
    with _session() as session:
        actor = _actor(session, telegram_id)
        if not _is_staff(actor):
            return None
        draft = get_bot_draft(session, telegram_id)
        if draft is None:
            return None
        kind = draft["kind"]
        if kind == "day":
            return None
        value = text
        if kind == "time":
            at = parse_bot_time(text)
            if at is None or at <= utcnow():
                return "Введите будущее время в формате ДД.ММ.ГГГГ ЧЧ:ММ по Москве или /cancel.", _keyboard(
                    [[("Отмена", "iv:cancel")]]
                )
            value = f"{at:%Y-%m-%dT%H:%M:%S}.000Z"
        limits = {"message": 3500, "room": 100, "location": 300, "time": 100}
        limit = limits.get(kind, 3500)
        if not text.strip() or len(text) > limit:
            return f"Введите текст длиной от 1 до {limit} символов или /cancel.", _keyboard([[("Отмена", "iv:cancel")]])
        filled = fill_bot_draft(session, telegram_id, value)
        slot = load_bot_slot(session, telegram_id, str(draft.get("slotId") or ""))
        if filled is None or slot is None:
            return "Действие устарело. /help — начать заново.", _keyboard([[("Меню", "iv:menu")]])
        candidate = ", ".join(_full_name_app(b["application"]) for b in slot["bookings"]) or "Свободный слот"
        label = "Отправить сообщение" if kind == "message" else "Подтвердить изменение"
        preview = f"{label}\n{candidate[:200]}\n{bot_slot_title(slot)[:250]}\n\n{text[:3500]}"
        return preview, _keyboard([[("Подтвердить", f"iv:ok:{filled['token']}"), ("Отмена", "iv:cancel")]])


def _confirm_draft(telegram_id: str, token: str) -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        result = confirm_bot_draft(session, telegram_id, token)
    if result.get("ok") and result.get("slotId"):
        markup = _keyboard([[("К встрече", f"iv:slot:{result['slotId']}")], [("Меню", "iv:menu")]])
    else:
        markup = _keyboard([[("Меню", "iv:menu")]])
    return str(result.get("message") or ""), markup


def _reviews_view(telegram_id: str, slot_id: str, page: int) -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        clear_bot_draft(session, telegram_id)
        history = bot_review_history(session, telegram_id, slot_id)
    if history is None or page < 0 or page >= len(history["pages"]):
        return "Оценки недоступны или страница устарела. Откройте встречу заново.", _keyboard([[("Меню", "iv:menu")]])
    rows: list[list[tuple[str, str]]] = []
    nav: list[tuple[str, str]] = []
    if page > 0:
        nav.append(("← Назад", f"iv:reviews:{slot_id}:{page - 1}"))
    if page + 1 < len(history["pages"]):
        nav.append(("Далее →", f"iv:reviews:{slot_id}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([("К встрече", f"iv:slot:{slot_id}"), ("Меню", "iv:menu")])
    text = (
        f"{str(history['name'])[:250]}\nПредыдущие оценки · {page + 1}/{len(history['pages'])}\n\n"
        f"{history['pages'][page]}"
    )
    return text, _keyboard(rows)


def _chat_view(telegram_id: str, slot_id: str) -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        clear_bot_draft(session, telegram_id)
        rows = bot_conversation(session, telegram_id, slot_id)
    if rows is None:
        text = "Переписка недоступна."
    elif not rows:
        text = "Сообщений пока нет."
    else:
        text = "\n\n".join(
            f"{'Организатор' if row['author'] == 'STAFF' else 'Участник'} "
            f"({bot_time(row['createdAt'])}): {row['text'][:650]}"
            for row in rows
        )[:3800]
    return text, _keyboard([[("К встрече", f"iv:slot:{slot_id}")]])


def _export_meta(telegram_id: str, kind: str) -> dict[str, Any]:
    with _session() as session:
        actor = _actor(session, telegram_id)
        if not _is_staff(actor) or not _can_manage(actor):
            return {
                "ok": False,
                "message": "Выгрузка доступна только администраторам."
                if kind == "candidates"
                else "Выгрузка доступна только администраторам с правом управления собеседованиями.",
            }
        assert actor is not None
        season_id = _season_id(session)
        if season_id is None:
            return {
                "ok": False,
                "message": "Текущий сезон не найден."
                if kind == "candidates"
                else "Текущий сезон не найден. Обратитесь к организаторам.",
            }
        if kind == "interviews":
            file = interview_export(session, season_id)
            return {
                "ok": True,
                "seasonId": season_id,
                "actorId": actor.id,
                "bytes": file["bytes"],
                "filename": "sha-interviews.xlsx",
                "caption": ("Расписание собеседований: лист — день, строки — мастера, столбцы — время по Москве."),
                "meta": {"via": "TELEGRAM", "days": file["days"], "slots": file["slots"]},
                "message": "",
            }
        file = candidate_export_file(session, season_id)
        return {
            "ok": True,
            "seasonId": season_id,
            "actorId": actor.id,
            "bytes": file["bytes"],
            "filename": "sha-candidates.xlsx",
            "caption": (
                f"Кандидаты текущего сезона: {file['candidates']}. "
                "Листы с анкетами, ДЗ, оценками, ЦО, собеседованиями и решениями."
            ),
            "meta": {"via": "TELEGRAM", "candidates": file["candidates"]},
            "message": "",
        }


def _write_export_audit(info: dict[str, Any], message_id: int | None) -> None:
    from app.core.audit import write_audit

    with _session() as session:
        meta = dict(info["meta"])
        if message_id is not None:
            meta["messageId"] = message_id
        write_audit(
            session,
            actor_id=info["actorId"],
            action="interview.export" if info["filename"].endswith("interviews.xlsx") else "candidate.export",
            entity_type="season",
            entity_id=info["seasonId"],
            meta=meta,
        )
        session.commit()


async def _send_export(bot: Bot, chat_id: int, telegram_id: str, kind: str) -> None:
    info = await _run(_export_meta, telegram_id, kind)
    if not info.get("ok"):
        await _staff_panel(bot, chat_id, telegram_id, str(info.get("message") or "Выгрузка недоступна."))
        return
    sent = await bot.send_document(
        chat_id=chat_id,
        document=BufferedInputFile(info["bytes"], filename=str(info["filename"])),
        caption=str(info["caption"]),
    )
    await _run(_write_export_audit, info, getattr(sent, "message_id", None))


def _announce_preview(telegram_id: str) -> tuple[str, InlineKeyboardMarkup] | None:
    with _session() as session:
        actor = _actor(session, telegram_id)
        if not _is_staff(actor) or not _can_manage(actor):
            return None
        assert actor is not None
        season_id = _season_id(session)
        if season_id is None:
            return "Текущий сезон не найден.", _keyboard([[("Меню", "iv:menu")]])
        count = preview_bot_announcement(session, season_id)
    text = (
        f"Уведомление о команде !собес получат {count} кандидатов с явкой на ЦО и Telegram. "
        "Повторно получившим эту отбивку сообщение не отправится.\n\n"
        "Текст: «Отправь боту !собес и выбери корпус, день и время кнопками. "
        "Если уже записан, можно один раз перезаписаться до 18:00 накануне»."
    )
    return text, _keyboard([[(f"Отправить {count}", "iv:announce-send")], [("Назад", "iv:menu")]])


def _announce_send(telegram_id: str) -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        actor = _actor(session, telegram_id)
        if not _is_staff(actor) or not _can_manage(actor):
            return "Рассылка доступна только администраторам.", _keyboard([[("Меню", "iv:menu")]])
        assert actor is not None
        season_id = _season_id(session)
        if season_id is None:
            return "Текущий сезон не найден.", _keyboard([[("Меню", "iv:menu")]])
        count = send_bot_announcement(session, season_id, actor.id)
    return (
        f"Создано уведомлений: {count}. Доставка в Telegram поставлена в срочную очередь.",
        _keyboard([[("Меню", "iv:menu")]]),
    )


async def cmd_help(message: Message, bot: Bot | None = None) -> None:
    if not message.from_user or message.chat.type != "private":
        return
    active_bot = _bot_of(message, bot)
    await _run(_clear_silent, str(message.from_user.id))
    text_value, markup = await _run(_menu_view, str(message.from_user.id))
    await _staff_panel(active_bot, message.chat.id, str(message.from_user.id), text_value, markup)


def _can_manage_flag(telegram_id: str) -> bool:
    with _session() as session:
        actor = _actor(session, telegram_id)
        return bool(_is_staff(actor) and actor is not None and bot_can_manage_all(actor))


async def cmd_today(message: Message, bot: Bot | None = None) -> None:
    if message.from_user and message.chat.type == "private":
        active_bot = _bot_of(message, bot)
        await _run(_clear_silent, str(message.from_user.id))
        text_value, markup = await _run(_list_text, str(message.from_user.id), bot_day(), 0)
        await _staff_panel(active_bot, message.chat.id, str(message.from_user.id), text_value, markup)


async def cmd_tomorrow(message: Message, bot: Bot | None = None) -> None:
    if message.from_user and message.chat.type == "private":
        active_bot = _bot_of(message, bot)
        await _run(_clear_silent, str(message.from_user.id))
        text_value, markup = await _run(_list_text, str(message.from_user.id), bot_day(offset=1), 0)
        await _staff_panel(active_bot, message.chat.id, str(message.from_user.id), text_value, markup)


async def cmd_cancel(message: Message, bot: Bot | None = None) -> None:
    if message.from_user and message.chat.type == "private":
        active_bot = _bot_of(message, bot)
        text_value = await _run(_clear_draft, str(message.from_user.id))
        await _staff_panel(active_bot, message.chat.id, str(message.from_user.id), text_value)


async def cb_staff(callback: CallbackQuery, bot: Bot | None = None) -> None:
    if not callback.data or not callback.from_user:
        return
    active_bot = _bot_of(callback, bot)
    await _answer_callback(active_bot, callback)
    message = callback.message
    if message is None or message.chat.type != "private":
        return
    chat_id = message.chat.id
    uid = str(callback.from_user.id)
    data = callback.data
    if not await _run(_staff_flag, uid):
        await _staff_panel(
            active_bot,
            chat_id,
            uid,
            "Раздел доступен действующим мастерам и администраторам с привязанным Telegram.",
        )
        return
    if data in ("iv:menu", "iv:cancel"):
        text_value, markup = await _run(_menu_view, uid)
        await _staff_panel(active_bot, chat_id, uid, text_value, markup)
        return
    if data in ("iv:announce-preview", "iv:announce-send"):
        if not await _run(_can_manage_flag, uid):
            await _staff_panel(active_bot, chat_id, uid, "Рассылка доступна только администраторам.")
            return
        if data == "iv:announce-preview":
            result = await _run(_announce_preview, uid)
            if result is None:
                await _staff_panel(active_bot, chat_id, uid, "Рассылка доступна только администраторам.")
                return
            text_value, markup = result
        else:
            text_value, markup = await _run(_announce_send, uid)
        await _staff_panel(active_bot, chat_id, uid, text_value, markup)
        return
    if data == "iv:export-candidates":
        await _send_export(active_bot, chat_id, uid, "candidates")
        return
    if data == "iv:day":
        text_value, markup = await _run(_begin_draft_message, uid, "day", None)
        await _staff_panel(active_bot, chat_id, uid, text_value, markup)
        return
    match = re.match(r"^iv:list:(20\d{2}-\d{2}-\d{2}):(\d{1,4})$", data)
    if match:
        text_value, markup = await _run(_list_text, uid, match.group(1), int(match.group(2)))
        await _staff_panel(active_bot, chat_id, uid, text_value, markup)
        return
    match = re.match(r"^iv:reviews:([a-zA-Z0-9-]{1,40}):(\d{1,4})$", data)
    if match:
        text_value, markup = await _run(_reviews_view, uid, match.group(1), int(match.group(2)))
        await _staff_panel(active_bot, chat_id, uid, text_value, markup)
        return
    match = re.match(r"^iv:slot:([a-zA-Z0-9-]{1,40})$", data)
    if match:
        text_value, markup = await _run(_slot_card, uid, match.group(1))
        await _staff_panel(active_bot, chat_id, uid, text_value, markup)
        return
    match = re.match(r"^iv:chat:([a-zA-Z0-9-]{1,40})$", data)
    if match:
        text_value, markup = await _run(_chat_view, uid, match.group(1))
        await _staff_panel(active_bot, chat_id, uid, text_value, markup)
        return
    match = re.match(r"^iv:(message|room|time|location):([a-zA-Z0-9-]{1,40})$", data)
    if match:
        text_value, markup = await _run(_begin_draft_message, uid, match.group(1), match.group(2))
        await _staff_panel(active_bot, chat_id, uid, text_value, markup)
        return
    match = re.match(r"^iv:ok:([a-f0-9]{12})$", data)
    if match:
        text_value, markup = await _run(_confirm_draft, uid, match.group(1))
        await _staff_panel(active_bot, chat_id, uid, text_value, markup)
        return
    await _staff_panel(active_bot, chat_id, uid, "Кнопка устарела. /help — открыть меню заново.")


# --- Кандидат: запись на собеседование ----------------------------------------------


def _place_key(place: str) -> str:
    return hashlib.sha256(place.encode()).hexdigest()[:12]


def _candidate_menu(telegram_id: str, notice: str = "") -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        user = _db_user(session, telegram_id)
        if user is None or user.status != Userstatus.ACTIVE:
            return (
                "Чтобы записаться, сначала откройте /start и войдите через свой Telegram. "
                "Если аккаунт не найден, напишите организаторам.",
                _keyboard([]),
            )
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
                else "Выберите удобный корпус, затем день и время. Мастера выбирать не нужно.",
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
    places = sorted({slot["location"] for slot in view["slots"]}, key=ru_sort_key)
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
        [
            (
                f"{date.split('-')[2]}.{date.split('-')[1]}.{date.split('-')[0]}",
                f"ivc:day:{key}:{date}",
            )
        ]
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
    date_parts = day.split("-")
    return (
        f"{place} · {date_parts[2]}.{date_parts[1]}\nВыберите свободное время.",
        _keyboard(rows),
    )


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
                    (
                        "Подтвердить перезапись" if view["booking"] else "Записаться",
                        f"ivc:book:{slot_id}",
                    )
                ],
                [("Назад", "ivc:places")],
            ]
        ),
    )


def _candidate_book(telegram_id: str, slot_id: str) -> tuple[str, InlineKeyboardMarkup]:
    with _session() as session:
        user = _db_user(session, telegram_id)
        if user is None or user.status != Userstatus.ACTIVE:
            return _candidate_menu(telegram_id)
        view = load_interview(session, user.id, utcnow())
        if (
            view is None
            or not view["allowed"]
            or view["final"]
            or view["bookingCancelled"]
            or not any(slot["id"] == slot_id for slot in view["slots"])
        ):
            return _candidate_menu(telegram_id, "Это время уже недоступно. Выберите другое.")
        result = book_slot(session, user.id, slot_id, utcnow())
    return _candidate_menu(telegram_id, str(result.get("message", "")))


async def candidate_besed(message: Message, bot: Bot | None = None) -> None:
    if not message.from_user or message.chat.type != "private":
        return
    active_bot = _bot_of(message, bot)
    text_value, markup = await _run(_candidate_menu, str(message.from_user.id))
    await _candidate_panel(active_bot, message.chat.id, str(message.from_user.id), text_value, markup)


async def cb_candidate(callback: CallbackQuery, bot: Bot | None = None) -> None:
    if not callback.data or not callback.from_user:
        return
    active_bot = _bot_of(callback, bot)
    await _answer_callback(active_bot, callback)
    message = callback.message
    if message is None or message.chat.type != "private":
        return
    chat_id = message.chat.id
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
                        _candidate_times,
                        uid,
                        match.group(1),
                        match.group(2),
                        min(int(match.group(3)), 100),
                    )
                else:
                    match = re.match(r"^ivc:(slot|book):([a-zA-Z0-9-]{1,40})$", data)
                    if match:
                        func = _candidate_book if match.group(1) == "book" else _candidate_confirm
                        text_value, markup = await _run(func, uid, match.group(2))
                    else:
                        text_value, markup = await _run(_candidate_menu, uid, "Кнопка устарела. Выберите время заново.")
    await _candidate_panel(active_bot, chat_id, uid, text_value, markup)


async def cb_arrive(callback: CallbackQuery, bot: Bot | None = None) -> None:
    if not callback.data or not callback.from_user:
        return
    active_bot = _bot_of(callback, bot)
    message = callback.message
    if message is None or message.chat.type != "private":
        await _answer_callback(active_bot, callback, text="Ответь в личном чате с ботом.")
        return
    parts = callback.data.split(":")
    answer = 0 if parts[1] == "yes" else 1
    notification_id = parts[2]
    telegram_id = str(callback.from_user.id)

    def save() -> str:
        with _session() as session:
            user = _db_user(session, telegram_id)
            if user is None or user.status != Userstatus.ACTIVE:
                return "unavailable"
            return save_arrival_choice(session, notification_id, answer, user.id, True)

    status = await _run(save)
    await _answer_callback(
        active_bot,
        callback,
        text=("Опрос недоступен. Напиши организаторам." if status == "unavailable" else "Спасибо за твой ответ"),
        show_alert=True,
    )


# --- Тексты и документы ---------------------------------------------------------------


def _claim_message(chat_id: int, message_id: int) -> bool:
    with _session() as session:
        claimed = claim_incoming_message(session, chat_id, message_id, utcnow())
        session.commit()
        return claimed


def _message_seen(chat_id: int, message_id: int) -> bool:
    with _session() as session:
        return incoming_message_seen(session, chat_id, message_id)


def _get_draft(telegram_id: str) -> dict[str, Any] | None:
    with _session() as session:
        return get_bot_draft(session, telegram_id)


async def on_text(message: Message, bot: Bot | None = None) -> None:
    if not message.from_user or message.chat.type != "private" or not message.text:
        return
    active_bot = _bot_of(message, bot)
    chat_id = message.chat.id
    uid = str(message.from_user.id)
    text_value = message.text.strip()
    if re.match(r"^(?:!\s*)?(?:помощь|help)$|^!$", text_value, re.IGNORECASE):
        await cmd_help(message, active_bot)
        return
    if re.match(r"^!\s*выгрузка$", text_value, re.IGNORECASE):
        await _send_export(active_bot, chat_id, uid, "interviews")
        return
    if text_value.startswith("/"):
        await _run(_clear_silent, uid)
        await _send_plain(active_bot, chat_id, "Такой команды нет. Есть вопрос — напишите его обычным сообщением.")
        return
    if await _run(_staff_flag, uid):
        if not await _run(_claim_message, chat_id, message.message_id):
            return
        draft = await _run(_get_draft, uid)
        if draft is not None:
            if draft["kind"] == "day":
                day = parse_bot_day(text_value)
                if day is None:
                    await _staff_panel(
                        active_bot,
                        chat_id,
                        uid,
                        "Дата не распознана. Введите ДД.ММ.ГГГГ или /cancel.",
                    )
                    return
                result = await _run(_list_text, uid, day, 0)
                await _staff_panel(active_bot, chat_id, uid, result[0], result[1])
                return
            filled_result = await _run(_fill_and_confirm, uid, text_value)
            if filled_result is not None:
                await _staff_panel(active_bot, chat_id, uid, filled_result[0], filled_result[1])
                return
        await _staff_panel(
            active_bot,
            chat_id,
            uid,
            "Выберите собеседование и действие через /help. "
            "Чтобы написать участнику, сначала нажмите «Написать участнику» в его карточке.",
        )
        return
    reply_text = await _run(
        _receive_text_once,
        _user(message.from_user),
        text_value,
        chat_id,
        message.message_id,
    )
    if reply_text:
        await _send_plain(active_bot, chat_id, reply_text)


def _receive_text(tg: TelegramWebAppUser, text: str) -> str:
    with _session() as session:
        result = receive_from_telegram(session, tg, text)
        session.commit()
        return str(result.get("reply") or "")


def _receive_text_once(tg: TelegramWebAppUser, text: str, chat_id: int, message_id: int) -> str:
    with _session() as session:
        if not claim_incoming_message(session, chat_id, message_id, utcnow()):
            return ""
        result = receive_from_telegram(session, tg, text)
        session.commit()
        return str(result.get("reply") or "")


async def on_file(message: Message, bot: Bot | None = None) -> None:
    if not message.from_user or message.chat.type != "private":
        return
    active_bot = _bot_of(message, bot)
    chat_id = message.chat.id
    app_url = get_settings().app_url
    caption = (message.caption or "").strip().lower()
    if caption != "заявление":
        if message.document:
            await _send_plain(
                active_bot,
                chat_id,
                "Домашнее задание сдаётся в анкете на сайте: выложите работу на Google Диск, "
                "Яндекс Диск или в облако VK и вставьте ссылку в раздел «Домашнее задание». "
                f"{app_url}/cabinet/application",
            )
        else:
            await _send_plain(
                active_bot,
                chat_id,
                "Принимаю текст: вопрос организаторам — обычным сообщением. "
                "Домашнее задание — ссылками в анкете на сайте.",
            )
        return
    uid = str(message.from_user.id)
    if await _run(_message_seen, chat_id, message.message_id):
        return
    if not await _run(_can_scan_now, uid):
        await _send_plain(
            active_bot,
            chat_id,
            "Прислать заявление можно после приглашения и до отправки анкеты участника.",
        )
        return
    file_obj = message.document or (message.photo[-1] if message.photo else None)
    if file_obj is None:
        return
    file_size = getattr(file_obj, "file_size", None) or 0
    if file_size > 8 * 1024 * 1024:
        await _send_plain(
            active_bot,
            chat_id,
            "Файл слишком большой. Пришли подписанное заявление размером до 8 МБ.",
        )
        return
    try:
        loaded: Any = await active_bot.download(file_obj.file_id)
        data = loaded.read() if hasattr(loaded, "read") else bytes(loaded or b"")
        reply = await _run(_accept_scan_once, uid, data, chat_id, message.message_id)
    except Exception:
        reply = "Не удалось сохранить заявление. Попробуй прислать его ещё раз."
    if reply:
        await _send_plain(active_bot, chat_id, reply)


async def on_other(message: Message, bot: Bot | None = None) -> None:
    if message.from_user and message.chat.type == "private":
        active_bot = _bot_of(message, bot)
        await _send_plain(
            active_bot,
            message.chat.id,
            "Принимаю текст: вопрос организаторам — обычным сообщением. Домашнее задание — ссылками в анкете на сайте.",
        )


def _can_scan(telegram_id: str) -> bool:
    with _session() as session:
        return can_receive_scan(session, telegram_id)


def _accept_scan(telegram_id: str, data: bytes) -> str:
    with _session() as session:
        return save_consent_scan(session, telegram_id, data)


def _accept_scan_once(telegram_id: str, data: bytes, chat_id: int, message_id: int) -> str:
    with _session() as session:
        if not claim_incoming_message(session, chat_id, message_id, utcnow()):
            return ""
        reply = save_consent_scan(session, telegram_id, data)
        session.commit()
        return reply


async def _set_commands(bot: Bot) -> None:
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


def build_router() -> Router:
    bot_router = Router()
    bot_router.message.register(cmd_start, Command("start"))
    bot_router.message.register(cmd_password, Command("password"))
    bot_router.message.register(cmd_help, Command("help", "interviews"))
    bot_router.message.register(cmd_today, Command("today"))
    bot_router.message.register(cmd_tomorrow, Command("tomorrow"))
    bot_router.message.register(cmd_cancel, Command("cancel"))
    bot_router.message.register(candidate_besed, F.text.regexp(r"^!\s*собес$", flags=re.IGNORECASE))
    bot_router.message.register(on_text, F.text)
    bot_router.message.register(on_file, F.document | F.photo)
    bot_router.message.register(on_other)
    bot_router.callback_query.register(cb_login, F.data.startswith("login:"))
    bot_router.callback_query.register(cb_login_no, F.data == "login_no")
    bot_router.callback_query.register(cb_staff, F.data.startswith("iv:"))
    bot_router.callback_query.register(cb_candidate, F.data.startswith("ivc:"))
    bot_router.callback_query.register(cb_arrive, F.data.regexp(r"^arrive:(yes|no):[a-z0-9-]{1,40}$"))
    return bot_router


router = build_router()


def create_dispatcher() -> Dispatcher:
    dispatcher = Dispatcher()
    dedup = UpdateDeduplicator(max_size=DEDUP_MAX_SIZE, ttl=DEDUP_TTL)

    async def dedup_update(
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        update_id = getattr(event, "update_id", None)
        if isinstance(update_id, int) and dedup.is_duplicate(update_id):
            logger.info("Повторный Telegram update_id=%s пропущен.", update_id)
            return None
        return await handler(event, data)

    dispatcher.update.outer_middleware(dedup_update)
    dispatcher.include_router(build_router())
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
