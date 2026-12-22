from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.serialization import js_iso
from app.core.time import utcnow
from app.domain.notifications.selection_reminders import materialize_assessment_reminders
from app.domain.participation import (
    PARTICIPATION_PATH,
    is_arrival_poll_key,
    materialize_participation_reminders,
    participation_notification,
    participation_notification_is_current,
)
from app.models import (
    Applications,
    AssessmentGroups,
    AssessmentMembers,
    NotificationDeliveries,
    Notifications,
    Participation,
    PushSubscriptions,
    Seasons,
    StageDecisions,
    Users,
    Userstatus,
)


def make_user(db: Session, **fields: object) -> Users:
    values: dict[str, object] = {
        "id": new_cuid(),
        "email": f"{new_cuid()}@example.com",
        "firstName": "Анна",
        "lastName": "Смирнова",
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


def make_season(db: Session) -> Seasons:
    season = Seasons(id=new_cuid(), slug=f"s-{new_cuid()[-8:]}", title="Сезон", year=2026, isCurrent=True)
    db.add(season)
    db.flush()
    return season


def make_candidate(db: Session, season: Seasons, **user_fields: object) -> tuple[Users, Applications]:
    user = make_user(db, **user_fields)
    app = Applications(
        id=new_cuid(),
        seasonId=season.id,
        userId=user.id,
        status="SUBMITTED",
        lastName="Смирнова",
        firstName="Анна",
        submittedAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(app)
    db.flush()
    return user, app


def accept(db: Session, app: Applications, *, published: bool = True) -> None:
    db.add(
        StageDecisions(
            id=new_cuid(),
            applicationId=app.id,
            stageKind="INTERVIEW",
            outcome="PASSED",
            decidedAt=utcnow(),
            publishedAt=utcnow() if published else None,
        )
    )
    db.flush()


def test_participation_reminders_trigger_at_09_msk_and_use_special_options(db: Session) -> None:
    season = make_season(db)
    user, app = make_candidate(db, season, telegramId="123")
    db.add(PushSubscriptions(id=new_cuid(), userId=user.id, endpoint="https://push.example/1", p256dh="p", auth="a"))
    accept(db, app)
    db.add(
        Participation(
            applicationId=app.id,
            invitedAt=datetime(2026, 11, 17, 12, 0),
            questions={},
        )
    )
    db.flush()

    assert materialize_participation_reminders(db, datetime(2026, 11, 18, 5, 59, 59)) == 0
    now = datetime(2026, 11, 18, 6, 0)
    assert materialize_participation_reminders(db, now) == 1
    assert materialize_participation_reminders(db, now + timedelta(minutes=1)) == 0
    notification = db.execute(select(Notifications).where(Notifications.userId == user.id)).scalar_one()
    assert notification.key == f"sha-participation:{app.id}:2026-11-18"
    assert notification.category.value == "SYSTEM"
    assert notification.title == "Заполни анкету участника Школы Актива"
    assert notification.body == (
        "Пожалуйста, заполни и отправь анкету в личном кабинете, чтобы подтвердить участие в Школе Актива."
    )
    assert notification.url == PARTICIPATION_PATH
    deliveries = (
        db.execute(select(NotificationDeliveries).where(NotificationDeliveries.notificationId == notification.id))
        .scalars()
        .all()
    )
    assert [delivery.channel.value for delivery in deliveries] == ["TELEGRAM"]
    assert deliveries[0].scheduledAt == now


def test_participation_reminders_use_moscow_day_boundary(db: Session) -> None:
    season = make_season(db)
    user, app = make_candidate(db, season, telegramId="123")
    accept(db, app)
    db.add(
        Participation(
            applicationId=app.id,
            invitedAt=datetime(2026, 11, 17, 12, 0),
            questions={},
        )
    )
    db.flush()
    # 22:30 UTC 18 ноября — это 01:30 19 ноября по Москве: до 09:00 ещё рано.
    assert materialize_participation_reminders(db, datetime(2026, 11, 18, 22, 30)) == 0
    assert materialize_participation_reminders(db, datetime(2026, 11, 19, 6, 0)) == 1
    notification = db.execute(select(Notifications).where(Notifications.userId == user.id)).scalar_one()
    assert notification.key == f"sha-participation:{app.id}:2026-11-19"


def test_participation_requires_published_decision_and_active_user(db: Session) -> None:
    season = make_season(db)
    unpublished_user, unpublished_app = make_candidate(db, season, telegramId="1")
    accept(db, unpublished_app, published=False)
    blocked_user, blocked_app = make_candidate(db, season, telegramId="2", status=Userstatus.BLOCKED)
    accept(db, blocked_app)
    db.add_all(
        [
            Participation(applicationId=unpublished_app.id, invitedAt=datetime(2026, 11, 17, 12, 0), questions={}),
            Participation(applicationId=blocked_app.id, invitedAt=datetime(2026, 11, 17, 12, 0), questions={}),
        ]
    )
    db.flush()
    assert materialize_participation_reminders(db, datetime(2026, 11, 18, 6, 0)) == 0
    assert unpublished_user.id != blocked_user.id


def test_participation_notification_regex_and_current() -> None:
    match = participation_notification("sha-participation:abc-123:invite")
    assert match is not None and match.group(1) == "abc-123" and match.group(2) == "invite"
    assert participation_notification("sha-participation:abc:2026-11-18") is not None
    assert participation_notification("sha-participation:ABC:invite") is None
    assert participation_notification("other") is None
    assert is_arrival_poll_key("sha-arrival:s1:1")
    assert not is_arrival_poll_key("sha-arrival")
    assert not is_arrival_poll_key(None)


def test_participation_notification_is_current_for_invite_and_day(db: Session) -> None:
    season = make_season(db)
    user, app = make_candidate(db, season)
    accept(db, app)
    participation = Participation(
        applicationId=app.id,
        invitedAt=datetime(2026, 11, 16, 12, 0),
        questions={},
    )
    db.add(participation)
    db.flush()
    invite_match = participation_notification(f"sha-participation:{app.id}:invite")
    day_match = participation_notification(f"sha-participation:{app.id}:2026-11-18")
    assert invite_match is not None and day_match is not None
    now = datetime(2026, 11, 18, 6, 0)
    assert participation_notification_is_current(db, invite_match, user.id, now) is True
    assert participation_notification_is_current(db, day_match, user.id, now) is True
    assert participation_notification_is_current(db, day_match, user.id, now + timedelta(days=1)) is False
    assert participation_notification_is_current(db, invite_match, new_cuid(), now) is False
    participation.submittedAt = now
    db.flush()
    assert participation_notification_is_current(db, invite_match, user.id, now) is False


def test_assessment_reminders_use_published_place_snapshot(db: Session) -> None:
    season = make_season(db)
    now = datetime(2026, 11, 14, 12, 0)
    starts_at = datetime(2026, 11, 15, 12, 0)
    user, app = make_candidate(db, season, telegramId="123")
    draft_user, draft_app = make_candidate(db, season)
    db.execute(update(Applications).where(Applications.id == draft_app.id).values(status="DRAFT"))
    blocked_user, blocked_app = make_candidate(db, season, status=Userstatus.BLOCKED)
    group = AssessmentGroups(
        id=new_cuid(),
        seasonId=season.id,
        title="Группа",
        startsAt=datetime(2026, 12, 1),
        room="Скрытая",
        notifiedAt=now,
        notified={"building": "2", "room": "305", "startsAt": js_iso(starts_at), "note": "Возьми студенческий"},
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(group)
    db.flush()
    db.add_all(
        [
            AssessmentMembers(id=new_cuid(), groupId=group.id, applicationId=app.id, addedAt=utcnow()),
            AssessmentMembers(id=new_cuid(), groupId=group.id, applicationId=draft_app.id, addedAt=utcnow()),
            AssessmentMembers(id=new_cuid(), groupId=group.id, applicationId=blocked_app.id, addedAt=utcnow()),
        ]
    )
    # Группа без notifiedAt и группа с некорректным временем не срабатывают.
    silent_group = AssessmentGroups(
        id=new_cuid(),
        seasonId=season.id,
        title="Молчит",
        notified=None,
        notifiedAt=None,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    broken_group = AssessmentGroups(
        id=new_cuid(),
        seasonId=season.id,
        title="Сломанная",
        notified={"startsAt": "ошибка"},
        notifiedAt=now,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    silent_user, silent_app = make_candidate(db, season)
    broken_user, broken_app = make_candidate(db, season)
    db.add_all([silent_group, broken_group])
    db.flush()
    db.add_all(
        [
            AssessmentMembers(id=new_cuid(), groupId=silent_group.id, applicationId=silent_app.id, addedAt=utcnow()),
            AssessmentMembers(id=new_cuid(), groupId=broken_group.id, applicationId=broken_app.id, addedAt=utcnow()),
        ]
    )
    db.flush()

    assert materialize_assessment_reminders(db, now - timedelta(seconds=1)) == 0
    assert materialize_assessment_reminders(db, now) == 1
    assert materialize_assessment_reminders(db, now) == 0
    notification = db.execute(select(Notifications).where(Notifications.userId == user.id)).scalar_one()
    assert notification.category.value == "SELECTION"
    assert notification.title == "Напоминание о центре оценки"
    assert notification.body == (
        "Центр оценки — 15 ноября в 15:00 по Москве. Корпус 2, аудитория 305 Возьми студенческий"
    )
    assert "Скрытая" not in notification.body
    assert notification.url == "/cabinet"
    assert notification.key == f"assessment:{group.id}:{js_iso(starts_at)}:24h"
    assert db.execute(select(Notifications).where(Notifications.userId == draft_user.id)).first() is None
    assert db.execute(select(Notifications).where(Notifications.userId == blocked_user.id)).first() is None
    assert db.execute(select(Notifications).where(Notifications.userId == silent_user.id)).first() is None
    assert db.execute(select(Notifications).where(Notifications.userId == broken_user.id)).first() is None

    # После опубликованного переноса ключ и окно считаются по новой дате.
    new_starts = starts_at + timedelta(days=1)
    group.notified = {"startsAt": js_iso(new_starts), "room": "306"}
    db.flush()
    assert materialize_assessment_reminders(db, now) == 0
    assert materialize_assessment_reminders(db, new_starts - timedelta(hours=24)) == 1
    moved = (
        db.execute(select(Notifications).where(Notifications.key == f"assessment:{group.id}:{js_iso(new_starts)}:24h"))
        .scalars()
        .all()
    )
    assert len(moved) == 1 and moved[0].body == "Центр оценки — 16 ноября в 15:00 по Москве. Аудитория 306"


def test_assessment_reminders_skip_old_season(db: Session) -> None:
    season = make_season(db)
    user, app = make_candidate(db, season)
    group = AssessmentGroups(
        id=new_cuid(),
        seasonId=season.id,
        title="Группа",
        notifiedAt=utcnow(),
        notified={"building": "1", "startsAt": js_iso(datetime(2026, 11, 15, 12, 0))},
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(group)
    db.flush()
    db.add(AssessmentMembers(id=new_cuid(), groupId=group.id, applicationId=app.id, addedAt=utcnow()))
    season.isCurrent = False
    db.flush()
    assert materialize_assessment_reminders(db, datetime(2026, 11, 14, 12, 0)) == 0
    assert user.id
