from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime, timedelta
from io import BytesIO
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook  # type: ignore[import-untyped]
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.bot import main as bot_main
from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.auth.telegram_init_data import TelegramWebAppUser
from app.domain.auth.telegram_users import confirm_login_code
from app.domain.interview_admin import (
    InterviewExportDay,
    InterviewExportSlot,
    build_interview_export,
    create_interview_workbook,
    interview_export,
)
from app.main import create_app
from app.models import (
    AuditLogs,
    Sessions,
    SlotInterviewers,
    TelegramLoginCodes,
    Users,
)
from app.tests.helpers import (
    book,
    make_actor,
    make_candidate,
    make_season,
    make_slot,
    make_user,
)


def _open(book_bytes: bytes) -> Any:
    return load_workbook(BytesIO(book_bytes))


def _client_as(db: Session, user: Users, address: tuple[str, int] = ("testclient", 50000)) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app, client=address)
    client.cookies.set(COOKIE, start_session(db, user.id, Response(), secure=False))
    return client


def _slot(
    day: int,
    hour: int,
    minute: int,
    *,
    month: int = 11,
    master: str = "Ярцев Егор",
    candidate: str | None = "Петров Пётр",
    location: str = "Eat Market",
    room: str | None = "12",
    duration: int = 45,
) -> InterviewExportSlot:
    start_msk = datetime(2026, month, day, hour, minute, tzinfo=None)
    starts_at = start_msk - timedelta(hours=3)
    ends_at = starts_at + timedelta(minutes=duration)
    return InterviewExportSlot(
        starts_at=starts_at,
        ends_at=ends_at,
        location=location,
        room=room,
        master=master,
        candidate=candidate,
    )


def test_build_interview_export_days_masters_times_cells_and_msk() -> None:
    days = build_interview_export(
        [
            _slot(3, 9, 20, master="Ярцев Егор", candidate="Петров Пётр", location="Eat Market", room="12"),
            _slot(2, 8, 30, master="Иванова Инна", candidate="Сидорова Анна", location="Масловка", room=None),
            _slot(2, 9, 20, master="Иванова Инна", candidate=None, location="Масловка", room=None),
            _slot(2, 9, 20, master="Иванова Инна", candidate="Второй Кандидат", location="Корпус 2", room="5"),
            # 22:30 UTC 2 ноября — это 01:30 3 ноября по Москве.
            _slot(3, 1, 30, master="Абрамов Антон", candidate="Ночной Кандидат", location="Корпус", room=None),
        ]
    )

    assert [day.name for day in days] == ["пн 02.11", "вт 03.11"]
    first, second = days
    assert first.date == "2026-11-02"
    assert first.times == ["08:30–09:15", "09:20–10:05"]
    assert first.masters == ["Иванова Инна"]
    assert first.cells["Иванова Инна\00008:30–09:15"] == "Сидорова Анна\nМасловка"
    assert first.cells["Иванова Инна\00009:20–10:05"] == ("Свободно\nМасловка\n\nВторой Кандидат\nКорпус 2 · 5")

    assert second.date == "2026-11-03"
    assert second.times == ["01:30–02:15", "09:20–10:05"]
    assert second.masters == ["Абрамов Антон", "Ярцев Егор"]
    assert second.cells["Абрамов Антон\00001:30–02:15"] == "Ночной Кандидат\nКорпус"
    assert second.cells["Ярцев Егор\00009:20–10:05"] == "Петров Пётр\nEat Market · 12"
    assert "Ярцев Егор\00001:30–02:15" not in second.cells


def test_create_interview_workbook_layout_styles_and_empty_sheet() -> None:
    long_cell = "\n".join(f"Строка {index}" for index in range(1, 10))
    day = InterviewExportDay(
        date="2026-11-02",
        name="пн 02.11",
        times=["08:30–09:15", "09:20–10:05"],
        masters=["Иванова Инна", "Ярцев Егор"],
        cells={
            "Иванова Инна\00008:30–09:15": "Сидорова Анна\nМасловка",
            "Иванова Инна\00009:20–10:05": long_cell,
            "Ярцев Егор\00008:30–09:15": "Петров Пётр\nEat Market · 12",
            "Ярцев Егор\00009:20–10:05": "Второй\nКорпус",
        },
    )
    buffer = BytesIO()
    create_interview_workbook([day]).save(buffer)
    opened = _open(buffer.getvalue())

    assert opened.properties.creator == "Школа Актива"
    assert [sheet.title for sheet in opened.worksheets] == ["пн 02.11"]
    sheet = opened["пн 02.11"]
    assert sheet.freeze_panes == "B2"
    assert sheet["A1"].value == "Мастер отбора / время"
    assert sheet["B1"].value == "08:30–09:15"
    assert sheet["C1"].value == "09:20–10:05"
    assert sheet.row_dimensions[1].height == 30
    assert sheet["A1"].font.bold is True
    assert sheet["A1"].font.color.rgb.endswith("FFFFFFFF")
    assert sheet["A1"].fill.fgColor.rgb.endswith("FF242424")
    assert sheet["A1"].alignment.vertical == "center"
    assert sheet["A1"].alignment.wrap_text is True
    assert sheet["B1"].font.bold is True
    assert sheet.column_dimensions["A"].width == 29
    assert sheet.column_dimensions["B"].width == 42
    assert sheet.column_dimensions["C"].width == 42

    assert sheet["A2"].value == "Иванова Инна"
    assert sheet["B2"].value == "Сидорова Анна\nМасловка"
    assert sheet["C2"].value == long_cell
    assert sheet.row_dimensions[2].height == 110
    assert sheet["A2"].alignment.vertical == "top"
    assert sheet["A2"].alignment.wrap_text is True
    assert sheet["A2"].font.bold is True
    assert sheet["B2"].font.bold is not True
    assert sheet["A2"].fill.fill_type is None

    assert sheet["A3"].value == "Ярцев Егор"
    assert sheet["B3"].value == "Петров Пётр\nEat Market · 12"
    assert sheet.row_dimensions[3].height == 46
    assert sheet["A3"].font.bold is True
    assert sheet["A3"].fill.fgColor.rgb.endswith("FFF6F7FA")
    assert sheet["B3"].fill.fgColor.rgb.endswith("FFF6F7FA")
    assert sheet.auto_filter.ref == "A1:C3"

    empty_buffer = BytesIO()
    create_interview_workbook([]).save(empty_buffer)
    empty = _open(empty_buffer.getvalue())
    assert [sheet.title for sheet in empty.worksheets] == ["Нет слотов"]
    empty_sheet = empty["Нет слотов"]
    assert empty_sheet["A1"].value == "Мастер отбора / время"
    assert empty_sheet.max_column == 1
    assert empty_sheet.max_row == 1
    assert empty_sheet.auto_filter.ref == "A1:A1"
    assert empty_sheet.freeze_panes == "B2"


def test_interview_export_db_rows_slots_days_and_workbook(db: Session) -> None:
    season = make_season(db, slug="export-fix")
    other = make_season(db, slug="other-season")
    master = make_user(db, firstName="Инна", lastName="Иванова")
    second = make_user(db, firstName="Егор", lastName="Ярцев")
    candidate_user, application = make_candidate(db, season, first_name="Анна", last_name="Смирнова", faculty="ЮФ")
    application.middleName = "Игоревна"
    db.flush()

    first_slot = make_slot(
        db,
        season,
        datetime(2026, 11, 2, 5, 30),
        location="Масловка",
        room=None,
        master=master,
    )
    canceled = book(db, application, first_slot, created_at=datetime(2026, 11, 1, 10, 0), cancelled_at=utcnow())

    shared = make_slot(
        db,
        season,
        datetime(2026, 11, 3, 6, 20),
        ends_at=datetime(2026, 11, 3, 7, 5),
        location="Eat Market",
        room="12",
        master=master,
    )
    db.add(SlotInterviewers(id=new_cuid(), slotId=shared.id, userId=second.id))
    db.flush()
    book(db, application, shared, created_at=datetime(2026, 11, 1, 11, 0))

    no_master = make_slot(db, season, datetime(2026, 11, 5, 7, 0), location="Без мастера")
    archived = make_slot(
        db,
        season,
        datetime(2026, 11, 4, 7, 0),
        location="Архив",
        master=master,
        archived_at=utcnow(),
    )
    foreign = make_slot(db, other, datetime(2026, 11, 6, 7, 0), location="Чужой сезон", master=master)
    assert canceled.cancelledAt is not None
    assert no_master.id and archived.id and foreign.id

    file = interview_export(db, season.id)
    assert file["slots"] == 3
    assert file["days"] == 2
    opened = _open(file["bytes"])
    assert [sheet.title for sheet in opened.worksheets] == ["пн 02.11", "вт 03.11"]

    first_day = opened["пн 02.11"]
    assert first_day["A1"].value == "Мастер отбора / время"
    assert first_day["B1"].value == "08:30–09:15"
    assert first_day["A2"].value == "Инна Иванова"
    assert first_day["B2"].value == "Свободно\nМасловка"

    second_day = opened["вт 03.11"]
    assert second_day["B1"].value == "09:20–10:05"
    assert [second_day["A2"].value, second_day["A3"].value] == ["Егор Ярцев", "Инна Иванова"]
    assert second_day["B2"].value == "Смирнова Анна Игоревна\nEat Market · 12"
    assert second_day["B3"].value == "Смирнова Анна Игоревна\nEat Market · 12"


def test_interview_export_http_headers_content_and_audit_request_meta(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    season = make_season(db, slug="export-http")
    actor = make_actor(db, ["interviews.manage"])
    master = make_user(db, firstName="Инна", lastName="Иванова")
    _candidate, application = make_candidate(db, season, first_name="Анна", last_name="Смирнова")
    slot = make_slot(
        db,
        season,
        datetime(2026, 11, 2, 5, 30),
        ends_at=datetime(2026, 11, 2, 6, 15),
        location="Масловка",
        room="101",
        master=master,
    )
    book(db, application, slot)
    assert slot.id

    monkeypatch.setenv("TRUSTED_PROXIES", "127.0.0.1")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        client = _client_as(db, actor, ("127.0.0.1", 50000))
        response = client.get(
            "/api/staff/interviews/export",
            headers={
                "x-forwarded-for": "203.0.113.7, 10.0.0.1",
                "user-agent": "ExportAudit/1.0",
            },
        )
    finally:
        get_settings.cache_clear()

    assert response.status_code == 200
    assert response.headers["content-type"] == ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert response.headers["content-disposition"] == 'attachment; filename="sha-interviews.xlsx"'
    assert response.headers["cache-control"] == "private, no-store"
    opened = _open(response.content)
    assert [sheet.title for sheet in opened.worksheets] == ["пн 02.11"]
    assert opened["пн 02.11"]["B2"].value == "Смирнова Анна\nМасловка · 101"

    audit = db.execute(select(AuditLogs).where(AuditLogs.action == "interview.export")).scalar_one()
    assert audit.actorId == actor.id
    assert audit.entityType == "season"
    assert audit.entityId == season.id
    assert audit.meta == {"days": 1, "slots": 1}
    assert audit.ip == "203.0.113.7"
    assert audit.userAgent == "ExportAudit/1.0"

    plain = make_actor(db, [])
    denied = _client_as(db, plain).get("/api/staff/interviews/export")
    assert denied.status_code == 403
    get_settings.cache_clear()


def test_bot_export_meta_uses_schedule_workbook_and_caption(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    season = make_season(db, slug="export-bot")
    admin = make_user(db, telegramId="777", isOwner=True)
    master = make_user(db, firstName="Инна", lastName="Иванова")
    _candidate, application = make_candidate(db, season, first_name="Анна", last_name="Смирнова")
    slot = make_slot(
        db,
        season,
        datetime(2026, 11, 2, 5, 30),
        location="Масловка",
        room="101",
        master=master,
    )
    book(db, application, slot)
    assert admin.id
    monkeypatch.setattr(bot_main, "_session", lambda: nullcontext(db))

    info = bot_main._export_meta("777", "interviews")
    assert info["ok"] is True
    assert info["filename"] == "sha-interviews.xlsx"
    assert info["caption"] == ("Расписание собеседований: лист — день, строки — мастера, столбцы — время по Москве.")
    assert info["meta"] == {"via": "TELEGRAM", "days": 1, "slots": 1}
    opened = _open(info["bytes"])
    assert [sheet.title for sheet in opened.worksheets] == ["пн 02.11"]
    assert opened["пн 02.11"]["A1"].value == "Мастер отбора / время"
    assert opened["пн 02.11"]["B1"].value == "08:30–09:15"

    candidates = bot_main._export_meta("777", "candidates")
    assert candidates["ok"] is True
    assert candidates["filename"] == "sha-candidates.xlsx"
    assert "Кандидаты текущего сезона: 1." in candidates["caption"]

    denied = bot_main._export_meta("999", "interviews")
    assert denied["ok"] is False
    assert "Выгрузка доступна только администраторам" in str(denied["message"])


def test_telegram_login_code_consumed_atomically_once(db: Session) -> None:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    issued = client.post("/api/auth/telegram-code").json()
    code = str(issued["code"])
    tg = TelegramWebAppUser(id="9001", first_name="Анна", last_name="Смирнова", username="anna")
    confirmed = confirm_login_code(db, code, tg)
    assert confirmed.ok is True
    db.flush()
    row = db.execute(select(TelegramLoginCodes).where(TelegramLoginCodes.code == code)).scalar_one()
    assert row.userId == confirmed.user_id
    assert row.telegramId == "9001"
    # Бот только записывает userId, как в старом confirmLoginCode; гасит код сайт.
    assert row.consumedAt is None

    first = client.post("/api/auth/telegram-login", json={"code": code})
    assert first.status_code == 200
    assert first.json() == {"ok": True, "message": "Здравствуйте!"}
    db.flush()
    assert row.consumedAt is not None
    sessions = db.execute(select(Sessions).where(Sessions.userId == confirmed.user_id)).scalars().all()
    assert len(sessions) == 1

    second = client.post("/api/auth/telegram-login", json={"code": code})
    assert second.status_code == 200
    assert second.json() == {"ok": False, "message": "Код устарел. Получите новый."}
    db.flush()
    assert len(db.execute(select(Sessions).where(Sessions.userId == confirmed.user_id)).scalars().all()) == 1
    assert confirm_login_code(db, code, tg).reason == "stale"


def test_interview_export_empty_season_has_no_slots_sheet(db: Session) -> None:
    season = make_season(db, slug="export-empty")
    file = interview_export(db, season.id)
    assert file == {"bytes": file["bytes"], "slots": 0, "days": 0}
    opened = _open(file["bytes"])
    assert [sheet.title for sheet in opened.worksheets] == ["Нет слотов"]
    assert opened["Нет слотов"]["A1"].value == "Мастер отбора / время"
