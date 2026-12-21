from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.quiz.store import (
    QuestionInput,
    delete_quiz_question,
    load_candidate_test,
    load_quiz,
    move_quiz_question,
    save_quiz_question,
    submit_test,
)
from app.domain.quiz.store import test_overview as compute_overview
from app.domain.quiz.store import test_rows as load_test_rows
from app.domain.quiz.test import Submission
from app.models import Applications, QuizAttempts, Seasons
from app.tests.games.support import add_quiz_question, make_season, make_user


def _setup_quiz(db: Session) -> tuple[Seasons, list[str]]:
    season = make_season(db)
    first = add_quiz_question(
        db,
        season.id,
        text="Сколько дней?",
        options=["1", "2", "3"],
        correct=2,
        order=0,
    )
    second = add_quiz_question(
        db,
        season.id,
        text="Из искры — …",
        options=["свет", "пламя"],
        correct=1,
        order=1,
    )
    return season, [first.id, second.id]


def test_candidate_questions_have_no_answers_and_only_one_attempt(db: Session) -> None:
    season, ids = _setup_quiz(db)
    user = make_user(db, firstName="Аня", lastName=None)
    assert user.onboardedAt is None

    before = load_candidate_test(db, user.id)
    assert before["done"] is None
    questions = before["questions"]
    assert isinstance(questions, list) and len(questions) == 2
    assert "correct" not in json.dumps(before)
    assert all(set(question) == {"id", "text", "options"} for question in questions)

    answers = [
        Submission(question_id=ids[0], chosen=2, ms=1000),
        Submission(question_id=ids[1], chosen=0, ms=2000),
    ]
    assert submit_test(db, user.id, answers) == {"ok": True, "score": 1, "total": 2}
    second = submit_test(db, user.id, answers)
    assert second["ok"] is False
    assert second["message"] == "Вы уже прошли тест — засчитывается первая попытка."

    after = load_candidate_test(db, user.id)
    assert after["questions"] == []
    done = after["done"]
    assert isinstance(done, dict)
    assert done["score"] == 1 and done["total"] == 2 and done["fromBot"] is False
    assert isinstance(done["completedAt"], datetime)

    # Регистрация после теста не теряет попытку и не разрешает новую.
    user.onboardedAt = utcnow()
    db.flush()
    assert load_candidate_test(db, user.id)["done"] == done
    assert submit_test(db, user.id, answers)["ok"] is False
    assert (
        db.execute(
            select(func.count()).select_from(QuizAttempts).where(QuizAttempts.seasonId == season.id)
        ).scalar_one()
        == 1
    )


def test_bot_attempt_found_by_telegram_and_attached(db: Session) -> None:
    season, _ids = _setup_quiz(db)
    bot_attempt = QuizAttempts(
        id=new_cuid(),
        seasonId=season.id,
        telegramId="555",
        score=7,
        total=10,
        durationMs=30_000,
        source="BOT",
        answers=[{"questionId": None, "question": "Из искры — …", "chosen": "", "correct": True, "ms": 900}],
        profile={
            "lastName": "Петров",
            "firstName": "Пётр",
            "phone": "+79990000000",
            "username": "petr",
        },
        completedAt=utcnow(),
    )
    db.add(bot_attempt)
    db.flush()
    user = make_user(db, firstName="Пётр", lastName=None, telegramId="555")

    loaded = load_candidate_test(db, user.id)
    done = loaded["done"]
    assert isinstance(done, dict)
    assert done["score"] == 7 and done["total"] == 10 and done["fromBot"] is True
    assert (
        db.execute(select(func.count()).select_from(QuizAttempts).where(QuizAttempts.userId == user.id)).scalar_one()
        == 1
    )
    assert submit_test(db, user.id, [])["ok"] is False

    rows = load_test_rows(db, season.id)
    assert len(rows) == 1
    row = rows[0]
    assert row.name == "Пётр"
    assert row.telegram == "@petr"
    assert row.phone == "+79990000000"
    assert row.source == "BOT"
    assert row.answers[0].question == "Из искры — …"

    stats = compute_overview(db, season.id)
    assert stats["bySource"] == {"site": 0, "bot": 1}
    question_rows = stats["questions"]
    assert isinstance(question_rows, list)
    found = next(item for item in question_rows if item["question"] == "Из искры — …")
    assert found["answered"] == 1


def test_test_rows_priority_of_person_application_and_profile(db: Session) -> None:
    season, _ids = _setup_quiz(db)
    user = make_user(
        db,
        lastName=None,
        firstName=None,
        email=None,
        telegramUsername=None,
        phone=None,
        studentId=None,
        course=None,
        faculty=None,
    )
    application = Applications(
        id=new_cuid(),
        seasonId=season.id,
        userId=user.id,
        status="SUBMITTED",
        lastName="Старова",
        firstName="Старая",
        middleName="Петровна",
        studentId="1900123",
        updatedAt=utcnow(),
    )
    db.add(application)
    db.add(
        QuizAttempts(
            id=new_cuid(),
            seasonId=season.id,
            userId=user.id,
            score=1,
            total=2,
            durationMs=5000,
            source="SITE",
            answers=[],
            profile={
                "username": "botnick",
                "phone": "+79990000001",
                "course": "1",
                "faculty": "ФФ",
                "studentId": "проф",
            },
            completedAt=utcnow(),
        )
    )
    db.flush()
    row = load_test_rows(db, season.id)[0]
    assert row.name == "Старова Старая Петровна"
    assert row.telegram == "@botnick"
    assert row.course == "1"
    assert row.faculty == "ФФ"
    assert row.student_id == "1900123"
    assert row.phone == "+79990000001"

    onboarded = make_user(
        db,
        lastName="Новиков",
        firstName="Иван",
        middleName="Петрович",
        course="2",
        faculty="ЮФ",
        studentId="1900999",
        phone="+79991112233",
        telegramUsername="ivan_new",
    )
    db.add(
        QuizAttempts(
            id=new_cuid(),
            seasonId=season.id,
            userId=onboarded.id,
            score=2,
            total=2,
            durationMs=5000,
            source="SITE",
            answers=[],
            profile={"username": "old_nick", "phone": "+70000000000"},
            completedAt=utcnow(),
        )
    )
    db.flush()
    rows = load_test_rows(db, season.id)
    assert rows[1].name == "Новиков Иван Петрович"
    assert rows[1].telegram == "@ivan_new"
    assert rows[1].phone == "+79991112233"
    assert rows[1].course == "2"


def _draft(**overrides: Any) -> QuestionInput:
    values: dict[str, Any] = {
        "id": None,
        "text": "Что такое ША?",
        "options": ["Проект", "Факультет", "Столовая"],
        "correct": 0,
        "is_active": True,
    }
    values.update(overrides)
    return QuestionInput(**values)


def test_admin_quiz_validation_and_crud(db: Session) -> None:
    season = make_season(db)
    assert save_quiz_question(db, season.id, _draft(text="  "))["ok"] is False
    assert save_quiz_question(db, season.id, _draft(options=["Один"]))["ok"] is False
    assert save_quiz_question(db, season.id, _draft(correct=9))["ok"] is False
    assert save_quiz_question(db, season.id, _draft(options=["a", "b", "c", "d", "e", "f", "g"])) == {
        "ok": False,
        "message": "Не больше шести вариантов.",
    }

    assert save_quiz_question(db, season.id, _draft()) == {"ok": True}
    assert save_quiz_question(db, season.id, _draft(text="Второй?")) == {"ok": True}
    loaded = load_quiz(db, season.id)
    assert [question["text"] for question in loaded] == ["Что такое ША?", "Второй?"]
    assert [question["order"] for question in loaded] == [1, 2]
    second = loaded[1]

    assert move_quiz_question(db, season.id, str(second["id"]), "up") == {"ok": True}
    assert [question["text"] for question in load_quiz(db, season.id)] == ["Второй?", "Что такое ША?"]
    first = load_quiz(db, season.id)[0]
    assert move_quiz_question(db, season.id, str(first["id"]), "up") == {
        "ok": False,
        "message": "Двигать некуда.",
    }

    assert save_quiz_question(
        db,
        season.id,
        _draft(
            id=str(first["id"]),
            text="  Правка?  ",
            options=[" Да ", "Да", " Нет "],
            correct=1,
            is_active=False,
        ),
    ) == {"ok": True}
    edited = load_quiz(db, season.id)[0]
    assert edited["text"] == "Правка?"
    assert edited["options"] == ["Да", "Нет"]
    assert edited["correct"] == 1
    assert edited["isActive"] is False

    assert delete_quiz_question(db, season.id, str(first["id"])) == {"ok": True}
    assert len(load_quiz(db, season.id)) == 1
    assert delete_quiz_question(db, season.id, "нет")["ok"] is False
    assert move_quiz_question(db, season.id, "нет", "down")["ok"] is False


def test_admin_quiz_isolated_by_season(db: Session) -> None:
    season = make_season(db)
    other = make_season(db)
    assert save_quiz_question(db, other.id, _draft(text="Чужой")) == {"ok": True}
    foreign = load_quiz(db, other.id)[0]
    assert save_quiz_question(db, season.id, _draft(id=str(foreign["id"]), text="Свой")) == {
        "ok": False,
        "message": "Вопрос не найден.",
    }
    assert delete_quiz_question(db, season.id, str(foreign["id"]))["ok"] is False
    assert move_quiz_question(db, season.id, str(foreign["id"]), "up")["ok"] is False
