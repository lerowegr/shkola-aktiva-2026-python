"""«Угадай по пикселям»: герой Школы открывается из крупных пикселей."""

from __future__ import annotations

from dataclasses import dataclass

from app.games.rng import Rng, shuffled


@dataclass(frozen=True)
class PixelPuzzle:
    src: str
    name: str


#: Маскоты и объекты бренда: картинки уже лежат в public/brand.
PUZZLES: list[PixelPuzzle] = [
    PixelPuzzle("/brand/mascots/green.webp", "Зелёный маскот"),
    PixelPuzzle("/brand/mascots/orange.webp", "Оранжевый маскот"),
    PixelPuzzle("/brand/mascots/purple.webp", "Фиолетовый маскот"),
    PixelPuzzle("/brand/mascots/yellow-b.webp", "Жёлтый маскот"),
    PixelPuzzle("/brand/mascots/blue-a.webp", "Синий маскот"),
    PixelPuzzle("/brand/mascots/cyan.webp", "Голубой маскот"),
    PixelPuzzle("/brand/mascots/black-a.webp", "Чёрный маскот"),
    PixelPuzzle("/brand/mascots/orange-angry.webp", "Сердитый маскот"),
    PixelPuzzle("/brand/objects/heart-pixel.webp", "Пиксельное сердце"),
    PixelPuzzle("/brand/objects/star-pixel.webp", "Пиксельная звезда"),
    PixelPuzzle("/brand/objects/asterisk-pixel.webp", "Пиксельная звёздочка"),
    PixelPuzzle("/brand/objects/moon-pixel.webp", "Пиксельная луна"),
    PixelPuzzle("/brand/objects/flame-pixel.webp", "Пиксельное пламя"),
    PixelPuzzle("/brand/objects/smile-pixel.webp", "Пиксельный смайлик"),
    PixelPuzzle("/brand/objects/cursor-pixel.webp", "Пиксельный курсор"),
    PixelPuzzle("/brand/objects/lightning-pixel.webp", "Пиксельная молния"),
]

#: Размер блока в пикселях на каждой стадии; 0 — исходник.
STAGE_BLOCKS = [48, 24, 12, 6, 0]
_ROUND_BASE = [500, 400, 300, 200, 100]


@dataclass(frozen=True)
class PixelRound:
    src: str
    name: str
    options: list[str]
    correct: int


def build_party(rng: Rng, rounds: int = 5) -> list[PixelRound]:
    """Партия: пять разных загадок, у каждой четыре варианта ответа."""
    result: list[PixelRound] = []
    for puzzle in shuffled(PUZZLES, rng)[:rounds]:
        distractors = [
            other.name for other in shuffled([other for other in PUZZLES if other.name != puzzle.name], rng)[:3]
        ]
        options = shuffled([puzzle.name, *distractors], rng)
        result.append(
            PixelRound(
                src=puzzle.src,
                name=puzzle.name,
                options=options,
                correct=options.index(puzzle.name),
            )
        )
    return result


def round_score(stage: int, seconds: int, wrong: int) -> int:
    """Очки раунда: стадия + скорость − ошибки, в минус не уходит."""
    base = _ROUND_BASE[min(max(stage, 0), len(_ROUND_BASE) - 1)]
    return max(0, base + max(0, 30 - seconds) * 2 - wrong * 50)
