from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.domain.participation import QUESTIONS
from app.models import Answers, Participation
from app.services.exports.common import csv_cell, csv_value
from app.services.exports.selection import (
    PARTICIPATION_ANSWER_KEYS,
    selection_csv,
)
from app.tests.helpers import (
    book,
    decide,
    invite,
    make_assessment_session,
    make_candidate,
    make_criterion,
    make_question,
    make_review,
    make_season,
    make_slot,
    make_user,
)


def test_completed_csv_includes_both_oral_stages_regardless_of_decision(db: Session) -> None:
    season = make_season(db, slug="sha-select", title="ША")
    _u1, rejected = make_candidate(db, season, first_name="Есть оценка", last_name="Смирнова")
    decide(db, rejected, "REJECTED")
    _u2, _booked_only = make_candidate(db, season, first_name="Только запись", last_name="Смирнова")
    _u3, absent = make_candidate(db, season, first_name="Без ЦО", last_name="Смирнова")
    master = make_user(db, firstName="Мастер")
    session = make_assessment_session(db, season, datetime(2026, 11, 1, 10, 0), title="ЦО")
    invite(db, rejected, session, attended=True)
    invite(db, _booked_only, session, attended=True)
    criterion = make_criterion(db, season, "INTERVIEW", title="Вопрос", max_score=5)
    make_review(db, rejected, master, "INTERVIEW", scores=[(criterion, 3)])
    make_review(db, absent, master, "INTERVIEW", scores=[(criterion, 3)])
    slot = make_slot(db, season, datetime(2026, 11, 3, 10, 0), location="Корпус")
    book(db, _booked_only, slot)
    question = make_question(
        db,
        season,
        label="Учебная группа",
        section="Профиль",
        order=1,
        type_="SHORT_TEXT",
    )
    db.add(Answers(applicationId=rejected.id, questionId=question.id, value="Ю26-3В"))
    db.flush()

    csv = selection_csv(db, season.id, "completed")
    assert csv["count"] == 1
    assert csv["text"].startswith("\ufeff")
    assert csv["text"].endswith("\r\n")
    assert "Есть оценка" in csv["text"]
    assert "Собеседование — балл" in csv["text"]
    assert ";3;5;3;Не берём;Да;Ю26-3В;" in csv["text"]
    assert "Без ЦО" not in csv["text"]
    assert "Только запись" not in csv["text"]


def test_participation_csv_columns_values_and_escaping(db: Session) -> None:
    season = make_season(db, slug="sha-part", title="ША")
    user, application = make_candidate(
        db,
        season,
        first_name="Анна",
        last_name="Иванова",
        telegramUsername="anna_26",
        phone="+79990000000",
        email="anna@example.test",
        submitted_at=datetime(2026, 11, 1, 9, 0),
    )
    application.studentId = "1901234"
    decide(db, application, "RESERVE")
    question = make_question(db, season, label="Учебная группа", section="Профиль", order=1)
    db.add(Answers(applicationId=application.id, questionId=question.id, value=["Ю26-3В", "=1+1"]))
    db.add(
        Participation(
            applicationId=application.id,
            questions=QUESTIONS,
            invitedAt=datetime(2026, 11, 2, 10, 0),
            submittedAt=datetime(2026, 11, 3, 11, 0),
            attending=False,
            answers={"consent": True, "attending": False, "diet": " =1+1"},
            scanMime=None,
        )
    )
    db.flush()

    csv = selection_csv(db, season.id, "participation")
    assert csv["count"] == 1
    text = csv["text"]
    assert text.startswith("\ufeff")
    assert text.endswith("\r\n")
    assert "\r\n" in text
    assert "Не сможет приехать" in text
    assert "Анкета участника — статус" in text
    assert "Скан заявления получен" in text
    assert "Согласие на обработку данных" in text
    assert "Ю26-3В, '=1+1" in text
    assert "' =1+1" in text
    header = text.lstrip("\ufeff").split("\r\n")[0].split(";")
    assert header[:9] == [
        "ID анкеты",
        "ФИО",
        "Факультет",
        "Курс",
        "Телефон в профиле",
        "Почта",
        "Telegram в боте",
        "Студенческий билет",
        "Анкета отправлена",
    ]
    assert "Анкета — балл" in header
    assert "Собеседование — максимум" in header
    assert "Итоговый балл" in header
    assert "Итоговое решение" in header
    assert "Явка на ЦО" in header
    assert "Домашнее задание" in header
    assert "Анкета участника — Согласие на обработку данных" in header
    assert header[-1] == "Скан заявления получен"
    for key in PARTICIPATION_ANSWER_KEYS:
        assert any(column.startswith("Анкета участника — ") for column in header)
        assert key != "scan"
    assert "https://t.me/anna_26" in text
    assert "01.11.2026, 12:00" in text
    assert "02.11.2026, 13:00" in text
    assert "03.11.2026, 14:00" in text
    assert "Резерв" in text
    assert ";Нет;" in text  # attending=false и скан отсутствует
    assert user.id


def test_completed_csv_counts_only_selected_after_round(db: Session) -> None:
    season = make_season(db, slug="sha-completed", title="ША")
    user, application = make_candidate(db, season, first_name="Анна", last_name="Петрова")
    session = make_assessment_session(db, season, datetime(2026, 11, 1, 10, 0))
    invite(db, application, session, attended=True)
    from app.models import InterviewNotes, InterviewQuestions

    db.add(
        InterviewQuestions(
            id="iq-1",
            seasonId=season.id,
            order=1,
            block="Блок",
            text="Вопрос",
        )
    )
    db.flush()
    db.add(
        InterviewNotes(
            id="in-1",
            applicationId=application.id,
            questionId="iq-1",
            authorId=user.id,
            note="Заметка",
            updatedAt=datetime(2026, 11, 2, 10, 0),
        )
    )
    db.flush()
    csv = selection_csv(db, season.id, "completed")
    assert csv["count"] == 1
    assert "Петрова Анна" in csv["text"]


def test_csv_value_and_cell_helpers() -> None:
    assert csv_value(True) == "Да"
    assert csv_value(["a", "b"]) == "a, b"
    assert csv_value(" =1+1") == "' =1+1"
    assert csv_value("+79991234567") == "'+79991234567"
    assert csv_cell("+79991234567") == "+79991234567"
    assert csv_cell(csv_value("+79991234567")) == "'+79991234567"
    assert csv_cell(csv_value("=HYPERLINK()")) == "'=HYPERLINK()"
    assert csv_cell("a;b") == '"a;b"'
    assert csv_cell("a\nb") == '"a\nb"'
