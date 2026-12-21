"""Мини-игры: названия, что считается лучше и где кончается правдоподобие.

Модуль чистый: им пользуются и сервер (проверка и рейтинг), и страницы
(подписи и формат результата).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Protocol

GameKind = Literal["MEMORY", "SLIDE", "CATCH", "TETRIS", "PIXEL", "SNAKE", "QUIZ", "MERGE"]

GAME_KINDS: tuple[GameKind, ...] = (
    "MEMORY",
    "SLIDE",
    "CATCH",
    "TETRIS",
    "PIXEL",
    "SNAKE",
    "QUIZ",
    "MERGE",
)

#: Игры с партиями и рейтингом. «Тест про ША» (QUIZ) — не партия: попытка
#: одна, счёт считает сервер (app/domain/quiz), в рейтинг не идёт.
RATED_GAMES: tuple[GameKind, ...] = tuple(kind for kind in GAME_KINDS if kind != "QUIZ")

#: Длина партии «Лови» — правила игры (app/games/catch.py) берут её отсюда.
CATCH_SECONDS = 45
#: Длина партии «Тетриса» — правила игры (app/games/tetris.py) берут её отсюда.
TETRIS_SECONDS = 120
#: Длина партии «Змейки» — правила игры (app/games/snake.py) берут её отсюда.
SNAKE_SECONDS = 90
#: Лимит партии «2048» — правила игры (app/games/merge.py) берут её отсюда.
MERGE_SECONDS = 300


@dataclass(frozen=True)
class Range:
    min: int
    max: int

    def within(self, value: object) -> bool:
        return isinstance(value, int) and not isinstance(value, bool) and self.min <= value <= self.max


@dataclass(frozen=True)
class GameRules:
    slug: str
    title: str
    about: str
    better: Literal["lower", "higher"]
    score: Range
    moves: Range | None
    duration: Range


GAMES: dict[GameKind, GameRules] = {
    "MEMORY": GameRules(
        slug="memory",
        title="Пары",
        about="Найдите пары маскотов за меньшее число ходов.",
        better="lower",
        # Восемь пар: меньше восьми ходов не бывает.
        score=Range(8, 400),
        moves=Range(8, 400),
        duration=Range(4_000, 60 * 60 * 1000),
    ),
    "SLIDE": GameRules(
        slug="puzzle",
        title="Пятнашки",
        about="Соберите стикер-логотип Школы из перемешанных кусочков.",
        better="lower",
        # Здесь главный показатель — время сборки в миллисекундах.
        score=Range(2_000, 60 * 60 * 1000),
        moves=Range(2, 5_000),
        duration=Range(2_000, 60 * 60 * 1000),
    ),
    "CATCH": GameRules(
        slug="catch",
        title="Лови",
        about="Ловите стеклянные объекты и уворачивайтесь от тёмных молний.",
        better="higher",
        # Объектов за партию падает меньше сотни, звёздочка — самая дорогая (+3).
        score=Range(-500, 300),
        moves=None,
        duration=Range(CATCH_SECONDS * 1000 - 1_000, CATCH_SECONDS * 1000 + 1_000),
    ),
    "TETRIS": GameRules(
        slug="tetris",
        title="Тетрис",
        about="Собирайте ряды из пиксельных объектов за две минуты.",
        better="higher",
        # Идеальная игра за две минуты — около 150 тысяч; запас сверху на всякий случай.
        score=Range(0, 200_000),
        moves=None,
        # Сбрасывая фигуры подряд, поле можно забить за пару секунд — тоже честная партия.
        duration=Range(1_000, TETRIS_SECONDS * 1000 + 5_000),
    ),
    "PIXEL": GameRules(
        slug="pixels",
        title="Пиксели",
        about="Угадайте героя Школы по крупным пикселям — чем раньше, тем больше очков.",
        better="higher",
        # Пять загадок: максимум 560 за раунд, запас сверху.
        score=Range(0, 3_000),
        moves=None,
        duration=Range(5_000, 305_000),
    ),
    "SNAKE": GameRules(
        slug="snake",
        title="Змейка",
        about="Собирайте звёзды и растите. Стены и собственный хвост — конец партии.",
        better="higher",
        score=Range(0, 120),
        moves=None,
        # Смерть на первой секунде — тоже честная партия.
        duration=Range(1_000, SNAKE_SECONDS * 1000 + 5_000),
    ),
    "QUIZ": GameRules(
        slug="quiz",
        title="Тест про ША",
        about=("Насколько хорошо ты знаешь Школу Актива? Десять вопросов, попытка одна, в конце — только баллы."),
        better="higher",
        # Десять ответов: максимум 250 за вопрос.
        score=Range(0, 2_500),
        moves=None,
        duration=Range(5_000, 200_000),
    ),
    "MERGE": GameRules(
        slug="merge",
        title="2048",
        about="Сливайте одинаковых маскотов и соберите логотип Школы.",
        better="higher",
        score=Range(0, 100_000),
        moves=None,
        duration=Range(3_000, MERGE_SECONDS * 1000 + 10_000),
    ),
}

_SLUGS: dict[str, GameKind] = {rules.slug: kind for kind, rules in GAMES.items()}


def game_by_slug(slug: str) -> GameKind | None:
    return _SLUGS.get(slug)


@dataclass(frozen=True)
class ResultInput:
    game: str
    score: int
    duration_ms: int
    moves: int | None = None


class ScoreLike(Protocol):
    @property
    def score(self) -> int: ...

    @property
    def duration_ms(self) -> int: ...


class ResultLike(ScoreLike, Protocol):
    @property
    def moves(self) -> int | None: ...


def _is_game(value: str) -> bool:
    return value in GAMES


def implausible(result: ResultInput) -> str | None:
    """Правдоподобен ли результат. Ответ — причина отказа или None."""
    if not _is_game(result.game):
        return "Такой результат получиться не мог. Сыграйте ещё раз."
    rules = GAMES[result.game]  # type: ignore[index]
    problem = "Такой результат получиться не мог. Сыграйте ещё раз."

    if not rules.score.within(result.score) or not rules.duration.within(result.duration_ms):
        return problem
    if rules.moves is not None and (result.moves is None or not rules.moves.within(result.moves)):
        return problem
    if result.game == "SLIDE" and result.score != result.duration_ms:
        return problem
    return None


def js_round(value: float) -> int:
    """Math.round из JS: половина округляется вверх, а не к чётному."""
    return int(math.floor(value + 0.5))


def is_better(game: str, a: ScoreLike, b: ScoreLike) -> bool:
    """Лучше ли результат a, чем b. Равные очки решает время."""
    if a.score != b.score:
        return a.score < b.score if GAMES[game].better == "lower" else a.score > b.score  # type: ignore[index]
    return a.duration_ms < b.duration_ms


def clock(ms: int) -> str:
    """«1:05» — минуты и секунды."""
    seconds = js_round(ms / 1000)
    return f"{seconds // 60}:{seconds % 60:02d}"


def _plural(count: int, forms: tuple[str, str, str]) -> str:
    mod10 = count % 10
    mod100 = count % 100
    if mod10 == 1 and mod100 != 11:
        return forms[0]
    if 2 <= mod10 <= 4 and (mod100 < 12 or mod100 > 14):
        return forms[1]
    return forms[2]


def describe_result(game: str, result: ResultLike) -> str:
    """Результат человеческими словами: «12 ходов, 0:41», «57 очков»."""

    def moves(n: int) -> str:
        return f"{n} {_plural(n, ('ход', 'хода', 'ходов'))}"

    if game == "MEMORY":
        return f"{moves(result.score)}, {clock(result.duration_ms)}"
    if game == "SLIDE":
        return (
            f"{clock(result.duration_ms)}, {moves(result.moves)}"
            if result.moves is not None
            else clock(result.duration_ms)
        )
    if game == "SNAKE":
        return f"{result.score} {_plural(abs(result.score), ('звёздочка', 'звёздочки', 'звёздочек'))}"
    return f"{result.score} {_plural(abs(result.score), ('очко', 'очка', 'очков'))}"
