from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.models import (
    AuditLogs,
    QuizAttempts,
    QuizQuestions,
    Reviews,
    Seasons,
    StageDecisions,
)
from app.tests.games.support import (
    add_quiz_question,
    client_as,
    client_for,
    make_season,
    make_staff,
    make_user,
)


def _setup(db: Session) -> tuple[Seasons, QuizQuestions, QuizQuestions, Any]:
    season = make_season(db)
    first = add_quiz_question(db, season.id, text="Сколько дней?", options=["1", "2", "3"], correct=2, order=1)
    second = add_quiz_question(db, season.id, text="Из искры — …", options=["свет", "пламя"], correct=1, order=2)
    candidate = make_user(db, firstName="Аня", lastName=None)
    return season, first, second, candidate


def _walk(value: Any) -> tuple[list[str], list[str]]:
    keys: list[str] = []
    strings: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            keys.append(str(key))
            child_keys, child_strings = _walk(item)
            keys.extend(child_keys)
            strings.extend(child_strings)
    elif isinstance(value, list):
        for item in value:
            child_keys, child_strings = _walk(item)
            keys.extend(child_keys)
            strings.extend(child_strings)
    elif isinstance(value, str):
        strings.append(value)
    return keys, strings


def test_candidate_test_api_hides_answers_and_allows_one_attempt(db: Session) -> None:
    season, first, second, candidate = _setup(db)
    client = client_as(db, candidate)
    reviews_before = db.execute(select(func.count()).select_from(Reviews)).scalar_one()
    decisions_before = db.execute(select(func.count()).select_from(StageDecisions)).scalar_one()

    before = client.get("/api/cabinet/test")
    assert before.status_code == 200
    body = before.json()
    assert body["done"] is None
    questions = body["questions"]
    assert [question["id"] for question in questions] == [first.id, second.id]
    assert all(set(question) == {"id", "text", "options"} for question in questions)
    assert "correct" not in json.dumps(body)
    keys, _strings = _walk(body)
    assert "correct" not in keys

    empty = client.post("/api/cabinet/test/submit", json={"answers": []})
    assert empty.status_code == 200
    assert empty.json() == {
        "ok": False,
        "message": "Ответьте на все вопросы — тогда тест засчитается.",
    }

    partial = client.post(
        "/api/cabinet/test/submit",
        json={"answers": [{"questionId": first.id, "chosen": 2, "ms": 1000}]},
    )
    assert partial.status_code == 200
    assert partial.json() == {
        "ok": False,
        "message": "Ответьте на все вопросы — тогда тест засчитается.",
    }

    submitted = client.post(
        "/api/cabinet/test/submit",
        json={
            "answers": [
                {"questionId": first.id, "chosen": 2, "ms": 1000},
                {"questionId": second.id, "chosen": 0, "ms": 2000},
            ]
        },
    )
    assert submitted.status_code == 200
    assert submitted.json() == {"ok": True, "score": 1, "total": 2}

    attempt = db.execute(select(QuizAttempts).where(QuizAttempts.userId == candidate.id)).scalar_one()
    assert attempt.seasonId == season.id
    assert attempt.score == 1 and attempt.total == 2 and attempt.durationMs == 3000
    assert attempt.source == "SITE"
    assert attempt.profile is None
    assert attempt.telegramId is None
    answers = attempt.answers
    assert isinstance(answers, list) and len(answers) == 2
    assert answers[0] == {
        "questionId": first.id,
        "question": "Сколько дней?",
        "chosen": "3",
        "correct": True,
        "ms": 1000,
    }
    assert answers[1]["correct"] is False and answers[1]["chosen"] == "свет"

    again = client.post(
        "/api/cabinet/test/submit",
        json={
            "answers": [
                {"questionId": first.id, "chosen": 2, "ms": 1000},
                {"questionId": second.id, "chosen": 1, "ms": 2000},
            ]
        },
    )
    assert again.status_code == 200
    assert again.json() == {
        "ok": False,
        "message": "Вы уже прошли тест — засчитывается первая попытка.",
    }
    assert (
        db.execute(
            select(func.count()).select_from(QuizAttempts).where(QuizAttempts.seasonId == season.id)
        ).scalar_one()
        == 1
    )

    after = client.get("/api/cabinet/test")
    assert after.status_code == 200
    after_body = after.json()
    assert after_body["questions"] == []
    done = after_body["done"]
    assert done["score"] == 1 and done["total"] == 2 and done["fromBot"] is False
    assert isinstance(done["completedAt"], str) and done["completedAt"].endswith("Z")
    after_keys, _ = _walk(after_body)
    assert "correct" not in after_keys
    assert db.execute(select(func.count()).select_from(Reviews)).scalar_one() == reviews_before
    assert db.execute(select(func.count()).select_from(StageDecisions)).scalar_one() == decisions_before


def test_test_submit_requires_password_change_but_not_onboarding(db: Session) -> None:
    _season, first, second, _candidate = _setup(db)
    temp = make_user(db, firstName="Временный", lastName=None, mustChangePassword=True)
    client = client_as(db, temp)
    loaded = client.get("/api/cabinet/test")
    assert loaded.status_code == 200
    blocked = client.post(
        "/api/cabinet/test/submit",
        json={
            "answers": [
                {"questionId": first.id, "chosen": 2, "ms": 1000},
                {"questionId": second.id, "chosen": 1, "ms": 1000},
            ]
        },
    )
    assert blocked.status_code == 403
    assert blocked.json() == {
        "ok": False,
        "message": "Сначала задайте свой пароль вместо временного.",
    }
    assert db.execute(select(func.count()).select_from(QuizAttempts)).scalar_one() == 0


def test_bot_attempt_found_by_telegram_via_api(db: Session) -> None:
    season, first, second, _candidate = _setup(db)
    db.add(
        QuizAttempts(
            id=new_cuid(),
            seasonId=season.id,
            telegramId="555",
            score=7,
            total=10,
            durationMs=30_000,
            source="BOT",
            answers=[{"questionId": None, "question": "Из искры — …", "chosen": "", "correct": True, "ms": 900}],
            profile={"lastName": "Петров", "firstName": "Пётр", "username": "petr"},
            completedAt=utcnow(),
        )
    )
    db.flush()
    user = make_user(db, firstName="Пётр", lastName=None, telegramId="555")
    client = client_as(db, user)

    loaded = client.get("/api/cabinet/test")
    assert loaded.status_code == 200
    done = loaded.json()["done"]
    assert done["score"] == 7 and done["total"] == 10 and done["fromBot"] is True
    assert loaded.json()["questions"] == []
    assert (
        db.execute(select(func.count()).select_from(QuizAttempts).where(QuizAttempts.userId == user.id)).scalar_one()
        == 1
    )

    second_try = client.post(
        "/api/cabinet/test/submit",
        json={
            "answers": [
                {"questionId": first.id, "chosen": 2, "ms": 1000},
                {"questionId": second.id, "chosen": 1, "ms": 1000},
            ]
        },
    )
    assert second_try.status_code == 200
    assert second_try.json() == {
        "ok": False,
        "message": "Вы уже прошли тест — засчитывается первая попытка.",
    }
    assert (
        db.execute(select(func.count()).select_from(QuizAttempts).where(QuizAttempts.userId == user.id)).scalar_one()
        == 1
    )


def test_no_current_season(db: Session) -> None:
    _season, first, second, candidate = _setup(db)
    db.execute(update(Seasons).values(isCurrent=False))
    db.flush()
    client = client_as(db, candidate)
    assert client.get("/api/cabinet/test").json() == {"done": None, "questions": []}
    submitted = client.post(
        "/api/cabinet/test/submit",
        json={
            "answers": [
                {"questionId": first.id, "chosen": 2, "ms": 1000},
                {"questionId": second.id, "chosen": 1, "ms": 1000},
            ]
        },
    )
    assert submitted.status_code == 200
    assert submitted.json() == {
        "ok": False,
        "message": "Сезон ещё не начался — тест появится позже.",
    }

    master = make_staff(db, ["forms.manage"], name="Мастер")
    admin = client_as(db, master)
    missing = admin.get("/api/admin/quiz")
    assert missing.status_code == 404
    assert missing.json() == {"statusCode": 404, "statusMessage": "Сезон ещё не заведён."}
    missing_results = admin.get("/api/admin/quiz/results")
    assert missing_results.status_code == 404
    assert missing_results.json() == {"statusCode": 404, "statusMessage": "Сезон ещё не заведён."}


def _assert_forbidden(response: Any, message_part: str = "Недостаточно прав") -> None:
    assert response.status_code == 403
    assert message_part in json.dumps(response.json(), ensure_ascii=False)


def test_admin_quiz_crud_permissions_and_audit(db: Session) -> None:
    _season, first, second, candidate = _setup(db)
    master = make_staff(db, ["forms.manage"], name="Мастер")
    exporter = make_staff(db, ["applications.view_all"], name="Экспортёр")

    anonymous = client_for(db)
    _assert_forbidden(anonymous.get("/api/admin/quiz"), "Нужно войти")
    candidate_client = client_as(db, candidate)
    _assert_forbidden(candidate_client.get("/api/admin/quiz"))
    _assert_forbidden(
        candidate_client.post(
            "/api/admin/quiz/save",
            json={"text": "Нельзя?", "options": ["Да", "Нет"], "correct": 0, "isActive": True},
        )
    )

    master_client = client_as(db, master)
    listed = master_client.get("/api/admin/quiz")
    assert listed.status_code == 200
    questions = listed.json()["questions"]
    assert [question["id"] for question in questions] == [first.id, second.id]
    assert questions[0]["options"] == ["1", "2", "3"]
    assert questions[0]["correct"] == 2
    assert questions[0]["isActive"] is True

    created = master_client.post(
        "/api/admin/quiz/save",
        json={
            "text": "Новый вопрос?",
            "options": ["Да", "Нет"],
            "correct": 0,
            "isActive": True,
        },
    )
    assert created.status_code == 200
    assert created.json() == {"ok": True, "message": "Вопрос сохранён."}
    saved = db.execute(select(QuizQuestions).where(QuizQuestions.text == "Новый вопрос?")).scalar_one()
    assert saved.order == 3 and saved.isActive is True and saved.options == ["Да", "Нет"]
    save_audit = db.execute(select(AuditLogs).where(AuditLogs.action == "quiz.question")).scalar_one()
    assert save_audit.actorId == master.id
    assert save_audit.entityType == "question"
    assert save_audit.entityId is None
    assert save_audit.meta == {"text": "Новый вопрос?"}

    invalid = master_client.post(
        "/api/admin/quiz/save",
        json={"text": "   ", "options": ["Да", "Нет"], "correct": 0, "isActive": True},
    )
    assert invalid.status_code == 200
    assert invalid.json() == {"ok": False, "message": "Напишите сам вопрос."}
    assert (
        db.execute(select(func.count()).select_from(AuditLogs).where(AuditLogs.action == "quiz.question")).scalar_one()
        == 1
    )

    moved = master_client.post("/api/admin/quiz/move", json={"id": saved.id, "dir": "up"})
    assert moved.status_code == 200
    assert moved.json() == {"ok": True}
    assert [question["text"] for question in master_client.get("/api/admin/quiz").json()["questions"]] == [
        "Сколько дней?",
        "Новый вопрос?",
        "Из искры — …",
    ]
    assert db.get(QuizQuestions, saved.id).order == 2  # type: ignore[union-attr]

    deleted = master_client.post("/api/admin/quiz/delete", json={"id": saved.id})
    assert deleted.status_code == 200
    assert deleted.json() == {"ok": True, "message": "Вопрос удалён."}
    delete_audit = db.execute(select(AuditLogs).where(AuditLogs.action == "quiz.delete")).scalar_one()
    assert delete_audit.actorId == master.id
    assert delete_audit.entityType == "question"
    assert delete_audit.entityId == saved.id
    assert db.get(QuizQuestions, saved.id) is None

    exporter_client = client_as(db, exporter)
    _assert_forbidden(exporter_client.get("/api/admin/quiz"))
    _assert_forbidden(
        exporter_client.post(
            "/api/admin/quiz/save",
            json={"text": "x", "options": ["a", "b"], "correct": 0, "isActive": True},
        )
    )


def test_admin_results_and_csv_contract(db: Session) -> None:
    season, first, second, candidate = _setup(db)
    master = make_staff(db, ["forms.manage"], name="Мастер")
    exporter = make_staff(db, ["applications.view_all"], name="Экспортёр")

    candidate_client = client_as(db, candidate)
    assert candidate_client.post(
        "/api/cabinet/test/submit",
        json={
            "answers": [
                {"questionId": first.id, "chosen": 2, "ms": 1000},
                {"questionId": second.id, "chosen": 0, "ms": 2000},
            ]
        },
    ).json() == {"ok": True, "score": 1, "total": 2}

    master_client = client_as(db, master)
    results = master_client.get("/api/admin/quiz/results")
    assert results.status_code == 200
    payload = results.json()
    assert set(payload) == {"stats", "canExport"}
    assert payload["canExport"] is False
    stats = payload["stats"]
    assert stats["participants"] == 1
    assert stats["average"] == 1
    assert stats["bySource"] == {"site": 1, "bot": 0}
    assert len(stats["distribution"]) == 11
    keys, strings = _walk(payload)
    for forbidden_key in ("name", "telegram", "phone", "email", "studentId", "firstName", "lastName"):
        assert forbidden_key not in keys
    for secret in ("Аня", "Смирнова", str(candidate.email)):
        assert all(secret not in text for text in strings)

    _assert_forbidden(master_client.get("/api/admin/quiz/results.csv"))
    _assert_forbidden(candidate_client.get("/api/admin/quiz/results.csv"))

    exporter_client = client_as(db, exporter)
    csv = exporter_client.get("/api/admin/quiz/results.csv")
    assert csv.status_code == 200
    assert csv.headers["content-type"] == "text/csv; charset=utf-8"
    assert csv.headers["content-disposition"] == 'attachment; filename="sha-test.csv"'
    assert csv.headers["cache-control"] == "no-store"
    assert csv.content.startswith(b"\xef\xbb\xbf")
    assert csv.content.endswith(b"\r\n")
    lines = csv.content.decode("utf-8-sig").split("\r\n")
    assert lines[0] == (
        "ФИО;Telegram;Курс;Факультет;Студбилет;Телефон;Балл;Из;Время, с;Где прошёл;Когда (МСК);в1;в2;в1, с;в2, с"
    )
    columns = lines[1].split(";")
    assert len(columns) == 15
    assert columns[0] == "Аня"
    assert columns[6:8] == ["1", "2"]
    assert columns[8] == "3"
    assert columns[9] == "сайт"
    assert columns[11:] == ["1", "0", "1", "2"]
    assert len(lines) == 3 and lines[2] == ""

    export_audit = db.execute(select(AuditLogs).where(AuditLogs.action == "quiz.export")).scalar_one()
    assert export_audit.actorId == exporter.id
    assert export_audit.meta == {"rows": 1}
    assert export_audit.entityType is None and export_audit.entityId is None
    saved_attempt = db.get(QuizAttempts, db.execute(select(QuizAttempts.id)).scalar_one())
    assert saved_attempt is not None and saved_attempt.seasonId == season.id


def test_quiz_results_csv_exact_reference(db: Session) -> None:
    season = make_season(db)
    add_quiz_question(db, season.id, text="Вопрос 1", options=["Да", "Нет"], correct=0, order=1)
    add_quiz_question(db, season.id, text="Вопрос 2", options=["А", "Б"], correct=1, order=2)
    exporter = make_staff(db, ["applications.view_all"], name="Экспортёр")
    user = make_user(
        db,
        lastName="Петров",
        firstName="Пётр",
        middleName="Иванович",
        course="3",
        faculty="ЮФ",
        studentId="1901234",
        phone="+79991234567",
        telegramUsername="petr",
        telegramId="555",
    )
    db.add(
        QuizAttempts(
            id=new_cuid(),
            seasonId=season.id,
            userId=user.id,
            telegramId="555",
            score=1,
            total=2,
            durationMs=30_500,
            source="BOT",
            answers=[
                {"questionId": None, "question": "Вопрос 1", "chosen": "Да", "correct": True, "ms": 1500},
                {"questionId": None, "question": "Вопрос 2", "chosen": "А", "correct": False, "ms": 2490},
            ],
            profile=None,
            completedAt=datetime(2026, 10, 4, 23, 30, tzinfo=UTC).replace(tzinfo=None),
        )
    )
    db.flush()
    client = client_as(db, exporter)
    response = client.get("/api/admin/quiz/results.csv")
    assert response.status_code == 200
    head = "ФИО;Telegram;Курс;Факультет;Студбилет;Телефон;Балл;Из;Время, с;Где прошёл;Когда (МСК);в1;в2;в1, с;в2, с"
    # «@» в начале ячейки Excel считает формулой — csv_cell экранирует его кавычкой.
    row = "Петров Пётр Иванович;'@petr;3;ЮФ;1901234;+79991234567;1;2;30.5;бот;05.10.2026, 02:30;1;0;1.5;2.5"
    expected = ("\ufeff" + "\r\n".join([head, row]) + "\r\n").encode("utf-8")
    assert response.content == expected
