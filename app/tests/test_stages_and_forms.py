from datetime import datetime, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.domain.admin.forms import (
    CriterionInput,
    MarkerInput,
    QuestionInput,
    SectionInput,
    delete_criterion,
    delete_marker,
    delete_question,
    delete_section,
    load_editor,
    move,
    renumber_questions,
    save_criterion,
    save_marker,
    save_question,
    save_section,
)
from app.domain.stages import stage_state
from app.main import create_app
from app.models import (
    Answers,
    Applications,
    Criteria,
    FormQuestions,
    FormSections,
    Markers,
    ReviewMarkers,
    Reviews,
    ReviewScores,
    Roles,
    Seasons,
    Stages,
    UserRoles,
    Users,
    Userstatus,
)


def timing(mode: str, opens: datetime | None = None, closes: datetime | None = None) -> SimpleNamespace:
    return SimpleNamespace(mode=mode, opensAt=opens, closesAt=closes)


def test_stage_state() -> None:
    now = datetime(2026, 10, 1, 12, 0)
    assert stage_state(timing("OPEN"), now) == "open"
    assert stage_state(timing("CLOSED"), now) == "closed"
    assert stage_state(timing("AUTO", now + timedelta(hours=1)), now) == "upcoming"
    assert stage_state(timing("AUTO", now - timedelta(hours=1)), now) == "open"
    assert stage_state(timing("AUTO", now - timedelta(hours=2), now - timedelta(hours=1)), now) == "closed"
    assert stage_state(timing("AUTO", None, now - timedelta(hours=1)), now) == "upcoming"


def make_season(db: Session) -> Seasons:
    db.execute(update(Seasons).values(isCurrent=False))
    season = Seasons(id=new_cuid(), slug=f"t-{new_cuid()[:8]}", title="Тест", year=2026, isCurrent=True)
    db.add(season)
    db.flush()
    return season


def make_staff(db: Session, permission: str) -> Users:
    suffix = new_cuid()[:8]
    role = Roles(
        id=new_cuid(),
        name=f"Роль {suffix}",
        slug=f"role-{suffix}",
        permissions=[permission],
        isSystem=False,
        priority=10,
    )
    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName="Ольга",
        status=Userstatus.ACTIVE,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    db.add_all([role, user])
    db.flush()
    db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id))
    db.flush()
    return user


def client_for(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def test_section_and_question_flow(db: Session) -> None:
    season = make_season(db)
    assert save_section(db, season.id, SectionInput("О себе", "Описание")).ok
    section = db.execute(FormSections.__table__.select().where(FormSections.seasonId == season.id)).first()
    assert section is not None

    assert save_question(
        db,
        season.id,
        QuestionInput(
            section="О себе",
            type="SHORT_TEXT",
            label="Телефон",
            help=None,
            required=True,
            options=[],
            maxLength=20,
            format="PHONE",
        ),
    ).ok
    question = db.execute(FormQuestions.__table__.select().where(FormQuestions.seasonId == season.id)).first()
    assert question is not None

    # Формат только у строки.
    assert not save_question(
        db,
        season.id,
        QuestionInput(
            section="О себе",
            type="LONG_TEXT",
            label="Текст",
            help=None,
            required=True,
            options=[],
            maxLength=None,
            format="PHONE",
        ),
    ).ok

    # Ответили — тип и используемый вариант менять нельзя.
    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName="Анна",
        status=Userstatus.ACTIVE,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    application = Applications(id=new_cuid(), seasonId=season.id, userId=user.id, status="DRAFT", updatedAt=utcnow())
    db.add_all([user, application])
    db.flush()
    db.add(Answers(id=new_cuid(), applicationId=application.id, questionId=question.id, value="+7 (999) 000-00-00"))
    db.flush()

    assert not save_question(
        db,
        season.id,
        QuestionInput(
            id=question.id,
            section="О себе",
            type="LONG_TEXT",
            label="Телефон",
            help=None,
            required=True,
            options=[],
            maxLength=None,
        ),
    ).ok
    assert not delete_question(db, season.id, question.id).ok

    # Вопрос с ответом нельзя удалить, но переименовать можно.
    assert save_question(
        db,
        season.id,
        QuestionInput(
            id=question.id,
            section="О себе",
            type="SHORT_TEXT",
            label="Новый телефон",
            help=None,
            required=False,
            options=[],
            maxLength=30,
            format="PHONE",
        ),
    ).ok


def test_section_guard_and_rename(db: Session) -> None:
    season = make_season(db)
    save_section(db, season.id, SectionInput("Старый раздел", None))
    save_question(
        db,
        season.id,
        QuestionInput(
            section="Старый раздел",
            type="SHORT_TEXT",
            label=" Имя ",
            help=None,
            required=True,
            options=[],
            maxLength=None,
        ),
    )
    section = db.execute(FormSections.__table__.select().where(FormSections.seasonId == season.id)).first()
    assert section is not None
    assert not delete_section(db, season.id, section.id).ok

    assert save_section(db, season.id, SectionInput("Новый раздел", None, id=section.id)).ok
    renamed = db.execute(FormQuestions.__table__.select().where(FormQuestions.seasonId == season.id)).first()
    assert renamed is not None and renamed.section == "Новый раздел"


def test_renumber_and_move(db: Session) -> None:
    season = make_season(db)
    save_section(db, season.id, SectionInput("A", None))
    save_section(db, season.id, SectionInput("B", None))
    for label in ("1", "2", "3"):
        save_question(
            db,
            season.id,
            QuestionInput(
                section="A",
                type="SHORT_TEXT",
                label=label,
                help=None,
                required=True,
                options=[],
                maxLength=None,
            ),
        )
    save_question(
        db,
        season.id,
        QuestionInput(
            section="B",
            type="SHORT_TEXT",
            label="4",
            help=None,
            required=True,
            options=[],
            maxLength=None,
        ),
    )
    renumber_questions(db, season.id)
    rows = db.execute(
        FormQuestions.__table__.select().where(FormQuestions.seasonId == season.id).order_by(FormQuestions.order)
    ).all()
    assert [row.label for row in rows] == ["1", "2", "3", "4"]

    assert move(db, "question", rows[0].id, 1).ok
    renumber_questions(db, season.id)
    rows2 = db.execute(
        FormQuestions.__table__.select().where(FormQuestions.seasonId == season.id).order_by(FormQuestions.order)
    ).all()
    assert [row.label for row in rows2][:2] == ["2", "1"]


def test_criteria_and_markers(db: Session) -> None:
    season = make_season(db)
    assert save_criterion(
        db,
        season.id,
        CriterionInput(
            stage="APPLICATION",
            title="Критерий",
            badge=None,
            maxScore=5,
            levels=[{"score": 7, "text": "вне шкалы"}, {"score": 3, "text": "ок"}, {"score": 1, "text": " "}],
        ),
    ).ok
    criterion = db.execute(Criteria.__table__.select().where(Criteria.seasonId == season.id)).first()
    assert criterion is not None and criterion.maxScore == 5
    assert [level["score"] for level in criterion.levels] == [3]

    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName="Анна",
        status=Userstatus.ACTIVE,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    application = Applications(id=new_cuid(), seasonId=season.id, userId=user.id, status="DRAFT", updatedAt=utcnow())
    db.add_all([user, application])
    db.flush()
    review = Reviews(
        id=new_cuid(), applicationId=application.id, stageKind="APPLICATION", reviewerId=user.id, updatedAt=utcnow()
    )
    db.add(review)
    db.flush()
    db.add(ReviewScores(id=new_cuid(), reviewId=review.id, criterionId=criterion.id, score=4))
    db.flush()

    assert not delete_criterion(db, criterion.id).ok
    assert not save_criterion(
        db,
        season.id,
        CriterionInput(
            id=criterion.id,
            stage="APPLICATION",
            title="Критерий",
            badge=None,
            maxScore=3,
            levels=[],
        ),
    ).ok

    assert save_marker(db, season.id, MarkerInput(stage="APPLICATION", title="Маркер", example="пример")).ok
    marker = db.execute(Markers.__table__.select().where(Markers.seasonId == season.id)).first()
    assert marker is not None
    db.add(ReviewMarkers(id=new_cuid(), reviewId=review.id, markerId=marker.id, note="заметка"))
    db.flush()
    assert not delete_marker(db, marker.id).ok


def test_editor_load(db: Session) -> None:
    season = make_season(db)
    save_section(db, season.id, SectionInput("Раздел", None))
    save_question(
        db,
        season.id,
        QuestionInput(
            section="Раздел",
            type="MULTI_CHOICE",
            label="Выбор",
            help=None,
            required=True,
            options=["a", "b", "a"],
            maxLength=None,
        ),
    )
    data = load_editor(db, season.id)
    sections = data["sections"]
    questions = data["questions"]
    assert isinstance(sections, list) and len(sections) == 1
    assert isinstance(questions, list)
    assert questions[0]["options"] == ["a", "b"]
    assert questions[0]["answers"] == 0


def test_stage_api(db: Session) -> None:
    season = make_season(db)
    stage = Stages(
        id=new_cuid(),
        seasonId=season.id,
        kind="APPLICATION",
        title="Анкета",
        order=1,
        mode="AUTO",
        opensAt=utcnow() - timedelta(days=1),
        closesAt=utcnow() + timedelta(days=1),
    )
    db.add(stage)
    staff = make_staff(db, "stages.manage")
    token = start_session(db, staff.id, Response(), secure=False)
    client = client_for(db)
    client.cookies.set(COOKIE, token)

    read = client.get("/api/staff/stages")
    assert read.status_code == 200
    assert read.json()["season"]["stages"][0]["state"] == "open"

    bad = client.post(
        "/api/staff/stages/update",
        json={
            "stageId": stage.id,
            "opensAt": "2026-10-02T10:00:00.000Z",
            "closesAt": "2026-10-01T10:00:00.000Z",
            "mode": "AUTO",
        },
    )
    assert bad.json() == {"ok": False, "message": "Этап должен закрываться позже, чем открывается."}

    ok = client.post(
        "/api/staff/stages/update",
        json={
            "stageId": stage.id,
            "opensAt": "2026-10-01T10:00:00.000Z",
            "closesAt": "2026-10-02T10:00:00.000Z",
            "mode": "OPEN",
            "description": "  текст  ",
        },
    )
    assert ok.json() == {"ok": True, "message": "«Анкета» сохранён."}
    db.refresh(stage)
    assert stage.description == "текст"
    assert stage.mode.value == "OPEN"

    forms = client.get("/api/admin/forms")
    assert forms.status_code == 403
