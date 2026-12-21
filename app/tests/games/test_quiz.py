from __future__ import annotations

from dataclasses import dataclass

from app.domain.quiz.test import (
    MAX_MS_PER_QUESTION,
    AnswerSnapshot,
    Submission,
    csv_cell,
    grade,
    read_answers,
)
from app.domain.quiz.test import TestQuestion as QuizQuestionDef
from app.domain.quiz.test import test_stats as compute_stats

QUESTIONS = [
    QuizQuestionDef(id="q1", text="Сколько дней идёт ША?", options=["1", "2", "3"], correct=2),
    QuizQuestionDef(id="q2", text="Из искры — …", options=["свет", "пламя"], correct=1),
]


@dataclass(frozen=True)
class Attempt:
    score: int
    total: int
    source: str
    answers: list[AnswerSnapshot]


@dataclass(frozen=True)
class Order:
    id: str
    text: str


def test_grade_counts_by_server_answer_key() -> None:
    result = grade(
        QUESTIONS,
        [
            Submission(question_id="q1", chosen=2, ms=1200),
            Submission(question_id="q2", chosen=0, ms=800),
        ],
    )
    assert result.ok is True
    assert result.score == 1
    assert result.total == 2
    assert result.duration_ms == 2000
    assert result.answers[1].question_id == "q2"
    assert result.answers[1].chosen == "свет"
    assert result.answers[1].correct is False
    assert result.answers[0].correct is True


def test_grade_rejects_missing_duplicate_extra_and_bad_options() -> None:
    missing = grade(QUESTIONS, [Submission(question_id="q1", chosen=2, ms=1)])
    assert missing.ok is False and missing.message == "Ответьте на все вопросы — тогда тест засчитается."

    duplicate = grade(
        QUESTIONS,
        [
            Submission(question_id="q1", chosen=2, ms=1),
            Submission(question_id="q1", chosen=1, ms=1),
        ],
    )
    assert duplicate.ok is False and duplicate.message == "Ответ на один вопрос пришёл дважды — пройдите тест заново."

    bad_option = grade(
        QUESTIONS,
        [
            Submission(question_id="q1", chosen=5, ms=1),
            Submission(question_id="q2", chosen=1, ms=1),
        ],
    )
    assert bad_option.ok is False and "Вопросы поменялись" in str(bad_option.message)

    extra = grade(
        QUESTIONS,
        [
            Submission(question_id="q1", chosen=2, ms=1),
            Submission(question_id="q2", chosen=1, ms=1),
            Submission(question_id="q3", chosen=0, ms=1),
        ],
    )
    assert extra.ok is False and "Вопросы поменялись" in str(extra.message)

    empty = grade([], [])
    assert empty.ok is False and empty.message == "В тесте пока нет вопросов — загляните позже."


def test_grade_clamps_time() -> None:
    result = grade(
        QUESTIONS,
        [
            Submission(question_id="q1", chosen=2, ms=-5),
            Submission(question_id="q2", chosen=1, ms=99_999_999),
        ],
    )
    assert result.ok is True
    assert [answer.ms for answer in result.answers] == [0, MAX_MS_PER_QUESTION]
    assert result.duration_ms == MAX_MS_PER_QUESTION


def test_read_answers_handles_garbage_and_valid_snapshot() -> None:
    assert read_answers("x") == []
    assert read_answers([{"question": 1}]) == []
    assert read_answers([None, "x", {"question": "Q", "correct": "yes"}]) == []
    parsed = read_answers(
        [
            {"questionId": "q1", "question": "Q", "chosen": "A", "correct": True, "ms": 900},
            {"questionId": 5, "question": "Q2", "chosen": 3, "correct": False},
        ]
    )
    assert parsed[0] == AnswerSnapshot(question_id="q1", question="Q", chosen="A", correct=True, ms=900)
    assert parsed[1] == AnswerSnapshot(question_id=None, question="Q2", chosen="", correct=False, ms=0)


def test_stats_distribution_questions_and_sources() -> None:
    site = Attempt(
        score=2,
        total=2,
        source="SITE",
        answers=[
            AnswerSnapshot("q1", "Сколько дней идёт ША?", "3", True, 1000),
            AnswerSnapshot("q2", "Из искры — …", "пламя", True, 3000),
        ],
    )
    bot = Attempt(
        score=0,
        total=2,
        source="BOT",
        answers=[
            AnswerSnapshot(None, "Из искры — …", "", False, 1000),
            AnswerSnapshot(None, "Сколько дней идёт ША?", "", False, 3000),
        ],
    )
    order = [Order("q1", "Сколько дней идёт ША?"), Order("q2", "Из искры — …")]
    stats = compute_stats([site, bot], order)
    assert stats["participants"] == 2
    assert stats["average"] == 1
    distribution = stats["distribution"]
    assert isinstance(distribution, list)
    assert len(distribution) == 11
    assert next(row for row in distribution if row["score"] == 2)["count"] == 1
    question_rows = stats["questions"]
    assert isinstance(question_rows, list)
    assert [(row["question"], row["correctShare"], row["averageMs"]) for row in question_rows] == [
        ("Сколько дней идёт ША?", 0.5, 2000),
        ("Из искры — …", 0.5, 2000),
    ]
    assert stats["bySource"] == {"site": 1, "bot": 1}
    assert compute_stats([], order)["average"] is None


def test_stats_orders_current_questions_first_and_rounds_average() -> None:
    old = Attempt(
        score=1,
        total=2,
        source="SITE",
        answers=[
            AnswerSnapshot("gone", "Удалённый вопрос", "Да", True, 1000),
            AnswerSnapshot("q1", "Текущий вопрос", "3", False, 3000),
        ],
    )
    second = Attempt(
        score=2,
        total=2,
        source="SITE",
        answers=[
            AnswerSnapshot("q1", "Текущий вопрос", "3", True, 1000),
            AnswerSnapshot("q2", "Второй", "пламя", True, 1000),
        ],
    )
    stats = compute_stats([old, second], [Order("q1", "Текущий вопрос"), Order("q2", "Второй")])
    assert stats["average"] == 1.5
    question_rows = stats["questions"]
    assert isinstance(question_rows, list)
    assert [row["question"] for row in question_rows] == ["Текущий вопрос", "Второй", "Удалённый вопрос"]
    assert question_rows[-1]["answered"] == 1 and question_rows[-1]["correctShare"] == 1


def test_csv_cell_quotes_separators_and_formulas() -> None:
    assert csv_cell("Иванов; Иван") == '"Иванов; Иван"'
    assert csv_cell('Он сказал "да"') == '"Он сказал ""да"""'
    assert csv_cell("=HYPERLINK()") == "'=HYPERLINK()"
    assert csv_cell("@cmd") == "'@cmd"
    assert csv_cell("+79991234567") == "+79991234567"
    assert csv_cell("+cmd") == "'+cmd"
    assert csv_cell("-1") == "-1"
    assert csv_cell("строка\nвторая") == '"строка\nвторая"'
    assert csv_cell(None) == ""
    assert csv_cell(10.0) == "10"
    assert csv_cell(1.5) == "1.5"
    assert csv_cell(7) == "7"
