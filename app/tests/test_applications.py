from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.applications.assignment import (
    ReviewerLoad,
    assign_application,
    assign_follow_up,
    assign_unassigned,
    pick_reviewer,
    reassign_application,
)
from app.domain.applications.candidate import (
    editable_draft,
    load_candidate_application,
)
from app.domain.applications.form import format_value, normalize_answer, normalize_url, submit_problems
from app.domain.applications.submission import homework_text
from app.main import create_app
from app.models import (
    Answers,
    Applications,
    FormQuestions,
    FormSections,
    Reviews,
    Roles,
    Seasons,
    Stages,
    Submissions,
    UserRoles,
    Users,
    Userstatus,
)


def make_season(db: Session, state: str = "open") -> tuple[Seasons, Stages]:
    db.execute(update(Seasons).values(isCurrent=False))
    season = Seasons(id=new_cuid(), slug=f"t-{new_cuid()[-8:]}", title="Тест", year=2026, isCurrent=True)
    db.add(season)
    db.flush()
    now = utcnow()
    stage = Stages(
        id=new_cuid(),
        seasonId=season.id,
        kind="APPLICATION",
        title="Анкета",
        order=1,
        mode="AUTO",
        opensAt=now - timedelta(days=1) if state != "upcoming" else now + timedelta(days=1),
        closesAt=now + timedelta(days=1) if state != "closed" else now - timedelta(hours=1),
        createdAt=now,
        updatedAt=now,
    )
    db.add(stage)
    db.flush()
    return season, stage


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


def make_master(db: Session, name: str = "Мастер") -> Users:
    suffix = new_cuid()[-8:]
    role = Roles(
        id=new_cuid(),
        name=f"{name} {suffix}",
        slug=f"master-{suffix}",
        permissions=["applications.review"],
        isSystem=False,
        priority=10,
    )
    user = make_user(db, firstName=name, lastName=f"Пользователь {suffix}")
    db.add(role)
    db.flush()
    db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id))
    db.flush()
    return user


def add_question(
    db: Session,
    season_id: str,
    *,
    qtype: str = "SHORT_TEXT",
    section: str = "О себе",
    label: str = "Имя",
    required: bool = True,
    options: list[str] | None = None,
    fmt: str | None = None,
    order: int = 1,
    stage: str = "APPLICATION",
) -> FormQuestions:
    q = FormQuestions(
        id=new_cuid(),
        seasonId=season_id,
        stageKind=stage,
        order=order,
        section=section,
        type=qtype,
        label=label,
        required=required,
        options=options or [],
        format=fmt,
        maxLength=None,
        minLength=None,
        updatedAt=utcnow(),
    )
    db.add(q)
    db.flush()
    return q


def add_section(
    db: Session, season_id: str, title: str = "О себе", homework: bool = False, order: int = 1
) -> FormSections:
    s = FormSections(
        id=new_cuid(),
        seasonId=season_id,
        stageKind="APPLICATION",
        order=order,
        title=title,
        homework=homework,
        updatedAt=utcnow(),
    )
    db.add(s)
    db.flush()
    return s


def client_for(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def test_form_rules() -> None:
    assert format_value("DIGITS", "12 34").value == "1234"
    assert not format_value("DIGITS", "12a").ok
    assert format_value("PHONE", "8 999 123-45-67").value == "+7 (999) 123-45-67"
    assert format_value("VK", "vk.com/ivan").value == "https://vk.ru/ivan"
    assert format_value("TELEGRAM", "@ivan_petrov").value == "@ivan_petrov"
    assert normalize_url("vk.com/id1") == "https://vk.com/id1"
    assert normalize_url("javascript:alert(1)") is None

    question = {"id": "q1", "type": "MULTI_CHOICE", "options": ["a", "b", "c"], "maxLength": None, "format": None}
    assert normalize_answer(question, ["c", "a"]).value == ["a", "c"]
    assert not normalize_answer(question, ["z"]).ok
    single = {"id": "q2", "type": "SINGLE_CHOICE", "options": ["a"], "maxLength": None, "format": None}
    assert not normalize_answer(single, "b").ok
    text = {"id": "q3", "type": "SHORT_TEXT", "options": [], "maxLength": 5, "format": None}
    assert not normalize_answer(text, "123456").ok

    questions = [
        {
            "id": "q1",
            "type": "SHORT_TEXT",
            "label": "Имя",
            "required": True,
            "options": [],
            "format": None,
            "maxLength": None,
        }
    ]
    assert submit_problems(questions, {}, {"lastName": "С", "firstName": "А", "studentId": "1"})[0]["field"] == "q1"
    assert (
        submit_problems(questions, {}, {"lastName": "", "firstName": "А", "studentId": "1"})[0]["field"] == "lastName"
    )
    assert (
        "ссылка"
        in submit_problems(
            [
                {
                    "id": "u",
                    "type": "URL",
                    "label": "Ссылка",
                    "required": True,
                    "options": [],
                    "format": None,
                    "maxLength": None,
                }
            ],
            {"u": "просто текст"},
            {"lastName": "С", "firstName": "А", "studentId": "1"},
        )[0]["message"]
    )


def test_homework_text() -> None:
    questions = [
        {"id": "a", "section": "О себе", "label": "Имя"},
        {"id": "b", "section": "Домашка", "label": "Эссе"},
    ]
    assert homework_text(questions, {"Домашка"}, {"a": "Анна", "b": "https://disk/1"}) == "Эссе: https://disk/1"
    assert homework_text(questions, set(), {"b": "x"}) is None


def test_candidate_load_and_draft(db: Session) -> None:
    season, _ = make_season(db)
    add_section(db, season.id, "О себе")
    add_section(db, season.id, "Хобби")
    q1 = add_question(db, season.id, label="Курс", qtype="SINGLE_CHOICE", options=["1 курс", "2 курс"], order=1)
    q2 = add_question(db, season.id, label="Расскажите", section="Хобби", order=2)
    user = make_user(db, course="1", faculty="ЮФ", phone="+7 (999) 000-00-00")
    data = load_candidate_application(db, user.id)
    assert data is not None
    assert data["application"]["status"] == "DRAFT"
    assert data["application"]["answers"][q1.id] == "1 курс"
    assert data["sections"][0]["title"] == "О себе" and data["sections"][1]["title"] == "Хобби"
    assert data["editable"] is True

    # Вопрос из раздела без записи в form_sections не теряется.
    q3 = add_question(db, season.id, label="Без раздела", section="Потерянный", order=3)
    data2 = load_candidate_application(db, user.id)
    assert data2 is not None and data2["sections"][-1]["title"] == "Потерянный"
    assert {q1.id, q2.id, q3.id} <= set(data2["questions"][i]["id"] for i in range(3))


def test_editable_stage_states(db: Session) -> None:
    make_season(db, state="upcoming")
    user = make_user(db)
    assert editable_draft(db, user.id) == {"ok": False, "message": "Приём анкет ещё не открыт."}
    make_season(db, state="closed")
    assert editable_draft(db, user.id)["message"] == "Приём анкет закрыт — изменения не сохранятся."
    make_season(db, state="open")
    draft = editable_draft(db, user.id)
    assert draft["ok"] and draft["applicationId"]
    app_row = db.get(Applications, draft["applicationId"])
    assert app_row is not None and app_row.status.value == "DRAFT"


def test_assignments_pick_and_distribute(db: Session) -> None:
    season, _ = make_season(db)
    master1 = make_master(db, "Илья")
    master2 = make_master(db, "Пётр")
    assert pick_reviewer([]) is None
    assert pick_reviewer([ReviewerLoad("b", 2), ReviewerLoad("a", 2), ReviewerLoad("c", 3)]) == "a"

    user1 = make_user(db)
    user2 = make_user(db)
    app1 = Applications(id=new_cuid(), seasonId=season.id, userId=user1.id, status="SUBMITTED", updatedAt=utcnow())
    app2 = Applications(id=new_cuid(), seasonId=season.id, userId=user2.id, status="SUBMITTED", updatedAt=utcnow())
    db.add_all([app1, app2])
    db.flush()

    review = assign_application(db, app1.id, "APPLICATION", None)
    assert review is not None and review.reviewerId in {master1.id, master2.id}
    # Повторное назначение возвращает ту же запись.
    repeated = assign_application(db, app1.id, "APPLICATION", None)
    assert repeated is not None and repeated.id == review.id
    follow = assign_follow_up(db, app1.id, "HOMEWORK")
    assert follow is not None and follow.reviewerId == review.reviewerId

    created = assign_unassigned(db, season.id, "APPLICATION", None)
    assert len(created) == 1
    assert len(assign_unassigned(db, season.id, "APPLICATION", None)) == 0

    other = master2 if review.reviewerId == master1.id else master1
    transferred = reassign_application(db, app1.id, "APPLICATION", other.id)
    assert transferred.reviewerId == other.id
    assert reassign_application(db, app1.id, "APPLICATION", other.id).id == transferred.id


def test_candidate_api_full_flow(db: Session) -> None:
    season, _ = make_season(db)
    add_section(db, season.id, "О себе", order=1)
    add_section(db, season.id, "Домашка", homework=True, order=2)
    q_name = add_question(db, season.id, label="Ваше имя", section="О себе", order=1)
    q_phone = add_question(db, season.id, label="Телефон", section="О себе", fmt="PHONE", order=2)
    q_work = add_question(db, season.id, label="Работа", section="Домашка", qtype="URL", order=3)
    master = make_master(db)

    user = make_user(db, onboardedAt=utcnow(), lastName=None, firstName=None, studentId=None)
    token = start_session(db, user.id, Response(), secure=False)
    client = client_for(db)
    client.cookies.set(COOKIE, token)

    loaded = client.get("/api/cabinet/application")
    assert loaded.status_code == 200
    payload = loaded.json()["data"]
    assert [q["id"] for q in payload["questions"]] == [q_name.id, q_phone.id, q_work.id]
    assert payload["editable"] is True

    saved = client.post("/api/cabinet/application/answer", json={"questionId": q_phone.id, "value": "89991234567"})
    assert saved.json()["ok"] is True and "savedAt" in saved.json()
    answer = db.execute(select(Answers).where(Answers.questionId == q_phone.id)).scalar_one()
    assert answer.value == "+7 (999) 123-45-67"

    bad = client.post("/api/cabinet/application/answer", json={"questionId": "нет", "value": "x"})
    assert bad.json()["message"].startswith("Вопрос не найден")
    wrong_type = client.post("/api/cabinet/application/answer", json={"questionId": q_phone.id, "value": ["x"]})
    assert wrong_type.json() == {"ok": False, "message": "Ответ должен быть текстом."}

    empty = client.post("/api/cabinet/application/answer", json={"questionId": q_phone.id, "value": "  "})
    assert empty.json()["ok"] is True
    assert db.execute(select(Answers).where(Answers.questionId == q_phone.id)).first() is None

    assert client.post(
        "/api/cabinet/application/profile", json={"lastName": "Смирнова", "firstName": "Анна", "studentId": "1901234"}
    ).json()["ok"]
    missing = client.post("/api/cabinet/application/submit", json={}).json()
    assert missing["ok"] is False and missing["problems"]
    assert "Осталось заполнить" in missing["message"]

    client.post("/api/cabinet/application/answer", json={"questionId": q_name.id, "value": "Анна"})
    client.post("/api/cabinet/application/answer", json={"questionId": q_phone.id, "value": "+7 999 123-45-67"})
    client.post("/api/cabinet/application/answer", json={"questionId": q_work.id, "value": "https://disk.example/work"})
    result = client.post("/api/cabinet/application/submit", json={})
    assert result.json() == {"ok": True, "message": "Анкета отправлена!"}

    application = db.execute(select(Applications).where(Applications.userId == user.id)).scalar_one()
    assert application.status.value == "SUBMITTED" and application.submittedAt is not None
    submission = db.execute(select(Submissions).where(Submissions.applicationId == application.id)).scalar_one()
    assert submission.text == "Работа: https://disk.example/work"
    reviews = db.execute(select(Reviews).where(Reviews.applicationId == application.id)).scalars().all()
    assert {review.stageKind for review in reviews} == {"APPLICATION", "HOMEWORK"}
    assert {review.reviewerId for review in reviews} == {master.id}

    # После отправки ответы не меняются.
    locked = client.post("/api/cabinet/application/answer", json={"questionId": q_name.id, "value": "Другое"})
    assert locked.json()["message"] == "Анкета уже отправлена — менять её нельзя."
    again = client.post("/api/cabinet/application/submit", json={})
    assert again.json()["ok"] is False
    assert len(db.execute(select(Submissions).where(Submissions.applicationId == application.id)).scalars().all()) == 1


def test_assign_all_and_reassign_api(db: Session) -> None:
    season, _ = make_season(db)
    master = make_master(db)
    app_user = make_user(db)
    application = Applications(
        id=new_cuid(),
        seasonId=season.id,
        userId=app_user.id,
        status="SUBMITTED",
        lastName="Смирнова",
        firstName="Анна",
        updatedAt=utcnow(),
    )
    db.add(application)
    db.flush()

    admin = make_user(db, isOwner=True)
    token = start_session(db, admin.id, Response(), secure=False)
    client = client_for(db)
    client.cookies.set(COOKIE, token)

    reviewers = client.get("/api/staff/reviewers")
    assert reviewers.status_code == 200 and any(row["id"] == master.id for row in reviewers.json()["reviewers"])

    assigned = client.post("/api/staff/applications/assign-all", json={})
    assert assigned.json()["ok"] is True
    assert "Распределено анкет: 1." in assigned.json()["message"]
    assert client.post("/api/staff/applications/assign-all", json={}).json()["ok"] is False

    other = make_master(db, "Второй")
    changed = client.post(
        "/api/staff/applications/reassign",
        json={
            "applicationId": application.id,
            "reviewerId": other.id,
            "notify": False,
        },
    )
    assert changed.json()["ok"] is True
    review = db.execute(select(Reviews).where(Reviews.applicationId == application.id)).scalar_one()
    assert review.reviewerId == other.id

    not_master = make_user(db)
    wrong = client.post(
        "/api/staff/applications/reassign",
        json={
            "applicationId": application.id,
            "reviewerId": not_master.id,
        },
    )
    assert wrong.json()["message"].startswith("Этот человек не мастер")
