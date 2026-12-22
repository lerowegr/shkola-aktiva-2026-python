"""Регрессия аудита ЦО: синхронизация оценок, права, вместимость, явка и заметки."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import msk_day_key, utcnow
from app.db.session import get_db
from app.domain.assessment.capacity import used_assessment_places
from app.domain.assessment.groups import (
    GroupError,
    delete_group,
    delete_group_info,
    delete_task,
    load_tasks,
    place_member,
    save_group,
    save_group_note,
    save_task,
    save_task_note,
    set_attended,
    set_experts,
    set_experts_details,
)
from app.domain.assessment.sessions import (
    invite_session,
    message_session,
    move_candidate,
    save_session,
)
from app.main import create_app
from app.models import (
    Applications,
    AssessmentGroupNotes,
    AssessmentGroups,
    AssessmentInvites,
    AssessmentMembers,
    AssessmentSessions,
    AuditLogs,
    Notifications,
    Reviews,
    ReviewScores,
    Seasons,
    UserRoles,
    Users,
    Userstatus,
    t_assessment_experts,
)
from app.tests.helpers import make_candidate, make_criterion, make_role, make_season, make_user

PASSWORD = "Надёжный-пароль-2026"


def _client(db: Session, user: Users) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    token = start_session(db, user.id, Response(), secure=False)
    client = TestClient(app)
    client.cookies.set(COOKIE, token)
    return client


def _staff(db: Session, permissions: list[str], *, owner: bool = False, **fields: Any) -> Users:
    user = make_user(db, isOwner=owner, **fields)
    if not owner:
        role = make_role(db, permissions)
        db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id))
        db.flush()
    return user


def _session(
    db: Session,
    season: Seasons,
    *,
    title: str = "Сбор",
    starts_at: Any = None,
    faculties: list[str] | None = None,
    reserve: bool = False,
    capacity: int = 50,
) -> AssessmentSessions:
    row = AssessmentSessions(
        id=new_cuid(),
        seasonId=season.id,
        title=title,
        startsAt=starts_at or (utcnow() + timedelta(days=2)),
        reserve=reserve,
        building="Корпус 2",
        room="305",
        faculties=faculties if faculties is not None else ["ЮФ"],
        capacity=capacity,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(row)
    db.flush()
    return row


def _candidate(
    db: Session,
    season: Seasons,
    *,
    faculty: str | None = "ЮФ",
    name: str = "Кандидат",
) -> tuple[Users, Applications]:
    return make_candidate(
        db,
        season,
        first_name=name,
        last_name="Тестов",
        faculty=faculty,
        submitted=True,
        submitted_at=utcnow(),
    )


def _invite(
    db: Session,
    application: Applications,
    slot: AssessmentSessions,
    *,
    answer: str | None = "GOING",
    reserve_queued: bool = False,
    attended: bool = False,
) -> AssessmentInvites:
    row = AssessmentInvites(
        id=new_cuid(),
        sessionId=slot.id,
        applicationId=application.id,
        invitedAt=utcnow(),
        invitedDay=msk_day_key(slot.startsAt),
        invitedFaculty=application.users.faculty if application.users else None,
        answer=answer,
        reserveQueued=reserve_queued,
        reserveOffered=False,
        attended=attended,
    )
    db.add(row)
    db.flush()
    return row


def _review(
    db: Session,
    application: Applications,
    reviewer: Users,
    *,
    comment: str | None = None,
) -> Reviews:
    row = Reviews(
        id=new_cuid(),
        applicationId=application.id,
        stageKind="ASSESSMENT",
        reviewerId=reviewer.id,
        assignedAt=utcnow(),
        updatedAt=utcnow(),
        comment=comment,
    )
    db.add(row)
    db.flush()
    return row


def test_save_group_validations_faculty_and_session(db: Session) -> None:
    season = make_season(db)
    slot = _session(db, season, faculties=["ЮФ", "МЭО"])
    single = _session(db, season, title="Только ЮФ", faculties=["ЮФ"])
    reserve = _session(db, season, title="Резерв", faculties=[], reserve=True)
    other_season = Seasons(
        id=new_cuid(), slug=f"o-{new_cuid()[-6:]}", title="Другой", year=2025, isCurrent=False, updatedAt=utcnow()
    )
    db.add(other_season)
    db.flush()
    other_slot = _session(db, other_season, title="Чужой сбор", faculties=["ЮФ"])

    for title in ("", "   ", "я" * 81):
        try:
            save_group(db, season.id, {"sessionId": slot.id, "title": title, "faculty": "ЮФ"})
        except GroupError as error:
            assert error.message == "Название подгруппы — от 1 до 80 знаков."
        else:
            raise AssertionError("Некорректное название должно отклоняться")

    for session_id in ("нет-сбора", other_slot.id):
        try:
            save_group(db, season.id, {"sessionId": session_id, "title": "Группа", "faculty": "ЮФ"})
        except GroupError as error:
            assert error.message == "Сбор не найден — обновите страницу."
        else:
            raise AssertionError("Сбор другого сезона или несуществующий не подходит")

    try:
        save_group(db, season.id, {"sessionId": slot.id, "title": "Без факультета"})
    except GroupError as error:
        assert error.message == "Выберите факультет подгруппы."
    else:
        raise AssertionError("В многофакультетном сборе факультет обязателен")

    for faculty in ("Неизвестный", "ВШУ"):
        try:
            save_group(db, season.id, {"sessionId": slot.id, "title": "Чужой факультет", "faculty": faculty})
        except GroupError as error:
            assert error.message == "Факультет не относится к этому времени ЦО."
        else:
            raise AssertionError("Факультет не из сбора должен отклоняться")

    auto_single = save_group(db, season.id, {"sessionId": single.id, "title": "Одна ЮФ"})
    assert db.get(AssessmentGroups, auto_single).faculty == "ЮФ"  # type: ignore[union-attr]
    auto_reserve = save_group(db, season.id, {"sessionId": reserve.id, "title": "Общая резервная"})
    assert db.get(AssessmentGroups, auto_reserve).faculty is None  # type: ignore[union-attr]
    explicit_null = save_group(db, season.id, {"sessionId": reserve.id, "title": "Явно общая", "faculty": None})
    assert db.get(AssessmentGroups, explicit_null).faculty is None  # type: ignore[union-attr]

    group_id = save_group(db, season.id, {"sessionId": slot.id, "title": "Группа", "faculty": "ЮФ"})
    wrong_session = save_group(db, season.id, {"sessionId": single.id, "title": "x", "faculty": "ЮФ"})
    assert wrong_session != group_id
    try:
        save_group(db, season.id, {"id": group_id, "sessionId": single.id, "title": "Переезд", "faculty": "ЮФ"})
    except GroupError as error:
        assert error.message == "Подгруппа не найдена в выбранном времени."
    else:
        raise AssertionError("Группу нельзя молча перенести в другой сбор")

    save_group(db, season.id, {"id": group_id, "sessionId": slot.id, "title": "Новое имя", "faculty": "ЮФ"})
    assert db.get(AssessmentGroups, group_id).title == "Новое имя"  # type: ignore[union-attr]

    _, own_member = _candidate(db, season, faculty="ЮФ", name="Свой факультет")
    db.add(AssessmentMembers(id=new_cuid(), groupId=group_id, applicationId=own_member.id, addedAt=utcnow()))
    db.flush()
    try:
        save_group(db, season.id, {"id": group_id, "sessionId": slot.id, "title": "Новое имя", "faculty": "МЭО"})
    except GroupError as error:
        assert error.message == "В подгруппе есть кандидаты другого факультета. Сначала перенесите их."
    else:
        raise AssertionError("Нельзя сменить факультет группы с кандидатами другого факультета")


def test_expert_gets_review_after_set_experts_place_member_and_save_group(db: Session) -> None:
    season = make_season(db)
    slot = _session(db, season, faculties=["ЮФ"])
    owner = _staff(db, [], owner=True, firstName="Владелец", lastName="ЦО")
    expert = _staff(db, ["applications.review"], firstName="Эксперт", lastName="Свой")
    _, application = _candidate(db, season, faculty="ЮФ", name="Анна")
    _invite(db, application, slot)
    group_id = save_group(db, season.id, {"sessionId": slot.id, "title": "Группа", "faculty": "ЮФ"}, actor_id=owner.id)

    owner_client = _client(db, owner)
    expert_client = _client(db, expert)
    saved = owner_client.post(
        "/api/staff/assessment/experts",
        json={"groupId": group_id, "userIds": [expert.id]},
    )
    assert saved.json()["ok"] is True and saved.json()["message"] == "Эксперты сохранены."
    placed = owner_client.post(
        "/api/staff/assessment/member",
        json={"groupId": group_id, "applicationId": application.id},
    )
    assert placed.json() == {"ok": True, "message": "Кандидат в группе «Группа»."}

    reviews = (
        db.execute(
            select(Reviews).where(
                Reviews.applicationId == application.id,
                Reviews.stageKind == "ASSESSMENT",
                Reviews.reviewerId == expert.id,
            )
        )
        .scalars()
        .all()
    )
    assert len(reviews) == 1 and reviews[0].assignedById == owner.id
    assert (
        db.execute(select(AssessmentInvites).where(AssessmentInvites.applicationId == application.id))
        .scalar_one()
        .attended
        is True
    )

    sheet = expert_client.get(f"/api/staff/assessment/{group_id}")
    assert sheet.status_code == 200
    payload = sheet.json()
    assert payload["isExpert"] is True
    member = payload["sheet"]["members"][0]
    assert member["applicationId"] == application.id
    assert len(member["reviews"]) == 1 and member["reviews"][0]["isMine"] is True
    assert member["reviews"][0]["id"] == reviews[0].id
    assert expert_client.get(f"/staff/assessment/{group_id}").status_code == 200

    # Повторные сохранение, эксперты и постановка не дублируют и не сбрасывают строку.
    save_group(
        db, season.id, {"id": group_id, "sessionId": slot.id, "title": "Группа 2", "faculty": "ЮФ"}, actor_id=owner.id
    )
    assert set_experts(db, group_id, [expert.id], actor_id=owner.id, season_id=season.id) == 1
    again = place_member(db, season.id, application.id, group_id, owner.id)
    assert again == {"from": "Группа 2", "to": "Группа 2", "kept": 0}
    assert (
        db.execute(
            select(func.count())
            .select_from(Reviews)
            .where(Reviews.applicationId == application.id, Reviews.reviewerId == expert.id)
        ).scalar_one()
        == 1
    )

    # Второй эксперт и второй кандидат: появляются все пары, старая строка остаётся.
    second_expert = _staff(db, ["applications.review"], firstName="Эксперт", lastName="Второй")
    _, second_application = _candidate(db, season, faculty="ЮФ", name="Борис")
    _invite(db, second_application, slot)
    set_experts(db, group_id, [expert.id, second_expert.id], actor_id=owner.id, season_id=season.id)
    place_member(db, season.id, second_application.id, group_id, owner.id)
    pairs = set(
        db.execute(select(Reviews.applicationId, Reviews.reviewerId).where(Reviews.stageKind == "ASSESSMENT")).all()
    )
    assert pairs == {
        (application.id, expert.id),
        (application.id, second_expert.id),
        (second_application.id, expert.id),
        (second_application.id, second_expert.id),
    }


def test_set_experts_validation_and_started_review_protection(db: Session) -> None:
    season = make_season(db)
    slot = _session(db, season, faculties=["ЮФ"])
    group_id = save_group(db, season.id, {"sessionId": slot.id, "title": "Группа", "faculty": "ЮФ"})
    valid = _staff(db, ["applications.review"], firstName="Катя", lastName="Эксперт")
    second = _staff(db, ["applications.review"], firstName="Илья", lastName="Эксперт")
    no_role = _staff(db, ["applications.view_all"], firstName="Без", lastName="Права")
    owner = _staff(db, [], owner=True, firstName="Владелец")
    blocked = _staff(db, ["applications.review"], firstName="Блок", lastName="Эксперт", status=Userstatus.BLOCKED)
    _, application = _candidate(db, season, faculty="ЮФ")
    _invite(db, application, slot)
    place_member(db, season.id, application.id, group_id, None)

    for invalid in (no_role.id, owner.id, blocked.id, "нет-такого"):
        try:
            set_experts(db, group_id, [valid.id, invalid], actor_id=owner.id, season_id=season.id)
        except GroupError as error:
            assert error.message == "Оценивать могут только мастера отбора — обновите список."
        else:
            raise AssertionError("Недопустимый эксперт должен отклоняться")
        assert (
            db.execute(select(t_assessment_experts.c.userId).where(t_assessment_experts.c.groupId == group_id))
            .scalars()
            .all()
            == []
        )

    assert set_experts(db, group_id, [valid.id, second.id], actor_id=owner.id, season_id=season.id) == 2
    first_review = db.execute(
        select(Reviews).where(Reviews.reviewerId == valid.id, Reviews.applicationId == application.id)
    ).scalar_one()
    first_review.comment = "Начатая оценка"
    db.flush()

    try:
        set_experts(db, group_id, [second.id], actor_id=owner.id, season_id=season.id)
    except GroupError as error:
        assert error.message == "Катя Эксперт уже оценивает кандидатов этой группы — снять нельзя: оценки пропали бы."
    else:
        raise AssertionError("Эксперта с начатой оценкой снимать нельзя")
    assert valid.id in (
        db.execute(select(t_assessment_experts.c.userId).where(t_assessment_experts.c.groupId == group_id))
        .scalars()
        .all()
    )

    info = set_experts_details(db, group_id, [valid.id], actor_id=owner.id, season_id=season.id)
    assert info["removed"] == [second.id]
    assert (
        db.execute(
            select(Reviews).where(Reviews.reviewerId == second.id, Reviews.applicationId == application.id)
        ).scalar_one_or_none()
        is None
    )
    assert db.get(Reviews, first_review.id) is not None

    # Только пустые заготовки снимаются; маркер/балл тоже считаются начатой оценкой.
    criterion = make_criterion(db, season, "ASSESSMENT", title="Командность", max_score=2)
    second_review = _review(db, application, second)
    db.add(ReviewScores(id=new_cuid(), reviewId=second_review.id, criterionId=criterion.id, score=2))
    db.flush()
    set_experts(db, group_id, [valid.id, second.id], actor_id=owner.id, season_id=season.id)
    try:
        set_experts(db, group_id, [valid.id], actor_id=owner.id, season_id=season.id)
    except GroupError as error:
        assert "уже оценивает кандидатов этой группы" in error.message
    else:
        raise AssertionError("Оценка с баллом не должна удаляться")


def test_place_member_rules_attendance_and_review_sync(db: Session) -> None:
    season = make_season(db)
    day = _session(db, season, title="День 1", faculties=["ЮФ"])
    other_day = _session(db, season, title="День 2", faculties=["ЮФ"], starts_at=utcnow() + timedelta(days=3))
    reserve = _session(db, season, title="Резерв", faculties=[], reserve=True, starts_at=utcnow() + timedelta(days=4))
    g1 = save_group(db, season.id, {"sessionId": day.id, "title": "Группа 1", "faculty": "ЮФ"})
    g2 = save_group(db, season.id, {"sessionId": day.id, "title": "Группа 2", "faculty": "ЮФ"})
    g_other = save_group(db, season.id, {"sessionId": other_day.id, "title": "Другой день", "faculty": "ЮФ"})
    g_reserve = save_group(db, season.id, {"sessionId": reserve.id, "title": "Резервная", "faculty": None})
    expert1 = _staff(db, ["applications.review"], firstName="Катя", lastName="Эксперт")
    expert2 = _staff(db, ["applications.review"], firstName="Илья", lastName="Эксперт")
    expert3 = _staff(db, ["applications.review"], firstName="Оля", lastName="Эксперт")
    set_experts(db, g1, [expert1.id, expert2.id], actor_id=None, season_id=season.id)
    set_experts(db, g2, [expert3.id], actor_id=None, season_id=season.id)
    set_experts(db, g_reserve, [expert1.id], actor_id=None, season_id=season.id)

    _, foreign = _candidate(db, season, faculty="МЭО", name="Чужой")
    _invite(db, foreign, day)
    try:
        place_member(db, season.id, foreign.id, g1, None)
    except GroupError as error:
        assert error.message == "Кандидат другого факультета — выберите подгруппу его факультета в этом времени."
    else:
        raise AssertionError("Кандидата другого факультета класть нельзя")

    _, uninvited = _candidate(db, season, faculty="ЮФ", name="Без приглашения")
    try:
        place_member(db, season.id, uninvited.id, g1, None)
    except GroupError as error:
        assert error.message == "Кандидат не приглашён на центр оценки — сначала пригласите его на сбор."
    else:
        raise AssertionError("Без приглашения класть нельзя")

    _, other_day_candidate = _candidate(db, season, faculty="ЮФ", name="Другой день")
    _invite(db, other_day_candidate, day)
    try:
        place_member(db, season.id, other_day_candidate.id, g_other, None)
    except GroupError as error:
        assert error.message == "Этот кандидат придёт в другой день — положите его в подгруппу того сбора."
    else:
        raise AssertionError("Нельзя положить в подгруппу другого дня")

    _, queued = _candidate(db, season, faculty="ЮФ", name="Очередь резерва")
    _invite(db, queued, day, answer="RESERVE", reserve_queued=True)
    try:
        place_member(db, season.id, queued.id, g_reserve, None)
    except GroupError:
        pass
    else:
        raise AssertionError("Очередь резерва ещё не привязана к резервному дню")

    _, reserve_person = _candidate(db, season, faculty="ЮФ", name="Резервный")
    reserve_invite = _invite(db, reserve_person, day, answer="RESERVE", reserve_queued=False)
    placed_reserve = place_member(db, season.id, reserve_person.id, g_reserve, None)
    assert placed_reserve == {"from": None, "to": "Резервная", "kept": 0}
    db.refresh(reserve_invite)
    assert reserve_invite.attended is True
    assert (
        db.execute(
            select(Reviews).where(Reviews.applicationId == reserve_person.id, Reviews.reviewerId == expert1.id)
        ).scalar_one_or_none()
        is not None
    )

    # Общая резервная подгруппа без факультета принимает кандидата любого факультета.
    _, alien_reserve = _candidate(db, season, faculty="ВШУ", name="Другой факультет")
    _invite(db, alien_reserve, reserve, answer="RESERVE", reserve_queued=False)
    assert place_member(db, season.id, alien_reserve.id, g_reserve, None)["to"] == "Резервная"

    _, cant_person = _candidate(db, season, faculty="ЮФ", name="Не смог")
    _invite(db, cant_person, day, answer="CANT")
    assert place_member(db, season.id, cant_person.id, g1, None)["to"] == "Группа 1"

    _, moved_person = _candidate(db, season, faculty="ЮФ", name="Перенос")
    moved_invite = _invite(db, moved_person, day, answer="GOING")
    place_member(db, season.id, moved_person.id, g1, None)
    db.refresh(moved_invite)
    assert moved_invite.attended is True
    started = db.execute(
        select(Reviews).where(Reviews.applicationId == moved_person.id, Reviews.reviewerId == expert1.id)
    ).scalar_one()
    started.comment = "Уже начал"
    db.flush()

    result = place_member(db, season.id, moved_person.id, g2, None)
    assert result == {"from": "Группа 1", "to": "Группа 2", "kept": 1}
    reviewers = list(
        db.execute(
            select(Reviews.reviewerId).where(
                Reviews.applicationId == moved_person.id, Reviews.stageKind == "ASSESSMENT"
            )
        ).scalars()
    )
    assert set(reviewers) == {expert1.id, expert3.id}
    assert db.get(Reviews, started.id) is not None
    remaining_blank = db.execute(
        select(Reviews).where(
            Reviews.applicationId == moved_person.id,
            Reviews.reviewerId == expert2.id,
        )
    ).scalar_one_or_none()
    assert remaining_blank is None
    target_blank = db.execute(
        select(Reviews).where(
            Reviews.applicationId == moved_person.id,
            Reviews.reviewerId == expert3.id,
        )
    ).scalar_one_or_none()
    assert target_blank is not None

    removed = place_member(db, season.id, moved_person.id, None, None)
    assert removed == {"from": "Группа 2", "to": None, "kept": 1}
    assert (
        db.execute(
            select(AssessmentMembers).where(AssessmentMembers.applicationId == moved_person.id)
        ).scalar_one_or_none()
        is None
    )
    assert db.get(Reviews, started.id) is not None
    assert db.get(Reviews, target_blank.id) is None

    other_season = Seasons(
        id=new_cuid(), slug=f"other-{new_cuid()[-6:]}", title="Другой", year=2025, isCurrent=False, updatedAt=utcnow()
    )
    db.add(other_season)
    db.flush()
    _, missing = _candidate(db, other_season, faculty="ЮФ", name="Чужая анкета")
    try:
        place_member(db, season.id, missing.id, g1, None)
    except GroupError as error:
        assert error.message == "Кандидат не найден — обновите страницу."
    else:
        raise AssertionError("Анкета другого сезона не должна находиться")

    try:
        place_member(db, season.id, moved_person.id, "нет-группы", None)
    except GroupError as error:
        assert error.message == "Подгруппа не найдена — обновите страницу."
    else:
        raise AssertionError("Несуществующая подгруппа должна отклоняться")


def test_delete_group_cleanup_started_reviews_and_api_audit(db: Session) -> None:
    season = make_season(db)
    slot = _session(db, season, faculties=["ЮФ"])
    owner = _staff(db, [], owner=True, firstName="Владелец")
    expert = _staff(db, ["applications.review"], firstName="Катя", lastName="Эксперт")
    group_id = save_group(db, season.id, {"sessionId": slot.id, "title": "Группа", "faculty": "ЮФ"})
    set_experts(db, group_id, [expert.id], actor_id=owner.id, season_id=season.id)
    _, first = _candidate(db, season, faculty="ЮФ", name="Анна")
    _, second = _candidate(db, season, faculty="ЮФ", name="Борис")
    _invite(db, first, slot)
    _invite(db, second, slot)
    place_member(db, season.id, first.id, group_id, owner.id)
    place_member(db, season.id, second.id, group_id, owner.id)
    started = db.execute(
        select(Reviews).where(Reviews.applicationId == first.id, Reviews.reviewerId == expert.id)
    ).scalar_one()
    started.comment = "Хорош"
    db.flush()

    client = _client(db, owner)
    response = client.post("/api/staff/assessment/group-delete", json={"id": group_id})
    assert response.json() == {
        "ok": True,
        "message": "Подгруппа удалена. Кандидаты (2) — снова нераспределённые. Начатые оценки (1) сохранены.",
    }
    assert db.get(AssessmentGroups, group_id) is None
    assert db.execute(select(func.count()).select_from(AssessmentMembers)).scalar_one() == 0
    assert list(db.execute(select(Reviews.id)).scalars()) == [started.id]
    assert db.execute(select(func.count()).select_from(AssessmentInvites)).scalar_one() == 2
    audit_row = db.execute(
        select(AuditLogs).where(AuditLogs.action == "assessment.group.delete", AuditLogs.entityId == group_id)
    ).scalar_one()
    assert audit_row.meta == {"title": "Группа", "members": 2, "kept": 1}

    # Прямой вызов с чужим сезоном не находит группу.
    another = make_season(db)
    group2 = save_group(db, another.id, {"sessionId": _session(db, another, faculties=["ЮФ"]).id, "title": "Другая"})
    try:
        delete_group_info(db, group2, season_id=season.id)
    except GroupError as error:
        assert error.message == "Группа не найдена — обновите страницу."
    else:
        raise AssertionError("Группа другого сезона не удаляется")
    assert delete_group(db, group2) == "Другая"


def test_save_group_note_only_experts_no_owner_bypass(db: Session) -> None:
    season = make_season(db)
    slot = _session(db, season, faculties=["ЮФ"])
    owner = _staff(db, [], owner=True, firstName="Владелец")
    expert = _staff(db, ["applications.review"], firstName="Катя", lastName="Эксперт")
    outsider = _staff(db, ["applications.review"], firstName="Чужой", lastName="Эксперт")
    group_id = save_group(db, season.id, {"sessionId": slot.id, "title": "Группа", "faculty": "ЮФ"})

    owner_client = _client(db, owner)
    expert_client = _client(db, expert)
    outsider_client = _client(db, outsider)
    denied = owner_client.post("/api/staff/assessment/group-note", json={"groupId": group_id, "text": "Фон"})
    assert denied.json() == {"ok": False, "message": "Это не ваша подгруппа — фон пишут её эксперты."}
    assert save_group_note(db, group_id=group_id, author_id=owner.id, text="Фон", season_id=season.id) == {
        "ok": False,
        "message": "Это не ваша подгруппа — фон пишут её эксперты.",
    }
    assert outsider_client.post(
        "/api/staff/assessment/group-note", json={"groupId": group_id, "text": "Фон"}
    ).json() == {"ok": False, "message": "Это не ваша подгруппа — фон пишут её эксперты."}
    assert db.execute(select(func.count()).select_from(AssessmentGroupNotes)).scalar_one() == 0

    set_experts(db, group_id, [expert.id], actor_id=owner.id, season_id=season.id)
    saved = expert_client.post(
        "/api/staff/assessment/group-note", json={"groupId": group_id, "text": "Рабочая атмосфера"}
    )
    assert saved.json() == {"ok": True}
    assert db.execute(select(AssessmentGroupNotes)).scalar_one().text == "Рабочая атмосфера"
    assert owner_client.get("/api/staff/assessment/notes", params={"groupId": group_id}).status_code == 200

    # Если владелец сам эксперт подгруппы (назначен явно), писать может — правило то же.
    db.execute(t_assessment_experts.insert().values(groupId=group_id, userId=owner.id))
    db.flush()
    owner_as_expert = owner_client.post(
        "/api/staff/assessment/group-note", json={"groupId": group_id, "text": "Фон владельца"}
    )
    assert owner_as_expert.json() == {"ok": True}


def test_save_session_reserve_first_capacity_and_values(db: Session) -> None:
    season = make_season(db)
    normal = _session(db, season, title="Обычный", faculties=["ЮФ"])
    for index in range(3):
        _, application = _candidate(db, season, faculty="ЮФ", name=f"Резерв {index}")
        _invite(db, application, normal, answer="RESERVE", reserve_queued=False)

    starts = utcnow() + timedelta(days=5)
    base: dict[str, Any] = {
        "title": "Резервный день",
        "building": "2",
        "room": "410",
        "startsAt": starts,
        "note": "",
        "faculties": [],
        "reserve": True,
    }
    too_small = save_session(db, season.id, {**base, "capacity": 2})
    assert too_small.to_dict() == {
        "ok": False,
        "message": "В резервный день уже перешли 3. Лимит нельзя установить ниже этого числа.",
    }
    created = save_session(db, season.id, {**base, "capacity": 3})
    assert created.ok
    slot_id = (created.data or {})["id"]
    slot = db.get(AssessmentSessions, slot_id)
    assert slot is not None and slot.capacity == 3 and slot.reserve is True

    # У первого резервного времени лимит тоже нельзя опустить ниже уже перешедших.
    lowered = save_session(db, season.id, {**base, "id": slot_id, "capacity": 2})
    assert lowered.to_dict() == {
        "ok": False,
        "message": "Уже приглашено 3. Лимит нельзя уменьшить ниже этого числа.",
    }

    other_day = save_session(db, season.id, {**base, "startsAt": starts + timedelta(days=1), "capacity": 5})
    assert other_day.to_dict()["ok"] is False
    assert other_day.message == "Резервный день уже есть — «Резервный день». Добавляйте времена в тот же день."

    for bad_capacity in (0, -1, 10001, 1.5, True):
        result = save_session(db, season.id, {**base, "title": "Ещё", "startsAt": starts, "capacity": bad_capacity})
        assert result.to_dict() == {
            "ok": False,
            "message": "Лимит приглашений — целое число от 1 до 10 000.",
        }
    spaced = save_session(
        db,
        season.id,
        {
            "title": "Длинный корпус",
            "building": " " + "х" * 120,
            "room": "1",
            "startsAt": starts,
            "note": "",
            "faculties": ["ЮФ"],
            "reserve": False,
        },
    )
    assert spaced.message == "Корпус и аудитория — до 120 знаков."
    assert save_session(db, season.id, {**base, "title": "Без факультетов", "reserve": False}).message == (
        "Отметьте факультеты, которых приглашаете на этот сбор."
    )


def test_set_attended_limits_current_season_and_returns_source_error(db: Session) -> None:
    season = make_season(db)
    slot = _session(db, season, faculties=["ЮФ"])
    _, application = _candidate(db, season, faculty="ЮФ")
    invite = _invite(db, application, slot, attended=False)

    old_season = Seasons(
        id=new_cuid(), slug=f"old-{new_cuid()[-6:]}", title="Старый", year=2024, isCurrent=False, updatedAt=utcnow()
    )
    db.add(old_season)
    db.flush()
    old_slot = _session(db, old_season, title="Старый сбор", faculties=["ЮФ"])
    _, old_application = _candidate(db, old_season, faculty="ЮФ")
    old_invite = _invite(db, old_application, old_slot, attended=False)

    for target in (old_application.id, "нет-анкеты"):
        try:
            set_attended(db, season.id, target, True)
        except GroupError as error:
            assert error.message == "Кандидат не приглашён на центр оценки — сначала пригласите его."
        else:
            raise AssertionError("Отметка вне текущего сезона должна отклоняться")
    db.refresh(old_invite)
    assert old_invite.attended is False

    set_attended(db, season.id, application.id, True)
    db.refresh(invite)
    assert invite.attended is True
    set_attended(db, season.id, application.id, False)
    db.refresh(invite)
    assert invite.attended is False

    owner = _staff(db, [], owner=True, firstName="Владелец")
    client = _client(db, owner)
    missing = client.post("/api/staff/assessment/attend", json={"applicationId": old_application.id, "attended": True})
    assert missing.json() == {
        "ok": False,
        "message": "Кандидат не приглашён на центр оценки — сначала пригласите его.",
    }
    ok = client.post("/api/staff/assessment/attend", json={"applicationId": application.id, "attended": True})
    assert ok.json()["ok"] is True
    db.refresh(invite)
    assert invite.attended is True
    assert (
        db.execute(
            select(func.count())
            .select_from(AuditLogs)
            .where(AuditLogs.action == "assessment.attend", AuditLogs.entityId == application.id)
        ).scalar_one()
        == 1
    )


def test_move_candidate_removes_group_keeps_started_and_checks_capacity(db: Session) -> None:
    season = make_season(db)
    first_slot = _session(db, season, title="Первый", faculties=["ЮФ"], capacity=1)
    second_slot = _session(
        db, season, title="Второй", faculties=["ЮФ"], capacity=1, starts_at=utcnow() + timedelta(days=3)
    )
    group_id = save_group(db, season.id, {"sessionId": first_slot.id, "title": "Группа", "faculty": "ЮФ"})
    expert1 = _staff(db, ["applications.review"], firstName="Катя", lastName="Эксперт")
    expert2 = _staff(db, ["applications.review"], firstName="Илья", lastName="Эксперт")
    set_experts(db, group_id, [expert1.id, expert2.id], actor_id=None, season_id=season.id)
    _, application = _candidate(db, season, faculty="ЮФ", name="Переносимый")
    invite = _invite(db, application, first_slot, answer="GOING")
    place_member(db, season.id, application.id, group_id, None)
    started = db.execute(
        select(Reviews).where(Reviews.applicationId == application.id, Reviews.reviewerId == expert1.id)
    ).scalar_one()
    started.comment = "Начато"
    db.flush()
    blank = db.execute(
        select(Reviews).where(Reviews.applicationId == application.id, Reviews.reviewerId == expert2.id)
    ).scalar_one()

    result = move_candidate(db, season.id, application.id, {"kind": "reserve"}, notify_candidate=False)
    assert result.ok and (result.data or {})["fromGroup"] is True
    db.refresh(invite)
    assert str(getattr(invite.answer, "value", invite.answer)) == "RESERVE"
    assert invite.reserveQueued is True and invite.reserveOffered is False
    assert (
        db.execute(
            select(AssessmentMembers).where(AssessmentMembers.applicationId == application.id)
        ).scalar_one_or_none()
        is None
    )
    assert db.get(Reviews, started.id) is not None
    assert db.get(Reviews, blank.id) is None

    # Двое уже идут на второй сбор: перенос превышает лимит, но выполняется с предупреждением.
    for index in range(2):
        _, going = _candidate(db, season, faculty="ЮФ", name=f"Идущий {index}")
        _invite(db, going, second_slot, answer="GOING")
    moved = move_candidate(
        db, season.id, application.id, {"kind": "session", "sessionId": second_slot.id}, notify_candidate=True
    )
    assert moved.ok
    assert (moved.data or {})["over"] is True
    assert (moved.data or {})["fromGroup"] is False
    db.refresh(invite)
    assert str(getattr(invite.answer, "value", invite.answer)) == "GOING"
    assert invite.sessionId == second_slot.id and invite.reserveQueued is False
    notifications = (
        db.execute(select(Notifications).where(Notifications.userId == application.users.id)).scalars().all()
    )
    assert any(row.title == "Центр оценки: ваше время изменено" for row in notifications)

    cant = move_candidate(db, season.id, application.id, {"kind": "cant"}, notify_candidate=True)
    assert cant.ok
    db.refresh(invite)
    assert str(getattr(invite.answer, "value", invite.answer)) == "CANT"
    assert invite.sessionId == second_slot.id
    # У кандидата не было подгруппы нового дня — снимать нечего.
    assert (cant.data or {})["fromGroup"] is False

    # Новичок без приглашения не может уйти в резерв/отказ, но перенос на сбор создаёт приглашение.
    _, fresh = _candidate(db, season, faculty="ЮФ", name="Новичок")
    reserve_result = move_candidate(db, season.id, fresh.id, {"kind": "reserve"}, notify_candidate=False)
    assert reserve_result.ok is False
    assert reserve_result.message == "Кандидат ещё не приглашён — сначала перенесите его на какой-нибудь сбор."
    created = move_candidate(
        db, season.id, fresh.id, {"kind": "session", "sessionId": second_slot.id}, notify_candidate=False
    )
    assert created.ok
    fresh_invite = db.execute(select(AssessmentInvites).where(AssessmentInvites.applicationId == fresh.id)).scalar_one()
    assert fresh_invite.sessionId == second_slot.id


def test_message_session_only_attendees_of_this_season_and_session(db: Session) -> None:
    season = make_season(db)
    slot = _session(db, season, title="День", faculties=["ЮФ"])
    _, going = _candidate(db, season, faculty="ЮФ", name="Идёт")
    _, silent = _candidate(db, season, faculty="ЮФ", name="Молчит")
    _, cant = _candidate(db, season, faculty="ЮФ", name="Не сможет")
    _, queued = _candidate(db, season, faculty="ЮФ", name="Очередь")
    _invite(db, going, slot, answer="GOING")
    _invite(db, silent, slot, answer=None)
    _invite(db, cant, slot, answer="CANT")
    _invite(db, queued, slot, answer="RESERVE", reserve_queued=True)

    result = message_session(db, season.id, slot.id, "Вход со двора")
    assert result.ok and (result.data or {})["sent"] == 1
    notes = db.execute(select(Notifications)).scalars().all()
    assert [row.userId for row in notes] == [going.users.id]


def test_group_api_messages_audit_and_member_remove(db: Session) -> None:
    season = make_season(db)
    slot = _session(db, season, faculties=["ЮФ"])
    owner = _staff(db, [], owner=True, firstName="Владелец")
    expert = _staff(db, ["applications.review"], firstName="Катя", lastName="Эксперт")
    _, application = _candidate(db, season, faculty="ЮФ", name="Анна")
    _invite(db, application, slot)
    client = _client(db, owner)
    created = client.post(
        "/api/staff/assessment/group",
        json={"sessionId": slot.id, "title": "Группа API", "faculty": "ЮФ"},
    )
    assert created.json()["ok"] is True
    assert created.json()["message"] == "Подгруппа создана."
    group_id = created.json()["id"]
    updated = client.post(
        "/api/staff/assessment/group",
        json={"id": group_id, "sessionId": slot.id, "title": "Группа API 2", "faculty": "ЮФ"},
    )
    assert updated.json() == {"ok": True, "id": group_id, "message": "Сохранено."}
    member = client.post("/api/staff/assessment/member", json={"applicationId": application.id, "groupId": group_id})
    assert member.json() == {"ok": True, "message": "Кандидат в группе «Группа API 2»."}
    experts = client.post("/api/staff/assessment/experts", json={"groupId": group_id, "userIds": [expert.id]})
    assert experts.json()["ok"] is True
    user_notifications = db.execute(select(Notifications).where(Notifications.userId == expert.id)).scalars().all()
    assert any(row.title == "Вам назначена группа центра оценки" for row in user_notifications)
    removed = client.post("/api/staff/assessment/member", json={"applicationId": application.id, "groupId": None})
    assert removed.json() == {"ok": True, "message": "Кандидат убран из групп."}
    actions = set(
        db.execute(
            select(AuditLogs.action).where(
                AuditLogs.action.in_(
                    [
                        "assessment.group.create",
                        "assessment.group.update",
                        "assessment.experts",
                        "assessment.member",
                    ]
                )
            )
        ).scalars()
    )
    assert actions == {
        "assessment.group.create",
        "assessment.group.update",
        "assessment.experts",
        "assessment.member",
    }

    missing_group = client.post("/api/staff/assessment/member", json={"applicationId": application.id})
    assert missing_group.status_code == 200
    assert missing_group.json() == {"ok": False, "message": "Заполните обязательное поле."}

    # Приглашение не занимает место и не меняет ответ кандидата.
    _, candidate = _candidate(db, season, faculty="ЮФ", name="Приглашённый")
    occupied_before = used_assessment_places(db, slot)
    invited = invite_session(db, season.id, slot.id, [candidate.id])
    assert invited.ok
    assert used_assessment_places(db, slot) == occupied_before
    invite_row = db.execute(
        select(AssessmentInvites).where(AssessmentInvites.applicationId == candidate.id)
    ).scalar_one()
    assert invite_row.answer is None
    assert invite_row.sessionId == slot.id


def test_tasks_and_task_notes_contract(db: Session) -> None:
    season = make_season(db)
    slot = _session(db, season, faculties=["ЮФ"])
    group_id = save_group(db, season.id, {"sessionId": slot.id, "title": "Группа", "faculty": "ЮФ"})
    expert = _staff(db, ["applications.review"], firstName="Катя", lastName="Эксперт")
    set_experts(db, group_id, [expert.id], actor_id=None, season_id=season.id)
    _, application = _candidate(db, season, faculty="ЮФ")
    _invite(db, application, slot)
    place_member(db, season.id, application.id, group_id, None)

    task_id = save_task(db, season.id, {"title": "Рефлексия"})
    assert load_tasks(db, season.id)[0] == {"id": task_id, "title": "Рефлексия", "order": 1, "active": True}
    too_long = save_task_note(
        db,
        task_id=task_id,
        application_id=application.id,
        author_id=expert.id,
        text="а" * 2001,
        season_id=season.id,
    )
    assert too_long == {"ok": False, "message": "Не длиннее 2000 знаков — сократите текст."}
    assert save_task_note(
        db,
        task_id=task_id,
        application_id=application.id,
        author_id=expert.id,
        text="Взял роль спикера",
        season_id=season.id,
    ) == {"ok": True}
    try:
        delete_task(db, season.id, task_id)
    except GroupError as error:
        assert error.message == "К заданию уже есть комментарии экспертов (1) — его можно только выключить."
    else:
        raise AssertionError("Задание с комментариями удалять нельзя")
    save_task(db, season.id, {"id": task_id, "title": "Рефлексия", "active": False})
    assert load_tasks(db, season.id) == []
    assert load_tasks(db, season.id, all_items=True)[0]["active"] is False
    assert save_task_note(
        db,
        task_id=task_id,
        application_id=application.id,
        author_id=expert.id,
        text="   ",
        season_id=season.id,
    ) == {"ok": True}
    assert delete_task(db, season.id, task_id) == "Рефлексия"
