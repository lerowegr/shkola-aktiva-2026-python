"""Снимок сида по естественным ключам — для сверки A/B и эталона."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AssessmentTasks,
    Criteria,
    FormQuestions,
    FormSections,
    InterviewQuestions,
    Markers,
    QuizQuestions,
    Roles,
    Seasons,
    Stages,
    Users,
)


def _value(item: object) -> str | None:
    if item is None:
        return None
    return str(item.value) if hasattr(item, "value") else str(item)


def seed_snapshot(session: Session) -> dict[str, Any]:
    role_rows = session.execute(select(Roles)).scalars().all()
    season_rows = session.execute(select(Seasons)).scalars().all()
    season_slug = {row.id: row.slug for row in season_rows}

    roles = {
        row.slug: {
            "name": row.name,
            "description": row.description,
            "color": row.color,
            "priority": int(row.priority),
            "isSystem": bool(row.isSystem),
            "permissions": list(row.permissions or []),
        }
        for row in sorted(role_rows, key=lambda item: item.slug)
    }
    seasons = {
        row.slug: {"title": row.title, "year": int(row.year), "isCurrent": bool(row.isCurrent)}
        for row in sorted(season_rows, key=lambda item: item.slug)
    }

    stages: dict[str, dict[str, Any]] = {}
    for stage_row in session.execute(select(Stages)).scalars().all():
        slug = season_slug.get(stage_row.seasonId, stage_row.seasonId)
        stages.setdefault(slug, {})[_value(stage_row.kind) or ""] = {
            "title": stage_row.title,
            "order": int(stage_row.order),
            "mode": _value(stage_row.mode),
        }

    sections: dict[str, dict[str, dict[str, Any]]] = {}
    for section_row in session.execute(select(FormSections)).scalars().all():
        slug = season_slug.get(section_row.seasonId, section_row.seasonId)
        sections.setdefault(slug, {}).setdefault(_value(section_row.stageKind) or "", {})[section_row.title] = {
            "order": int(section_row.order),
            "description": section_row.description,
            "homework": bool(section_row.homework),
        }

    questions: dict[str, dict[str, dict[str, Any]]] = {}
    for question_row in session.execute(select(FormQuestions)).scalars().all():
        slug = season_slug.get(question_row.seasonId, question_row.seasonId)
        questions.setdefault(slug, {}).setdefault(_value(question_row.stageKind) or "", {})[str(question_row.order)] = {
            "section": question_row.section,
            "type": _value(question_row.type),
            "label": question_row.label,
            "help": question_row.help,
            "required": bool(question_row.required),
            "options": list(question_row.options or []),
            "maxLength": question_row.maxLength,
            "minLength": question_row.minLength,
            "format": _value(question_row.format),
        }

    criteria: dict[str, dict[str, dict[str, Any]]] = {}
    for criterion_row in session.execute(select(Criteria)).scalars().all():
        slug = season_slug.get(criterion_row.seasonId, criterion_row.seasonId)
        criteria.setdefault(slug, {}).setdefault(_value(criterion_row.stageKind) or "", {})[
            str(criterion_row.order)
        ] = {
            "title": criterion_row.title,
            "badge": criterion_row.badge,
            "description": criterion_row.description,
            "indicators": criterion_row.indicators,
            "examples": criterion_row.examples,
            "maxScore": int(criterion_row.maxScore),
            "levels": criterion_row.levels,
        }

    markers: dict[str, dict[str, dict[str, Any]]] = {}
    for marker_row in session.execute(select(Markers)).scalars().all():
        slug = season_slug.get(marker_row.seasonId, marker_row.seasonId)
        markers.setdefault(slug, {}).setdefault(_value(marker_row.stageKind) or "", {})[str(marker_row.order)] = {
            "title": marker_row.title,
            "example": marker_row.example,
        }

    quiz: dict[str, dict[str, Any]] = {}
    for quiz_row in session.execute(select(QuizQuestions)).scalars().all():
        slug = season_slug.get(quiz_row.seasonId, quiz_row.seasonId)
        quiz.setdefault(slug, {})[str(quiz_row.order)] = {
            "text": quiz_row.text,
            "options": list(quiz_row.options or []),
            "correct": int(quiz_row.correct),
            "isActive": bool(quiz_row.isActive),
        }

    interviews: dict[str, dict[str, Any]] = {}
    for interview_row in session.execute(select(InterviewQuestions)).scalars().all():
        slug = season_slug.get(interview_row.seasonId, interview_row.seasonId)
        interviews.setdefault(slug, {})[str(interview_row.order)] = {
            "block": interview_row.block,
            "text": interview_row.text,
            "intro": bool(interview_row.intro),
        }

    tasks: dict[str, dict[str, Any]] = {}
    for task_row in session.execute(select(AssessmentTasks)).scalars().all():
        slug = season_slug.get(task_row.seasonId, task_row.seasonId)
        tasks.setdefault(slug, {})[str(task_row.order)] = {
            "title": task_row.title,
            "active": bool(task_row.active),
        }

    users = {
        user_row.email: {"isOwner": bool(user_row.isOwner)}
        for user_row in session.execute(select(Users)).scalars().all()
        if user_row.email
    }
    return {
        "roles": roles,
        "seasons": seasons,
        "stages": stages,
        "form_sections": sections,
        "form_questions": questions,
        "criteria": criteria,
        "markers": markers,
        "quiz_questions": quiz,
        "interview_questions": interviews,
        "assessment_tasks": tasks,
        "users": users,
    }


def compare_snapshots(source: dict[str, Any], target: dict[str, Any]) -> list[str]:
    """Вернуть различия по наборам естественных ключей (пусто — совпали)."""
    problems: list[str] = []
    for key in source:
        if source[key] == target.get(key):
            continue
        left, right = source[key], target.get(key)
        if isinstance(left, dict) and isinstance(right, dict):
            for item_key in sorted(set(left) | set(right)):
                if left.get(item_key) != right.get(item_key):
                    problems.append(f"{key}[{item_key}]: {left.get(item_key)!r} != {right.get(item_key)!r}")
        else:
            problems.append(f"{key}: {left!r} != {right!r}")
    for key in target:
        if key not in source:
            problems.append(f"лишний набор {key}")
    return problems
