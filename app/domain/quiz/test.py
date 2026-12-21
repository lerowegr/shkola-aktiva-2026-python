"""«Тест про ША»: правила без базы — подсчёт, снимок ответов, итоги.

Модуль чистый: его читают сервер и страница админки. Верный ответ живёт
только на сервере: клиент присылает, какой вариант выбран (индекс в
исходном порядке), и время на вопрос — счёт считается здесь.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from app.domain.games.rules import js_round

#: Больше — уже не «читал вопрос», а ушёл пить чай: в итоги не тянем.
MAX_MS_PER_QUESTION = 10 * 60 * 1000


@dataclass(frozen=True)
class TestQuestion:
    id: str
    text: str
    options: list[str]
    correct: int


@dataclass(frozen=True)
class Submission:
    question_id: str
    chosen: int
    ms: int


@dataclass(frozen=True)
class AnswerSnapshot:
    """Ответ на вопрос в момент прохождения — не зависит от поздних правок."""

    question_id: str | None
    question: str
    chosen: str
    correct: bool
    ms: int

    def to_json(self) -> dict[str, object]:
        return {
            "questionId": self.question_id,
            "question": self.question,
            "chosen": self.chosen,
            "correct": self.correct,
            "ms": self.ms,
        }


@dataclass(frozen=True)
class GradeResult:
    ok: bool
    message: str | None = None
    score: int = 0
    total: int = 0
    duration_ms: int = 0
    answers: list[AnswerSnapshot] = field(default_factory=list)


def grade(questions: Sequence[TestQuestion], submission: Sequence[Submission]) -> GradeResult:
    """Проверить ответы на все вопросы теста и посчитать баллы."""
    if not questions:
        return GradeResult(ok=False, message="В тесте пока нет вопросов — загляните позже.")

    by_id = {item.question_id: item for item in submission}
    if len(by_id) != len(submission):
        return GradeResult(
            ok=False,
            message="Ответ на один вопрос пришёл дважды — пройдите тест заново.",
        )

    answers: list[AnswerSnapshot] = []
    for question in questions:
        given = by_id.get(question.id)
        if given is None:
            return GradeResult(ok=False, message="Ответьте на все вопросы — тогда тест засчитается.")
        if (
            isinstance(given.chosen, bool)
            or not isinstance(given.chosen, int)
            or given.chosen < 0
            or given.chosen >= len(question.options)
        ):
            return GradeResult(
                ok=False,
                message="Вопросы поменялись, пока вы отвечали, — откройте тест заново.",
            )
        answers.append(
            AnswerSnapshot(
                question_id=question.id,
                question=question.text,
                chosen=question.options[given.chosen],
                correct=given.chosen == question.correct,
                ms=max(0, min(MAX_MS_PER_QUESTION, js_round(given.ms))),
            )
        )
    if len(submission) != len(questions):
        return GradeResult(
            ok=False,
            message="Вопросы поменялись, пока вы отвечали, — откройте тест заново.",
        )

    return GradeResult(
        ok=True,
        score=sum(1 for answer in answers if answer.correct),
        total=len(answers),
        duration_ms=sum(answer.ms for answer in answers),
        answers=answers,
    )


def read_answers(raw: object) -> list[AnswerSnapshot]:
    """Снимок из JSON базы; мусор — пустой список."""
    if not isinstance(raw, list):
        return []
    result: list[AnswerSnapshot] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        question = item.get("question")
        correct = item.get("correct")
        if not isinstance(question, str) or not isinstance(correct, bool):
            continue
        question_id_value = item.get("questionId")
        chosen_value = item.get("chosen")
        ms_value = item.get("ms")
        ms = 0 if isinstance(ms_value, bool) or not isinstance(ms_value, (int, float)) else int(ms_value)
        result.append(
            AnswerSnapshot(
                question_id=question_id_value if isinstance(question_id_value, str) else None,
                question=question,
                chosen=chosen_value if isinstance(chosen_value, str) else "",
                correct=correct,
                ms=ms,
            )
        )
    return result


class AttemptLike(Protocol):
    @property
    def score(self) -> int: ...

    @property
    def total(self) -> int: ...

    @property
    def source(self) -> str: ...

    @property
    def answers(self) -> Sequence[AnswerSnapshot]: ...


class OrderQuestion(Protocol):
    @property
    def id(self) -> str: ...

    @property
    def text(self) -> str: ...


def _clean_number(value: float) -> int | float:
    return int(value) if value.is_integer() else value


def test_stats(
    attempts: Sequence[AttemptLike],
    order: Sequence[OrderQuestion],
) -> dict[str, object]:
    participants = len(attempts)
    top = max([10, *(attempt.total for attempt in attempts)])
    distribution = [
        {
            "score": score,
            "count": sum(1 for attempt in attempts if attempt.score == score),
        }
        for score in range(top + 1)
    ]

    id_order = {question.id: index for index, question in enumerate(order)}
    text_to_id: dict[str, str] = {}
    for question in order:
        text_to_id.setdefault(question.text, question.id)
    text_by_id = {question.id: question.text for question in order}

    def key_of(answer: AnswerSnapshot) -> str:
        if answer.question_id:
            return answer.question_id
        return text_to_id.get(answer.question, f"text:{answer.question}")

    groups: dict[str, dict[str, object]] = {}
    for attempt in attempts:
        for answer in attempt.answers:
            key = key_of(answer)
            group = groups.get(key)
            if group is None:
                group = {"question": answer.question, "answers": []}
                groups[key] = group
            answer_list = group["answers"]
            assert isinstance(answer_list, list)
            answer_list.append(answer)

    def rank(key: str) -> int:
        return id_order.get(key, 2**53 - 1)

    question_rows: list[dict[str, object]] = []
    for key, group in sorted(groups.items(), key=lambda item: rank(item[0])):
        answer_list = group["answers"]
        assert isinstance(answer_list, list)
        count = len(answer_list)
        correct_count = sum(1 for answer in answer_list if answer.correct)
        total_ms = sum(answer.ms for answer in answer_list)
        question_rows.append(
            {
                "question": text_by_id.get(key, str(group["question"])),
                "answered": count,
                "correctShare": _clean_number(correct_count / count),
                "averageMs": js_round(total_ms / count),
            }
        )

    average: int | float | None = None
    if participants:
        total_score = sum(attempt.score for attempt in attempts)
        average = _clean_number(js_round((total_score / participants) * 10) / 10)

    return {
        "participants": participants,
        "average": average,
        "distribution": distribution,
        "questions": question_rows,
        "bySource": {
            "site": sum(1 for attempt in attempts if attempt.source == "SITE"),
            "bot": sum(1 for attempt in attempts if attempt.source == "BOT"),
        },
    }


_FORMULA_START = re.compile(r"^[=@\t\r]")
_FORMULA_PREFIX = re.compile(r"^[+-][^\d]")
_NEEDS_QUOTES = re.compile(r'[";\n\r]')


def csv_cell(value: str | int | float | None) -> str:
    """Строка CSV для русского Excel: «;» и кавычки, формулы обезврежены."""
    if value is None:
        text = ""
    elif isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, float) and value.is_integer():
        text = str(int(value))
    else:
        text = str(value)
    # Формулу Excel запускает «=», «@» и «+»/«-» перед не-цифрой; телефон «+7…» не трогаем.
    if _FORMULA_START.search(text) or _FORMULA_PREFIX.search(text):
        text = f"'{text}"
    if _NEEDS_QUOTES.search(text):
        quoted = text.replace('"', '""')
        text = f'"{quoted}"'
    return text
