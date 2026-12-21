from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.models import QuizAttempts, QuizQuestions
from app.services.exports.quiz import csv_cell, grade, quiz_results_csv, read_answers
from app.services.exports.quiz import test_overview as quiz_test_overview
from app.services.exports.quiz import test_rows as quiz_test_rows
from app.services.exports.quiz import test_stats as quiz_test_stats
from app.tests.helpers import make_application, make_season, make_user


def test_grade_rules() -> None:
    questions = [
        {"id": "q1", "text": "Сколько дней идёт ША?", "options": ["1", "2", "3"], "correct": 2},
        {"id": "q2", "text": "Из искры — …", "options": ["свет", "пламя"], "correct": 1},
    ]
    result = grade(
        questions,
        [
            {"questionId": "q1", "chosen": 2, "ms": 1200},
            {"questionId": "q2", "chosen": 0, "ms": 800},
        ],
    )
    assert result["ok"] is True
    assert result["score"] == 1
    assert result["total"] == 2
    assert result["durationMs"] == 2000
    assert result["answers"][1]["chosen"] == "свет"
    assert result["answers"][1]["correct"] is False
    assert grade(questions, [{"questionId": "q1", "chosen": 2, "ms": 1}])["ok"] is False
    assert (
        grade(
            questions,
            [
                {"questionId": "q1", "chosen": 5, "ms": 1},
                {"questionId": "q2", "chosen": 1, "ms": 1},
            ],
        )["ok"]
        is False
    )
    assert (
        grade(
            questions,
            [
                {"questionId": "q1", "chosen": 2, "ms": 1},
                {"questionId": "q2", "chosen": 1, "ms": 1},
                {"questionId": "q3", "chosen": 0, "ms": 1},
            ],
        )["ok"]
        is False
    )
    timed = grade(
        questions,
        [
            {"questionId": "q1", "chosen": 2, "ms": -5},
            {"questionId": "q2", "chosen": 1, "ms": 99_999_999},
        ],
    )
    assert timed["ok"] is True
    assert [answer["ms"] for answer in timed["answers"]] == [0, 600_000]


def test_read_answers_and_stats() -> None:
    assert read_answers("x") == []
    assert read_answers([{"question": 1}]) == []
    questions = [
        {"id": "q1", "text": "Сколько дней идёт ША?"},
        {"id": "q2", "text": "Из искры — …"},
    ]
    site = {
        "score": 2,
        "total": 2,
        "source": "SITE",
        "answers": [
            {
                "questionId": "q1",
                "question": "Сколько дней идёт ША?",
                "chosen": "3",
                "correct": True,
                "ms": 1000,
            },
            {
                "questionId": "q2",
                "question": "Из искры — …",
                "chosen": "пламя",
                "correct": True,
                "ms": 3000,
            },
        ],
    }
    bot = {
        "score": 0,
        "total": 2,
        "source": "BOT",
        "answers": [
            {
                "questionId": None,
                "question": "Из искры — …",
                "chosen": "",
                "correct": False,
                "ms": 1000,
            },
            {
                "questionId": None,
                "question": "Сколько дней идёт ША?",
                "chosen": "",
                "correct": False,
                "ms": 3000,
            },
        ],
    }
    stats = quiz_test_stats([site, bot], questions)
    assert stats["participants"] == 2
    assert stats["average"] == 1
    assert next(row for row in stats["distribution"] if row["score"] == 2)["count"] == 1
    assert len(stats["distribution"]) == 11
    assert [[row["question"], row["correctShare"], row["averageMs"]] for row in stats["questions"]] == [
        ["Сколько дней идёт ША?", 0.5, 2000],
        ["Из искры — …", 0.5, 2000],
    ]
    assert stats["bySource"] == {"site": 1, "bot": 1}


def test_csv_cell() -> None:
    assert csv_cell("Иванов; Иван") == '"Иванов; Иван"'
    assert csv_cell('Он сказал "да"') == '"Он сказал ""да"""'
    assert csv_cell("=HYPERLINK()") == "'=HYPERLINK()"
    assert csv_cell("+79991234567") == "+79991234567"
    assert csv_cell("+cmd") == "'+cmd"
    assert csv_cell(None) == ""


def test_test_rows_overview_and_csv(db: Session) -> None:
    season = make_season(db, slug="quiz", title="S")
    q1 = QuizQuestions(
        id="q1",
        seasonId=season.id,
        order=0,
        text="Сколько дней?",
        options=["1", "2", "3"],
        correct=2,
    )
    q2 = QuizQuestions(
        id="q2",
        seasonId=season.id,
        order=1,
        text="Из искры — …",
        options=["свет", "пламя"],
        correct=1,
    )
    db.add_all([q1, q2])
    bot_user = make_user(db, firstName="Пётр", telegramId="555")
    db.add(
        QuizAttempts(
            id="att-bot",
            seasonId=season.id,
            userId=bot_user.id,
            telegramId="555",
            score=7,
            total=10,
            durationMs=30000,
            source="BOT",
            completedAt=datetime(2026, 11, 3, 7, 0),
            answers=[
                {
                    "questionId": None,
                    "question": "Из искры — …",
                    "chosen": "",
                    "correct": True,
                    "ms": 900,
                }
            ],
            profile={"lastName": "Петров", "firstName": "Пётр", "phone": "+79990000000", "username": "petr"},
        )
    )
    site_user = make_user(
        db,
        firstName="Анна",
        lastName="Иванова",
        middleName="Петровна",
        telegramUsername="anna_site",
        course="2",
        faculty="МЭО",
        studentId="999",
        phone="+79991112233",
        email="anna@example.test",
    )
    application = make_application(
        db,
        season,
        site_user,
        status="SUBMITTED",
        firstName="Анна",
        lastName="Иванова",
        studentId="app-1",
    )
    db.add(
        QuizAttempts(
            id="att-site",
            seasonId=season.id,
            userId=site_user.id,
            score=9,
            total=10,
            durationMs=60000,
            source="SITE",
            completedAt=datetime(2026, 11, 4, 7, 0),
            answers=[
                {
                    "questionId": "q1",
                    "question": "Сколько дней?",
                    "chosen": "3",
                    "correct": True,
                    "ms": 1200,
                },
                {
                    "questionId": "q2",
                    "question": "Из искры — …",
                    "chosen": "свет",
                    "correct": False,
                    "ms": 2300,
                },
            ],
        )
    )
    db.flush()

    rows = quiz_test_rows(db, season.id)
    assert len(rows) == 2
    bot_row, site_row = rows
    assert bot_row["name"] == "Пётр"
    assert bot_row["telegram"] == "@petr"
    assert bot_row["phone"] == "+79990000000"
    assert bot_row["source"] == "BOT"
    assert site_row["name"] == "Иванова Анна Петровна"
    assert site_row["telegram"] == "@anna_site"
    assert site_row["course"] == "2"
    assert site_row["faculty"] == "МЭО"
    assert site_row["studentId"] == "999"
    assert site_row["phone"] == "+79991112233"
    assert len(site_row["answers"]) == 2
    assert application.id

    stats = quiz_test_overview(db, season.id)
    assert stats["participants"] == 2
    assert next(row for row in stats["questions"] if row["question"] == "Из искры — …")["answered"] == 2

    csv = quiz_results_csv(db, season.id)
    assert csv["rows"] == 2
    text = csv["text"]
    assert text.startswith("\ufeff")
    assert text.endswith("\r\n")
    lines = text.lstrip("\ufeff").split("\r\n")
    header = lines[0].split(";")
    assert header[:11] == [
        "ФИО",
        "Telegram",
        "Курс",
        "Факультет",
        "Студбилет",
        "Телефон",
        "Балл",
        "Из",
        "Время, с",
        "Где прошёл",
        "Когда (МСК)",
    ]
    assert header[11:] == ["в1", "в2", "в1, с", "в2, с"]
    assert len(lines) == 4
    assert lines[1].startswith("Пётр;'@petr;")
    assert ";30;бот;03.11.2026, 10:00;" in lines[1]
    assert ";60;сайт;04.11.2026, 10:00;" in lines[2]
    assert ";9;10;60;сайт;04.11.2026, 10:00;1;0;1.2;2.3" in lines[2]
    assert "+79991112233" in lines[2]
