"""Отправка анкеты и домашнее задание как раздел анкеты."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.applications.candidate import application_questions, application_sections, suggest_answers
from app.domain.applications.form import format_value, normalize_url, submit_problems
from app.models import Answers, Applications, Submissions, Users


def homework_text(
    questions: list[dict[str, Any]],
    homework_sections: set[str],
    answers: dict[str, Any],
) -> str | None:
    lines: list[str] = []
    for question in questions:
        if question["section"] not in homework_sections:
            continue
        value = answers.get(question["id"])
        if isinstance(value, list):
            text = ", ".join(str(item) for item in value)
        elif isinstance(value, str):
            text = value.strip()
        else:
            text = ""
        if text:
            lines.append(f"{question['label']}: {text}")
    return "\n".join(lines) if lines else None


@dataclass
class SubmitOutcome:
    ok: bool
    message: str = ""
    problems: list[dict[str, str]] = field(default_factory=list)
    application_id: str = ""
    homework: bool = False
    student_id: str | None = None


def perform_submit(
    session: Session,
    user_id: str,
    season_id: str,
    application_id: str,
) -> SubmitOutcome:
    """Проверяет полноту и в одной транзакции переводит черновик в отправленную.

    Коммит делает вызывающий после записи аудита; при отказе изменений нет.
    """
    questions = application_questions(session, season_id)
    application = session.get(Applications, application_id)
    person = session.get(Users, user_id)
    if application is None or person is None:
        return SubmitOutcome(ok=False, message="Анкета не найдена.")

    profile = {
        "lastName": application.lastName or person.lastName,
        "firstName": application.firstName or person.firstName,
        "middleName": application.middleName or person.middleName,
        "studentId": application.studentId or person.studentId,
    }

    suggested = suggest_answers(
        questions,
        {
            "course": person.course,
            "faculty": person.faculty,
            "phone": person.phone,
        },
    )
    existing_rows = session.execute(select(Answers).where(Answers.applicationId == application.id)).scalars().all()
    known = {answer.questionId for answer in existing_rows}
    filled = {qid: value for qid, value in suggested.items() if qid not in known}

    answers: dict[str, Any] = {**filled, **{answer.questionId: answer.value for answer in existing_rows}}
    problems = submit_problems(questions, answers, profile)
    if problems:
        if len(problems) == 1:
            message = problems[0]["message"]
        else:
            message = f"Осталось заполнить: {len(problems)}. {problems[0]['message']}"
        return SubmitOutcome(ok=False, message=message, problems=problems)

    by_id = {question["id"]: question for question in questions}
    now = utcnow()

    if filled:
        session.execute(
            insert(Answers)
            .values(
                [
                    {
                        "id": new_cuid(),
                        "applicationId": application.id,
                        "questionId": qid,
                        "value": value,
                        "updatedAt": now,
                    }
                    for qid, value in filled.items()
                ]
            )
            .on_conflict_do_nothing(index_elements=[Answers.applicationId, Answers.questionId])
        )

    for answer in existing_rows:
        question = by_id.get(answer.questionId)
        if question is None or not isinstance(answer.value, str):
            continue
        value: str | None = None
        if question.get("format"):
            formatted = format_value(question["format"], answer.value)
            if formatted.ok:
                value = formatted.value
        elif question.get("type") == "URL":
            value = normalize_url(answer.value)
        if value and value != answer.value:
            answer.value = value
            answer.updatedAt = now

    student = format_value("DIGITS", profile.get("studentId") or "")
    student_id = student.value if student.ok else application.studentId
    session.execute(
        update(Applications)
        .where(Applications.id == application.id)
        .values(
            lastName=profile["lastName"],
            firstName=profile["firstName"],
            middleName=profile["middleName"],
            **({"studentId": student_id} if student.ok else {}),
            updatedAt=now,
        )
    )

    sections = application_sections(session, season_id, questions)
    homework_sections = {section["title"] for section in sections if section["homework"]}
    homework = homework_text(questions, homework_sections, answers) if homework_sections else None
    if homework:
        session.execute(
            update(Submissions)
            .where(
                Submissions.applicationId == application.id,
                Submissions.stageKind == "HOMEWORK",
                Submissions.replacedAt.is_(None),
            )
            .values(replacedAt=now)
        )
        session.add(
            Submissions(
                id=new_cuid(),
                applicationId=application.id,
                stageKind="HOMEWORK",
                text=homework,
                via="SITE",
                submittedAt=now,
            )
        )

    # Условие status=DRAFT — вторая одновременная отправка ничего не сделает.
    changed = session.execute(
        update(Applications)
        .where(Applications.id == application.id, Applications.status == "DRAFT")
        .values(status="SUBMITTED", submittedAt=now, updatedAt=now)
    )
    if not (changed.rowcount if hasattr(changed, "rowcount") else 0):
        session.rollback()
        return SubmitOutcome(ok=False, message="Анкета уже отправлена — менять её нельзя.")

    return SubmitOutcome(
        ok=True,
        message="Анкета отправлена!",
        application_id=application.id,
        homework=bool(homework_sections),
        student_id=student_id,
    )
