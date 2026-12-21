"""«Тест про ША»: итоги, строки и CSV — порт ``sha-test.ts``/``sha-test-store.ts``."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Applications, QuizAttempts, QuizQuestions, Users
from app.services.exports.common import csv_cell
from app.services.reporting.timefmt import bot_when, round1, round_js

__all__ = ["csv_cell", "grade", "quiz_results_csv", "read_answers", "test_overview", "test_rows", "test_stats"]

MAX_MS_PER_QUESTION = 10 * 60 * 1000


def grade(questions: list[dict[str, Any]], submission: list[dict[str, Any]]) -> dict[str, Any]:
    """Проверка ответов теста по эталону сервера."""
    if not questions:
        return {"ok": False, "message": "В тесте пока нет вопросов — загляните позже."}
    by_id: dict[str, dict[str, Any]] = {}
    for item in submission:
        question_id = str(item.get("questionId"))
        if question_id in by_id:
            return {"ok": False, "message": "Ответ на один вопрос пришёл дважды — пройдите тест заново."}
        by_id[question_id] = item
    answers: list[dict[str, Any]] = []
    for question in questions:
        given = by_id.get(str(question["id"]))
        if given is None:
            return {"ok": False, "message": "Ответьте на все вопросы — тогда тест засчитается."}
        chosen = given.get("chosen")
        options = list(question.get("options") or [])
        if not isinstance(chosen, int) or isinstance(chosen, bool) or chosen < 0 or chosen >= len(options):
            return {"ok": False, "message": "Вопросы поменялись, пока вы отвечали, — откройте тест заново."}
        ms = max(0, min(MAX_MS_PER_QUESTION, round_js(float(given.get("ms", 0)))))
        answers.append(
            {
                "questionId": question["id"],
                "question": question["text"],
                "chosen": options[chosen],
                "correct": chosen == question.get("correct"),
                "ms": ms,
            }
        )
    if len(submission) != len(questions):
        return {"ok": False, "message": "Вопросы поменялись, пока вы отвечали, — откройте тест заново."}
    return {
        "ok": True,
        "score": sum(1 for answer in answers if answer["correct"]),
        "total": len(answers),
        "durationMs": sum(int(answer["ms"]) for answer in answers),
        "answers": answers,
    }


def _val(item: Any) -> Any:
    return item.value if hasattr(item, "value") else item


def read_answers(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    result: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        question = item.get("question")
        correct = item.get("correct")
        if not isinstance(question, str) or not isinstance(correct, bool):
            continue
        question_id = item.get("questionId")
        chosen = item.get("chosen")
        ms = item.get("ms")
        result.append(
            {
                "questionId": question_id if isinstance(question_id, str) else None,
                "question": question,
                "chosen": chosen if isinstance(chosen, str) else "",
                "correct": correct,
                "ms": ms if isinstance(ms, (int, float)) and not isinstance(ms, bool) else 0,
            }
        )
    return result


def test_stats(
    attempts: list[dict[str, Any]],
    order: list[dict[str, Any]],
) -> dict[str, Any]:
    participants = len(attempts)
    top = max([10] + [int(attempt["total"]) for attempt in attempts])
    distribution = [
        {
            "score": score,
            "count": sum(1 for attempt in attempts if int(attempt["score"]) == score),
        }
        for score in range(top + 1)
    ]

    groups: dict[str, dict[str, Any]] = {}
    order_by_id = {str(item["id"]): item for item in order}

    def key_of(answer: dict[str, Any]) -> str:
        if answer.get("questionId"):
            return str(answer["questionId"])
        for question in order:
            if question["text"] == answer["question"]:
                return str(question["id"])
        return f"text:{answer['question']}"

    for attempt in attempts:
        for answer in attempt.get("answers", []):
            key = key_of(answer)
            group = groups.get(key)
            if group is None:
                group = {"question": answer["question"], "answers": []}
                groups[key] = group
            group["answers"].append(answer)

    def rank(key: str) -> int:
        for index, question in enumerate(order):
            if str(question["id"]) == key:
                return index
        return 9007199254740991

    questions = []
    for key, group in sorted(groups.items(), key=lambda pair: rank(pair[0])):
        answers = group["answers"]
        answered = len(answers)
        question_text = str(order_by_id[key]["text"]) if key in order_by_id else group["question"]
        questions.append(
            {
                "question": question_text,
                "answered": answered,
                "correctShare": sum(1 for answer in answers if answer["correct"]) / answered,
                "averageMs": round_js(sum(float(answer["ms"]) for answer in answers) / answered),
            }
        )
    return {
        "participants": participants,
        "average": round1(sum(float(attempt["score"]) for attempt in attempts) / participants)
        if participants
        else None,
        "distribution": distribution,
        "questions": questions,
        "bySource": {
            "site": sum(1 for attempt in attempts if attempt["source"] == "SITE"),
            "bot": sum(1 for attempt in attempts if attempt["source"] == "BOT"),
        },
    }


def _text(profile: Any, key: str) -> str | None:
    if not isinstance(profile, dict):
        return None
    value = profile.get(key)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _display_name(first: str | None, last: str | None, username: str | None, email: str | None) -> str:
    full = " ".join(part for part in (first, last) if part).strip()
    if full:
        return full
    if username:
        return f"@{username}"
    return email or "Без имени"


def test_rows(session: Session, season_id: str) -> list[dict[str, Any]]:
    attempts = session.execute(
        select(
            QuizAttempts.id,
            QuizAttempts.score,
            QuizAttempts.total,
            QuizAttempts.durationMs,
            QuizAttempts.source,
            QuizAttempts.completedAt,
            QuizAttempts.answers,
            QuizAttempts.profile,
            QuizAttempts.userId,
            Users.firstName,
            Users.lastName,
            Users.middleName,
            Users.email,
            Users.telegramUsername,
            Users.course,
            Users.faculty,
            Users.studentId,
            Users.phone,
            Users.id.label("person_id"),
        )
        .outerjoin(Users, Users.id == QuizAttempts.userId)
        .where(QuizAttempts.seasonId == season_id)
        .order_by(QuizAttempts.completedAt.asc())
    ).all()

    user_ids = sorted({row.userId for row in attempts if row.userId and row.person_id})
    apps_by_user: dict[str, Any] = {}
    if user_ids:
        for app in session.execute(
            select(
                Applications.userId,
                Applications.lastName,
                Applications.firstName,
                Applications.middleName,
                Applications.studentId,
            ).where(Applications.seasonId == season_id, Applications.userId.in_(user_ids))
        ).all():
            apps_by_user.setdefault(app.userId, app)

    rows: list[dict[str, Any]] = []
    for attempt in attempts:
        profile = attempt.profile if isinstance(attempt.profile, dict) else None
        person_exists = attempt.person_id is not None
        application = apps_by_user.get(attempt.userId) if attempt.userId else None
        from_application = (
            " ".join(part for part in (application.lastName, application.firstName, application.middleName) if part)
            if application is not None
            else ""
        )
        from_bot = " ".join(
            part
            for part in (
                _text(profile, "lastName"),
                _text(profile, "firstName"),
                _text(profile, "middleName"),
            )
            if part
        )
        if person_exists and attempt.telegramUsername is not None:
            username: str | None = attempt.telegramUsername
        else:
            username = _text(profile, "username")
        from_onboarding = ""
        if person_exists and attempt.lastName and attempt.firstName:
            from_onboarding = " ".join(
                part for part in (attempt.lastName, attempt.firstName, attempt.middleName) if part
            )
        onboarding_display = (
            _display_name(attempt.firstName, attempt.lastName, attempt.telegramUsername, attempt.email)
            if person_exists
            else ""
        )
        name = from_onboarding or from_application or onboarding_display or from_bot or "Без имени"

        if person_exists and attempt.course is not None:
            course: str | None = attempt.course
        else:
            course = _text(profile, "course")
        if person_exists and attempt.faculty is not None:
            faculty: str | None = attempt.faculty
        else:
            faculty = _text(profile, "faculty")
        if person_exists and attempt.studentId is not None:
            student_id: str | None = attempt.studentId
        elif application is not None and application.studentId is not None:
            student_id = application.studentId
        else:
            student_id = _text(profile, "studentId")
        if person_exists and attempt.phone is not None:
            phone: str | None = attempt.phone
        else:
            phone = _text(profile, "phone")

        rows.append(
            {
                "name": name,
                "telegram": f"@{username}" if username else None,
                "course": course,
                "faculty": faculty,
                "studentId": student_id,
                "phone": phone,
                "score": int(attempt.score),
                "total": int(attempt.total),
                "durationMs": int(attempt.durationMs),
                "source": str(_val(attempt.source)),
                "completedAt": attempt.completedAt,
                "answers": read_answers(attempt.answers),
            }
        )
    return rows


def test_overview(session: Session, season_id: str) -> dict[str, Any]:
    rows = test_rows(session, season_id)
    questions = session.execute(
        select(QuizQuestions.id, QuizQuestions.text)
        .where(QuizQuestions.seasonId == season_id, QuizQuestions.isActive.is_(True))
        .order_by(QuizQuestions.order.asc(), QuizQuestions.id.asc())
    ).all()
    return test_stats(rows, [{"id": row.id, "text": row.text} for row in questions])


def _duration_seconds(milliseconds: int) -> int | float:
    return round_js(milliseconds / 100) / 10


def quiz_results_csv(session: Session, season_id: str) -> dict[str, Any]:
    rows = test_rows(session, season_id)
    width = max([0] + [len(row["answers"]) for row in rows])
    head: list[Any] = [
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
        *[f"в{i + 1}" for i in range(width)],
        *[f"в{i + 1}, с" for i in range(width)],
    ]

    def normalize(value: int | float) -> int | float:
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value

    lines: list[str] = []
    for row in rows:
        answers = row["answers"]
        values: list[Any] = [
            row["name"],
            row["telegram"],
            row["course"],
            row["faculty"],
            row["studentId"],
            row["phone"],
            row["score"],
            row["total"],
            normalize(_duration_seconds(row["durationMs"])),
            "бот" if row["source"] == "BOT" else "сайт",
            bot_when(row["completedAt"]),
            *[(1 if answers[index]["correct"] else 0) if index < len(answers) else "" for index in range(width)],
            *[
                normalize(round_js(float(answers[index]["ms"]) / 100) / 10) if index < len(answers) else ""
                for index in range(width)
            ],
        ]
        lines.append(";".join(csv_cell(value) for value in values))

    text = "\ufeff" + "\r\n".join([";".join(csv_cell(value) for value in head), *lines]) + "\r\n"
    return {"text": text, "rows": len(rows)}
