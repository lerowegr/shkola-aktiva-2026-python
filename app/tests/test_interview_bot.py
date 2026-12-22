from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.interview_bot import (
    BOT_ANNOUNCEMENT,
    begin_bot_draft,
    bot_conversation,
    bot_day,
    bot_review_history,
    bot_text_pages,
    clear_bot_draft,
    confirm_bot_draft,
    fill_bot_draft,
    get_bot_draft,
    list_bot_slots,
    load_bot_slot,
    parse_bot_day,
    parse_bot_time,
    preview_bot_announcement,
    review_history_text,
    send_bot_announcement,
)
from app.models import (
    Applications,
    AssessmentInvites,
    AssessmentSessions,
    AuditLogs,
    InterviewBookings,
    InterviewSlots,
    Messages,
    Notifications,
    Roles,
    Seasons,
    SlotInterviewers,
    UserRoles,
    Users,
    Userstatus,
)


def _user(db: Session, **fields: object) -> Users:
    values: dict[str, object] = {
        "id": new_cuid(),
        "status": Userstatus.ACTIVE,
        "isOwner": False,
        "mustChangePassword": False,
        "updatedAt": utcnow(),
    }
    values.update(fields)
    user = Users(**values)
    db.add(user)
    db.flush()
    return user


def _role(db: Session, user: Users, permissions: list[str], slug: str = "x") -> Roles:
    role = Roles(
        id=new_cuid(),
        name=f"Роль {new_cuid()[-6:]}",
        slug=f"{slug}-{new_cuid()[-6:]}",
        permissions=permissions,
        priority=1,
        isSystem=False,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(role)
    db.flush()
    db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id, assignedAt=utcnow()))
    db.flush()
    return role


def _fixture(db: Session) -> dict[str, Any]:
    now = datetime(2026, 11, 2, 6, 0, 0)
    season = Seasons(
        id=new_cuid(),
        slug=f"bot-{new_cuid()[-6:]}",
        title="Сезон",
        year=2026,
        isCurrent=True,
        createdAt=now,
        updatedAt=now,
    )
    db.add(season)
    db.flush()
    master = _user(db, firstName="Мастер", telegramId="10001")
    _role(db, master, ["applications.review", "applications.view_all", "messages.reply"])
    other = _user(db, telegramId="10002")
    _role(db, other, ["applications.review", "applications.view_all", "messages.reply"])
    admin = _user(db, telegramId="10003", isOwner=True)
    candidate = _user(db, firstName="Участник", telegramId="10004")
    application = Applications(
        id=new_cuid(),
        seasonId=season.id,
        userId=candidate.id,
        status="SUBMITTED",
        firstName="Участник",
        interviewReschedulesUsed=1,
        updatedAt=now,
    )
    db.add(application)
    db.flush()
    starts = datetime(2026, 11, 3, 7, 0, 0)
    slot = InterviewSlots(
        id=new_cuid(),
        seasonId=season.id,
        startsAt=starts,
        endsAt=starts + timedelta(minutes=45),
        location="Масловка",
        capacity=1,
        createdAt=now,
    )
    db.add(slot)
    db.flush()
    db.add(SlotInterviewers(id=new_cuid(), slotId=slot.id, userId=master.id))
    booking = InterviewBookings(id=new_cuid(), slotId=slot.id, applicationId=application.id, createdAt=now)
    db.add(booking)
    db.flush()
    return {
        "now": now,
        "season": season,
        "master": master,
        "other": other,
        "admin": admin,
        "candidate": candidate,
        "application": application,
        "slot": slot,
        "booking": booking,
    }


def test_bot_rules_and_history_pages() -> None:
    assert bot_day(datetime(2026, 11, 2, 21, 0, tzinfo=UTC)) == "2026-11-03"
    assert parse_bot_day("31.02.2026") is None
    assert parse_bot_day("03.11.2026") == "2026-11-03"
    assert parse_bot_time("03.11.2026 24:00") is None
    parsed = parse_bot_time("03.11.2026 17:25")
    assert parsed == datetime(2026, 11, 3, 14, 25)
    text = review_history_text(
        {
            "stages": [
                {
                    "label": "Анкета",
                    "reviews": [
                        {
                            "reviewer": "Мастер",
                            "total": 4,
                            "max": 5,
                            "percent": 80,
                            "status": "done",
                            "comment": "Итог",
                            "criteria": [{"title": "Мотивация", "max": 5, "score": 4, "comment": "Хорошо"}],
                            "markers": [{"title": "Лидерство", "note": "Проявил"}],
                        }
                    ],
                },
                {"label": "Домашнее задание", "reviews": []},
            ]
        }
    )
    assert "АНКЕТА" in text and "Мотивация: 4/5" in text and "Комментарий к критерию: Хорошо" in text
    assert "Маркер «Лидерство»: Проявил" in text and "Общий комментарий: Итог" in text
    assert "ДОМАШНЕЕ ЗАДАНИЕ" in text and "Оценок пока нет." in text
    source = "а" * 3399 + "😀" + "б" * 7000
    pages = bot_text_pages(source)
    assert "".join(pages) == source and all(len(page) <= 3400 for page in pages)
    assert not pages[0].endswith("\ud83d")


def test_bot_slots_scopes_and_drafts(db: Session) -> None:
    data = _fixture(db)
    now = data["now"]
    assert isinstance(now, datetime)
    slot = data["slot"]
    master = data["master"]
    assert isinstance(slot, InterviewSlots) and isinstance(master, Users)
    listed = list_bot_slots(db, "10001", "2026-11-03")
    assert listed is not None and listed["total"] == 1
    other_list = list_bot_slots(db, "10002", "2026-11-03")
    assert other_list is not None and other_list["total"] == 0
    assert load_bot_slot(db, "10002", slot.id) is None
    admin_list = list_bot_slots(db, "10003", "2026-11-03")
    assert admin_list is not None and admin_list["total"] == 1
    assert begin_bot_draft(db, "10002", "room", slot.id, now) is None
    assert begin_bot_draft(db, "10001", "day", None, now) is None
    assert begin_bot_draft(db, "10003", "day", None, now) is not None

    draft = begin_bot_draft(db, "10001", "message", slot.id, now)
    assert draft is not None
    first = fill_bot_draft(db, "10001", "Жду у аудитории 205", now)
    assert first is not None
    second = fill_bot_draft(db, "10001", "Второй текст", now)
    assert second is not None and second["token"] != first["token"]
    assert get_bot_draft(db, "10001", now + timedelta(minutes=16)) is None
    assert confirm_bot_draft(db, "10001", str(first["token"]), now)["ok"] is False
    assert confirm_bot_draft(db, "10002", str(second["token"]), now)["ok"] is False
    result = confirm_bot_draft(db, "10001", str(second["token"]), now)
    assert result["ok"] is True and result["slotId"] == slot.id
    assert confirm_bot_draft(db, "10001", str(second["token"]), now)["ok"] is False
    message = db.execute(select(Messages)).scalar_one()
    assert message.text == "Второй текст" and getattr(message.via, "value", message.via) == "TELEGRAM"
    assert (
        db.execute(select(func.count()).select_from(AuditLogs).where(AuditLogs.action == "message.reply")).scalar_one()
        == 1
    )
    note = db.execute(select(Notifications).where(Notifications.userId == data["candidate"].id)).scalars().one()
    assert note.body == "Второй текст"
    conversation = bot_conversation(db, "10001", slot.id)
    assert conversation is not None and conversation[0]["text"] == "Второй текст"
    assert bot_conversation(db, "10002", slot.id) is None
    history = bot_review_history(db, "10001", slot.id)
    assert history is not None and "Участник" in history["name"]


def test_bot_moves_checks_and_announcement(db: Session) -> None:
    data = _fixture(db)
    now = data["now"]
    assert isinstance(now, datetime)
    slot = data["slot"]
    master = data["master"]
    candidate = data["candidate"]
    application = data["application"]
    season = data["season"]
    assert isinstance(slot, InterviewSlots) and isinstance(season, Seasons) and isinstance(application, Applications)
    conflict_start = datetime(2026, 11, 3, 8, 0, 0)
    conflict_slot = InterviewSlots(
        id=new_cuid(),
        seasonId=season.id,
        startsAt=conflict_start,
        endsAt=conflict_start + timedelta(minutes=45),
        location="Масловка",
        capacity=1,
        createdAt=now,
    )
    db.add(conflict_slot)
    db.flush()
    db.add(SlotInterviewers(id=new_cuid(), slotId=conflict_slot.id, userId=master.id))
    draft = begin_bot_draft(db, "10001", "time", slot.id, now)
    assert draft is not None
    bad = fill_bot_draft(db, "10001", "2026-11-03T07:20:00.000Z", now)
    assert bad is not None
    bad_result = confirm_bot_draft(db, "10001", str(bad["token"]), now)
    assert bad_result["ok"] is False and "5 минут" in bad_result["message"]
    good = fill_bot_draft(db, "10001", "2026-11-03T07:10:00.000Z", now)
    assert good is not None
    good_result = confirm_bot_draft(db, "10001", str(good["token"]), now)
    assert good_result["ok"] is True
    db.expire_all()
    refreshed = db.get(InterviewSlots, slot.id)
    assert (
        refreshed is not None
        and refreshed.startsAt == datetime(2026, 11, 3, 7, 10)
        and refreshed.endsAt == datetime(2026, 11, 3, 7, 55)
    )
    active = (
        db.execute(
            select(InterviewBookings).where(
                InterviewBookings.applicationId == application.id, InterviewBookings.cancelledAt.is_(None)
            )
        )
        .scalars()
        .one()
    )
    assert active.id != data["booking"].id
    refreshed_app = db.get(Applications, application.id)
    assert refreshed_app is not None and refreshed_app.interviewReschedulesUsed == 1
    room_draft = begin_bot_draft(db, "10001", "room", slot.id, now)
    assert room_draft is not None
    room_filled = fill_bot_draft(db, "10001", "205", now)
    assert room_filled is not None
    room_result = confirm_bot_draft(db, "10001", str(room_filled["token"]), now + timedelta(minutes=5))
    assert room_result["ok"] is True
    db.expire_all()
    refreshed_slot = db.get(InterviewSlots, slot.id)
    assert refreshed_slot is not None and refreshed_slot.room == "205"
    # Начавшаяся встреча не меняется
    near_start = refreshed.startsAt - timedelta(minutes=5)
    began = begin_bot_draft(db, "10001", "room", slot.id, near_start)
    assert began is not None
    filled_began = fill_bot_draft(db, "10001", "206", near_start)
    assert filled_began is not None
    late = confirm_bot_draft(db, "10001", str(filled_began["token"]), refreshed.startsAt + timedelta(minutes=1))
    assert late["ok"] is False and "началась" in late["message"]
    clear_bot_draft(db, "10001")
    assert get_bot_draft(db, "10001", now) is None

    # Анонс: кандидату с явкой на ЦО и Telegram, без повторной отправки
    assessment = AssessmentSessions(
        id=new_cuid(),
        seasonId=season.id,
        title="ЦО",
        startsAt=now - timedelta(days=1),
        capacity=5,
        reserve=False,
        createdAt=now,
        updatedAt=now,
    )
    db.add(assessment)
    db.flush()
    db.add(
        AssessmentInvites(
            id=new_cuid(),
            sessionId=assessment.id,
            applicationId=application.id,
            invitedAt=now,
            attended=True,
            reserveQueued=False,
            reserveOffered=False,
        )
    )
    db.flush()
    assert preview_bot_announcement(db, season.id, now) == 1  # будущая запись тоже получает анонс
    created = send_bot_announcement(db, season.id, data["admin"].id, now)
    assert created == 1
    assert send_bot_announcement(db, season.id, data["admin"].id, now) == 0
    note = db.execute(
        select(Notifications).where(
            Notifications.userId == candidate.id, Notifications.key == f"interview-bot-access:{season.id}"
        )
    ).scalar_one()
    assert note.body == BOT_ANNOUNCEMENT
    audit_rows = db.execute(select(AuditLogs)).scalars().all()
    assert len([r for r in audit_rows if r.action == "interview.bot_announcement"]) == 2


def test_bot_entry_and_candidate_texts() -> None:
    from app.bot.main import _candidate_menu, _entry_greeting, _entry_keyboard

    markup = _entry_keyboard("https://example.org", True)
    assert markup is not None and len(markup.inline_keyboard) == 3
    assert _entry_keyboard("http://localhost:8000", False) is None
    assert "Тест: http://localhost:8000/tg?screen=test" in _entry_greeting("http://localhost:8000")
    text, _ = _candidate_menu("0")
    assert "/start" in text
