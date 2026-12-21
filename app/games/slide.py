"""«Пятнашки» n×n: плитки 1…n²−1 и пустое место 0."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from app.games.rng import Rng

Direction = Literal["up", "down", "left", "right"]


def solved_board(n: int) -> list[int]:
    return [*range(1, n * n), 0]


def is_solved(board: Sequence[int]) -> bool:
    last = len(board) - 1
    return all(tile == (0 if index == last else index + 1) for index, tile in enumerate(board))


def _neighbors(n: int, index: int) -> list[int]:
    row = index // n
    col = index % n
    values = [
        index - n if row > 0 else -1,
        index + n if row < n - 1 else -1,
        index - 1 if col > 0 else -1,
        index + 1 if col < n - 1 else -1,
    ]
    return [value for value in values if value >= 0]


def slide(board: Sequence[int], n: int, index: int) -> list[int] | None:
    """Сдвинуть плитку с позиции index на пустое место, если оно рядом."""
    empty = board.index(0)
    if index not in _neighbors(n, empty):
        return None
    next_board = list(board)
    next_board[empty] = next_board[index]
    next_board[index] = 0
    return next_board


def slide_by_key(board: Sequence[int], n: int, direction: Direction) -> list[int] | None:
    """Стрелка двигает плитку в эту сторону: «вверх» — плитка под пустым местом."""
    empty = board.index(0)
    row = empty // n
    col = empty % n
    if direction == "up":
        source = empty + n if row < n - 1 else -1
    elif direction == "down":
        source = empty - n if row > 0 else -1
    elif direction == "left":
        source = empty + 1 if col < n - 1 else -1
    else:
        source = empty - 1 if col > 0 else -1
    return slide(board, n, source) if source >= 0 else None


def shuffle_board(n: int, rng: Rng, steps: int = 160) -> list[int]:
    board = solved_board(n)
    previous = -1
    step = 0
    while step < steps or is_solved(board):
        empty = board.index(0)
        # Не возвращаем плитку туда, откуда она только что пришла.
        options = [index for index in _neighbors(n, empty) if index != previous]
        pick = options[int(rng() * len(options))]
        moved = slide(board, n, pick)
        assert moved is not None
        board = moved
        previous = empty
        step += 1
    return board
