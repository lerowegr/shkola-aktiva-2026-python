"""«2048 с маскотами»: сдвиги и слияния на поле 4×4, 11 ступеней."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from app.domain.games.rules import MERGE_SECONDS
from app.games.rng import Rng

MERGE_SIZE = 4
#: Лимит партии в миллисекундах — из правил (app/domain/games/rules.py).
MERGE_MS = MERGE_SECONDS * 1000

MergeDir = Literal["up", "down", "left", "right"]


@dataclass(frozen=True)
class MergeTile:
    id: int
    #: Показатель степени: значение плитки = 2^exp.
    exp: int


@dataclass(frozen=True)
class MergeState:
    board: list[MergeTile | None]
    next_id: int
    score: int
    time_ms: int
    over: bool


@dataclass(frozen=True)
class MergeMove:
    state: MergeState
    gained: int
    moved: bool


def value_of(tile: MergeTile) -> int:
    return int(2**tile.exp)


def stage_image(exp: int) -> str:
    """Картинка ступени: маскоты растут, вершина — стикер-логотип."""
    faces = [
        "/brand/mascots/green.webp",
        "/brand/mascots/orange.webp",
        "/brand/mascots/purple.webp",
        "/brand/mascots/yellow-b.webp",
        "/brand/mascots/blue-a.webp",
        "/brand/mascots/cyan.webp",
        "/brand/mascots/black-a.webp",
        "/brand/mascots/orange-angry.webp",
        "/brand/mascots/green-angry.webp",
        "/brand/mascots/purple-angry.webp",
        "/brand/logo-sticker.webp",
    ]
    return faces[min(max(exp - 1, 0), len(faces) - 1)]


STAGES = [2 ** (index + 1) for index in range(11)]


def _spawn(board: list[MergeTile | None], next_id: int, rng: Rng) -> tuple[list[MergeTile | None], int]:
    empty = [index for index, tile in enumerate(board) if tile is None]
    if not empty:
        return board, next_id
    at = empty[int(rng() * len(empty))]
    next_board = list(board)
    next_board[at] = MergeTile(id=next_id, exp=1 if rng() < 0.9 else 2)
    return next_board, next_id + 1


def create_merge(rng: Rng) -> MergeState:
    empty: list[MergeTile | None] = [None] * (MERGE_SIZE * MERGE_SIZE)
    first = _spawn(empty, 1, rng)
    second = _spawn(first[0], first[1], rng)
    return MergeState(board=second[0], next_id=second[1], score=0, time_ms=0, over=False)


def _lines(direction: MergeDir) -> list[list[int]]:
    n = MERGE_SIZE
    rows = [[row * n + col for col in range(n)] for row in range(n)]
    if direction == "left":
        return rows
    if direction == "right":
        return [list(reversed(row)) for row in rows]
    cols = [[row * n + col for row in range(n)] for col in range(n)]
    if direction == "up":
        return cols
    return [list(reversed(col)) for col in cols]


def _has_moves(board: list[MergeTile | None]) -> bool:
    if any(tile is None for tile in board):
        return True
    n = MERGE_SIZE
    for row in range(n):
        for col in range(n):
            tile = board[row * n + col]
            assert tile is not None
            if col + 1 < n and board[row * n + col + 1].exp == tile.exp:  # type: ignore[union-attr]
                return True
            if row + 1 < n and board[(row + 1) * n + col].exp == tile.exp:  # type: ignore[union-attr]
                return True
    return False


def move(state: MergeState, direction: MergeDir, rng: Rng) -> MergeMove:
    """Сдвинуть и слить; после удачного хода появляется новая плитка."""
    if state.over:
        return MergeMove(state=state, gained=0, moved=False)
    board: list[MergeTile | None] = [None] * (MERGE_SIZE * MERGE_SIZE)
    gained = 0
    moved = False

    for line in _lines(direction):
        tiles = [state.board[index] for index in line if state.board[index] is not None]
        merged: list[dict[str, int | bool]] = []
        for tile in tiles:
            assert tile is not None
            last = merged[-1] if merged else None
            if last is not None and last["exp"] == tile.exp and not last["merged"]:
                last["exp"] = int(last["exp"]) + 1
                last["merged"] = True
                gained += 2 ** int(last["exp"])
                moved = True
            else:
                merged.append({"id": tile.id, "exp": tile.exp, "merged": False})
        for position, index in enumerate(line):
            tile_data = merged[position] if position < len(merged) else None
            if tile_data is not None:
                board[index] = MergeTile(id=int(tile_data["id"]), exp=int(tile_data["exp"]))
            else:
                board[index] = None
            previous_tile = state.board[index]
            current_tile = board[index]
            if (previous_tile.id if previous_tile is not None else None) != (
                current_tile.id if current_tile is not None else None
            ):
                moved = True

    if not moved:
        return MergeMove(state=state, gained=0, moved=False)
    spawned_board, spawned_next_id = _spawn(board, state.next_id, rng)
    next_state = MergeState(
        board=spawned_board,
        next_id=spawned_next_id,
        score=state.score + gained,
        time_ms=state.time_ms,
        over=not _has_moves(spawned_board),
    )
    return MergeMove(state=next_state, gained=gained, moved=True)


def tick_time(state: MergeState, dt_ms: int) -> MergeState:
    """Сколько миллисекунд прошло — тикает компонент; лимит — в правилах."""
    if state.over:
        return state
    time_ms = min(state.time_ms + dt_ms, MERGE_MS)
    return replace(state, time_ms=time_ms, over=time_ms >= MERGE_MS or state.over)
