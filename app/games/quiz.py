"""«Викторина» задания дня: 10 вопросов на время из встроенного пула."""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.games.rules import js_round
from app.games.rng import Rng, shuffled


@dataclass(frozen=True)
class QuizQuestion:
    text: str
    answer: str
    wrong: list[str]


@dataclass(frozen=True)
class QuizRoundItem:
    id: str
    text: str
    answer: str
    options: list[str]
    correct: int


QUIZ_SECONDS_PER_QUESTION = 15
QUIZ_ROUND_SIZE = 10

QUIZ_QUESTIONS: list[QuizQuestion] = [
    QuizQuestion(
        "Что такое Школа Актива?",
        "Проект для студенческих активистов",
        ["Факультет", "Спортивная секция", "Столовая"],
    ),
    QuizQuestion("Сколько этапов в отборе ША 2026?", "Пять", ["Два", "Три", "Восемь"]),
    QuizQuestion("Что идёт после анкеты?", "Домашнее задание", ["Сразу итоги", "Выпускной", "Каникулы"]),
    QuizQuestion("Кто проверяет анкеты?", "Мастера отбора", ["Деканат", "Случайные студенты", "Нейросеть"]),
    QuizQuestion(
        "Где живут уведомления отбора?",
        "В колокольчике на сайте",
        ["На доске объявлений", "В газете", "По радио"],
    ),
    QuizQuestion(
        "Как войти в кабинет без пароля?", "Через Telegram", ["По студбилету в деканате", "По звонку другу", "Никак"]
    ),
    QuizQuestion(
        "Что будет, если пропустить дедлайн этапа?",
        "Этап закроется",
        ["Ничего страшного", "Дедлайн продлят", "Начнётся заново"],
    ),
    QuizQuestion(
        "Влияют ли мини-игры на отбор?",
        "Нет, это для ожидания",
        ["Да, это главный критерий", "Да, наполовину", "Только «Пятнашки»"],
    ),
    QuizQuestion(
        "Что такое слот собеседования?",
        "Время и место встречи",
        ["Игровой автомат", "Разъём для карты", "Пара в расписании"],
    ),
    QuizQuestion(
        "Когда кандидат видит решение по этапу?",
        "После публикации этапа целиком",
        ["Сразу после проверки", "За день до", "Никогда"],
    ),
    QuizQuestion(
        "Видит ли кандидат свои баллы за центр оценки?", "Нет", ["Да, сразу", "Только средний балл", "Только лучшие"]
    ),
    QuizQuestion(
        "Можно ли править отправленную анкету?", "Нет, только черновик", ["Да, всегда", "Да, за деньги", "Только ночью"]
    ),
]


def build_round(
    rng: Rng,
    pool: list[QuizQuestion] | None = None,
    size: int = QUIZ_ROUND_SIZE,
) -> list[QuizRoundItem]:
    """Раунд: 10 разных вопросов, варианты перемешаны."""
    source = QUIZ_QUESTIONS if pool is None else pool
    result: list[QuizRoundItem] = []
    for index, question in enumerate(shuffled(source, rng)[:size]):
        options = shuffled([question.answer, *question.wrong[:3]], rng)
        result.append(
            QuizRoundItem(
                id=f"q{index}",
                text=question.text,
                answer=question.answer,
                options=options,
                correct=options.index(question.answer),
            )
        )
    return result


def question_score(seconds_left: float) -> int:
    """Очки за верный ответ: 100 + секунда в запасе × 10."""
    return 100 + max(0, js_round(seconds_left)) * 10
