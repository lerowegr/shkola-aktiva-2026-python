from __future__ import annotations

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook  # type: ignore[import-untyped]
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from app.cli.main import app
from app.core.ids import new_cuid
from app.core.security.passwords import verify_password
from app.core.time import utcnow
from app.domain.legacy.errors import LegacyError
from app.domain.legacy.loadtest import loadtest_seed
from app.domain.quiz.store import load_candidate_test
from app.models import (
    Answers,
    Applications,
    AssessmentInvites,
    AssessmentSessions,
    AuditLogs,
    Criteria,
    FormQuestions,
    FormSections,
    InterviewQuestions,
    Markers,
    Notifications,
    QuizAttempts,
    QuizQuestions,
    Roles,
    Seasons,
    Sessions,
    SiteContents,
    Stages,
    TelegramLoginCodes,
    UserRoles,
    Users,
    Userstatus,
)

runner = CliRunner()
OWNER = "owner@example.test"


@contextmanager
def db(url: str) -> Iterator[Session]:
    engine = create_engine(url)
    session = Session(engine, expire_on_commit=False, autoflush=False)
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def invoke(url: str, args: list[str], *, input_text: str | None = None, env: dict[str, str] | None = None) -> Any:
    command = [*args, "--database-url", url]
    return runner.invoke(app, command, input=input_text, env=env)


def seed_cli(url: str) -> None:
    result = runner.invoke(app, ["seed"], env={"OWNER_EMAIL": OWNER})
    assert result.exit_code == 0, result.output


def make_user(session: Session, email: str, **kwargs: object) -> Users:
    values: dict[str, object] = {
        "id": new_cuid(),
        "email": email,
        "status": Userstatus.ACTIVE,
        "isOwner": False,
        "mustChangePassword": False,
        "updatedAt": utcnow(),
    }
    values.update(kwargs)
    user = Users(**values)
    session.add(user)
    session.flush()
    return user


def make_application(session: Session, user: Users, season: Seasons, **kwargs: object) -> Applications:
    values: dict[str, object] = {
        "id": new_cuid(),
        "seasonId": season.id,
        "userId": user.id,
        "status": "SUBMITTED",
        "lastName": user.lastName,
        "firstName": user.firstName,
        "updatedAt": utcnow(),
    }
    values.update(kwargs)
    row = Applications(**values)
    session.add(row)
    session.flush()
    return row


def test_seed_cli_owner_dry_run_idempotent_and_root_option(cli_env: str) -> None:
    missing = runner.invoke(app, ["seed", "--database-url", cli_env])
    assert missing.exit_code != 0
    assert "OWNER_EMAIL" in missing.output
    with db(cli_env) as session:
        assert session.execute(select(func.count()).select_from(Users)).scalar_one() == 0
        assert session.execute(select(func.count()).select_from(Roles)).scalar_one() == 0

    dry = runner.invoke(
        app,
        ["seed", "--dry-run", "--database-url", cli_env],
        env={"OWNER_EMAIL": OWNER},
    )
    assert dry.exit_code == 0, dry.output
    assert "откатаны" in dry.output
    with db(cli_env) as session:
        assert session.execute(select(func.count()).select_from(Seasons)).scalar_one() == 0
        assert session.execute(select(func.count()).select_from(Users)).scalar_one() == 0

    created = runner.invoke(app, ["seed", "--database-url", cli_env], env={"OWNER_EMAIL": OWNER})
    assert created.exit_code == 0, created.output
    assert "roles=3" in created.output and "questions=18" in created.output
    with db(cli_env) as session:
        assert session.execute(select(func.count()).select_from(QuizQuestions)).scalar_one() == 10
        assert session.execute(select(func.count()).select_from(InterviewQuestions)).scalar_one() == 26
        owner = session.execute(select(Users).where(Users.email == OWNER)).scalar_one()
        assert owner.isOwner is True

    again = runner.invoke(app, ["seed", "--database-url", cli_env], env={"OWNER_EMAIL": OWNER})
    assert again.exit_code == 0
    assert "roles=0" in again.output and "seasons=0" in again.output and "owner=0" in again.output

    # Общий --database-url до подкоманды тоже работает.
    root_option = runner.invoke(app, ["--database-url", cli_env, "seed"], env={"OWNER_EMAIL": OWNER})
    assert root_option.exit_code == 0, root_option.output
    assert "roles=0" in root_option.output


def test_user_password_by_login_and_email(cli_env: str) -> None:
    seed_cli(cli_env)
    with db(cli_env) as session:
        user = make_user(
            session,
            "ivan@example.test",
            login="ivan",
            passwordHash="old",
            firstName="Иван",
            lastName="Петров",
        )
        session.add(
            Sessions(
                id=new_cuid(),
                sessionToken="token-1",
                userId=user.id,
                expires=utcnow() + timedelta(days=1),
            )
        )
        blocked = make_user(session, "blocked@example.test", status=Userstatus.BLOCKED)
        session.commit()
        user_id = user.id
        blocked_id = blocked.id

    result = invoke(cli_env, ["user-password", "Ivan", "--length", "16"])
    assert result.exit_code == 0, result.output
    match = re.search(r"Новый пароль для ivan: ([a-z2-9]+)", result.output)
    assert match is not None
    plain = match.group(1)
    assert len(plain) == 16
    with db(cli_env) as session:
        fetched_user = session.get(Users, user_id)
        assert fetched_user is not None and verify_password(plain, fetched_user.passwordHash)
        sessions_left = session.execute(
            select(func.count()).select_from(Sessions).where(Sessions.userId == user_id)
        ).scalar_one()
        assert sessions_left == 0
        audit = session.execute(select(AuditLogs).where(AuditLogs.action == "user.password_reset")).scalar_one()
        assert audit.entityId == user_id and audit.meta == {"via": "script"}
        assert session.get(Users, blocked_id) is not None

    blocked_result = invoke(cli_env, ["user-password", "blocked@example.test"])
    assert blocked_result.exit_code != 0 and "заблокирован" in blocked_result.output
    missing_result = invoke(cli_env, ["user-password", "nobody@example.test"])
    assert missing_result.exit_code != 0 and "Нет человека" in missing_result.output

    email_result = invoke(cli_env, ["user-password", OWNER, "--length", "8"])
    assert email_result.exit_code == 0, email_result.output
    assert "Новый пароль для " + OWNER in email_result.output


def test_demo_reset_protections_and_only_demo_local(cli_env: str, monkeypatch: pytest.MonkeyPatch) -> None:
    seed_cli(cli_env)
    no_mode = invoke(cli_env, ["demo-reset", "--yes"])
    assert no_mode.exit_code != 0 and "DEMO_MODE" in no_mode.output

    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("APP_ENV", "production")
    prod = invoke(cli_env, ["demo-reset", "--yes"])
    assert prod.exit_code != 0 and "--force" in prod.output

    monkeypatch.setenv("APP_ENV", "development")
    no_yes = invoke(cli_env, ["demo-reset"], input_text="")
    assert no_yes.exit_code != 0
    with db(cli_env) as session:
        assert session.execute(select(func.count()).select_from(Users)).scalar_one() == 1

    done = invoke(cli_env, ["demo-reset", "--yes"])
    assert done.exit_code == 0, done.output
    assert "организаторов 4" in done.output and "кандидатов 11" in done.output
    with db(cli_env) as session:
        users = session.execute(select(Users)).scalars().all()
        non_demo = [user.email for user in users if not (user.email or "").endswith("@demo.local")]
        assert non_demo == [OWNER]
        assert len([user for user in users if (user.email or "").endswith("@demo.local")]) == 15
        owner = session.execute(select(Users).where(Users.email == OWNER)).scalar_one()
        assert owner.isOwner is True
        assert session.execute(select(func.count()).select_from(UserRoles)).scalar_one() == 4
        assert session.execute(select(func.count()).select_from(SiteContents)).scalar_one() == 0

    repeated = invoke(cli_env, ["demo-reset", "--yes"])
    assert repeated.exit_code == 0
    with db(cli_env) as session:
        emails = set(session.execute(select(Users.email)).scalars().all())
        assert len(emails) == 16
        assert {email for email in emails if email and not email.endswith("@demo.local")} == {OWNER}

    # На production с --force и подтверждением команда разрешена.
    monkeypatch.setenv("APP_ENV", "production")
    forced = invoke(cli_env, ["demo-reset", "--yes", "--force"])
    assert forced.exit_code == 0, forced.output


def test_demo_applications_only_demo_local_and_idempotent(cli_env: str, monkeypatch: pytest.MonkeyPatch) -> None:
    seed_cli(cli_env)
    monkeypatch.setenv("DEMO_MODE", "true")
    no_yes = invoke(cli_env, ["demo-applications"], input_text="")
    assert no_yes.exit_code != 0
    with db(cli_env) as session:
        assert session.execute(select(func.count()).select_from(Users)).scalar_one() == 1

    result = invoke(cli_env, ["demo-applications", "--yes"])
    assert result.exit_code == 0, result.output
    assert "добавлено 8" in result.output and "Демо-тексты сайта записаны." in result.output
    with db(cli_env) as session:
        users = session.execute(select(Users)).scalars().all()
        emails = {user.email for user in users}
        assert len(emails) == 10  # owner + voronov + 8 кандидатов
        assert {email for email in emails if email and not email.endswith("@demo.local")} == {OWNER}
        assert "voronov@demo.local" in emails and "alina_sm@demo.local" in emails
        assert session.execute(select(func.count()).select_from(Answers)).scalar_one() > 0
        assert session.execute(select(func.count()).select_from(SiteContents)).scalar_one() == 1
        voronov = session.execute(select(Users).where(Users.email == "voronov@demo.local")).scalar_one()
        master = session.execute(select(Roles).where(Roles.slug == "master")).scalar_one()
        assert (
            session.execute(
                select(UserRoles).where(UserRoles.userId == voronov.id, UserRoles.roleId == master.id)
            ).scalar_one_or_none()
            is not None
        )

    again = invoke(cli_env, ["demo-applications", "--yes"])
    assert again.exit_code == 0
    assert "добавлено 0" in again.output
    with db(cli_env) as session:
        assert session.execute(select(func.count()).select_from(Users)).scalar_one() == 10
        assert session.execute(select(func.count()).select_from(Applications)).scalar_one() == 8

    monkeypatch.setenv("APP_ENV", "production")
    refused = invoke(cli_env, ["demo-applications", "--yes"])
    assert refused.exit_code != 0 and "--force" in refused.output


def test_import_bot_test_idempotent_source_bot_and_available(cli_env: str, tmp_path: Path) -> None:
    seed_cli(cli_env)
    dump = {
        "users": [
            {
                "telegram_user_id": 111,
                "telegram_username": "u1",
                "result": "score_4",
                "completed_at": "2026-10-01 12:00:00",
                "last_name": "Иванов",
                "first_name": "Иван",
                "middle_name": None,
                "course": "1",
                "faculty": "ЮФ",
                "student_id": "123",
                "phone": "+7 (900) 000-00-00",
                "total_ms": 50000,
            },
            {"telegram_user_id": 222, "result": "bad", "completed_at": "2026-10-01T12:00:00Z"},
            {"telegram_user_id": 111, "result": "score_4", "completed_at": "2026-10-02 12:00:00"},
        ],
        "answers": [
            {"telegram_user_id": 111, "q_index": 1, "correct": 0, "time_ms": 2300},
            {"telegram_user_id": 111, "q_index": 0, "correct": 1, "time_ms": 1200},
            {"telegram_user_id": 111, "q_index": 99, "correct": 1, "time_ms": 100},
        ],
    }
    export = tmp_path / "bot-export.json"
    export.write_text(json.dumps(dump, ensure_ascii=False), encoding="utf-8")

    dry = invoke(cli_env, ["import-bot-test", str(export), "--dry-run"])
    assert dry.exit_code == 0, dry.output
    assert "перенесено 1" in dry.output
    with db(cli_env) as session:
        assert session.execute(select(func.count()).select_from(QuizAttempts)).scalar_one() == 0

    result = invoke(cli_env, ["import-bot-test", str(export)])
    assert result.exit_code == 0, result.output
    assert "перенесено 1, пропущено 2" in result.output
    with db(cli_env) as session:
        attempts = session.execute(select(QuizAttempts)).scalars().all()
        assert len(attempts) == 1
        attempt = attempts[0]
        assert attempt.source == "BOT"
        assert attempt.telegramId == "111" and attempt.userId is None
        assert attempt.score == 4 and attempt.total == 10 and attempt.durationMs == 50000
        assert attempt.completedAt == datetime(2026, 10, 1, 12, 0)
        answers = attempt.answers
        assert isinstance(answers, list) and len(answers) == 2
        assert answers[0]["correct"] is True and answers[0]["ms"] == 1200
        assert answers[0]["questionId"] is not None and answers[1]["correct"] is False
        profile = attempt.profile
        assert isinstance(profile, dict)
        assert profile["lastName"] == "Иванов" and profile["username"] == "u1"
        assert profile["middleName"] is None

    again = invoke(cli_env, ["import-bot-test", str(export)])
    assert again.exit_code == 0
    assert "перенесено 0, пропущено 3" in again.output
    with db(cli_env) as session:
        assert session.execute(select(func.count()).select_from(QuizAttempts)).scalar_one() == 1

        # Человек вошёл через тот же Telegram — старый результат виден и не даёт пройти заново.
        site_user = make_user(session, "site@example.test", telegramId="111", firstName="Иван", lastName="Иванов")
        session.commit()
        loaded = load_candidate_test(session, site_user.id)
        session.commit()
        assert loaded["done"] is not None
        done = loaded["done"]
        assert isinstance(done, dict)
        assert done["score"] == 4 and done["total"] == 10 and done["fromBot"] is True
        attempt = session.execute(select(QuizAttempts)).scalar_one()
        assert attempt.userId == site_user.id


def test_import_bot_test_questions_replaced_only_without_site_attempts(cli_env: str, tmp_path: Path) -> None:
    seed_cli(cli_env)
    with db(cli_env) as session:
        question = session.execute(select(QuizQuestions).order_by(QuizQuestions.order)).scalars().first()
        assert question is not None
        question.text = "Свой вопрос"
        session.commit()
    export = tmp_path / "empty.json"
    export.write_text(json.dumps({"users": [], "answers": []}), encoding="utf-8")
    result = invoke(cli_env, ["import-bot-test", str(export)])
    assert result.exit_code == 0, result.output
    assert "Вопросы теста: 10 из бота." in result.output
    with db(cli_env) as session:
        texts = session.execute(select(QuizQuestions.text).order_by(QuizQuestions.order)).scalars().all()
        assert list(texts)[0] == "Сколько лет исполняется проекту в этом году?"
        question = session.execute(select(QuizQuestions).order_by(QuizQuestions.order)).scalars().first()
        assert question is not None
        question.text = "Свой вопрос после сайта"
        session.add(
            QuizAttempts(
                id=new_cuid(),
                seasonId=question.seasonId,
                userId=None,
                telegramId="999",
                score=1,
                total=10,
                durationMs=1000,
                answers=[],
                source="SITE",
            )
        )
        session.commit()
    kept = invoke(cli_env, ["import-bot-test", str(export)])
    assert kept.exit_code == 0
    assert "Вопросы не тронуты" in kept.output
    with db(cli_env) as session:
        first = session.execute(select(QuizQuestions).order_by(QuizQuestions.order)).scalars().first()
        assert first is not None and first.text == "Свой вопрос после сайта"


def make_portrait_xlsx(tmp_path: Path) -> Path:
    path = tmp_path / "portrait.xlsx"
    workbook = Workbook()
    workbook.active.title = "анкета"
    workbook.save(path)
    return path


def test_apply_portrait_guard_on_existing_answers(cli_env: str, tmp_path: Path) -> None:
    seed_cli(cli_env)
    xlsx = make_portrait_xlsx(tmp_path)
    with db(cli_env) as session:
        season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True))).scalar_one()
        user = make_user(session, "candidate@example.test", firstName="Анна", lastName="Иванова")
        application = make_application(session, user, season)
        question = session.execute(select(FormQuestions).order_by(FormQuestions.order)).scalars().first()
        criterion = session.execute(select(Criteria).order_by(Criteria.order)).scalars().first()
        assert question is not None and criterion is not None
        session.add(Answers(applicationId=application.id, questionId=question.id, value="Ответ", updatedAt=utcnow()))
        session.commit()
        criterion_id = criterion.id
        title_before = criterion.title

    refused = invoke(cli_env, ["apply-portrait", str(xlsx)])
    assert refused.exit_code != 0
    assert "уже есть" in refused.output
    with db(cli_env) as session:
        criterion = session.get(Criteria, criterion_id)
        assert criterion is not None and criterion.title == title_before
        assert session.execute(select(func.count()).select_from(Criteria)).scalar_one() == 25

    missing = invoke(cli_env, ["apply-portrait", str(tmp_path / "nope.xlsx")])
    assert missing.exit_code != 0 and "не найден" in missing.output


def test_apply_portrait_dry_run_production_guard_and_success(cli_env: str, tmp_path: Path) -> None:
    seed_cli(cli_env)
    xlsx = make_portrait_xlsx(tmp_path)
    with db(cli_env) as session:
        criterion = session.execute(select(Criteria).order_by(Criteria.order)).scalars().first()
        question = session.execute(select(FormQuestions).order_by(FormQuestions.order)).scalars().first()
        assert criterion is not None and question is not None
        criterion.description = "Изменённое описание"
        question.label = "Изменённый вопрос"
        session.commit()
        criterion_id = criterion.id
        question_id = question.id

    dry = invoke(cli_env, ["apply-portrait", str(xlsx), "--dry-run"])
    assert dry.exit_code == 0 and "Изменения не внесены" in dry.output
    with db(cli_env) as session:
        criterion = session.get(Criteria, criterion_id)
        question = session.get(FormQuestions, question_id)
        assert criterion is not None and criterion.description == "Изменённое описание"
        assert question is not None and question.label == "Изменённый вопрос"

    prod = invoke(cli_env, ["apply-portrait", str(xlsx)], env={"APP_ENV": "production"})
    assert prod.exit_code != 0 and "--force" in prod.output
    with db(cli_env) as session:
        criterion = session.get(Criteria, criterion_id)
        assert criterion is not None and criterion.description == "Изменённое описание"

    applied = invoke(cli_env, ["apply-portrait", str(xlsx)])
    assert applied.exit_code == 0, applied.output
    assert "критериев 25" in applied.output
    with db(cli_env) as session:
        criterion = session.execute(select(Criteria).order_by(Criteria.order)).scalars().first()
        question = session.execute(select(FormQuestions).order_by(FormQuestions.order)).scalars().first()
        assert criterion is not None and criterion.description != "Изменённое описание"
        assert question is not None and question.label != "Изменённый вопрос"
        assert session.execute(select(func.count()).select_from(Criteria)).scalar_one() == 25
        assert session.execute(select(func.count()).select_from(Markers)).scalar_one() == 14
        assert session.execute(select(func.count()).select_from(FormQuestions)).scalar_one() == 18
        assert session.execute(select(func.count()).select_from(FormSections)).scalar_one() == 6
        assert session.execute(select(func.count()).select_from(InterviewQuestions)).scalar_one() == 26
        audit = session.execute(select(AuditLogs).where(AuditLogs.action == "form.portrait")).scalar_one()
        assert audit.entityType == "season"


def make_reopen_data(url: str) -> str:
    with db(url) as session:
        season = session.execute(select(Seasons).where(Seasons.isCurrent.is_(True))).scalar_one()
        user = make_user(session, "cant@example.test", firstName="Кант", lastName="Кантов")
        other = make_user(session, "going@example.test", firstName="Гоинг", lastName="Гоингов")
        app_cant = make_application(session, user, season)
        app_going = make_application(session, other, season)
        slot = AssessmentSessions(
            id=new_cuid(),
            seasonId=season.id,
            title="Завтрашний сбор",
            startsAt=utcnow() + timedelta(days=2),
            reserve=False,
            updatedAt=utcnow(),
        )
        session.add(slot)
        session.flush()
        invite = AssessmentInvites(
            id=new_cuid(),
            sessionId=slot.id,
            applicationId=app_cant.id,
            answer="CANT",
            reserveQueued=False,
        )
        going = AssessmentInvites(
            id=new_cuid(),
            sessionId=slot.id,
            applicationId=app_going.id,
            answer="GOING",
            reserveQueued=False,
        )
        session.add_all([invite, going])
        session.commit()
        return invite.id


def test_co_reopen_cant_dry_run_apply_audit_and_production_guard(cli_env: str) -> None:
    seed_cli(cli_env)
    invite_id = make_reopen_data(cli_env)

    dry = invoke(cli_env, ["co-reopen-cant"])
    assert dry.exit_code == 0, dry.output
    assert "«не смогу» — 1" in dry.output
    assert "Это проверка" in dry.output
    with db(cli_env) as session:
        invite = session.get(AssessmentInvites, invite_id)
        assert invite is not None and invite.answer == "CANT"
        assert session.execute(select(func.count()).select_from(Notifications)).scalar_one() == 0
        assert session.execute(select(func.count()).select_from(AuditLogs)).scalar_one() == 0

    prod_refused = invoke(cli_env, ["co-reopen-cant", "--apply"], env={"APP_ENV": "production"})
    assert prod_refused.exit_code != 0
    with db(cli_env) as session:
        invite = session.get(AssessmentInvites, invite_id)
        assert invite is not None and invite.answer == "CANT"

    applied = invoke(cli_env, ["co-reopen-cant", "--apply"])
    assert applied.exit_code == 0, applied.output
    assert "сброшены: 1" in applied.output and "Уведомлений создано: 1" in applied.output
    with db(cli_env) as session:
        invite = session.get(AssessmentInvites, invite_id)
        assert invite is not None
        assert invite.answer is None and invite.answeredAt is None and invite.reserveQueued is False
        note = session.execute(select(Notifications)).scalar_one()
        assert note.key == f"assessment-reopen:{invite_id}"
        assert note.title == "Центр оценки: выберите время"
        audit = session.execute(select(AuditLogs).where(AuditLogs.action == "assessment.reopen_cant")).scalar_one()
        assert audit.entityType == "assessment_invite" and audit.entityId == invite_id

    again = invoke(cli_env, ["co-reopen-cant", "--apply"])
    assert again.exit_code == 0
    assert "сброшены: 0" in again.output
    with db(cli_env) as session:
        assert session.execute(select(func.count()).select_from(Notifications)).scalar_one() == 1
        assert session.execute(select(func.count()).select_from(AuditLogs)).scalar_one() == 1

    forced = invoke(
        cli_env,
        ["co-reopen-cant", "--apply", "--silent", "--force"],
        env={"APP_ENV": "production"},
    )
    assert forced.exit_code == 0, forced.output


def test_loadtest_seed_clean_and_protections(cli_env: str) -> None:
    seed_cli(cli_env)
    seeded = invoke(cli_env, ["loadtest-seed", "--candidates", "3", "--staff", "2", "--open-application"])
    assert seeded.exit_code == 0, seeded.output
    line = next(item for item in seeded.output.splitlines() if item.strip().startswith("{"))
    payload = json.loads(line)
    assert payload["run"] and len(payload["candidates"]) == 3 and len(payload["staff"]) == 2
    assert len(set(payload["candidates"] + payload["staff"])) == 5
    with db(cli_env) as session:
        users = session.execute(select(Users).where(Users.email.like("%@loadtest.local"))).scalars().all()
        assert len(users) == 5
        assert all(user.email and user.email.endswith("@loadtest.local") for user in users)
        role = session.execute(select(Roles).where(Roles.slug == "loadtest")).scalar_one()
        assert role.permissions == ["applications.view_all"]
        assert session.execute(select(func.count()).select_from(Sessions)).scalar_one() == 5
        expires = session.execute(select(Sessions.expires)).scalars().first()
        assert expires is not None
        assert timedelta(hours=2, minutes=50) < expires - utcnow() < timedelta(hours=3, minutes=10)
        stage = session.execute(select(Stages).where(Stages.kind == "APPLICATION")).scalars().first()
        assert stage is not None and stage.mode == "AUTO"
        assert stage.opensAt is not None and stage.closesAt is not None
        seed_audit = session.execute(
            select(func.count()).select_from(AuditLogs).where(AuditLogs.action == "loadtest.seed")
        ).scalar_one()
        assert seed_audit == 1
        session.add(
            TelegramLoginCodes(
                id=new_cuid(),
                code="expired-code",
                expiresAt=utcnow() - timedelta(minutes=5),
            )
        )
        session.add(
            TelegramLoginCodes(
                id=new_cuid(),
                code="live-code",
                expiresAt=utcnow() + timedelta(minutes=5),
            )
        )
        session.commit()

    prod_seed = invoke(cli_env, ["loadtest-seed", "--candidates", "1", "--staff", "0"], env={"APP_ENV": "production"})
    assert prod_seed.exit_code != 0 and "--force" in prod_seed.output

    remote_open = runner.invoke(
        app,
        [
            "loadtest-seed",
            "--candidates",
            "0",
            "--staff",
            "0",
            "--open-application",
            "--database-url",
            "postgresql+psycopg://user@example.com/db",
        ],
        env={"DATABASE_URL": "postgresql+psycopg://user@example.com/db"},
    )
    assert remote_open.exit_code != 0 and "локальной" in remote_open.output

    no_yes = invoke(cli_env, ["loadtest-clean"], input_text="")
    assert no_yes.exit_code != 0
    with db(cli_env) as session:
        loadtest_count = session.execute(
            select(func.count()).select_from(Users).where(Users.email.like("%@loadtest.local"))
        ).scalar_one()
        assert loadtest_count == 5

    prod_clean = invoke(cli_env, ["loadtest-clean", "--yes"], env={"APP_ENV": "production"})
    assert prod_clean.exit_code != 0
    with db(cli_env) as session:
        loadtest_count = session.execute(
            select(func.count()).select_from(Users).where(Users.email.like("%@loadtest.local"))
        ).scalar_one()
        assert loadtest_count == 5

    cleaned = invoke(cli_env, ["loadtest-clean", "--yes"])
    assert cleaned.exit_code == 0, cleaned.output
    assert "Убрано: людей 5, просроченных кодов входа 1." in cleaned.output
    with db(cli_env) as session:
        loadtest_left = session.execute(
            select(func.count()).select_from(Users).where(Users.email.like("%@loadtest.local"))
        ).scalar_one()
        assert loadtest_left == 0
        assert session.execute(select(Roles).where(Roles.slug == "loadtest")).scalar_one_or_none() is None
        codes = set(session.execute(select(TelegramLoginCodes.code)).scalars().all())
        assert codes == {"live-code"}
        audit = session.execute(select(AuditLogs).where(AuditLogs.action == "loadtest.clean")).scalar_one()
        assert audit.meta == {"users": 5, "codes": 1}
        # Настоящий владелец не затронут.
        assert session.execute(select(Users).where(Users.email == OWNER)).scalar_one() is not None


def test_loadtest_open_application_rejects_remote_url_without_connection(cli_env: str) -> None:
    # Сервис проверяет URL до запросов к базе: удалённый адрес не трогаем.
    engine = create_engine(cli_env)
    with Session(engine) as session:
        try:
            loadtest_seed(
                session,
                candidates=0,
                staff=0,
                open_application=True,
                database_url="postgresql+psycopg://user@example.com/db",
            )
        except LegacyError as error:
            assert "локальной" in str(error)
        else:
            raise AssertionError("ожидали отказ локальной базы")
    engine.dispose()


def test_check_schema_ok_and_missing_url(cli_env: str, monkeypatch: pytest.MonkeyPatch) -> None:
    ok = invoke(cli_env, ["check-schema"])
    assert ok.exit_code == 0, ok.output
    assert "No new upgrade operations detected." in ok.output

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    missing = runner.invoke(app, ["check-schema"])
    assert missing.exit_code != 0
