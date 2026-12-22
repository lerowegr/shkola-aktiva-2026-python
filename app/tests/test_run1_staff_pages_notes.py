"""Регрессия зоны staff: страницы анкеты/ЦО/кабинета, права, заметки и аудит."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import msk_day_key, utcnow
from app.db.session import get_db
from app.main import create_app
from app.models import (
    Applications,
    AssessmentGroupNotes,
    AssessmentGroups,
    AssessmentInvites,
    AssessmentMembers,
    AssessmentSessions,
    AssessmentTaskNotes,
    AssessmentTasks,
    AuditLogs,
    Criteria,
    Reviews,
    ReviewScores,
    Seasons,
    Submissions,
    UserRoles,
    Users,
)
from app.tests.helpers import (
    make_candidate,
    make_criterion,
    make_role,
    make_season,
    make_user,
)


def _client(db: Session, user: Users) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    token = start_session(
        db, user.id, __import__("starlette.responses", fromlist=["Response"]).Response(), secure=False
    )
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
    season: Any,
    *,
    title: str,
    starts_at: Any,
    reserve: bool = False,
    building: str | None = None,
    room: str | None = None,
    note: str | None = None,
    faculties: list[str] | None = None,
    capacity: int = 50,
) -> AssessmentSessions:
    row = AssessmentSessions(
        id=new_cuid(),
        seasonId=season.id,
        title=title,
        startsAt=starts_at,
        reserve=reserve,
        building=building,
        room=room,
        note=note,
        faculties=faculties if faculties is not None else [],
        capacity=capacity,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(row)
    db.flush()
    return row


def _group(
    db: Session,
    season: Any,
    session_row: AssessmentSessions,
    *,
    title: str,
    faculty: str | None = None,
    experts: list[Users] | None = None,
    members: list[Applications] | None = None,
    building: str | None = None,
    room: str | None = None,
    starts_at: Any = None,
    note: str | None = None,
) -> AssessmentGroups:
    group = AssessmentGroups(
        id=new_cuid(),
        seasonId=season.id,
        sessionId=session_row.id,
        title=title,
        faculty=faculty,
        building=building,
        room=room,
        startsAt=starts_at,
        note=note,
        createdAt=utcnow(),
        updatedAt=utcnow(),
    )
    db.add(group)
    db.flush()
    from app.models import t_assessment_experts

    for expert in experts or []:
        db.execute(t_assessment_experts.insert().values(groupId=group.id, userId=expert.id))
    for application in members or []:
        db.add(AssessmentMembers(id=new_cuid(), groupId=group.id, applicationId=application.id, addedAt=utcnow()))
    db.flush()
    return group


def _review(
    db: Session,
    application: Applications,
    reviewer: Users,
    stage: str,
    criteria_scores: list[tuple[Criteria, int]] | None = None,
    *,
    released: bool = False,
) -> Reviews:
    review = Reviews(
        id=new_cuid(),
        applicationId=application.id,
        stageKind=stage,
        reviewerId=reviewer.id,
        assignedAt=utcnow(),
        updatedAt=utcnow(),
        releasedAt=utcnow() if released else None,
    )
    db.add(review)
    db.flush()
    for criterion, score in criteria_scores or []:
        db.add(
            ReviewScores(
                id=new_cuid(),
                reviewId=review.id,
                criterionId=criterion.id,
                score=score,
            )
        )
    db.flush()
    return review


def _invite(
    db: Session,
    application: Applications,
    session_row: AssessmentSessions,
    *,
    answer: str | None = None,
    reserve_queued: bool = False,
    attended: bool = False,
    faculty: str | None = "ЮФ",
) -> AssessmentInvites:
    row = AssessmentInvites(
        id=new_cuid(),
        applicationId=application.id,
        sessionId=session_row.id,
        invitedAt=utcnow(),
        invitedDay=msk_day_key(session_row.startsAt),
        invitedFaculty=faculty,
        answer=answer,
        reserveQueued=reserve_queued,
        reserveOffered=False,
        attended=attended,
    )
    db.add(row)
    db.flush()
    return row


def test_application_page_neighbours_homework_and_workload(db: Session) -> None:
    season = make_season(db)
    master = _staff(
        db,
        ["applications.review", "applications.view_all", "applications.assign"],
        firstName="Мастер",
        lastName="Анна",
    )
    other_master = _staff(db, ["applications.review"], firstName="Пётр", lastName="Мастер")
    older_season = Seasons(
        id=new_cuid(), slug=f"old-{new_cuid()[-8:]}", title="Прошлый", year=2025, isCurrent=False, updatedAt=utcnow()
    )
    db.add(older_season)
    db.flush()

    first_user, first = make_candidate(db, season, last_name="Альфа", submitted_at=utcnow() - timedelta(minutes=3))
    second_user, second = make_candidate(db, season, last_name="Бета", submitted_at=utcnow() - timedelta(minutes=2))
    third_user, third = make_candidate(db, season, last_name="Гамма", submitted_at=utcnow() - timedelta(minutes=1))
    older_user, older_app = make_candidate(db, older_season, last_name="Старая", submitted_at=utcnow())
    _review(db, first, master, "APPLICATION")
    _review(db, second, other_master, "APPLICATION")
    _review(db, third, master, "APPLICATION")
    _review(db, third, other_master, "APPLICATION")
    _review(db, older_app, other_master, "APPLICATION")
    third_criterion = make_criterion(db, season, "APPLICATION", title="Критерий", max_score=4, order=1)
    homework_review = _review(db, second, other_master, "HOMEWORK")
    # Нагрузка коллег: только APPLICATION текущего сезона (2 у other_master).
    assert homework_review.id
    assert third_criterion.id
    assert first_user.id and third_user.id

    client = _client(db, master)
    # "Мои" — Альфа, Гамма; вторая страница-ссылка ведёт на Гамму.
    mine_first = client.get(f"/staff/applications/{first.id}?from=mine")
    assert mine_first.status_code == 200
    assert f"/staff/applications/{third.id}?from=mine" in mine_first.text
    mine_third = client.get(f"/staff/applications/{third.id}?from=mine")
    assert f"/staff/applications/{first.id}?from=mine" in mine_third.text

    # "Все" — Альфа, Бета, Гамма; у средней соседи с двух сторон.
    all_second = client.get(f"/staff/applications/{second.id}?from=all")
    assert all_second.status_code == 200
    assert f"/staff/applications/{first.id}?from=all" in all_second.text
    assert f"/staff/applications/{third.id}?from=all" in all_second.text

    # Нагрузка реальная, а не «N из 5».
    assert "Мастер Пётр — 2" in all_second.text or "Пётр Мастер — 2" in all_second.text
    assert "из 5" not in all_second.text
    api_colleagues = client.get("/api/staff/colleagues")
    assert api_colleagues.status_code == 200
    loads = {row["name"]: row["load"] for row in api_colleagues.json()["colleagues"]}
    assert loads[f"{other_master.firstName} {other_master.lastName}"] == 2

    # ДЗ без сдачи — 404 с исходным текстом, даже если анкета чужая/не назначена.
    no_hw = client.get(f"/staff/applications/{first.id}?stage=HOMEWORK")
    assert no_hw.status_code == 404
    assert "Домашнее задание ещё не сдано." in no_hw.text
    db.add(
        Submissions(
            id=new_cuid(),
            applicationId=first.id,
            stageKind="HOMEWORK",
            via="SITE",
            submittedAt=utcnow(),
            text="Работа",
        )
    )
    db.flush()
    has_hw = client.get(f"/staff/applications/{first.id}?stage=HOMEWORK")
    assert has_hw.status_code == 200


def test_me_page_done_by_full_criteria(db: Session) -> None:
    season = make_season(db)
    master = _staff(db, ["applications.review"], firstName="Анна", lastName="Мастер")
    criteria = [
        make_criterion(db, season, "APPLICATION", title="Первый", max_score=4, order=1),
        make_criterion(db, season, "APPLICATION", title="Второй", max_score=2, order=2),
    ]
    _, app1 = make_candidate(db, season, last_name="Один")
    _, app2 = make_candidate(db, season, last_name="Два")
    _review(db, app1, master, "APPLICATION", [(criteria[0], 3)])
    _review(db, app2, master, "APPLICATION", [(criteria[0], 4), (criteria[1], 2)])

    client = _client(db, master)
    api_me = client.get("/api/staff/me")
    assert api_me.status_code == 200
    work = {row["stage"]: row for row in api_me.json()["work"]}
    assert work["APPLICATION"] == {"stage": "APPLICATION", "assigned": 2, "done": 1}

    page = client.get("/staff/me")
    assert page.status_code == 200
    import re

    match = re.search(r"1\s*<span[^>]*>из\s+2\s+оценено", page.text)
    assert match is not None


def test_assessment_overview_permissions_group_access_and_session_place(db: Session) -> None:
    season = make_season(db)
    expert = _staff(db, ["applications.review"], firstName="Эксперт", lastName="Свой")
    other_expert = _staff(db, ["applications.review"], firstName="Эксперт", lastName="Чужой")
    manager = _staff(db, ["applications.assign"], firstName="Менеджер", lastName="ЦО")
    starts_one = utcnow() + timedelta(days=2)
    starts_two = utcnow() + timedelta(days=3)
    session_one = _session(
        db, season, title="Первый сбор", starts_at=starts_one, building="Корпус 9", room="909", note="Из сессии"
    )
    session_two = _session(db, season, title="Второй сбор", starts_at=starts_two)
    group_one = _group(
        db,
        season,
        session_one,
        title="Своя подгруппа",
        faculty="ЮФ",
        experts=[expert],
        building="Корпус 1",
        room="101",
        note="Из группы",
    )
    group_two = _group(
        db,
        season,
        session_two,
        title="Чужая подгруппа",
        faculty="ЮФ",
        experts=[other_expert],
        building="Корпус 2",
        room="202",
    )

    expert_client = _client(db, expert)
    page = expert_client.get("/staff/assessment")
    assert page.status_code == 200
    assert "Первый сбор" in page.text and "Своя подгруппа" in page.text
    assert "Второй сбор" not in page.text and "Чужая подгруппа" not in page.text
    api = expert_client.get("/api/staff/assessment")
    assert api.status_code == 200
    payload = api.json()
    assert payload["manage"] is False and payload["viewAll"] is False
    assert [row["id"] for row in payload["sessions"]] == [session_one.id]
    assert [row["id"] for row in payload["sessions"][0]["groups"]] == [group_one.id]

    # Чужой с applications.review не пускается в подгруппу; 403 раньше 404.
    assert expert_client.get(f"/staff/assessment/{group_two.id}").status_code == 403
    assert "Эта подгруппа не ваша" in expert_client.get(f"/staff/assessment/{group_two.id}").text
    assert expert_client.get("/staff/assessment/nonexistent").status_code == 403
    assert expert_client.get(f"/api/staff/assessment/{group_two.id}").status_code == 403

    # Свой эксперт видит экран; место берётся из сессии, а не из группы.
    own_page = expert_client.get(f"/staff/assessment/{group_one.id}")
    assert own_page.status_code == 200
    own_api = expert_client.get(f"/api/staff/assessment/{group_one.id}").json()
    sheet = own_api["sheet"]
    assert own_api["isExpert"] is True
    assert sheet["building"] == "Корпус 9" and sheet["room"] == "909"
    assert sheet["note"] == "Из сессии" and sheet["startsAt"] is not None
    assert "Корпус 9" in own_page.text

    manager_client = _client(db, manager)
    assert manager_client.get(f"/staff/assessment/{group_one.id}").status_code == 200
    assert manager_client.get("/staff/assessment/nonexistent").status_code == 404
    assert "Подгруппа не найдена." in manager_client.get("/staff/assessment/nonexistent").text
    # Если у сессии поле пустое — падаем на поле группы (?? как в исходнике).
    sheet_two = manager_client.get(f"/api/staff/assessment/{group_two.id}").json()["sheet"]
    assert sheet_two["building"] == "Корпус 2" and sheet_two["room"] == "202"


def test_session_page_reserve_moved_day_filter_and_done(db: Session) -> None:
    season = make_season(db)
    manager = _staff(db, ["applications.assign"], firstName="Мен", lastName="ЦО")
    viewer = _staff(db, ["applications.view_all"], firstName="Смотр", lastName="ЦО")
    expert = _staff(db, ["applications.review"], firstName="Эксперт", lastName="Группы")
    criterion_one = make_criterion(db, season, "ASSESSMENT", title="Критерий 1", max_score=4, order=1)
    criterion_two = make_criterion(db, season, "ASSESSMENT", title="Критерий 2", max_score=4, order=2)

    session_one = _session(
        db,
        season,
        title="Обычный сбор",
        starts_at=utcnow() + timedelta(days=1),
        building="К1",
        room="101",
        faculties=["ЮФ"],
    )
    reserve = _session(
        db, season, title="Резерв", starts_at=utcnow() + timedelta(days=2), reserve=True, building="К2", room="202"
    )
    group_one = _group(db, season, session_one, title="Группа обычного дня", faculty="ЮФ", experts=[expert])
    reserve_group = _group(db, season, reserve, title="Группа резерва", experts=[expert])

    _, moved_to_group = make_candidate(db, season, first_name="Аня", last_name="Волкова", faculty="ЮФ")
    _, moved_unassigned = make_candidate(db, season, first_name="Боря", last_name="Р", faculty="ЮФ")
    _, cant_not_group = make_candidate(db, season, first_name="Вера", last_name="Н", faculty="ЮФ")
    _, cant_in_group = make_candidate(db, season, first_name="Гриша", last_name="Г", faculty="ЮФ")
    _, reserve_going = make_candidate(db, season, first_name="Дина", last_name="И", faculty="ЮФ")
    _, no_faculty = make_candidate(db, season, first_name="Егор", last_name="Б", faculty=None)
    db.add(
        AssessmentMembers(id=new_cuid(), groupId=reserve_group.id, applicationId=moved_to_group.id, addedAt=utcnow())
    )
    db.add(AssessmentMembers(id=new_cuid(), groupId=group_one.id, applicationId=cant_in_group.id, addedAt=utcnow()))
    db.flush()

    _invite(db, moved_to_group, session_one, answer="RESERVE", reserve_queued=False)
    _invite(db, moved_unassigned, session_one, answer="RESERVE", reserve_queued=False)
    _invite(db, cant_not_group, session_one, answer="CANT")
    _invite(db, cant_in_group, session_one, answer="CANT")
    _invite(db, reserve_going, reserve, answer="GOING")
    db.add(
        Submissions(
            id=new_cuid(),
            applicationId=moved_to_group.id,
            stageKind="HOMEWORK",
            via="SITE",
            submittedAt=utcnow(),
            text="Работа: https://docs.google.com/file/d/1",
        )
    )
    db.add(
        Submissions(
            id=new_cuid(),
            applicationId=moved_to_group.id,
            stageKind="HOMEWORK",
            via="SITE",
            submittedAt=utcnow() - timedelta(hours=1),
            replacedAt=utcnow(),
            text="Старая: https://old.example",
        )
    )
    db.flush()
    review = _review(db, moved_to_group, expert, "ASSESSMENT", [(criterion_one, 4)])

    manager_client = _client(db, manager)
    api = manager_client.get(f"/api/staff/assessment/session/{reserve.id}")
    assert api.status_code == 200
    payload = api.json()
    page = payload["page"]
    session_data = page["session"]
    assert session_data["counts"]["invited"] == 1
    assert session_data["counts"]["going"] == 3
    assert session_data["occupied"] == 3
    assert [row["applicationId"] for row in page["answers"]["going"]] == [reserve_going.id]
    reserve_group_row = next(row for row in page["groups"] if row["id"] == reserve_group.id)
    assert [row["applicationId"] for row in reserve_group_row["people"]] == [moved_to_group.id]
    assert reserve_group_row["people"][0]["homeworkLinks"] == [
        {"label": "Работа", "url": "https://docs.google.com/file/d/1"}
    ]
    assert reserve_group_row["done"] == 0
    unassigned_ids = {row["applicationId"] for row in page["unassigned"]}
    assert moved_unassigned.id in unassigned_ids and reserve_going.id in unassigned_ids
    assert cant_not_group.id not in unassigned_ids and cant_in_group.id not in unassigned_ids
    assert [row["applicationId"] for row in page["noFaculty"]] == [no_faculty.id]
    assert payload["manage"] is True and payload["experts"] and payload["targets"]

    # Полная заполненность критериев переводит группу в done.
    db.add(ReviewScores(id=new_cuid(), reviewId=review.id, criterionId=criterion_two.id, score=4))
    db.flush()
    updated = manager_client.get(f"/api/staff/assessment/session/{reserve.id}").json()["page"]
    assert next(row for row in updated["groups"] if row["id"] == reserve_group.id)["done"] == 1

    # Обычный сбор: «не смогу», но уже в подгруппе — в дне и в группе; остальные нет.
    ordinary = manager_client.get(f"/api/staff/assessment/session/{session_one.id}").json()["page"]
    ordinary_group = next(row for row in ordinary["groups"] if row["id"] == group_one.id)
    assert [row["applicationId"] for row in ordinary_group["people"]] == [cant_in_group.id]
    assert {row["applicationId"] for row in ordinary["answers"]["cant"]} == {cant_not_group.id, cant_in_group.id}
    assert not ordinary["unassigned"]

    # HTML-страница сбора использует те же данные.
    html = manager_client.get(f"/staff/assessment/session/{reserve.id}")
    assert html.status_code == 200
    assert "Резерв" in html.text and "Группа резерва" in html.text and "Волкова Аня" in html.text

    # Просмотр всех без распределения: страница доступна, но без управляющих данных.
    viewer_client = _client(db, viewer)
    viewer_page = viewer_client.get(f"/staff/assessment/session/{reserve.id}")
    assert viewer_page.status_code == 200
    viewer_api = viewer_client.get(f"/api/staff/assessment/session/{reserve.id}").json()
    assert viewer_api["manage"] is False and viewer_api["experts"] == [] and viewer_api["targets"] == []
    assert viewer_api["page"]["noFaculty"] == []

    # Эксперт без распределения/просмотра всех не открывает страницу сбора.
    expert_client = _client(db, expert)
    forbidden_page = expert_client.get(f"/staff/assessment/session/{reserve.id}")
    assert forbidden_page.status_code == 403
    assert "Страница сбора — для распределяющих. Ваши подгруппы — в «Центре оценки»." in forbidden_page.text
    forbidden_api = expert_client.get(f"/api/staff/assessment/session/{reserve.id}")
    assert forbidden_api.status_code == 403
    assert (
        forbidden_api.json()["statusMessage"]
        == "Страница сбора — для распределяющих. Ваши подгруппы — в «Центре оценки»."
    )


def test_assessment_notes_membership_delete_audit_and_access(db: Session) -> None:
    season = make_season(db)
    master = _staff(db, ["applications.review"], firstName="Мастер", lastName="Свой")
    outsider = _staff(db, ["applications.review"], firstName="Чужой", lastName="Эксперт")
    assign_only = _staff(db, ["applications.assign"], firstName="Распред", lastName="Анкет")
    view_all = _staff(db, ["applications.view_all"], firstName="Смотр", lastName="Всех")
    _, application = make_candidate(db, season, first_name="Кандидат", last_name="Тестов")
    session_row = _session(db, season, title="Сбор", starts_at=utcnow() + timedelta(days=1), faculties=["ЮФ"])
    group = _group(db, season, session_row, title="Группа", faculty="ЮФ", experts=[master], members=[application])
    task = AssessmentTasks(id=new_cuid(), seasonId=season.id, title="Рефлексия", order=1, active=True)
    db.add(task)
    db.flush()
    other_season = Seasons(
        id=new_cuid(), slug=f"other-{new_cuid()[-8:]}", title="Другой", year=2025, isCurrent=False, updatedAt=utcnow()
    )
    db.add(other_season)
    db.flush()
    other_task = AssessmentTasks(id=new_cuid(), seasonId=other_season.id, title="Чужая", order=1, active=True)
    db.add(other_task)
    db.flush()

    master_client = _client(db, master)
    outsider_client = _client(db, outsider)
    assign_client = _client(db, assign_only)
    view_client = _client(db, view_all)

    saved = master_client.post(
        "/api/staff/assessment/task-note",
        json={"applicationId": application.id, "taskId": task.id, "text": "Взял роль спикера"},
    )
    assert saved.json() == {"ok": True}
    notes = master_client.get("/api/staff/assessment/notes", params={"groupId": group.id})
    assert notes.status_code == 200
    data = notes.json()
    assert data["columns"][0] == {"id": master.id, "name": "Мастер Свой", "isMine": True, "expert": True}
    assert data["tasks"] == [{"id": task.id, "title": "Рефлексия"}]
    assert data["taskNotes"] == [
        {
            "taskId": task.id,
            "applicationId": application.id,
            "authorId": master.id,
            "text": "Взял роль спикера",
        }
    ]

    denied = outsider_client.get("/api/staff/assessment/notes", params={"groupId": group.id})
    assert denied.status_code == 403 and denied.json()["statusMessage"] == "Эта подгруппа не ваша."
    allowed_view = view_client.get("/api/staff/assessment/notes", params={"groupId": group.id})
    assert allowed_view.status_code == 200
    assert allowed_view.json()["columns"][0]["isMine"] is False
    assert assign_client.get("/api/staff/assessment/notes", params={"groupId": group.id}).status_code == 200
    missing = assign_client.get("/api/staff/assessment/notes", params={"groupId": "nope"})
    assert missing.status_code == 404 and missing.json()["statusMessage"] == "Подгруппа не найдена."

    foreign_note = outsider_client.post(
        "/api/staff/assessment/task-note",
        json={"applicationId": application.id, "taskId": task.id, "text": "Чужое"},
    )
    assert foreign_note.json() == {
        "ok": False,
        "message": "Кандидат не в вашей подгруппе — комментировать его могут её эксперты.",
    }
    assert (
        assign_client.post(
            "/api/staff/assessment/task-note",
            json={"applicationId": application.id, "taskId": task.id, "text": "Нет права"},
        ).status_code
        == 403
    )
    assert (
        view_client.post(
            "/api/staff/assessment/task-note",
            json={"applicationId": application.id, "taskId": task.id, "text": "Нет права"},
        ).status_code
        == 403
    )

    too_long = master_client.post(
        "/api/staff/assessment/task-note",
        json={"applicationId": application.id, "taskId": task.id, "text": "а" * 2001},
    )
    assert too_long.json() == {"ok": False, "message": "Не длиннее 2000 знаков — сократите текст."}
    wrong_task = master_client.post(
        "/api/staff/assessment/task-note",
        json={"applicationId": application.id, "taskId": other_task.id, "text": "Не туда"},
    )
    assert wrong_task.json() == {"ok": False, "message": "Задание не найдено — обновите страницу."}

    # Пустой текст удаляет заметку.
    cleared = master_client.post(
        "/api/staff/assessment/task-note",
        json={"applicationId": application.id, "taskId": task.id, "text": "   "},
    )
    assert cleared.json() == {"ok": True}
    assert db.execute(select(func.count()).select_from(AssessmentTaskNotes)).scalar_one() == 0

    # Фоновая заметка: только эксперт; пустая стирает; аудит throttled 5 минут.
    foreign_group_note = outsider_client.post(
        "/api/staff/assessment/group-note", json={"groupId": group.id, "text": "Чужое"}
    )
    assert foreign_group_note.json() == {
        "ok": False,
        "message": "Это не ваша подгруппа — фон пишут её эксперты.",
    }
    assert master_client.post(
        "/api/staff/assessment/group-note", json={"groupId": group.id, "text": "Атмосфера рабочая"}
    ).json() == {"ok": True}
    assert db.execute(select(func.count()).select_from(AssessmentGroupNotes)).scalar_one() == 1
    assert master_client.post(
        "/api/staff/assessment/group-note", json={"groupId": group.id, "text": "Ещё раз"}
    ).json() == {"ok": True}
    group_audits = db.execute(
        select(func.count())
        .select_from(AuditLogs)
        .where(AuditLogs.action == "assessment.group_note", AuditLogs.actorId == master.id)
    ).scalar_one()
    assert group_audits == 1
    db.execute(
        update(AuditLogs)
        .where(AuditLogs.action == "assessment.group_note", AuditLogs.actorId == master.id)
        .values(createdAt=utcnow() - timedelta(minutes=10))
    )
    db.flush()
    assert master_client.post(
        "/api/staff/assessment/group-note", json={"groupId": group.id, "text": "После паузы"}
    ).json() == {"ok": True}
    assert (
        db.execute(
            select(func.count())
            .select_from(AuditLogs)
            .where(AuditLogs.action == "assessment.group_note", AuditLogs.actorId == master.id)
        ).scalar_one()
        == 2
    )
    assert master_client.post("/api/staff/assessment/group-note", json={"groupId": group.id, "text": ""}).json() == {
        "ok": True
    }
    assert db.execute(select(func.count()).select_from(AssessmentGroupNotes)).scalar_one() == 0
    assert (
        outsider_client.post(
            "/api/staff/assessment/group-note", json={"groupId": group.id, "text": "Чужое"}
        ).status_code
        == 200
    )
    # Нота задания тоже пишет throttled-аудит (одна запись на серию).
    assert master_client.post(
        "/api/staff/assessment/task-note",
        json={"applicationId": application.id, "taskId": task.id, "text": "Первая"},
    ).json() == {"ok": True}
    assert master_client.post(
        "/api/staff/assessment/task-note",
        json={"applicationId": application.id, "taskId": task.id, "text": "Вторая"},
    ).json() == {"ok": True}
    task_audits = db.execute(
        select(func.count())
        .select_from(AuditLogs)
        .where(
            AuditLogs.action == "assessment.task_note",
            AuditLogs.actorId == master.id,
            AuditLogs.entityId == application.id,
        )
    ).scalar_one()
    assert task_audits == 1
    assert db.execute(select(func.count()).select_from(AssessmentTaskNotes)).scalar_one() == 1

    # Прямая проверка load_notes: чужая/без прав — не отдаём, эксперт — видит свою колонку.
    from app.domain.assessment.groups import load_notes, note_access
    from app.domain.users.actor import load_user

    master_actor = load_user(db, master.id)
    outsider_actor = load_user(db, outsider.id)
    assert master_actor is not None and outsider_actor is not None
    assert note_access(db, master_actor, group.id) == {"read": True, "write": True}
    assert note_access(db, outsider_actor, group.id) == {"read": False, "write": False}
    from app.domain.assessment.groups import GroupError

    try:
        load_notes(db, season.id, group.id, outsider.id)
    except GroupError as error:
        assert error.message == "Эта подгруппа не ваша."
    else:
        raise AssertionError("load_notes должен отказать чужому")
    direct = load_notes(db, season.id, group.id, master.id)
    assert any(column["isMine"] for column in direct["columns"])
    assert direct["taskNotes"] and direct["taskNotes"][0]["text"] == "Вторая"
