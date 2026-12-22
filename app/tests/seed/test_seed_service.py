from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.seed import run_seed
from app.domain.seed.service import SeedError, SeedService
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
from app.tests.seed.snapshot import seed_snapshot

EXPECTED = Path(__file__).parent / "data" / "expected_seed.json"
OWNER = "owner@example.test"


def counts(session: Session) -> dict[str, int]:
    return {
        "roles": int(session.execute(select(func.count()).select_from(Roles)).scalar_one()),
        "seasons": int(session.execute(select(func.count()).select_from(Seasons)).scalar_one()),
        "stages": int(session.execute(select(func.count()).select_from(Stages)).scalar_one()),
        "sections": int(session.execute(select(func.count()).select_from(FormSections)).scalar_one()),
        "questions": int(session.execute(select(func.count()).select_from(FormQuestions)).scalar_one()),
        "criteria": int(session.execute(select(func.count()).select_from(Criteria)).scalar_one()),
        "markers": int(session.execute(select(func.count()).select_from(Markers)).scalar_one()),
        "quiz": int(session.execute(select(func.count()).select_from(QuizQuestions)).scalar_one()),
        "interview": int(session.execute(select(func.count()).select_from(InterviewQuestions)).scalar_one()),
        "tasks": int(session.execute(select(func.count()).select_from(AssessmentTasks)).scalar_one()),
        "users": int(session.execute(select(func.count()).select_from(Users)).scalar_one()),
    }


def test_seed_matches_reference_and_is_idempotent(db: Session) -> None:
    first = run_seed(db, owner_email=OWNER)
    assert first == {
        "roles": 3,
        "seasons": 1,
        "stages": 5,
        "questions": 18,
        "sections": 6,
        "criteria": 25,
        "markers": 14,
        "quiz": 10,
        "interview": 26,
        "tasks": 4,
        "owner": 1,
    }
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    assert seed_snapshot(db) == expected
    before = counts(db)
    assert before == {
        "roles": 3,
        "seasons": 1,
        "stages": 5,
        "sections": 6,
        "questions": 18,
        "criteria": 25,
        "markers": 14,
        "quiz": 10,
        "interview": 26,
        "tasks": 4,
        "users": 1,
    }

    second = run_seed(db, owner_email=OWNER)
    assert all(value == 0 for value in second.values())
    assert counts(db) == before
    assert seed_snapshot(db) == expected
    owner = db.execute(select(Users).where(Users.email == OWNER)).scalar_one()
    assert owner.isOwner is True


def test_seed_methods_are_individually_idempotent(db: Session) -> None:
    service = SeedService(db, OWNER)
    season = service.season()
    assert season.slug == "sha-2026"
    assert service.season().id == season.id
    assert service.roles() == 3
    assert service.roles() == 0
    assert service.stages() == 5
    assert service.stages() == 0
    assert service.application_form() == {"questions": 18, "sections": 6}
    assert service.application_form() == {"questions": 0, "sections": 0}
    assert service.criteria() == {"criteria": 25, "markers": 14}
    assert service.criteria() == {"criteria": 0, "markers": 0}
    assert service.quiz() == 10
    assert service.quiz() == 0
    assert service.interviews() == 26
    assert service.interviews() == 0
    assert service.assessment() == 4
    assert service.assessment() == 0
    assert service.owner() == 1
    assert service.owner() == 0
    snapshot = counts(db)
    assert snapshot["roles"] == 3 and snapshot["users"] == 1 and snapshot["quiz"] == 10


def test_seed_does_not_overwrite_admin_edits(db: Session) -> None:
    run_seed(db, owner_email=OWNER)
    role = db.execute(select(Roles).where(Roles.slug == "master")).scalar_one()
    role.name = "Своё имя роли"
    role.permissions = ["applications.review"]
    season = db.execute(select(Seasons).where(Seasons.slug == "sha-2026")).scalar_one()
    season.title = "Свой сезон"
    season.year = 2030
    stage = db.execute(select(Stages).where(Stages.seasonId == season.id, Stages.kind == "INTERVIEW")).scalar_one()
    stage.title = "Своё собеседование"
    stage.order = 99
    section = db.execute(select(FormSections).order_by(FormSections.order)).scalars().first()
    assert section is not None
    section.description = "Своё описание раздела"
    question = db.execute(select(FormQuestions).order_by(FormQuestions.order)).scalars().first()
    assert question is not None
    question.label = "Свой вопрос"
    criterion = db.execute(select(Criteria).order_by(Criteria.order)).scalars().first()
    assert criterion is not None
    criterion.description = "Своё описание критерия"
    marker = db.execute(select(Markers).order_by(Markers.order)).scalars().first()
    assert marker is not None
    marker.example = "Свой пример маркера"
    quiz = db.execute(select(QuizQuestions).order_by(QuizQuestions.order)).scalars().first()
    assert quiz is not None
    quiz.text = "Свой вопрос теста"
    interview = db.execute(select(InterviewQuestions).order_by(InterviewQuestions.order)).scalars().first()
    assert interview is not None
    interview.text = "Свой вопрос собеса"
    task = db.execute(select(AssessmentTasks).order_by(AssessmentTasks.order)).scalars().first()
    assert task is not None
    task.title = "Своё задание ЦО"
    db.flush()

    second = run_seed(db, owner_email=OWNER)
    assert all(value == 0 for value in second.values())
    db.refresh(role)
    assert role.name == "Своё имя роли"
    assert list(role.permissions or []) == ["applications.review"]
    db.refresh(season)
    assert season.title == "Свой сезон" and season.year == 2030
    db.refresh(stage)
    assert stage.title == "Своё собеседование" and stage.order == 99
    db.refresh(section)
    assert section.description == "Своё описание раздела"
    db.refresh(question)
    assert question.label == "Свой вопрос"
    db.refresh(criterion)
    assert criterion.description == "Своё описание критерия"
    db.refresh(marker)
    assert marker.example == "Свой пример маркера"
    db.refresh(quiz)
    assert quiz.text == "Свой вопрос теста"
    db.refresh(interview)
    assert interview.text == "Свой вопрос собеса"
    db.refresh(task)
    assert task.title == "Своё задание ЦО"


def test_seed_requires_owner_and_does_nothing_without_it(db: Session) -> None:
    with pytest.raises(SeedError):
        run_seed(db)
    with pytest.raises(SeedError):
        run_seed(db, owner_email="   ")
    assert counts(db)["roles"] == 0 and counts(db)["seasons"] == 0 and counts(db)["users"] == 0
    service = SeedService(db, None)
    with pytest.raises(SeedError):
        service.owner()


def test_seed_owner_promotes_existing_and_normalizes_email(db: Session) -> None:
    existing = Users(email=OWNER, isOwner=False)
    db.add(existing)
    db.flush()
    assert run_seed(db, owner_email=f"  {OWNER.upper()}  ")["owner"] == 0
    db.refresh(existing)
    assert existing.isOwner is True
    owners = list(db.execute(select(Users).where(Users.email == OWNER)).scalars().all())
    assert len(owners) == 1
    assert run_seed(db, owner_email=OWNER)["owner"] == 0
    assert len(db.execute(select(Users).where(Users.email == OWNER)).scalars().all()) == 1
