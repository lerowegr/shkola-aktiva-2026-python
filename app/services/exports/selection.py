"""CSV выборок «прошедшие оба очных этапа» и «анкеты участников»."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.domain.decisions.decisions import FINAL_PARTS, rank_final
from app.domain.participation import PARTICIPATION_COLUMNS, QUESTIONS
from app.models import (
    Answers,
    Applications,
    AssessmentInvites,
    FormQuestions,
    InterviewNotes,
    Participation,
    Reviews,
    ReviewScores,
    Submissions,
    Uploads,
    Users,
)
from app.services.exports.common import csv_cell, csv_value
from app.services.reporting.timefmt import bot_when

STAGE_LABELS = ["Анкета", "ДЗ", "ЦО", "Собеседование"]
PARTICIPATION_ANSWER_KEYS = [key for key in QUESTIONS if key != "scan"]
DECISION_LABELS = {"PASSED": "Берём", "RESERVE": "Резерв", "REJECTED": "Не берём"}


def _val(item: Any) -> Any:
    return item.value if hasattr(item, "value") else item


def _when(value: Any) -> str | None:
    return bot_when(value) if value else None


def _selection_conditions(kind: str) -> list[Any]:
    if kind == "completed":
        review_with_score = exists(
            select(Reviews.id)
            .join(ReviewScores, ReviewScores.reviewId == Reviews.id)
            .where(
                Reviews.applicationId == Applications.id,
                Reviews.stageKind == "INTERVIEW",
            )
        )
        note_with_text = exists(
            select(InterviewNotes.id).where(
                InterviewNotes.applicationId == Applications.id,
                InterviewNotes.note != "",
            )
        )
        attended = exists(
            select(AssessmentInvites.id).where(
                AssessmentInvites.applicationId == Applications.id,
                AssessmentInvites.attended.is_(True),
            )
        )
        return [attended, or_(review_with_score, note_with_text)]
    participation_exists = exists(
        select(Participation.applicationId).where(Participation.applicationId == Applications.id)
    )
    return [participation_exists]


def selection_csv(session: Session, season_id: str, kind: str) -> dict[str, Any]:
    if kind not in ("completed", "participation"):
        raise ValueError(f"Неизвестный тип выгрузки: {kind}")
    ranking = rank_final(session, season_id)
    questions = session.execute(
        select(FormQuestions.id, FormQuestions.section, FormQuestions.label)
        .where(FormQuestions.seasonId == season_id, FormQuestions.stageKind == "APPLICATION")
        .order_by(FormQuestions.order.asc(), FormQuestions.id.asc())
    ).all()

    applications = session.execute(
        select(
            Applications.id,
            Applications.studentId.label("app_student_id"),
            Applications.submittedAt,
            Users.faculty,
            Users.course,
            Users.phone,
            Users.email,
            Users.telegramUsername,
            Users.studentId.label("user_student_id"),
        )
        .join(Users, Users.id == Applications.userId)
        .where(
            Applications.seasonId == season_id,
            Applications.status == "SUBMITTED",
            *_selection_conditions(kind),
        )
    ).all()
    app_by_id = {row.id: row for row in applications}
    app_ids = list(app_by_id)

    answers_by_app: dict[str, dict[str, Any]] = defaultdict(dict)
    submissions_by_app: dict[str, list[str]] = defaultdict(list)
    participations: dict[str, Participation] = {}
    if app_ids:
        for app_id, question_id, value in session.execute(
            select(Answers.applicationId, Answers.questionId, Answers.value).where(Answers.applicationId.in_(app_ids))
        ).all():
            answers_by_app[app_id][question_id] = value

        for app_id, text, filename in session.execute(
            select(
                Submissions.applicationId,
                Submissions.text,
                Uploads.filename,
            )
            .outerjoin(Uploads, Uploads.id == Submissions.uploadId)
            .where(
                Submissions.applicationId.in_(app_ids),
                Submissions.stageKind == "HOMEWORK",
                Submissions.replacedAt.is_(None),
            )
            .order_by(Submissions.submittedAt.asc(), Submissions.id.asc())
        ).all():
            parts = [part for part in (text, filename) if part]
            submissions_by_app[app_id].append(" — ".join(parts))

        if kind == "participation":
            for participation_row in session.execute(
                select(Participation).where(Participation.applicationId.in_(app_ids))
            ).scalars():
                participations[participation_row.applicationId] = participation_row

    include_participation = kind == "participation"
    header: list[Any] = [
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
    for label in STAGE_LABELS:
        header.extend([f"{label} — балл", f"{label} — максимум"])
    header.extend(["Итоговый балл", "Итоговое решение", "Явка на ЦО"])
    header.extend(f"{question.section} — {question.label}" for question in questions)
    header.append("Домашнее задание")
    if include_participation:
        header.extend(
            [
                "Анкета участника — статус",
                "Приглашение отправлено",
                "Анкета участника отправлена",
            ]
        )
        header.extend(f"Анкета участника — {PARTICIPATION_COLUMNS[key]}" for key in PARTICIPATION_ANSWER_KEYS)
        header.append("Скан заявления получен")
    rows: list[list[Any]] = [header]

    for rank in ranking:
        app = app_by_id.get(rank["id"])
        if app is None:
            continue
        answer_map = answers_by_app.get(app.id, {})
        signup = participations.get(app.id)
        signup_answers = signup.answers if signup is not None and isinstance(signup.answers, dict) else {}
        username = app.telegramUsername
        row: list[Any] = [
            rank["id"],
            rank["name"],
            app.faculty,
            app.course,
            app.phone,
            app.email,
            f"https://t.me/{username}" if username else None,
            app.app_student_id or app.user_student_id,
            _when(app.submittedAt),
        ]
        parts_by_stage = {part["stage"]: part for part in (rank.get("parts") or [])}
        for stage in FINAL_PARTS:
            part = parts_by_stage.get(stage)
            row.append(part.get("average") if part else None)
            row.append(part.get("max") if part else None)
        row.extend(
            [
                rank.get("average"),
                DECISION_LABELS.get(rank["decision"]) if rank.get("decision") else None,
                bool(rank.get("assessmentPassed")),
            ]
        )
        row.extend(answer_map.get(question.id) for question in questions)
        row.append("\n".join(submissions_by_app.get(app.id, [])))
        if include_participation:
            if signup is None or signup.submittedAt is None:
                state = "Ожидает ответа"
            elif signup.attending:
                state = "Участие подтверждено"
            else:
                state = "Не сможет приехать"
            row.extend(
                [
                    state,
                    _when(signup.invitedAt) if signup is not None else None,
                    _when(signup.submittedAt) if signup is not None else None,
                ]
            )
            row.extend(signup_answers.get(key) for key in PARTICIPATION_ANSWER_KEYS)
            row.append(bool(signup is not None and signup.scanMime is not None))
        rows.append(row)

    text = "\ufeff" + "\r\n".join(";".join(csv_cell(csv_value(value)) for value in row) for row in rows) + "\r\n"
    return {"count": len(rows) - 1, "text": text}
