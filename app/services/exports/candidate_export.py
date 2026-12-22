"""Подробная выгрузка кандидатов XLSX (11 листов) — порт ``candidate-export.ts``."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook  # type: ignore[import-untyped]
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Answers,
    Applications,
    AssessmentGroups,
    AssessmentInvites,
    AssessmentMembers,
    AssessmentSessions,
    AssessmentTaskNotes,
    AssessmentTasks,
    Criteria,
    FinalDecisionComments,
    FormQuestions,
    InterviewBookings,
    InterviewNotes,
    InterviewQuestions,
    InterviewSlots,
    Markers,
    ReviewMarkers,
    Reviews,
    ReviewScores,
    SlotInterviewers,
    StageDecisions,
    Submissions,
    Uploads,
    Users,
)
from app.services.exports.common import add_sheet, create_workbook, json_value, safe_export_cell
from app.services.reporting.timefmt import bot_when

__all__ = ["candidate_export_file", "safe_export_cell"]


def _val(item: Any) -> Any:
    return item.value if hasattr(item, "value") else item


def _display(first: str | None, last: str | None, username: str | None, email: str | None) -> str:
    full = " ".join(part for part in (first, last) if part).strip()
    if full:
        return full
    if username:
        return f"@{username}"
    return email or "Без имени"


def _when(value: datetime | None) -> str:
    return bot_when(value) if value else ""


def _full_name(last: str | None, first: str | None, middle: str | None) -> str:
    return " ".join(part for part in (last, first, middle) if part) or "Без имени"


def candidate_export_file(
    session: Session,
    season_id: str,
    *,
    application_ids: list[str] | None = None,
    workbook: Workbook | None = None,
) -> dict[str, Any]:
    conditions: list[Any] = [Applications.seasonId == season_id]
    if application_ids is not None:
        conditions.append(Applications.id.in_(application_ids))
    applications = session.execute(
        select(
            Applications.id,
            Applications.lastName,
            Applications.firstName,
            Applications.middleName,
            Applications.studentId.label("app_student_id"),
            Applications.status,
            Applications.submittedAt,
            Applications.interviewReschedulesUsed,
            Applications.userId,
            Users.email,
            Users.login,
            Users.telegramId,
            Users.telegramUsername,
            Users.phone,
            Users.course,
            Users.faculty,
            Users.studentId.label("user_student_id"),
            Users.status.label("user_status"),
        )
        .join(Users, Users.id == Applications.userId)
        .where(*conditions)
        .order_by(
            Applications.lastName.asc(),
            Applications.firstName.asc(),
            Applications.id.asc(),
        )
    ).all()
    app_ids = [row.id for row in applications]

    answers_by_app: dict[str, list[Any]] = defaultdict(list)
    submissions_by_app: dict[str, list[Any]] = defaultdict(list)
    reviews_by_app: dict[str, list[Any]] = defaultdict(list)
    scores_by_review: dict[str, list[Any]] = defaultdict(list)
    markers_by_review: dict[str, list[Any]] = defaultdict(list)
    decisions_by_app: dict[str, list[Any]] = defaultdict(list)
    invites_by_app: dict[str, Any] = {}
    members_by_app: dict[str, Any] = {}
    task_notes_by_app: dict[str, list[Any]] = defaultdict(list)
    bookings_by_app: dict[str, list[Any]] = defaultdict(list)
    interviewers_by_slot: dict[str, list[Any]] = defaultdict(list)
    interview_notes_by_app: dict[str, list[Any]] = defaultdict(list)
    comments_by_app: dict[str, list[Any]] = defaultdict(list)

    if app_ids:
        for answer_row in session.execute(
            select(
                Answers.applicationId,
                Answers.value,
                FormQuestions.stageKind,
                FormQuestions.section,
                FormQuestions.order,
                FormQuestions.label,
            )
            .join(FormQuestions, FormQuestions.id == Answers.questionId)
            .where(Answers.applicationId.in_(app_ids))
            .order_by(FormQuestions.order.asc(), FormQuestions.id.asc())
        ).all():
            answers_by_app[answer_row.applicationId].append(answer_row)

        for submission_row in session.execute(
            select(
                Submissions.applicationId,
                Submissions.stageKind,
                Submissions.text,
                Submissions.submittedAt,
                Submissions.replacedAt,
                Uploads.filename,
            )
            .outerjoin(Uploads, Uploads.id == Submissions.uploadId)
            .where(Submissions.applicationId.in_(app_ids))
            .order_by(Submissions.submittedAt.asc(), Submissions.id.asc())
        ).all():
            submissions_by_app[submission_row.applicationId].append(submission_row)

        reviews = session.execute(
            select(
                Reviews.id,
                Reviews.applicationId,
                Reviews.stageKind,
                Reviews.comment,
                Reviews.assignedAt,
                Reviews.releasedAt,
                Users.firstName,
                Users.lastName,
                Users.telegramUsername,
                Users.email,
            )
            .join(Users, Users.id == Reviews.reviewerId)
            .where(Reviews.applicationId.in_(app_ids))
            .order_by(Reviews.id.asc())
        ).all()
        for review in reviews:
            reviews_by_app[review.applicationId].append(review)
        review_ids = [review.id for review in reviews]
        if review_ids:
            for score_row in session.execute(
                select(
                    ReviewScores.reviewId,
                    ReviewScores.score,
                    ReviewScores.comment,
                    Criteria.title,
                    Criteria.maxScore,
                )
                .join(Criteria, Criteria.id == ReviewScores.criterionId)
                .where(ReviewScores.reviewId.in_(review_ids))
                .order_by(ReviewScores.id.asc())
            ).all():
                scores_by_review[score_row.reviewId].append(score_row)
            for marker_row in session.execute(
                select(ReviewMarkers.reviewId, ReviewMarkers.note, Markers.title)
                .join(Markers, Markers.id == ReviewMarkers.markerId)
                .where(ReviewMarkers.reviewId.in_(review_ids))
                .order_by(ReviewMarkers.id.asc())
            ).all():
                markers_by_review[marker_row.reviewId].append(marker_row)

        for decision_row in session.execute(
            select(
                StageDecisions.applicationId,
                StageDecisions.stageKind,
                StageDecisions.outcome,
                StageDecisions.decidedAt,
                StageDecisions.publishedAt,
                Users.id.label("decided_by_id"),
                Users.firstName,
                Users.lastName,
                Users.telegramUsername,
                Users.email,
            )
            .outerjoin(Users, Users.id == StageDecisions.decidedById)
            .where(StageDecisions.applicationId.in_(app_ids))
        ).all():
            decisions_by_app[decision_row.applicationId].append(decision_row)

        for invite_row in session.execute(
            select(
                AssessmentInvites.applicationId,
                AssessmentInvites.invitedAt,
                AssessmentInvites.attended,
                AssessmentInvites.reserveQueued,
                AssessmentInvites.reserveOffered,
                AssessmentInvites.answer,
                AssessmentSessions.title,
                AssessmentSessions.building,
                AssessmentSessions.room,
                AssessmentSessions.startsAt,
                AssessmentSessions.reserve,
            )
            .join(AssessmentSessions, AssessmentSessions.id == AssessmentInvites.sessionId)
            .where(AssessmentInvites.applicationId.in_(app_ids))
        ).all():
            invites_by_app[invite_row.applicationId] = invite_row

        for member_row in session.execute(
            select(
                AssessmentMembers.applicationId,
                AssessmentGroups.title,
                AssessmentGroups.building,
                AssessmentGroups.room,
                AssessmentGroups.startsAt,
            )
            .join(AssessmentGroups, AssessmentGroups.id == AssessmentMembers.groupId)
            .where(AssessmentMembers.applicationId.in_(app_ids))
        ).all():
            members_by_app[member_row.applicationId] = member_row

        for task_note_row in session.execute(
            select(
                AssessmentTaskNotes.applicationId,
                AssessmentTaskNotes.text,
                AssessmentTasks.title,
                Users.firstName,
                Users.lastName,
                Users.telegramUsername,
                Users.email,
            )
            .join(AssessmentTasks, AssessmentTasks.id == AssessmentTaskNotes.taskId)
            .join(Users, Users.id == AssessmentTaskNotes.authorId)
            .where(AssessmentTaskNotes.applicationId.in_(app_ids))
        ).all():
            task_notes_by_app[task_note_row.applicationId].append(task_note_row)

        bookings = session.execute(
            select(
                InterviewBookings.applicationId,
                InterviewBookings.slotId,
                InterviewBookings.createdAt,
                InterviewBookings.cancelledAt,
                InterviewSlots.startsAt,
                InterviewSlots.endsAt,
                InterviewSlots.location,
                InterviewSlots.room,
            )
            .join(InterviewSlots, InterviewSlots.id == InterviewBookings.slotId)
            .where(InterviewBookings.applicationId.in_(app_ids))
            .order_by(InterviewBookings.createdAt.asc(), InterviewBookings.id.asc())
        ).all()
        for booking in bookings:
            bookings_by_app[booking.applicationId].append(booking)
        slot_ids = sorted({booking.slotId for booking in bookings})
        if slot_ids:
            for interviewer_row in session.execute(
                select(
                    SlotInterviewers.slotId,
                    Users.firstName,
                    Users.lastName,
                    Users.telegramUsername,
                    Users.email,
                )
                .join(Users, Users.id == SlotInterviewers.userId)
                .where(SlotInterviewers.slotId.in_(slot_ids))
            ).all():
                interviewers_by_slot[interviewer_row.slotId].append(interviewer_row)

        for interview_note_row in session.execute(
            select(
                InterviewNotes.applicationId,
                InterviewNotes.note,
                InterviewQuestions.block,
                InterviewQuestions.text,
                Users.firstName,
                Users.lastName,
                Users.telegramUsername,
                Users.email,
            )
            .join(InterviewQuestions, InterviewQuestions.id == InterviewNotes.questionId)
            .join(Users, Users.id == InterviewNotes.authorId)
            .where(InterviewNotes.applicationId.in_(app_ids))
        ).all():
            interview_notes_by_app[interview_note_row.applicationId].append(interview_note_row)

        for comment_row in session.execute(
            select(
                FinalDecisionComments.applicationId,
                FinalDecisionComments.body,
                FinalDecisionComments.createdAt,
                Users.id.label("author_id"),
                Users.firstName,
                Users.lastName,
                Users.telegramUsername,
                Users.email,
            )
            .outerjoin(Users, Users.id == FinalDecisionComments.authorId)
            .where(FinalDecisionComments.applicationId.in_(app_ids))
            .order_by(FinalDecisionComments.createdAt.asc())
        ).all():
            comments_by_app[comment_row.applicationId].append(comment_row)

    book = workbook if workbook is not None else create_workbook()

    def full_name(app: Any) -> str:
        return _full_name(app.lastName, app.firstName, app.middleName)

    def display_from(row: Any, first: str, last: str) -> str:
        return _display(
            getattr(row, first),
            getattr(row, last),
            row.telegramUsername,
            row.email,
        )

    add_sheet(
        book,
        "Кандидаты",
        [
            "ID анкеты",
            "ФИО",
            "Статус анкеты",
            "Отправлена",
            "Факультет",
            "Курс",
            "Студбилет",
            "Телефон",
            "Telegram",
            "Telegram ID",
            "Почта",
            "Логин",
            "Статус аккаунта",
            "Явка ЦО",
            "Ответ на ЦО",
            "Собес: дата и время",
            "Корпус собеса",
            "Перезаписей",
        ],
        [
            [
                app.id,
                full_name(app),
                _val(app.status),
                _when(app.submittedAt),
                app.faculty,
                app.course,
                app.app_student_id if app.app_student_id is not None else app.user_student_id,
                app.phone,
                f"@{app.telegramUsername}" if app.telegramUsername else "",
                app.telegramId,
                app.email,
                app.login,
                _val(app.user_status),
                "Да" if invites_by_app.get(app.id) and invites_by_app[app.id].attended else "Нет",
                _val(invites_by_app[app.id].answer)
                if invites_by_app.get(app.id) and invites_by_app[app.id].answer is not None
                else "",
                (
                    _when(active.startsAt)
                    if (active := next((b for b in bookings_by_app.get(app.id, []) if b.cancelledAt is None), None))
                    else ""
                ),
                active.location if active else None,
                app.interviewReschedulesUsed,
            ]
            for app in applications
        ],
        detail=True,
    )

    add_sheet(
        book,
        "Ответы анкеты",
        ["ID анкеты", "ФИО", "Этап", "Раздел", "№", "Вопрос", "Ответ"],
        [
            [
                app.id,
                full_name(app),
                _val(answer.stageKind),
                answer.section,
                answer.order,
                answer.label,
                json_value(answer.value),
            ]
            for app in applications
            for answer in answers_by_app.get(app.id, [])
        ],
        detail=True,
    )

    add_sheet(
        book,
        "Домашние задания",
        ["ID анкеты", "ФИО", "Этап", "Текст или ссылка", "Файл", "Отправлено", "Заменено"],
        [
            [
                app.id,
                full_name(app),
                _val(submission.stageKind),
                submission.text,
                submission.filename,
                _when(submission.submittedAt),
                _when(submission.replacedAt),
            ]
            for app in applications
            for submission in submissions_by_app.get(app.id, [])
        ],
        detail=True,
    )

    score_rows: list[list[Any]] = []
    for app in applications:
        for review in reviews_by_app.get(app.id, []):
            scores = scores_by_review.get(review.id) or [None]
            for score in scores:
                score_rows.append(
                    [
                        app.id,
                        full_name(app),
                        _val(review.stageKind),
                        display_from(review, "firstName", "lastName"),
                        score.title if score is not None else None,
                        score.score if score is not None else None,
                        score.maxScore if score is not None else None,
                        score.comment if score is not None else None,
                        review.comment,
                        _when(review.assignedAt),
                        _when(review.releasedAt),
                    ]
                )
    add_sheet(
        book,
        "Оценки",
        [
            "ID анкеты",
            "ФИО",
            "Этап",
            "Мастер",
            "Критерий",
            "Балл",
            "Максимум",
            "Комментарий к критерию",
            "Общий комментарий",
            "Назначено",
            "Освобождено",
        ],
        score_rows,
        detail=True,
    )

    add_sheet(
        book,
        "Маркеры",
        ["ID анкеты", "ФИО", "Этап", "Мастер", "Маркер", "Комментарий"],
        [
            [
                app.id,
                full_name(app),
                _val(review.stageKind),
                display_from(review, "firstName", "lastName"),
                marker.title,
                marker.note,
            ]
            for app in applications
            for review in reviews_by_app.get(app.id, [])
            for marker in markers_by_review.get(review.id, [])
        ],
        detail=True,
    )

    add_sheet(
        book,
        "ЦО",
        [
            "ID анкеты",
            "ФИО",
            "Приглашение",
            "Ответ",
            "Явка",
            "Резервная очередь",
            "Резерв предложен",
            "Сбор",
            "Время сбора",
            "Корпус",
            "Аудитория",
            "Подгруппа",
            "Время подгруппы",
            "Корпус подгруппы",
        ],
        [
            [
                app.id,
                full_name(app),
                _when(invite.invitedAt) if invite else "",
                _val(invite.answer) if invite and invite.answer is not None else None,
                "Да" if invite and invite.attended else "Нет",
                "Да" if invite and invite.reserveQueued else "Нет",
                "Да" if invite and invite.reserveOffered else "Нет",
                invite.title if invite else None,
                _when(invite.startsAt) if invite else "",
                invite.building if invite else None,
                invite.room if invite else None,
                member.title if member else None,
                _when(member.startsAt) if member else "",
                member.building if member else None,
            ]
            for app in applications
            for invite in [invites_by_app.get(app.id)]
            for member in [members_by_app.get(app.id)]
        ],
        detail=True,
    )

    add_sheet(
        book,
        "Комментарии ЦО",
        ["ID анкеты", "ФИО", "Задание", "Эксперт", "Комментарий"],
        [
            [
                app.id,
                full_name(app),
                note.title,
                _display(note.firstName, note.lastName, note.telegramUsername, note.email),
                note.text,
            ]
            for app in applications
            for note in task_notes_by_app.get(app.id, [])
        ],
        detail=True,
    )

    interview_rows: list[list[Any]] = []
    for app in applications:
        for booking in bookings_by_app.get(app.id, []):
            interviewers = interviewers_by_slot.get(booking.slotId) or [None]
            for interviewer in interviewers:
                interview_rows.append(
                    [
                        app.id,
                        full_name(app),
                        _when(booking.startsAt),
                        _when(booking.endsAt),
                        booking.location,
                        booking.room,
                        (
                            _display(
                                interviewer.firstName,
                                interviewer.lastName,
                                interviewer.telegramUsername,
                                interviewer.email,
                            )
                            if interviewer is not None
                            else ""
                        ),
                        _when(booking.createdAt),
                        _when(booking.cancelledAt),
                    ]
                )
    add_sheet(
        book,
        "Собеседования",
        ["ID анкеты", "ФИО", "Дата и время", "Конец", "Корпус", "Аудитория", "Мастер", "Записан", "Отменён"],
        interview_rows,
        detail=True,
    )

    add_sheet(
        book,
        "Комментарии собесов",
        ["ID анкеты", "ФИО", "Блок", "Вопрос", "Мастер", "Комментарий"],
        [
            [
                app.id,
                full_name(app),
                note.block,
                note.text,
                _display(note.firstName, note.lastName, note.telegramUsername, note.email),
                note.note,
            ]
            for app in applications
            for note in interview_notes_by_app.get(app.id, [])
        ],
        detail=True,
    )

    add_sheet(
        book,
        "Решения",
        ["ID анкеты", "ФИО", "Этап", "Решение", "Кто принял", "Принято", "Опубликовано"],
        [
            [
                app.id,
                full_name(app),
                _val(decision.stageKind),
                _val(decision.outcome),
                (
                    _display(
                        decision.firstName,
                        decision.lastName,
                        decision.telegramUsername,
                        decision.email,
                    )
                    if decision.decided_by_id is not None
                    else ""
                ),
                _when(decision.decidedAt),
                _when(decision.publishedAt),
            ]
            for app in applications
            for decision in decisions_by_app.get(app.id, [])
        ],
        detail=True,
    )

    add_sheet(
        book,
        "Комментарии итогов",
        ["ID анкеты", "ФИО", "Организатор", "Комментарий", "Добавлен"],
        [
            [
                app.id,
                full_name(app),
                (
                    _display(
                        comment.firstName,
                        comment.lastName,
                        comment.telegramUsername,
                        comment.email,
                    )
                    if comment.author_id is not None
                    else "Организатор"
                ),
                comment.body,
                _when(comment.createdAt),
            ]
            for app in applications
            for comment in comments_by_app.get(app.id, [])
        ],
        detail=True,
    )

    buffer = BytesIO()
    book.save(buffer)
    return {"bytes": buffer.getvalue(), "candidates": len(applications)}
