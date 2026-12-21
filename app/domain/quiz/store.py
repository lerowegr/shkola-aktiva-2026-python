"""«Тест про ША» на базе: вопросы, одна попытка, итоги для организаторов.

Попытка ищется по человеку, а если её нет — по его Telegram: так человек,
прошедший тест в боте до переезда на сайт, видит свой результат и второй
раз не проходит. Найденная по Telegram попытка тут же привязывается к нему.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.quiz.test import (
    AnswerSnapshot,
    Submission,
    TestQuestion,
    grade,
    read_answers,
    test_stats,
)
from app.domain.users.actor import display_name
from app.models import Applications, QuizAttempts, QuizQuestions, Seasons, Users


def _current_season_id(session: Session) -> str | None:
    season = session.execute(select(Seasons.id).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
    return str(season) if season is not None else None


def _active_questions(session: Session, season_id: str) -> list[TestQuestion]:
    rows = (
        session.execute(
            select(QuizQuestions)
            .where(QuizQuestions.seasonId == season_id, QuizQuestions.isActive.is_(True))
            .order_by(QuizQuestions.order.asc())
        )
        .scalars()
        .all()
    )
    return [
        TestQuestion(
            id=row.id,
            text=row.text,
            options=list(row.options or []),
            correct=row.correct,
        )
        for row in rows
    ]


def _find_attempt(session: Session, season_id: str, user_id: str) -> QuizAttempts | None:
    own = session.execute(
        select(QuizAttempts).where(
            QuizAttempts.seasonId == season_id,
            QuizAttempts.userId == user_id,
        )
    ).scalar_one_or_none()
    if own is not None:
        return own

    user = session.get(Users, user_id)
    if user is None or not user.telegramId:
        return None
    from_bot = session.execute(
        select(QuizAttempts).where(
            QuizAttempts.seasonId == season_id,
            QuizAttempts.telegramId == user.telegramId,
        )
    ).scalar_one_or_none()
    if from_bot is None:
        return None
    if from_bot.userId is None:
        try:
            with session.begin_nested():
                session.execute(
                    update(QuizAttempts)
                    .where(QuizAttempts.id == from_bot.id)
                    .values(userId=user_id)
                    .execution_options(synchronize_session=False)
                )
                session.flush()
            from_bot.userId = user_id
        except IntegrityError:
            session.expire(from_bot, ["userId"])
    return from_bot


def load_candidate_test(session: Session, user_id: str) -> dict[str, object]:
    season_id = _current_season_id(session)
    if season_id is None:
        return {"done": None, "questions": []}

    attempt = _find_attempt(session, season_id, user_id)
    if attempt is not None:
        return {
            "done": {
                "score": attempt.score,
                "total": attempt.total,
                "completedAt": attempt.completedAt,
                "fromBot": attempt.source == "BOT",
            },
            "questions": [],
        }
    questions = _active_questions(session, season_id)
    return {
        "done": None,
        "questions": [
            {"id": question.id, "text": question.text, "options": list(question.options)} for question in questions
        ],
    }


def submit_test(
    session: Session,
    user_id: str,
    submission: Sequence[Submission],
) -> dict[str, object]:
    season_id = _current_season_id(session)
    if season_id is None:
        return {"ok": False, "message": "Сезон ещё не начался — тест появится позже."}

    if _find_attempt(session, season_id, user_id) is not None:
        return {"ok": False, "message": "Вы уже прошли тест — засчитывается первая попытка."}

    graded = grade(_active_questions(session, season_id), submission)
    if not graded.ok:
        return {"ok": False, "message": graded.message}

    user = session.get(Users, user_id)
    telegram_id = user.telegramId if user is not None else None
    try:
        with session.begin_nested():
            session.add(
                QuizAttempts(
                    id=new_cuid(),
                    seasonId=season_id,
                    userId=user_id,
                    telegramId=telegram_id,
                    score=graded.score,
                    total=graded.total,
                    durationMs=graded.duration_ms,
                    answers=[answer.to_json() for answer in graded.answers],
                    source="SITE",
                    completedAt=utcnow(),
                )
            )
            session.flush()
    except IntegrityError:
        # Двойное нажатие или вторая вкладка: засчитана первая.
        return {"ok": False, "message": "Вы уже прошли тест — засчитывается первая попытка."}
    return {"ok": True, "score": graded.score, "total": graded.total}


# ---------------------------------------------------------------------------
# Организаторам
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TestRow:
    name: str
    telegram: str | None
    course: str | None
    faculty: str | None
    student_id: str | None
    phone: str | None
    score: int
    total: int
    duration_ms: int
    source: str
    completed_at: datetime
    answers: list[AnswerSnapshot]


def _profile_text(profile: dict[str, Any] | None, key: str) -> str | None:
    if profile is None:
        return None
    value = profile.get(key)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _join_parts(*parts: str | None) -> str:
    return " ".join(part for part in parts if part)


def test_rows(session: Session, season_id: str) -> list[TestRow]:
    attempts = (
        session.execute(
            select(QuizAttempts).where(QuizAttempts.seasonId == season_id).order_by(QuizAttempts.completedAt.asc())
        )
        .scalars()
        .all()
    )
    user_ids = {attempt.userId for attempt in attempts if attempt.userId}
    users: dict[str, Users] = {}
    if user_ids:
        for user_row in session.execute(select(Users).where(Users.id.in_(user_ids))).scalars():
            users[user_row.id] = user_row
    applications: dict[str, Applications] = {}
    if user_ids:
        for application_row in session.execute(
            select(Applications).where(
                Applications.seasonId == season_id,
                Applications.userId.in_(user_ids),
            )
        ).scalars():
            applications.setdefault(application_row.userId, application_row)

    rows: list[TestRow] = []
    for attempt in attempts:
        raw_profile = attempt.profile
        profile: dict[str, Any] | None = raw_profile if isinstance(raw_profile, dict) else None
        person = users.get(attempt.userId) if attempt.userId else None
        application = applications.get(attempt.userId) if attempt.userId else None

        from_application = (
            _join_parts(application.lastName, application.firstName, application.middleName)
            if application is not None
            else ""
        )
        from_bot = _join_parts(
            _profile_text(profile, "lastName"),
            _profile_text(profile, "firstName"),
            _profile_text(profile, "middleName"),
        )
        if person is not None and person.telegramUsername is not None:
            username: str | None = person.telegramUsername
        else:
            username = _profile_text(profile, "username")

        from_onboarding = ""
        if person is not None and person.lastName and person.firstName:
            from_onboarding = _join_parts(person.lastName, person.firstName, person.middleName)
        name = (
            from_onboarding
            or from_application
            or (display_name(person) if person is not None else "")
            or from_bot
            or "Без имени"
        )

        if person is not None and person.course is not None:
            course: str | None = person.course
        else:
            course = _profile_text(profile, "course")
        if person is not None and person.faculty is not None:
            faculty: str | None = person.faculty
        else:
            faculty = _profile_text(profile, "faculty")
        if person is not None and person.studentId is not None:
            student_id: str | None = person.studentId
        elif application is not None and application.studentId is not None:
            student_id = application.studentId
        else:
            student_id = _profile_text(profile, "studentId")
        if person is not None and person.phone is not None:
            phone: str | None = person.phone
        else:
            phone = _profile_text(profile, "phone")

        rows.append(
            TestRow(
                name=name,
                telegram=f"@{username}" if username else None,
                course=course,
                faculty=faculty,
                student_id=student_id,
                phone=phone,
                score=attempt.score,
                total=attempt.total,
                duration_ms=attempt.durationMs,
                source=attempt.source,
                completed_at=attempt.completedAt,
                answers=read_answers(attempt.answers),
            )
        )
    return rows


def test_overview(session: Session, season_id: str) -> dict[str, object]:
    rows = test_rows(session, season_id)
    questions = _active_questions(session, season_id)
    return test_stats(rows, questions)


# ---------------------------------------------------------------------------
# Админка вопросов
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class QuestionInput:
    id: str | None
    text: str
    options: list[str]
    correct: int
    is_active: bool


def load_quiz(session: Session, season_id: str) -> list[dict[str, object]]:
    questions = (
        session.execute(
            select(QuizQuestions).where(QuizQuestions.seasonId == season_id).order_by(QuizQuestions.order.asc())
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": question.id,
            "order": question.order,
            "text": question.text,
            "options": list(question.options or []),
            "correct": question.correct,
            "isActive": question.isActive,
        }
        for question in questions
    ]


def save_quiz_question(session: Session, season_id: str, data: QuestionInput) -> dict[str, object]:
    text = data.text.strip()
    if not text:
        return {"ok": False, "message": "Напишите сам вопрос."}
    options = list(dict.fromkeys(option.strip() for option in data.options if option.strip()))
    if len(options) < 2:
        return {"ok": False, "message": "Нужно хотя бы два варианта ответа."}
    if len(options) > 6:
        return {"ok": False, "message": "Не больше шести вариантов."}
    if data.correct < 0 or data.correct >= len(options):
        return {"ok": False, "message": f"Верный вариант — номер от 1 до {len(options)}."}

    if data.id:
        existing = session.execute(
            select(QuizQuestions).where(
                QuizQuestions.id == data.id,
                QuizQuestions.seasonId == season_id,
            )
        ).scalar_one_or_none()
        if existing is None:
            return {"ok": False, "message": "Вопрос не найден."}
        existing.text = text
        existing.options = options
        existing.correct = data.correct
        existing.isActive = data.is_active
        session.flush()
    else:
        max_order = session.execute(
            select(func.max(QuizQuestions.order)).where(QuizQuestions.seasonId == season_id)
        ).scalar_one_or_none()
        session.add(
            QuizQuestions(
                id=new_cuid(),
                seasonId=season_id,
                order=(int(max_order) if max_order is not None else 0) + 1,
                text=text,
                options=options,
                correct=data.correct,
                isActive=data.is_active,
            )
        )
        session.flush()
    return {"ok": True}


def delete_quiz_question(session: Session, season_id: str, question_id: str) -> dict[str, object]:
    existing = session.execute(
        select(QuizQuestions).where(
            QuizQuestions.id == question_id,
            QuizQuestions.seasonId == season_id,
        )
    ).scalar_one_or_none()
    if existing is None:
        return {"ok": False, "message": "Вопрос не найден."}
    session.delete(existing)
    session.flush()
    return {"ok": True}


def move_quiz_question(
    session: Session,
    season_id: str,
    question_id: str,
    direction: Literal["up", "down"],
) -> dict[str, object]:
    questions = list(
        session.execute(
            select(QuizQuestions).where(QuizQuestions.seasonId == season_id).order_by(QuizQuestions.order.asc())
        )
        .scalars()
        .all()
    )
    index = next((i for i, question in enumerate(questions) if question.id == question_id), -1)
    other_index = index + (-1 if direction == "up" else 1)
    if index < 0 or other_index < 0 or other_index >= len(questions):
        return {"ok": False, "message": "Двигать некуда."}
    current = questions[index]
    other = questions[other_index]
    current.order, other.order = other.order, current.order
    session.flush()
    return {"ok": True}
