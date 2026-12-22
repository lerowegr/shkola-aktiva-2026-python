"""Перенос портрета участника ША'26 на сайт.

Порт scripts/apply-portrait.ts: критерии и маркеры анкеты, ДЗ, ЦО и
собеседования, вопросы и разделы анкеты, сценарий собеседования. Входной
xlsx не входит в репозиторий: файл проверяется openpyxl, а значения
портрета хранятся в app/domain/seed/data (они выгружены из тех же таблиц).
Команда отказывает целиком, если в текущем сезоне уже есть оценки, маркеры,
ответы анкеты или заметки собеседования.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook  # type: ignore[import-untyped]
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.core.audit import write_audit
from app.domain.legacy.errors import LegacyError
from app.domain.seed.service import EVALUATED_STAGES, SEED_LOCK
from app.domain.seed.service import load as load_seed_data
from app.models import (
    Answers,
    Applications,
    Criteria,
    FormQuestions,
    FormSections,
    InterviewNotes,
    InterviewQuestions,
    Markers,
    ReviewMarkers,
    ReviewScores,
    Seasons,
    Submissions,
)


def _check_workbook(xlsx_path: str | Path) -> list[str]:
    path = Path(xlsx_path)
    if not path.is_file():
        raise LegacyError(f"Файл xlsx не найден: {path}")
    try:
        workbook = load_workbook(filename=path, read_only=True, data_only=True)
    except Exception as error:  # openpyxl бросает разные типы для битого файла
        raise LegacyError(f"Не удалось открыть xlsx: {error}") from error
    try:
        names = list(workbook.sheetnames)
    finally:
        workbook.close()
    if not names:
        raise LegacyError("В xlsx нет ни одного листа.")
    return names


def _guard_counts(session: Session, season_id: str) -> dict[str, int]:
    scores = session.execute(
        select(func.count())
        .select_from(ReviewScores)
        .join(Criteria, Criteria.id == ReviewScores.criterionId)
        .where(Criteria.seasonId == season_id)
    ).scalar_one()
    markers = session.execute(
        select(func.count())
        .select_from(ReviewMarkers)
        .join(Markers, Markers.id == ReviewMarkers.markerId)
        .where(Markers.seasonId == season_id)
    ).scalar_one()
    answers = session.execute(
        select(func.count())
        .select_from(Answers)
        .join(Applications, Applications.id == Answers.applicationId)
        .where(Applications.seasonId == season_id)
    ).scalar_one()
    submissions = session.execute(
        select(func.count())
        .select_from(Submissions)
        .join(Applications, Applications.id == Submissions.applicationId)
        .where(Applications.seasonId == season_id)
    ).scalar_one()
    interview_notes = session.execute(
        select(func.count())
        .select_from(InterviewNotes)
        .join(InterviewQuestions, InterviewQuestions.id == InterviewNotes.questionId)
        .where(InterviewQuestions.seasonId == season_id)
    ).scalar_one()
    return {
        "scores": int(scores),
        "markers": int(markers),
        "answers": int(answers),
        "submissions": int(submissions),
        "interview_notes": int(interview_notes),
    }


def apply_portrait(
    session: Session,
    xlsx_path: str | Path,
    *,
    dry_run: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Применить портрет на текущий сезон, если данных оценки/ответов ещё нет."""
    _check_workbook(xlsx_path)
    season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True)).limit(1)).scalar_one_or_none()
    if season is None:
        raise LegacyError("Нет текущего сезона — сначала выполните seed.")

    session.execute(text(f"SELECT pg_advisory_xact_lock({SEED_LOCK})"))
    locked = _guard_counts(session, season.id)
    if any(locked.values()):
        raise LegacyError(
            "Портрет не применён: в сезоне уже есть данные оценки или ответы "
            f"(оценки {locked['scores']}, маркеры {locked['markers']}, "
            f"ответы {locked['answers']}, сданные ДЗ {locked['submissions']}, "
            f"заметки собеседования {locked['interview_notes']}). "
            "Правьте критерии и вопросы в админке."
        )

    portrait = load_seed_data("portrait")
    interview_questions = load_seed_data("interview_questions")
    counts: dict[str, int] = {
        "criteria": sum(len(portrait["criteria"][stage]) for stage in EVALUATED_STAGES),
        "markers": sum(len(portrait["markers"][stage]) for stage in EVALUATED_STAGES),
        "questions": len(portrait["questions"]),
        "sections": len(portrait["sections"]),
        "interview_questions": len(interview_questions),
    }
    if dry_run:
        return {**counts, "applied": 0}

    for stage_kind in EVALUATED_STAGES:
        session.execute(delete(Criteria).where(Criteria.seasonId == season.id, Criteria.stageKind == stage_kind))
        session.execute(delete(Markers).where(Markers.seasonId == season.id, Markers.stageKind == stage_kind))
        for index, criterion in enumerate(portrait["criteria"][stage_kind], start=1):
            session.add(
                Criteria(
                    seasonId=season.id,
                    stageKind=stage_kind,
                    order=index,
                    title=criterion["title"],
                    badge=criterion.get("badge"),
                    description=criterion.get("description"),
                    indicators=criterion.get("indicators"),
                    examples=criterion.get("examples"),
                    maxScore=criterion["maxScore"],
                    levels=criterion["levels"],
                )
            )
        for index, marker in enumerate(portrait["markers"][stage_kind], start=1):
            session.add(
                Markers(
                    seasonId=season.id,
                    stageKind=stage_kind,
                    order=index,
                    title=marker["title"],
                    example=marker["example"],
                )
            )

    session.execute(
        delete(FormQuestions).where(FormQuestions.seasonId == season.id, FormQuestions.stageKind == "APPLICATION")
    )
    session.execute(
        delete(FormSections).where(FormSections.seasonId == season.id, FormSections.stageKind == "APPLICATION")
    )
    for index, section in enumerate(portrait["sections"], start=1):
        session.add(
            FormSections(
                seasonId=season.id,
                stageKind="APPLICATION",
                order=index,
                title=section["title"],
                description=section.get("description"),
                homework=section.get("homework", False),
            )
        )
    for index, question in enumerate(portrait["questions"], start=1):
        session.add(
            FormQuestions(
                seasonId=season.id,
                stageKind="APPLICATION",
                order=index,
                section=question["section"],
                type=question["type"],
                label=question["label"],
                help=question.get("help"),
                required=question.get("required", True),
                options=question.get("options", []),
                maxLength=question.get("maxLength"),
                minLength=question.get("minLength"),
                format=question.get("format"),
            )
        )

    session.execute(delete(InterviewQuestions).where(InterviewQuestions.seasonId == season.id))
    for index, question in enumerate(interview_questions, start=1):
        session.add(
            InterviewQuestions(
                seasonId=season.id,
                order=index,
                block=question["block"],
                text=question["text"],
                intro=question.get("intro", False),
            )
        )

    session.flush()
    write_audit(
        session,
        actor_id=None,
        action="form.portrait",
        entity_type="season",
        entity_id=season.id,
        meta={"season": season.title, **counts},
    )
    session.flush()
    return {**counts, "applied": 1}
