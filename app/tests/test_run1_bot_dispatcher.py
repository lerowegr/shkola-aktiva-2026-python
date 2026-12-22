"""Диспетчер бота и edit-in-place панель на фейковом Telegram API."""

from __future__ import annotations

import asyncio
import io
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast

import pytest
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Update
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.bot import main as bot_main
from app.core.ids import new_cuid
from app.core.time import msk_day_key, msk_format, utcnow
from app.domain.bot_panel import UpdateDeduplicator, candidate_panel_key, panel_key
from app.models import (
    Applications,
    AssessmentInvites,
    AssessmentSessions,
    AuditLogs,
    InterviewBookings,
    InterviewSlots,
    Messages,
    Notifications,
    Participation,
    Reviews,
    Roles,
    Seasons,
    Settings,
    SlotInterviewers,
    StageDecisions,
    Stages,
    TelegramLinkCodes,
    TelegramLoginCodes,
    UserRoles,
    Users,
    Userstatus,
)


@dataclass
class FakeTelegram:
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    missing_ids: set[int] = field(default_factory=set)
    no_text_ids: set[int] = field(default_factory=set)
    not_modified_ids: set[int] = field(default_factory=set)
    next_message_id: int = 5000
    scan_data: bytes = b"%PDF-1.7 test scan"
    download_error: bool = False

    def record(self, method: str, kwargs: dict[str, Any]) -> None:
        self.calls.append((method, kwargs))

    def new_message(self) -> int:
        self.next_message_id += 1
        return self.next_message_id

    def last(self, method: str) -> tuple[str, dict[str, Any]] | None:
        for name, payload in reversed(self.calls):
            if name == method:
                return name, payload
        return None

    def count(self, method: str) -> int:
        return sum(1 for name, _ in self.calls if name == method)

    def messages(self, method: str) -> list[dict[str, Any]]:
        return [payload for name, payload in self.calls if name == method]


@dataclass
class BotEnv:
    session: Session
    factory: Callable[[], Session]
    fake: FakeTelegram
    bot: Bot
    dispatcher: Dispatcher
    update_serial: int = 0
    message_serial: int = 0

    def fresh(self) -> Session:
        return self.factory()

    def new_update_id(self) -> int:
        self.update_serial += 1
        return 100000 + self.update_serial

    def message_update(
        self,
        text: str | None = None,
        *,
        from_id: int = 12,
        update_id: int | None = None,
        message_id: int | None = None,
        chat_type: str = "private",
        chat_id: int | None = None,
        caption: str | None = None,
        document: dict[str, Any] | None = None,
        photo: list[dict[str, Any]] | None = None,
    ) -> Update:
        if message_id is None:
            self.message_serial += 1
            message_id = 100 + self.message_serial
        chat = (
            {"id": chat_id or from_id, "type": "private", "first_name": "Тест"}
            if chat_type == "private"
            else {"id": chat_id or -100, "type": "group", "title": "Группа"}
        )
        message: dict[str, Any] = {
            "message_id": message_id,
            "date": int(datetime.now(UTC).timestamp()),
            "chat": chat,
            "from": {"id": from_id, "is_bot": False, "first_name": "Тест"},
        }
        if text is not None:
            message["text"] = text
        if caption is not None:
            message["caption"] = caption
        if document is not None:
            message["document"] = document
        if photo is not None:
            message["photo"] = photo
        return Update.model_validate(
            {"update_id": update_id if update_id is not None else self.new_update_id(), "message": message},
            context={"bot": self.bot},
        )

    def callback_update(
        self,
        data: str,
        *,
        from_id: int = 11,
        update_id: int | None = None,
        message_id: int = 1,
        chat_type: str = "private",
    ) -> Update:
        chat = (
            {"id": from_id, "type": "private", "first_name": "Тест"}
            if chat_type == "private"
            else {"id": -100, "type": "group", "title": "Группа"}
        )
        message: dict[str, Any] = {
            "message_id": message_id,
            "date": int(datetime.now(UTC).timestamp()),
            "chat": chat,
            "text": "Панель",
        }
        if chat_type != "private":
            message["from"] = {"id": 11, "is_bot": True, "first_name": "Бот"}
        payload = {
            "update_id": update_id if update_id is not None else self.new_update_id(),
            "callback_query": {
                "id": f"cb-{self.update_serial + 1}",
                "from": {"id": from_id, "is_bot": False, "first_name": "Тест"},
                "chat_instance": "test",
                "data": data,
                "message": message,
            },
        }
        return Update.model_validate(payload, context={"bot": self.bot})

    async def dispatch(self, update: Update, dispatcher: Dispatcher | None = None) -> Any:
        return await (dispatcher or self.dispatcher).feed_update(self.bot, update)


def _bad_request(message: str) -> TelegramBadRequest:
    return TelegramBadRequest(method=cast(Any, None), message=message)


def _install_fake_bot(bot: Bot, fake: FakeTelegram) -> None:
    async def send_message(**kwargs: Any) -> SimpleNamespace:
        fake.record("sendMessage", dict(kwargs))
        return SimpleNamespace(message_id=fake.new_message())

    async def edit_message_text(**kwargs: Any) -> bool:
        fake.record("editMessageText", dict(kwargs))
        message_id = kwargs.get("message_id")
        if message_id in fake.missing_ids:
            raise _bad_request("Bad Request: message to edit not found")
        if message_id in fake.no_text_ids:
            raise _bad_request("Bad Request: there is no text in the message to edit")
        if message_id in fake.not_modified_ids:
            raise _bad_request("Bad Request: message is not modified")
        return True

    async def edit_message_caption(**kwargs: Any) -> bool:
        fake.record("editMessageCaption", dict(kwargs))
        message_id = kwargs.get("message_id")
        if message_id in fake.missing_ids:
            raise _bad_request("Bad Request: message to edit not found")
        if message_id in fake.not_modified_ids:
            raise _bad_request("Bad Request: message is not modified")
        return True

    async def answer_callback_query(**kwargs: Any) -> bool:
        fake.record("answerCallbackQuery", dict(kwargs))
        return True

    async def send_document(**kwargs: Any) -> SimpleNamespace:
        fake.record("sendDocument", dict(kwargs))
        return SimpleNamespace(message_id=fake.new_message())

    async def download(file_id: str, *args: Any, **kwargs: Any) -> io.BytesIO:
        fake.record("download", {"file_id": file_id})
        if fake.download_error:
            raise RuntimeError("download failed")
        return io.BytesIO(fake.scan_data)

    async def set_my_commands(*args: Any, **kwargs: Any) -> bool:
        fake.record("setMyCommands", {"args": list(args), "kwargs": kwargs})
        return True

    methods: dict[str, Any] = {
        "send_message": send_message,
        "edit_message_text": edit_message_text,
        "edit_message_caption": edit_message_caption,
        "answer_callback_query": answer_callback_query,
        "send_document": send_document,
        "download": download,
        "set_my_commands": set_my_commands,
    }
    for name, method in methods.items():
        setattr(bot, name, method)


@pytest.fixture
def bot_env(engine: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[BotEnv]:
    connection = engine.connect()
    transaction = connection.begin()

    def factory() -> Session:
        return Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

    session = factory()
    fake = FakeTelegram()
    bot = Bot("42:TEST-TOKEN")
    _install_fake_bot(bot, fake)
    dispatcher = bot_main.create_dispatcher()

    async def inline_run(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        return func(*args, **kwargs)

    monkeypatch.setattr(bot_main, "_run", inline_run)
    monkeypatch.setattr(bot_main, "_session", factory)
    env = BotEnv(session=session, factory=factory, fake=fake, bot=bot, dispatcher=dispatcher)
    try:
        yield env
    finally:
        session.close()
        transaction.rollback()
        connection.close()


def _sql_value(value: object) -> object:
    return value.value if hasattr(value, "value") else value


def make_user(
    session: Session,
    telegram: str | None,
    *,
    first_name: str = "Участник",
    last_name: str = "Тестов",
    middle_name: str | None = None,
    owner: bool = False,
) -> Users:
    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.test",
        login=f"login-{new_cuid()[-8:]}",
        telegramId=telegram,
        telegramUsername=None,
        firstName=first_name,
        lastName=last_name,
        middleName=middle_name,
        status=Userstatus.ACTIVE,
        isOwner=owner,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    session.add(user)
    session.flush()
    return user


def make_staff(
    session: Session,
    telegram: str,
    permissions: list[str],
    *,
    first_name: str = "Мастер",
    last_name: str = "Отбора",
) -> Users:
    user = make_user(session, telegram, first_name=first_name, last_name=last_name)
    role = Roles(
        id=new_cuid(),
        name=f"Роль {new_cuid()[-6:]}",
        slug=f"r-{new_cuid()[-8:]}",
        permissions=permissions,
        isSystem=False,
        priority=1,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    session.add(role)
    session.flush()
    session.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id, assignedAt=utcnow()))
    session.flush()
    return user


def make_season(session: Session) -> Seasons:
    session.execute(update(Seasons).values(isCurrent=False))
    now = utcnow()
    season = Seasons(
        id=new_cuid(),
        slug=f"s-{new_cuid()[-8:]}",
        title="Сезон",
        year=2026,
        isCurrent=True,
        createdAt=now,
        updatedAt=now,
    )
    session.add(season)
    session.flush()
    for kind, order in (("APPLICATION", 1), ("ASSESSMENT", 3), ("INTERVIEW", 4)):
        session.add(
            Stages(
                id=new_cuid(),
                seasonId=season.id,
                kind=kind,
                title=kind,
                order=order,
                mode="OPEN",
                createdAt=now,
                updatedAt=now,
            )
        )
    session.flush()
    return season


def make_candidate(
    session: Session,
    season: Seasons,
    telegram: str | None,
    *,
    attended: bool = True,
    accepted: bool = False,
    first_name: str = "Анна",
    last_name: str = "Смирнова",
    middle_name: str | None = "Игоревна",
) -> tuple[Users, Applications]:
    user = make_user(session, telegram, first_name=first_name, last_name=last_name, middle_name=middle_name)
    application = Applications(
        id=new_cuid(),
        seasonId=season.id,
        userId=user.id,
        status="SUBMITTED",
        firstName=first_name,
        lastName=last_name,
        middleName=middle_name,
        submittedAt=utcnow(),
        updatedAt=utcnow(),
    )
    session.add(application)
    session.flush()
    assessment = AssessmentSessions(
        id=new_cuid(),
        seasonId=season.id,
        title="ЦО",
        startsAt=utcnow() + timedelta(days=1),
        reserve=False,
        capacity=50,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    session.add(assessment)
    session.flush()
    session.add(
        AssessmentInvites(
            id=new_cuid(),
            sessionId=assessment.id,
            applicationId=application.id,
            invitedAt=utcnow(),
            attended=attended,
            reserveQueued=False,
            reserveOffered=False,
        )
    )
    if accepted:
        session.add(
            StageDecisions(
                id=new_cuid(),
                applicationId=application.id,
                stageKind="INTERVIEW",
                outcome="PASSED",
                decidedAt=utcnow(),
                publishedAt=None,
            )
        )
    session.flush()
    return user, application


def make_slot(
    session: Session,
    season: Seasons,
    master: Users,
    *,
    days: int = 2,
    hour_msk: int = 10,
    location: str = "Рязанка",
    room: str | None = None,
    application: Applications | None = None,
) -> InterviewSlots:
    day = msk_day_key(utcnow() + timedelta(days=days))
    starts = datetime.fromisoformat(f"{day}T{hour_msk:02d}:00:00+03:00").astimezone(UTC).replace(tzinfo=None)
    slot = InterviewSlots(
        id=new_cuid(),
        seasonId=season.id,
        startsAt=starts,
        endsAt=starts + timedelta(minutes=45),
        location=location,
        room=room,
        capacity=1,
        createdAt=utcnow(),
    )
    session.add(slot)
    session.flush()
    session.add(SlotInterviewers(id=new_cuid(), slotId=slot.id, userId=master.id))
    if application is not None:
        session.add(
            InterviewBookings(
                id=new_cuid(),
                slotId=slot.id,
                applicationId=application.id,
                createdAt=utcnow(),
            )
        )
        session.add(
            Reviews(
                id=new_cuid(),
                applicationId=application.id,
                stageKind="INTERVIEW",
                reviewerId=master.id,
                assignedAt=utcnow(),
                updatedAt=utcnow(),
            )
        )
    session.flush()
    return slot


def make_base(
    session: Session,
    *,
    master_permissions: list[str] | None = None,
    accepted: bool = False,
) -> dict[str, Any]:
    now = utcnow()
    season = make_season(session)
    master = make_staff(
        session,
        "11",
        master_permissions if master_permissions is not None else ["applications.review", "messages.reply"],
    )
    admin = make_user(session, "13", first_name="Главный", last_name="Админ", owner=True)
    candidate, application = make_candidate(session, season, "12", accepted=accepted)
    slot = make_slot(session, season, master, application=application)
    return {
        "now": now,
        "season": season,
        "master": master,
        "admin": admin,
        "candidate": candidate,
        "application": application,
        "slot": slot,
    }


def _settings_row(session: Session, key: str) -> Settings | None:
    session.expire_all()
    return session.get(Settings, key)


def _panel_state(session: Session, key: str) -> tuple[int, int]:
    row = _settings_row(session, key)
    assert row is not None and isinstance(row.data, dict)
    return int(row.data["chatId"]), int(row.data["messageId"])


def _button_data(call: dict[str, Any]) -> list[str]:
    markup = call.get("reply_markup")
    if markup is None:
        return []
    result: list[str] = []
    for row in markup.inline_keyboard:
        for button in row:
            if button.callback_data:
                result.append(button.callback_data)
    return result


def test_update_deduplicator_lru_and_ttl() -> None:
    moment = [1000.0]
    dedup = UpdateDeduplicator(max_size=2, ttl=timedelta(seconds=10), clock=lambda: moment[0])
    assert dedup.is_duplicate(1) is False
    assert dedup.is_duplicate(1) is True
    assert dedup.is_duplicate(2) is False
    assert dedup.is_duplicate(3) is False
    # 1 вытеснен по размеру (остались 2 и 3)
    assert dedup.is_duplicate(1) is False
    assert len(dedup) == 2
    moment[0] += 11
    assert dedup.is_duplicate(1) is False
    assert len(dedup) == 1


async def _impl_staff_panel_edit_in_place_and_missing_fallback(bot_env: BotEnv) -> None:
    data = make_base(bot_env.session)
    bot_env.session.commit()
    master = data["master"]
    slot = data["slot"]
    key = panel_key(master.id)
    assert key == f"bot-interview-panel:{master.id}"

    await bot_env.dispatch(bot_env.message_update("!помощь", from_id=11))
    assert bot_env.fake.count("sendMessage") == 1
    first = bot_env.fake.last("sendMessage")
    assert first is not None
    assert first[1]["chat_id"] == 11
    assert "Мои собеседования" in str(first[1]["text"])
    assert any(b.startswith("iv:list:") for b in _button_data(first[1]))
    chat_id, message_id = _panel_state(bot_env.session, key)
    assert (chat_id, message_id) == (11, bot_env.fake.next_message_id)

    await bot_env.dispatch(bot_env.callback_update(f"iv:slot:{slot.id}", from_id=11))
    assert bot_env.fake.count("sendMessage") == 1
    edited = bot_env.fake.last("editMessageText")
    assert edited is not None
    assert edited[1]["chat_id"] == 11 and edited[1]["message_id"] == message_id
    assert "Смирнова Анна Игоревна" in str(edited[1]["text"])
    assert f"iv:reviews:{slot.id}:0" in _button_data(edited[1])
    assert bot_env.fake.count("deleteMessage") == 0

    await bot_env.dispatch(bot_env.callback_update(f"iv:reviews:{slot.id}:0", from_id=11))
    reviews = bot_env.fake.last("editMessageText")
    assert reviews is not None and "Предыдущие оценки" in str(reviews[1]["text"])
    assert bot_env.fake.count("sendMessage") == 1

    # Ошибки staff-ветки тоже редактируют панель, а не спамят новыми сообщениями.
    await bot_env.dispatch(bot_env.callback_update("iv:announce-preview", from_id=11))
    announce_error = bot_env.fake.last("editMessageText")
    assert announce_error is not None
    assert "Рассылка доступна только администраторам." in str(announce_error[1]["text"])
    await bot_env.dispatch(bot_env.message_update("!выгрузка", from_id=11))
    export_error = bot_env.fake.last("editMessageText")
    assert export_error is not None
    assert "Выгрузка доступна только администраторам с правом управления собеседованиями." in str(
        export_error[1]["text"]
    )
    await bot_env.dispatch(bot_env.callback_update("iv:day", from_id=11))
    day_error = bot_env.fake.last("editMessageText")
    assert day_error is not None
    assert "Действие недоступно" in str(day_error[1]["text"])
    assert bot_env.fake.count("sendDocument") == 0
    assert bot_env.fake.count("sendMessage") == 1

    # Telegram сообщает, что сообщение панели не найдено — отправляем новое.
    bot_env.fake.missing_ids.add(message_id)
    await bot_env.dispatch(bot_env.callback_update(f"iv:chat:{slot.id}", from_id=11))
    assert bot_env.fake.count("sendMessage") == 2
    sent = bot_env.fake.last("sendMessage")
    assert sent is not None and "Сообщений пока нет." in str(sent[1]["text"])
    chat_id, new_message_id = _panel_state(bot_env.session, key)
    assert new_message_id != message_id
    assert chat_id == 11 and new_message_id == bot_env.fake.next_message_id

    # Следующее действие снова редактирует уже новое сообщение.
    await bot_env.dispatch(bot_env.callback_update("iv:menu", from_id=11))
    assert bot_env.fake.count("sendMessage") == 2
    edited = bot_env.fake.last("editMessageText")
    assert edited is not None and edited[1]["message_id"] == new_message_id

    # "message is not modified" — не ошибка, новое сообщение не отправляется.
    bot_env.fake.not_modified_ids.add(new_message_id)
    await bot_env.dispatch(bot_env.callback_update("iv:menu", from_id=11))
    assert bot_env.fake.count("sendMessage") == 2
    assert _panel_state(bot_env.session, key) == (11, new_message_id)


async def _impl_staff_panel_caption_fallback(bot_env: BotEnv) -> None:
    data = make_base(bot_env.session)
    bot_env.session.commit()
    master = data["master"]
    key = panel_key(master.id)
    bot_env.session.add(
        Settings(
            id=key,
            data={"chatId": 11, "messageId": 777},
            updatedAt=utcnow(),
        )
    )
    bot_env.session.commit()
    bot_env.fake.no_text_ids.add(777)

    await bot_env.dispatch(bot_env.message_update("/help", from_id=11))
    assert bot_env.fake.count("editMessageText") == 1
    assert bot_env.fake.count("editMessageCaption") == 1
    caption = bot_env.fake.last("editMessageCaption")
    assert caption is not None
    assert caption[1]["chat_id"] == 11 and caption[1]["message_id"] == 777
    assert "Мои собеседования" in str(caption[1]["caption"])
    assert any(b.startswith("iv:list:") for b in _button_data(caption[1]))
    assert bot_env.fake.count("sendMessage") == 0
    assert _panel_state(bot_env.session, key) == (11, 777)


async def _impl_staff_callback_and_draft_full_path(bot_env: BotEnv) -> None:
    data = make_base(bot_env.session)
    bot_env.session.commit()
    session = bot_env.session
    admin = data["admin"]
    candidate = data["candidate"]
    application = data["application"]
    slot = data["slot"]
    key = panel_key(admin.id)

    await bot_env.dispatch(bot_env.message_update("!помощь", from_id=13))
    first = bot_env.fake.last("sendMessage")
    assert first is not None
    assert "Собеседования всех мастеров" in str(first[1]["text"])
    buttons = _button_data(first[1])
    assert "iv:day" in buttons and "iv:export-candidates" in buttons and "iv:announce-preview" in buttons
    panel_chat, panel_message = _panel_state(session, key)

    await bot_env.dispatch(bot_env.callback_update("iv:day", from_id=13))
    day_prompt = bot_env.fake.last("editMessageText")
    assert day_prompt is not None and "Введите дату" in str(day_prompt[1]["text"])
    assert "iv:cancel" in _button_data(day_prompt[1])

    # Неверная дата остаётся в панели.
    await bot_env.dispatch(bot_env.message_update("31.02.2026", from_id=13))
    bad_day = bot_env.fake.last("editMessageText")
    assert bad_day is not None and "Дата не распознана" in str(bad_day[1]["text"])

    day = msk_day_key(slot.startsAt)
    await bot_env.dispatch(bot_env.message_update(f"{day[8:10]}.{day[5:7]}.{day[0:4]}", from_id=13))
    listed = bot_env.fake.last("editMessageText")
    assert listed is not None
    assert "Все собеседования на" in str(listed[1]["text"])
    assert f"iv:slot:{slot.id}" in _button_data(listed[1])
    assert _settings_row(session, f"bot-interview:{admin.id}") is None

    await bot_env.dispatch(bot_env.callback_update(f"iv:list:{day}:0", from_id=13))
    listed2 = bot_env.fake.last("editMessageText")
    assert listed2 is not None and f"iv:slot:{slot.id}" in _button_data(listed2[1])

    await bot_env.dispatch(bot_env.callback_update(f"iv:slot:{slot.id}", from_id=13))
    card = bot_env.fake.last("editMessageText")
    assert card is not None and "Смирнова Анна Игоревна" in str(card[1]["text"])
    card_buttons = _button_data(card[1])
    assert f"iv:reviews:{slot.id}:0" in card_buttons
    assert f"iv:message:{slot.id}" in card_buttons
    assert f"iv:chat:{slot.id}" in card_buttons
    assert f"iv:time:{slot.id}" in card_buttons and f"iv:room:{slot.id}" in card_buttons
    assert f"iv:location:{slot.id}" in card_buttons

    await bot_env.dispatch(bot_env.callback_update(f"iv:reviews:{slot.id}:0", from_id=13))
    reviews = bot_env.fake.last("editMessageText")
    assert reviews is not None and "Предыдущие оценки" in str(reviews[1]["text"])

    await bot_env.dispatch(bot_env.callback_update(f"iv:chat:{slot.id}", from_id=13))
    chat = bot_env.fake.last("editMessageText")
    assert chat is not None and "Сообщений пока нет." in str(chat[1]["text"])

    # Черновик сообщения участнику и отмена кнопкой (кнопка возвращает меню).
    await bot_env.dispatch(bot_env.callback_update(f"iv:message:{slot.id}", from_id=13))
    msg_prompt = bot_env.fake.last("editMessageText")
    assert msg_prompt is not None and "Следующее текстовое сообщение станет черновиком" in str(msg_prompt[1]["text"])
    await bot_env.dispatch(bot_env.callback_update("iv:cancel", from_id=13))
    cancelled = bot_env.fake.last("editMessageText")
    assert cancelled is not None and "Собеседования всех мастеров" in str(cancelled[1]["text"])
    assert _settings_row(session, f"bot-interview:{admin.id}") is None

    # Сообщение участнику: текст → подтверждение → повторное подтверждение не дублирует.
    await bot_env.dispatch(bot_env.callback_update(f"iv:message:{slot.id}", from_id=13))
    await bot_env.dispatch(bot_env.message_update("Жду на первом этаже", from_id=13))
    preview = bot_env.fake.last("editMessageText")
    assert preview is not None
    assert "Отправить сообщение" in str(preview[1]["text"])
    confirm_buttons = _button_data(preview[1])
    confirm_data = next(button for button in confirm_buttons if button.startswith("iv:ok:"))
    await bot_env.dispatch(bot_env.callback_update(confirm_data, from_id=13))
    sent_result = bot_env.fake.last("editMessageText")
    assert sent_result is not None and "Сообщение сохранено" in str(sent_result[1]["text"])
    with bot_env.fresh() as fresh:
        messages = fresh.execute(select(Messages)).scalars().all()
        assert len(messages) == 1
        message = messages[0]
        assert message.text == "Жду на первом этаже"
        assert _sql_value(message.author) == "STAFF"
        assert _sql_value(message.via) == "TELEGRAM"
        assert (
            fresh.execute(select(AuditLogs).where(AuditLogs.action == "message.reply")).scalars().all().__len__() == 1
        )
        notices = fresh.execute(select(Notifications).where(Notifications.userId == candidate.id)).scalars().all()
        assert len(notices) == 1 and notices[0].body == "Жду на первом этаже"
    await bot_env.dispatch(bot_env.callback_update(confirm_data, from_id=13))
    stale = bot_env.fake.last("editMessageText")
    assert stale is not None and "Подтверждение устарело" in str(stale[1]["text"])
    with bot_env.fresh() as fresh:
        assert fresh.execute(select(Messages)).scalars().all().__len__() == 1

    await bot_env.dispatch(bot_env.callback_update(f"iv:chat:{slot.id}", from_id=13))
    chat_after = bot_env.fake.last("editMessageText")
    assert chat_after is not None and "Жду на первом этаже" in str(chat_after[1]["text"])

    # Изменение времени: без расхода попытки кандидата, с новым booking id.
    old_booking_id = session.execute(
        select(InterviewBookings.id).where(InterviewBookings.applicationId == application.id)
    ).scalar_one()
    new_start = utcnow() + timedelta(days=4)
    new_day = msk_day_key(new_start)
    new_time_text = f"{new_day[8:10]}.{new_day[5:7]}.{new_day[0:4]} {msk_format(new_start, 'HH:mm')}"
    # Убедимся, что время в будущем и не совпадает с исходным.
    base_dt = datetime.fromisoformat(f"{new_day}T{msk_format(new_start, 'HH:mm')}:00+03:00")
    if base_dt.astimezone(UTC).replace(tzinfo=None) <= utcnow():
        new_time_text = f"{(utcnow() + timedelta(days=5, hours=1)):%d.%m.%Y %H:%M}"
    await bot_env.dispatch(bot_env.callback_update(f"iv:time:{slot.id}", from_id=13))
    time_prompt = bot_env.fake.last("editMessageText")
    assert time_prompt is not None and "Введите новое начало" in str(time_prompt[1]["text"])
    await bot_env.dispatch(bot_env.message_update(new_time_text, from_id=13))
    time_preview = bot_env.fake.last("editMessageText")
    assert time_preview is not None and "Подтвердить изменение" in str(time_preview[1]["text"])
    time_confirm = next(button for button in _button_data(time_preview[1]) if button.startswith("iv:ok:"))
    await bot_env.dispatch(bot_env.callback_update(time_confirm, from_id=13))
    time_result = bot_env.fake.last("editMessageText")
    assert time_result is not None and "Изменение сохранено в журнале" in str(time_result[1]["text"])
    with bot_env.fresh() as fresh:
        refreshed = fresh.get(InterviewSlots, slot.id)
        assert refreshed is not None and refreshed.startsAt != slot.startsAt
        assert refreshed.startsAt > utcnow()
        refreshed_app = fresh.get(Applications, application.id)
        assert refreshed_app is not None and refreshed_app.interviewReschedulesUsed == 0
        active_bookings = (
            fresh.execute(
                select(InterviewBookings).where(
                    InterviewBookings.applicationId == application.id,
                    InterviewBookings.cancelledAt.is_(None),
                )
            )
            .scalars()
            .all()
        )
        assert len(active_bookings) == 1 and active_bookings[0].id != old_booking_id
        audits = fresh.execute(select(AuditLogs).where(AuditLogs.action == "interview.bot_update")).scalars().all()
        assert len(audits) == 1
    await bot_env.dispatch(bot_env.callback_update(time_confirm, from_id=13))
    time_stale = bot_env.fake.last("editMessageText")
    assert time_stale is not None and "Подтверждение устарело" in str(time_stale[1]["text"])
    with bot_env.fresh() as fresh:
        audits = fresh.execute(select(AuditLogs).where(AuditLogs.action == "interview.bot_update")).scalars().all()
        assert len(audits) == 1

    # Аудитория и корпус.
    await bot_env.dispatch(bot_env.callback_update(f"iv:room:{slot.id}", from_id=13))
    await bot_env.dispatch(bot_env.message_update("205", from_id=13))
    room_preview = bot_env.fake.last("editMessageText")
    assert room_preview is not None
    room_confirm = next(button for button in _button_data(room_preview[1]) if button.startswith("iv:ok:"))
    await bot_env.dispatch(bot_env.callback_update(room_confirm, from_id=13))
    with bot_env.fresh() as fresh:
        room_slot = fresh.get(InterviewSlots, slot.id)
        assert room_slot is not None and room_slot.room == "205"

    await bot_env.dispatch(bot_env.callback_update(f"iv:location:{slot.id}", from_id=13))
    await bot_env.dispatch(bot_env.message_update("Корпус 2", from_id=13))
    place_preview = bot_env.fake.last("editMessageText")
    assert place_preview is not None
    place_confirm = next(button for button in _button_data(place_preview[1]) if button.startswith("iv:ok:"))
    await bot_env.dispatch(bot_env.callback_update(place_confirm, from_id=13))
    with bot_env.fresh() as fresh:
        place_slot = fresh.get(InterviewSlots, slot.id)
        assert place_slot is not None and place_slot.location == "Корпус 2"

    # Выгрузка кандидатов кнопкой и выгрузка собеседований командой.
    await bot_env.dispatch(bot_env.callback_update("iv:export-candidates", from_id=13))
    assert bot_env.fake.count("sendDocument") == 1
    export_doc = bot_env.fake.last("sendDocument")
    assert export_doc is not None
    assert export_doc[1]["chat_id"] == 13
    assert getattr(export_doc[1]["document"], "filename", None) == "sha-candidates.xlsx"
    assert "Кандидаты текущего сезона" in str(export_doc[1]["caption"])

    await bot_env.dispatch(bot_env.message_update("!выгрузка", from_id=13))
    assert bot_env.fake.count("sendDocument") == 2
    docs = bot_env.fake.messages("sendDocument")
    assert getattr(docs[1]["document"], "filename", None) == "sha-interviews.xlsx"
    assert "Расписание собеседований" in str(docs[1]["caption"])
    with bot_env.fresh() as fresh:
        assert len(fresh.execute(select(AuditLogs).where(AuditLogs.action == "interview.export")).scalars().all()) == 1
        assert len(fresh.execute(select(AuditLogs).where(AuditLogs.action == "candidate.export")).scalars().all()) == 1

    # Анонс: превью и отправка не дублируют уведомление.
    await bot_env.dispatch(bot_env.callback_update("iv:announce-preview", from_id=13))
    preview_announce = bot_env.fake.last("editMessageText")
    assert preview_announce is not None
    assert "Уведомление о команде !собес получат 1 кандидатов" in str(preview_announce[1]["text"])
    assert "iv:announce-send" in _button_data(preview_announce[1])
    await bot_env.dispatch(bot_env.callback_update("iv:announce-send", from_id=13))
    sent_announce = bot_env.fake.last("editMessageText")
    assert sent_announce is not None and "Создано уведомлений: 1" in str(sent_announce[1]["text"])
    await bot_env.dispatch(bot_env.callback_update("iv:announce-send", from_id=13))
    sent_again = bot_env.fake.last("editMessageText")
    assert sent_again is not None and "Создано уведомлений: 0" in str(sent_again[1]["text"])
    with bot_env.fresh() as fresh:
        notice = fresh.execute(
            select(Notifications).where(
                Notifications.userId == candidate.id,
                Notifications.key == f"interview-bot-access:{data['season'].id}",
            )
        ).scalar_one()
        assert "!собес" in (notice.body or "")

    # Неизвестная кнопка и /cancel.
    await bot_env.dispatch(bot_env.callback_update("iv:unknown", from_id=13))
    unknown = bot_env.fake.last("editMessageText")
    assert unknown is not None and "Кнопка устарела" in str(unknown[1]["text"])
    await bot_env.dispatch(bot_env.message_update("/cancel", from_id=13))
    cancel = bot_env.fake.last("editMessageText")
    assert cancel is not None and "Ввод отменён" in str(cancel[1]["text"])

    assert bot_env.fake.count("deleteMessage") == 0
    assert _panel_state(session, key) == (panel_chat, panel_message)


async def _impl_candidate_flow_ivc_panel_and_booking_idempotency(bot_env: BotEnv) -> None:
    data = make_base(bot_env.session)
    session = bot_env.session
    master = data["master"]
    candidate = data["candidate"]
    application = data["application"]
    slot = data["slot"]
    second_slot = make_slot(
        session,
        data["season"],
        master,
        days=3,
        hour_msk=11,
        location="Масловка",
        room="101",
    )
    # Первая запись кандидата: уберём бронь из базовой заготовки, чтобы проверить первичную запись.
    for booking in (
        session.execute(select(InterviewBookings).where(InterviewBookings.applicationId == application.id))
        .scalars()
        .all()
    ):
        session.delete(booking)
    session.commit()
    key = candidate_panel_key(candidate.id)

    await bot_env.dispatch(bot_env.message_update("!собес", from_id=12))
    assert bot_env.fake.count("sendMessage") == 1
    menu_call = bot_env.fake.last("sendMessage")
    assert menu_call is not None
    assert "Выберите удобный корпус" in str(menu_call[1]["text"])
    assert "ivc:places" in _button_data(menu_call[1])
    chat_id, message_id = _panel_state(session, key)
    assert chat_id == 12

    await bot_env.dispatch(bot_env.callback_update("ivc:places", from_id=12))
    assert bot_env.fake.count("sendMessage") == 1
    places = bot_env.fake.last("editMessageText")
    assert places is not None
    assert places[1]["message_id"] == message_id
    place_buttons = _button_data(places[1])
    assert len([b for b in place_buttons if b.startswith("ivc:place:")]) == 2
    # Найдём ключ «Рязанка» по названию кнопки.
    ryazanka_key = next(
        button.callback_data.split(":")[2]
        for row in places[1]["reply_markup"].inline_keyboard
        for button in row
        if button.text == "Рязанка" and button.callback_data
    )
    await bot_env.dispatch(bot_env.callback_update(f"ivc:place:{ryazanka_key}", from_id=12))
    days = bot_env.fake.last("editMessageText")
    assert days is not None and "Рязанка" in str(days[1]["text"])
    day_button = next(button for button in _button_data(days[1]) if button.startswith("ivc:day:"))
    await bot_env.dispatch(bot_env.callback_update(day_button, from_id=12))
    times = bot_env.fake.last("editMessageText")
    assert times is not None and "Выберите свободное время" in str(times[1]["text"])
    slot_button = next(button for button in _button_data(times[1]) if button.startswith("ivc:slot:"))
    await bot_env.dispatch(bot_env.callback_update(slot_button, from_id=12))
    confirm = bot_env.fake.last("editMessageText")
    assert confirm is not None
    assert "Записаться на" in str(confirm[1]["text"])
    confirm_buttons = _button_data(confirm[1])
    assert f"ivc:book:{slot.id}" in confirm_buttons
    assert "ivc:places" in confirm_buttons

    await bot_env.dispatch(bot_env.callback_update(f"ivc:book:{slot.id}", from_id=12))
    assert bot_env.fake.count("sendMessage") == 1
    booked = bot_env.fake.last("editMessageText")
    assert booked is not None and "Ваша запись:" in str(booked[1]["text"])
    with bot_env.fresh() as fresh:
        active = (
            fresh.execute(
                select(InterviewBookings).where(
                    InterviewBookings.applicationId == application.id,
                    InterviewBookings.cancelledAt.is_(None),
                )
            )
            .scalars()
            .all()
        )
        assert len(active) == 1 and active[0].slotId == slot.id

    # Повторное нажатие старой/той же кнопки не создаёт вторую бронь.
    await bot_env.dispatch(bot_env.callback_update(f"ivc:book:{slot.id}", from_id=12))
    duplicate = bot_env.fake.last("editMessageText")
    assert duplicate is not None
    with bot_env.fresh() as fresh:
        active = (
            fresh.execute(
                select(InterviewBookings).where(
                    InterviewBookings.applicationId == application.id,
                    InterviewBookings.cancelledAt.is_(None),
                )
            )
            .scalars()
            .all()
        )
        assert len(active) == 1

    # Перезапись на второй слот расходует единственную попытку.
    await bot_env.dispatch(bot_env.callback_update("ivc:places", from_id=12))
    places2 = bot_env.fake.last("editMessageText")
    assert places2 is not None
    second_key = next(
        button.callback_data.split(":")[2]
        for row in places2[1]["reply_markup"].inline_keyboard
        for button in row
        if button.text == "Масловка" and button.callback_data
    )
    await bot_env.dispatch(bot_env.callback_update(f"ivc:place:{second_key}", from_id=12))
    days2 = bot_env.fake.last("editMessageText")
    assert days2 is not None
    day2 = next(button for button in _button_data(days2[1]) if button.startswith("ivc:day:"))
    await bot_env.dispatch(bot_env.callback_update(day2, from_id=12))
    times2 = bot_env.fake.last("editMessageText")
    assert times2 is not None
    slot2_button = next(button for button in _button_data(times2[1]) if button.startswith("ivc:slot:"))
    await bot_env.dispatch(bot_env.callback_update(slot2_button, from_id=12))
    confirm2 = bot_env.fake.last("editMessageText")
    assert confirm2 is not None
    assert "Перезаписаться на" in str(confirm2[1]["text"])
    assert "единственную самостоятельную перезапись" in str(confirm2[1]["text"])
    await bot_env.dispatch(bot_env.callback_update(f"ivc:book:{second_slot.id}", from_id=12))
    with bot_env.fresh() as fresh:
        active = (
            fresh.execute(
                select(InterviewBookings).where(
                    InterviewBookings.applicationId == application.id,
                    InterviewBookings.cancelledAt.is_(None),
                )
            )
            .scalars()
            .all()
        )
        assert len(active) == 1 and active[0].slotId == second_slot.id
        app = fresh.get(Applications, application.id)
        assert app is not None and app.interviewReschedulesUsed == 1

    # Повторный клик по уже использованной перезаписи не меняет запись.
    await bot_env.dispatch(bot_env.callback_update(f"ivc:book:{slot.id}", from_id=12))
    with bot_env.fresh() as fresh:
        active = (
            fresh.execute(
                select(InterviewBookings).where(
                    InterviewBookings.applicationId == application.id,
                    InterviewBookings.cancelledAt.is_(None),
                )
            )
            .scalars()
            .all()
        )
        assert len(active) == 1 and active[0].slotId == second_slot.id
        app = fresh.get(Applications, application.id)
        assert app is not None and app.interviewReschedulesUsed == 1

    # Старые/неизвестные callback и чужая кнопка.
    await bot_env.dispatch(bot_env.callback_update("ivc:unknown", from_id=12))
    stale = bot_env.fake.last("editMessageText")
    assert stale is not None and "Кнопка устарела" in str(stale[1]["text"])

    # Пропавшая панель кандидата тоже восстанавливается новым сообщением.
    sends_before_missing = bot_env.fake.count("sendMessage")
    bot_env.fake.missing_ids.add(message_id)
    await bot_env.dispatch(bot_env.callback_update("ivc:menu", from_id=12))
    assert bot_env.fake.count("sendMessage") == sends_before_missing + 1
    assert _panel_state(session, key)[1] == bot_env.fake.next_message_id

    # Обычное сообщение кандидата не редактирует панель, а создаёт сообщение в ветке.
    before_send = bot_env.fake.count("sendMessage")
    await bot_env.dispatch(bot_env.message_update("Здравствуйте, вопрос", from_id=12))
    assert bot_env.fake.count("sendMessage") == before_send + 1
    with bot_env.fresh() as fresh:
        rows = fresh.execute(select(Messages).order_by(Messages.createdAt, Messages.id)).scalars().all()
        assert [row.text for row in rows] == [
            "Здравствуйте, вопрос",
            "Спасибо, сообщение получили — организаторы ответят здесь же.",
        ]
        assert len(rows) == 2


async def _impl_candidate_requires_attendance_and_ignores_group(bot_env: BotEnv) -> None:
    session = bot_env.session
    season = make_season(session)
    master = make_staff(session, "11", ["interviews.manage"])
    candidate, application = make_candidate(session, season, "12", attended=False)
    slot = make_slot(session, season, master)
    session.commit()

    await bot_env.dispatch(bot_env.message_update("!собес", from_id=12))
    menu = bot_env.fake.last("sendMessage")
    assert menu is not None
    assert "центра оценки" in str(menu[1]["text"])
    assert _button_data(menu[1]) == ["ivc:menu"]

    await bot_env.dispatch(bot_env.callback_update(f"ivc:book:{slot.id}", from_id=12))
    with bot_env.fresh() as fresh:
        assert (
            fresh.execute(select(InterviewBookings).where(InterviewBookings.applicationId == application.id))
            .scalars()
            .all()
            == []
        )
    # Групповой чат игнорируется, но callback получает answer.
    answers_before = bot_env.fake.count("answerCallbackQuery")
    edits_before = bot_env.fake.count("editMessageText")
    sends_before = bot_env.fake.count("sendMessage")
    await bot_env.dispatch(bot_env.callback_update("ivc:places", from_id=12, chat_type="group"))
    assert bot_env.fake.count("answerCallbackQuery") == answers_before + 1
    assert bot_env.fake.count("editMessageText") == edits_before
    assert bot_env.fake.count("sendMessage") == sends_before

    # /start в группе и /start в личке.
    await bot_env.dispatch(bot_env.message_update("/start", from_id=12, chat_type="group"))
    assert bot_env.fake.count("sendMessage") == sends_before
    await bot_env.dispatch(bot_env.message_update("/start", from_id=12))
    start = bot_env.fake.last("sendMessage")
    assert start is not None
    assert "Это бот Школы Актива 2026" in str(start[1]["text"])
    assert "!собес" in str(start[1]["text"])


async def _impl_update_dedup_in_memory_and_after_restart(bot_env: BotEnv) -> None:
    data = make_base(bot_env.session)
    session = bot_env.session
    application = data["application"]
    # Без существующей брони, чтобы первая запись прошла.
    for booking in (
        session.execute(select(InterviewBookings).where(InterviewBookings.applicationId == application.id))
        .scalars()
        .all()
    ):
        session.delete(booking)
    session.commit()

    # Один и тот же update_id в одном процессе обрабатывается один раз.
    update_id = bot_env.new_update_id()
    update_msg = bot_env.message_update("Первое сообщение", from_id=12, update_id=update_id, message_id=555)
    await bot_env.dispatch(update_msg)
    with bot_env.fresh() as fresh:
        first_count = len(fresh.execute(select(Messages).where(Messages.author == "CANDIDATE")).scalars().all())
        assert first_count == 1
    await bot_env.dispatch(update_msg)
    with bot_env.fresh() as fresh:
        assert len(fresh.execute(select(Messages).where(Messages.author == "CANDIDATE")).scalars().all()) == first_count

    # После перезапуска память пуста, но повтор того же сообщения не создаёт дубль в БД.
    restart_dispatcher = bot_main.create_dispatcher()
    await bot_env.dispatch(update_msg, restart_dispatcher)
    with bot_env.fresh() as fresh:
        assert len(fresh.execute(select(Messages).where(Messages.author == "CANDIDATE")).scalars().all()) == first_count

    # Повторный callback бронирования после перезапуска не создаёт вторую бронь.
    slot = data["slot"]
    same_callback_data = f"ivc:book:{slot.id}"
    cb_update_id = bot_env.new_update_id()
    cb_update = bot_env.callback_update(same_callback_data, from_id=12, update_id=cb_update_id)
    await bot_env.dispatch(cb_update)
    await bot_env.dispatch(cb_update)
    await bot_env.dispatch(cb_update, restart_dispatcher)
    with bot_env.fresh() as fresh:
        active = (
            fresh.execute(
                select(InterviewBookings).where(
                    InterviewBookings.applicationId == application.id,
                    InterviewBookings.cancelledAt.is_(None),
                )
            )
            .scalars()
            .all()
        )
        assert len(active) == 1

    # Повторный callback подтверждения сообщения после перезапуска не дублирует сообщение.
    await bot_env.dispatch(bot_env.message_update("!помощь", from_id=13))
    await bot_env.dispatch(bot_env.callback_update(f"iv:message:{slot.id}", from_id=13))
    await bot_env.dispatch(bot_env.message_update("Текст подтверждения", from_id=13))
    preview = bot_env.fake.last("editMessageText")
    assert preview is not None
    confirm = next(button for button in _button_data(preview[1]) if button.startswith("iv:ok:"))
    confirm_update_id = bot_env.new_update_id()
    confirm_update = bot_env.callback_update(confirm, from_id=13, update_id=confirm_update_id)
    await bot_env.dispatch(confirm_update)
    await bot_env.dispatch(confirm_update, restart_dispatcher)
    with bot_env.fresh() as fresh:
        staff_messages = [
            row for row in fresh.execute(select(Messages)).scalars().all() if _sql_value(row.author) == "STAFF"
        ]
        assert len(staff_messages) == 1
        assert staff_messages[0].text == "Текст подтверждения"


async def _impl_arrival_callbacks_legacy_buttons(bot_env: BotEnv) -> None:
    data = make_base(bot_env.session, accepted=True)
    session = bot_env.session
    candidate = data["candidate"]
    other, _ = make_candidate(session, data["season"], "99", accepted=True)
    notification = Notifications(
        id=new_cuid(),
        userId=candidate.id,
        category="SYSTEM",
        title="Подтверди участие",
        body="Ты придёшь?",
        key=f"sha-arrival:{data['season'].id}:legacy",
        arrivalOptions=[],
        createdAt=utcnow(),
    )
    session.add(notification)
    session.commit()

    await bot_env.dispatch(bot_env.callback_update(f"arrive:no:{notification.id}", from_id=99))
    denied = bot_env.fake.last("answerCallbackQuery")
    assert denied is not None
    assert "недоступен" in str(denied[1]["text"])
    assert denied[1]["show_alert"] is True
    with bot_env.fresh() as fresh:
        row = fresh.get(Notifications, notification.id)
        assert row is not None and row.arrivalAnswer is None

    await bot_env.dispatch(bot_env.callback_update(f"arrive:no:{notification.id}", from_id=12))
    saved = bot_env.fake.last("answerCallbackQuery")
    assert saved is not None
    assert saved[1]["text"] == "Спасибо за твой ответ"
    assert saved[1]["show_alert"] is True
    with bot_env.fresh() as fresh:
        row = fresh.get(Notifications, notification.id)
        assert row is not None and row.arrivalAnswer is False and row.arrivalChoice is None
        assert row.readAt is not None

    # Повторное нажатие обновляет ту же строку, а не создаёт дубль.
    await bot_env.dispatch(bot_env.callback_update(f"arrive:yes:{notification.id}", from_id=12))
    with bot_env.fresh() as fresh:
        rows = fresh.execute(select(Notifications).where(Notifications.id == notification.id)).scalars().all()
        assert len(rows) == 1 and rows[0].arrivalAnswer is True

    # Групповой чат: просим ответить в личке.
    await bot_env.dispatch(bot_env.callback_update(f"arrive:yes:{notification.id}", from_id=12, chat_type="group"))
    group_answer = bot_env.fake.last("answerCallbackQuery")
    assert group_answer is not None and "личном чате" in str(group_answer[1]["text"])
    assert "show_alert" not in group_answer[1] or group_answer[1]["show_alert"] is None


async def _impl_start_password_login_link_consent_and_scan(bot_env: BotEnv) -> None:
    session = bot_env.session
    season = make_season(session)
    candidate, application = make_candidate(
        session, season, "12", accepted=True, first_name="Анна", last_name="Смирнова"
    )
    session.add(
        Participation(
            applicationId=application.id,
            questions={"consent": "Согласие"},
            invitedAt=utcnow(),
        )
    )
    session.commit()

    # /start и /password: временный пароль на 24 часа.
    await bot_env.dispatch(bot_env.message_update("/start", from_id=12))
    greeting = bot_env.fake.last("sendMessage")
    assert greeting is not None and "Это бот Школы Актива 2026" in str(greeting[1]["text"])
    await bot_env.dispatch(bot_env.message_update("/password", from_id=12))
    password = bot_env.fake.last("sendMessage")
    assert password is not None
    text = str(password[1]["text"])
    assert "Временный пароль:" in text and "(МСК)" in text and "Участникам" in text
    with bot_env.fresh() as fresh:
        user_row = fresh.get(Users, candidate.id)
        assert user_row is not None and user_row.tempPasswordHash is not None
        assert user_row.tempPasswordExpiresAt is not None
        assert timedelta(hours=23) < user_row.tempPasswordExpiresAt - utcnow() <= timedelta(hours=24, seconds=5)

    # /start login_<code>: вопрос «Это вы?» и подтверждение кодом.
    code = "login-code-123"
    session.add(
        TelegramLoginCodes(
            id=new_cuid(),
            code=code,
            expiresAt=utcnow() + timedelta(minutes=5),
            createdAt=utcnow(),
        )
    )
    session.commit()
    await bot_env.dispatch(bot_env.message_update(f"/start login_{code}", from_id=12))
    login_question = bot_env.fake.last("sendMessage")
    assert login_question is not None
    assert "Это вы?" in str(login_question[1]["text"])
    assert f"login:{code}" in _button_data(login_question[1])
    assert "login_no" in _button_data(login_question[1])
    await bot_env.dispatch(bot_env.callback_update(f"login:{code}", from_id=12))
    login_done = bot_env.fake.last("editMessageText")
    assert login_done is not None and "Готово" in str(login_done[1]["text"])
    with bot_env.fresh() as fresh:
        login_row = fresh.execute(select(TelegramLoginCodes).where(TelegramLoginCodes.code == code)).scalar_one()
        assert login_row.userId == candidate.id and login_row.telegramId == "12"
    await bot_env.dispatch(bot_env.callback_update("login_no", from_id=12))
    cancelled = bot_env.fake.last("editMessageText")
    assert cancelled is not None and "вход отменён" in str(cancelled[1]["text"])

    # /start link_<code>: привязка Telegram к аккаунту.
    link_user = make_user(session, None, first_name="Полина", last_name="Связная")
    link_code = "link-code-123"
    session.add(
        TelegramLinkCodes(
            id=new_cuid(),
            code=link_code,
            userId=link_user.id,
            expiresAt=utcnow() + timedelta(minutes=10),
            createdAt=utcnow(),
        )
    )
    session.commit()
    await bot_env.dispatch(bot_env.message_update(f"/start link_{link_code}", from_id=555))
    linked = bot_env.fake.last("sendMessage")
    assert linked is not None and "готово" in str(linked[1]["text"]).lower()
    with bot_env.fresh() as fresh:
        link_row = fresh.get(Users, link_user.id)
        assert link_row is not None and link_row.telegramId == "555"
    await bot_env.dispatch(bot_env.message_update(f"/start link_{link_code}", from_id=555))
    stale_link = bot_env.fake.last("sendMessage")
    assert stale_link is not None and "Ссылка устарела" in str(stale_link[1]["text"])

    # /start parent_consent без приглашения участия отвечает отказом.
    make_candidate(session, season, "44", accepted=True)
    session.commit()
    await bot_env.dispatch(bot_env.message_update("/start parent_consent", from_id=44))
    denied_consent = bot_env.fake.last("sendMessage")
    assert denied_consent is not None
    assert "после приглашения и до отправки анкеты участника" in str(denied_consent[1]["text"])
    assert bot_env.fake.count("sendDocument") == 0

    # /start parent_consent приглашает прислать скан.
    await bot_env.dispatch(bot_env.message_update("/start parent_consent", from_id=12))
    assert bot_env.fake.count("sendDocument") == 1
    consent_doc = bot_env.fake.last("sendDocument")
    assert consent_doc is not None
    assert consent_doc[1]["chat_id"] == 12
    assert getattr(consent_doc[1]["document"], "filename", None) == ("Заявление для несовершеннолетних.docx")
    assert "Пришли подписанное заявление" in str(consent_doc[1]["caption"])

    # Скан согласия: сохраняется байт-в-байт, повтор не дублирует загрузку и ответ.
    pdf = b"%PDF-1.7 test scan"
    file_payload = {
        "file_id": "file-1",
        "file_unique_id": "uniq-1",
        "file_name": "scan.pdf",
        "mime_type": "application/pdf",
        "file_size": len(pdf),
    }
    scan_update = bot_env.message_update(
        None,
        from_id=12,
        message_id=777,
        caption="заявление",
        document=file_payload,
    )
    bot_env.fake.scan_data = pdf
    await bot_env.dispatch(scan_update)
    accepted = bot_env.fake.last("sendMessage")
    assert accepted is not None and "Заявление принято" in str(accepted[1]["text"])
    with bot_env.fresh() as fresh:
        participation_row = fresh.get(Participation, application.id)
        assert participation_row is not None
        assert participation_row.consentScan == pdf and participation_row.scanMime == "application/pdf"
    downloads_before = bot_env.fake.count("download")
    sends_before = bot_env.fake.count("sendMessage")
    restart = bot_main.create_dispatcher()
    await bot_env.dispatch(scan_update, restart)
    assert bot_env.fake.count("download") == downloads_before
    assert bot_env.fake.count("sendMessage") == sends_before

    # Не-заявление: документ подсказывает про домашнее задание, фото — про текст.
    await bot_env.dispatch(
        bot_env.message_update(
            None,
            from_id=12,
            document={**file_payload, "file_id": "file-2", "file_unique_id": "uniq-2"},
        )
    )
    homework = bot_env.fake.last("sendMessage")
    assert homework is not None and "Домашнее задание" in str(homework[1]["text"])
    await bot_env.dispatch(
        bot_env.message_update(
            None,
            from_id=12,
            photo=[
                {
                    "file_id": "photo-1",
                    "file_unique_id": "photo-uniq-1",
                    "width": 10,
                    "height": 10,
                    "file_size": 10,
                }
            ],
        )
    )
    photo_hint = bot_env.fake.last("sendMessage")
    assert photo_hint is not None and "Принимаю текст" in str(photo_hint[1]["text"])


def test_staff_panel_edit_in_place_and_missing_fallback(bot_env: BotEnv) -> None:
    asyncio.run(_impl_staff_panel_edit_in_place_and_missing_fallback(bot_env))


def test_staff_panel_caption_fallback(bot_env: BotEnv) -> None:
    asyncio.run(_impl_staff_panel_caption_fallback(bot_env))


def test_staff_callback_and_draft_full_path(bot_env: BotEnv) -> None:
    asyncio.run(_impl_staff_callback_and_draft_full_path(bot_env))


def test_candidate_flow_ivc_panel_and_booking_idempotency(bot_env: BotEnv) -> None:
    asyncio.run(_impl_candidate_flow_ivc_panel_and_booking_idempotency(bot_env))


def test_candidate_requires_attendance_and_ignores_group(bot_env: BotEnv) -> None:
    asyncio.run(_impl_candidate_requires_attendance_and_ignores_group(bot_env))


def test_update_dedup_in_memory_and_after_restart(bot_env: BotEnv) -> None:
    asyncio.run(_impl_update_dedup_in_memory_and_after_restart(bot_env))


def test_arrival_callbacks_legacy_buttons(bot_env: BotEnv) -> None:
    asyncio.run(_impl_arrival_callbacks_legacy_buttons(bot_env))


def test_start_password_login_link_consent_and_scan(bot_env: BotEnv) -> None:
    asyncio.run(_impl_start_password_login_link_consent_and_scan(bot_env))


def test_bot_commands_registration() -> None:
    fake = FakeTelegram()
    bot = Bot("42:TEST-TOKEN")
    _install_fake_bot(bot, fake)
    asyncio.run(bot_main._set_commands(bot))
    call = fake.last("setMyCommands")
    assert call is not None
    commands = call[1]["args"][0]
    assert [command.command for command in commands] == [
        "start",
        "help",
        "today",
        "tomorrow",
        "interviews",
        "cancel",
        "password",
    ]
    assert commands[0].description == "Открыть Школу Актива"
    assert commands[-1].description == "Забыли пароль — временный на 24 часа"


def test_real_token_smoke_is_optional() -> None:
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    if not token or os.environ.get("BOT_SMOKE") != "1":
        pytest.skip("Реальный Telegram не проверяется без TELEGRAM_BOT_TOKEN и BOT_SMOKE=1")

    async def smoke() -> None:
        bot = Bot(token)
        try:
            me = await bot.get_me()
            assert me.is_bot and me.id > 0
        finally:
            await bot.session.close()

    asyncio.run(smoke())
