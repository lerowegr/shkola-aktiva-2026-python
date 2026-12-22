"""Edit-in-place панель Telegram-бота.

Повторяет поведение старого ``bot/interview-panel.ts``: находит сохранённое
сообщение панели в settings и редактирует его (текст или подпись) с нужной
клавиатурой. Если сообщение удалено или недоступно для редактирования —
отправляет новое и обновляет сохранённый messageId. Обычные сообщения
кандидату идут мимо панели.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardMarkup, Message
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_session_factory
from app.domain.bot_panel import (
    PanelState,
    candidate_panel_key,
    load_bot_panel,
    panel_key,
    save_bot_panel,
)
from app.domain.interview_bot import _bot_actor
from app.models import Users, Userstatus

T = TypeVar("T")
SessionFactory = Callable[[], Session]
Runner = Callable[..., Awaitable[Any]]

_NOT_MODIFIED = re.compile(r"message is not modified", re.IGNORECASE)
_NO_TEXT = re.compile(
    r"there is no text in the message to edit|message has no text|no text in the message",
    re.IGNORECASE,
)
_MISSING = re.compile(
    r"message to edit not found|message can['’]?t be edited|message_id_invalid|"
    r"message id invalid|message not found|no caption in the message",
    re.IGNORECASE,
)


def _default_session() -> Session:
    return get_session_factory()()


def _load_state(factory: SessionFactory, key: str) -> PanelState | None:
    with factory() as session:
        return load_bot_panel(session, key)


def _save_state(factory: SessionFactory, key: str, state: PanelState) -> None:
    with factory() as session:
        save_bot_panel(session, key, state)


def _resolve_actor_id(factory: SessionFactory, telegram_id: str) -> str | None:
    with factory() as session:
        actor = _bot_actor(session, telegram_id)
        return actor.id if actor is not None else None


def _resolve_candidate_id(factory: SessionFactory, telegram_id: str) -> str | None:
    with factory() as session:
        user = session.execute(select(Users).where(Users.telegramId == telegram_id)).scalar_one_or_none()
        if user is None or user.status != Userstatus.ACTIVE:
            return None
        return user.id


def _message_id(sent: object) -> int | None:
    if isinstance(sent, Message):
        return sent.message_id
    value = sent.get("message_id") if isinstance(sent, dict) else getattr(sent, "message_id", None)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


async def render_bot_panel(
    bot: Bot,
    chat_id: int,
    key: str,
    text: str,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
    session_factory: SessionFactory | None = None,
    runner: Runner | None = None,
) -> None:
    factory = session_factory or _default_session
    run: Runner = runner or asyncio.to_thread
    old = await run(_load_state, factory, key)
    updated = False
    edit_markup = reply_markup if reply_markup is not None else InlineKeyboardMarkup(inline_keyboard=[])
    if old is not None and old.chat_id == chat_id:
        try:
            edited = await bot.edit_message_text(
                text=text,
                chat_id=chat_id,
                message_id=old.message_id,
                reply_markup=edit_markup,
            )
            updated = edited is not False
        except TelegramAPIError as error:
            description = str(getattr(error, "message", "")) or str(error)
            if _NOT_MODIFIED.search(description):
                updated = True
            elif _NO_TEXT.search(description):
                updated = await _edit_caption(bot, chat_id, old.message_id, text, edit_markup, run)
            elif not _MISSING.search(description):
                raise
    if not updated:
        sent = await bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)
        message_id = _message_id(sent)
        if message_id is not None:
            await run(_save_state, factory, key, PanelState(chat_id=chat_id, message_id=message_id))


async def _edit_caption(
    bot: Bot,
    chat_id: int,
    message_id: int,
    text: str,
    reply_markup: InlineKeyboardMarkup,
    run: Runner,
) -> bool:
    try:
        edited = await bot.edit_message_caption(
            caption=text,
            chat_id=chat_id,
            message_id=message_id,
            reply_markup=reply_markup,
        )
        return edited is not False
    except TelegramAPIError as error:
        description = str(getattr(error, "message", "")) or str(error)
        if _NOT_MODIFIED.search(description):
            return True
        if _MISSING.search(description):
            return False
        raise


async def _send_plain(
    bot: Bot,
    chat_id: int,
    text: str,
    reply_markup: InlineKeyboardMarkup | None,
) -> None:
    if reply_markup is not None and not reply_markup.inline_keyboard:
        reply_markup = None
    await bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)


async def interview_panel(
    bot: Bot,
    chat_id: int,
    telegram_id: str,
    text: str,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
    session_factory: SessionFactory | None = None,
    runner: Runner | None = None,
) -> None:
    """Панель мастера: ключ ``bot-interview-panel:<actorId>``."""
    factory = session_factory or _default_session
    run: Runner = runner or asyncio.to_thread
    actor_id = await run(_resolve_actor_id, factory, telegram_id)
    if actor_id is None:
        await _send_plain(bot, chat_id, text, reply_markup)
        return
    await render_bot_panel(
        bot,
        chat_id,
        panel_key(actor_id),
        text,
        reply_markup=reply_markup,
        session_factory=factory,
        runner=run,
    )


async def candidate_interview_panel(
    bot: Bot,
    chat_id: int,
    telegram_id: str,
    text: str,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
    session_factory: SessionFactory | None = None,
    runner: Runner | None = None,
) -> None:
    """Панель кандидата: ключ ``bot-candidate-interview-panel:<userId>``."""
    factory = session_factory or _default_session
    run: Runner = runner or asyncio.to_thread
    user_id = await run(_resolve_candidate_id, factory, telegram_id)
    if user_id is None:
        await _send_plain(bot, chat_id, text, reply_markup)
        return
    await render_bot_panel(
        bot,
        chat_id,
        candidate_panel_key(user_id),
        text,
        reply_markup=reply_markup,
        session_factory=factory,
        runner=run,
    )
