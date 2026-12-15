"""Начальные данные платформы.

Порт prisma/seed.ts: всё создаётся только если ещё не существует, поэтому
правки из админки повторный запуск не перезаписывает. Данные анкеты, критериев,
вопросов и заданий выгружены из исходных TS-модулей в JSON (см. data/).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.permissions import PERMISSION_GROUPS, PERMISSION_KEYS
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

DATA = Path(__file__).parent / "data"

STAGES = [
    ("APPLICATION", "Анкета", 1),
    ("HOMEWORK", "Домашнее задание", 2),
    ("ASSESSMENT", "Центр оценки", 3),
    ("INTERVIEW", "Собеседование", 4),
    ("RESULTS", "Итоги", 5),
]

_SELECTION = tuple(
    permission.key for group in PERMISSION_GROUPS if group.key == "selection" for permission in group.permissions
)

ROLES = [
    {
        "slug": "master",
        "name": "Мастер отбора",
        "description": "Проверяет назначенные анкеты и отвечает кандидатам.",
        "color": "#6152ff",
        "priority": 10,
        "permissions": ["applications.review", "messages.reply"],
    },
    {
        "slug": "lead",
        "name": "Главный организатор",
        "description": "Ведёт отбор целиком: этапы, распределение, решения, команда.",
        "color": "#d9f99d",
        "priority": 50,
        "permissions": [
            *_SELECTION,
            "users.manage",
            "notifications.broadcast",
            "content.manage",
            "dashboards.view",
            "audit.view",
        ],
    },
    {
        "slug": "admin",
        "name": "Тех.админ",
        "description": "Все права, включая настройку ролей.",
        "color": "#16161d",
        "priority": 100,
        "permissions": list(PERMISSION_KEYS),
    },
]

EVALUATED_STAGES = ("APPLICATION", "HOMEWORK", "ASSESSMENT", "INTERVIEW")


def load(name: str) -> Any:
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _exists(session: Session, model: type[Any], *conditions: Any) -> bool:
    return session.execute(select(func.count()).select_from(model).where(*conditions)).scalar_one() > 0


def run_seed(session: Session, owner_email: str | None = None) -> dict[str, int]:
    created = {
        "roles": 0,
        "seasons": 0,
        "stages": 0,
        "questions": 0,
        "sections": 0,
        "criteria": 0,
        "markers": 0,
        "quiz": 0,
        "interview": 0,
        "tasks": 0,
        "owner": 0,
    }

    for role in ROLES:
        if not _exists(session, Roles, Roles.slug == role["slug"]):
            session.add(Roles(isSystem=True, **role))
            created["roles"] += 1
    session.flush()

    season = session.execute(select(Seasons).where(Seasons.slug == "sha-2026")).scalar_one_or_none()
    if season is None:
        season = Seasons(slug="sha-2026", title="Школа Актива 2026", year=2026, isCurrent=True)
        session.add(season)
        session.flush()
        created["seasons"] += 1

    for kind, title, order in STAGES:
        if not _exists(session, Stages, Stages.seasonId == season.id, Stages.kind == kind):
            session.add(Stages(seasonId=season.id, kind=kind, title=title, order=order))
            created["stages"] += 1
    session.flush()

    portrait = load("portrait")

    if not _exists(
        session, FormQuestions, FormQuestions.seasonId == season.id, FormQuestions.stageKind == "APPLICATION"
    ):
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
            created["questions"] += 1

    if not _exists(session, FormSections, FormSections.seasonId == season.id, FormSections.stageKind == "APPLICATION"):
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
            created["sections"] += 1
    session.flush()

    for stage_kind in EVALUATED_STAGES:
        if not _exists(session, Criteria, Criteria.seasonId == season.id, Criteria.stageKind == stage_kind):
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
                created["criteria"] += 1
        if not _exists(session, Markers, Markers.seasonId == season.id, Markers.stageKind == stage_kind):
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
                created["markers"] += 1
    session.flush()

    if not _exists(session, QuizQuestions, QuizQuestions.seasonId == season.id):
        for index, question in enumerate(load("quiz_questions"), start=1):
            session.add(
                QuizQuestions(
                    seasonId=season.id,
                    order=index,
                    text=question["text"],
                    options=question["options"],
                    correct=question["correct"],
                    isActive=True,
                )
            )
            created["quiz"] += 1

    if not _exists(session, InterviewQuestions, InterviewQuestions.seasonId == season.id):
        for index, question in enumerate(load("interview_questions"), start=1):
            session.add(
                InterviewQuestions(
                    seasonId=season.id,
                    order=index,
                    block=question["block"],
                    text=question["text"],
                    intro=question.get("intro", False),
                )
            )
            created["interview"] += 1

    if not _exists(session, AssessmentTasks, AssessmentTasks.seasonId == season.id):
        for index, title in enumerate(load("assessment_tasks"), start=1):
            session.add(AssessmentTasks(seasonId=season.id, order=index, title=title))
            created["tasks"] += 1
    session.flush()

    email = normalize_email(owner_email) if owner_email and owner_email.strip() else None
    if email:
        owner = session.execute(select(Users).where(Users.email == email)).scalar_one_or_none()
        if owner is None:
            session.add(Users(email=email, isOwner=True))
            created["owner"] += 1
        elif not owner.isOwner:
            owner.isOwner = True
    session.flush()
    return created
