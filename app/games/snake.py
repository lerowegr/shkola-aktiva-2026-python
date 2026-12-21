"""«Змейка»: поле 17×17, партия 90 секунд или до смерти."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from app.domain.games.rules import SNAKE_SECONDS
from app.games.rng import Rng

SNAKE_COLS = 17
SNAKE_ROWS = 17
#: Длина партии в миллисекундах — из правил (app/domain/games/rules.py).
SNAKE_MS = SNAKE_SECONDS * 1000

_BASE_STEP = 140
_MIN_STEP = 90

SnakeDir = Literal["up", "down", "left", "right"]


@dataclass(frozen=True)
class SnakeState:
    #: Клетки тела от головы к хвосту.
    body: list[int]
    dir: SnakeDir
    queue: list[SnakeDir]
    food: int
    score: int
    time_ms: int
    acc: int
    alive: bool


@dataclass(frozen=True)
class SnakeStep:
    state: SnakeState
    ate: bool


_DELTA: dict[SnakeDir, int] = {
    "up": -SNAKE_COLS,
    "down": SNAKE_COLS,
    "left": -1,
    "right": 1,
}
_OPPOSITE: dict[SnakeDir, SnakeDir] = {
    "up": "down",
    "down": "up",
    "left": "right",
    "right": "left",
}


def _free_cell(body: list[int], rng: Rng) -> int:
    taken = set(body)
    free = [index for index in range(SNAKE_COLS * SNAKE_ROWS) if index not in taken]
    if not free:
        return 0
    return free[int(rng() * len(free))]


def snake_step_ms(score: int) -> int:
    return max(_MIN_STEP, _BASE_STEP - score * 2)


def create_snake(rng: Rng) -> SnakeState:
    middle = (SNAKE_ROWS // 2) * SNAKE_COLS + 3
    body = [middle + 2, middle + 1, middle]
    return SnakeState(
        body=body,
        dir="right",
        queue=[],
        food=_free_cell(body, rng),
        score=0,
        time_ms=0,
        acc=0,
        alive=True,
    )


def input(state: SnakeState, direction: SnakeDir) -> SnakeState:  # noqa: A001 - имя из исходной игры
    """Повернуть: разворот и повторы игнорируются, очередь не длиннее трёх."""
    if not state.alive:
        return state
    last = state.queue[-1] if state.queue else state.dir
    if direction == last or direction == _OPPOSITE[last] or len(state.queue) >= 3:
        return state
    return replace(state, queue=[*state.queue, direction])


def _move_once(state: SnakeState, rng: Rng) -> SnakeStep:
    queue = list(state.queue)
    direction = queue.pop(0) if queue else state.dir
    head = state.body[0]
    col = head % SNAKE_COLS
    # Уход за край по горизонтали — тоже стена, а не перенос на другой край.
    if (direction == "left" and col == 0) or (direction == "right" and col == SNAKE_COLS - 1):
        return SnakeStep(state=replace(state, alive=False), ate=False)
    next_cell = head + _DELTA[direction]
    eating = next_cell == state.food
    # Хвост, который сейчас уйдёт, — не препятствие.
    obstacle = state.body if eating else state.body[:-1]
    if next_cell < 0 or next_cell >= SNAKE_COLS * SNAKE_ROWS or next_cell in obstacle:
        return SnakeStep(state=replace(state, alive=False), ate=False)
    body = [next_cell, *state.body]
    if not eating:
        body.pop()
    return SnakeStep(
        state=replace(
            state,
            body=body,
            dir=direction,
            queue=queue,
            food=_free_cell(body, rng) if eating else state.food,
            score=state.score + 1 if eating else state.score,
        ),
        ate=eating,
    )


def step(state: SnakeState, dt_ms: int, rng: Rng) -> SnakeStep:
    if not state.alive:
        return SnakeStep(state=state, ate=False)
    time_ms = min(state.time_ms + dt_ms, SNAKE_MS)
    if time_ms >= SNAKE_MS:
        return SnakeStep(state=replace(state, time_ms=time_ms, alive=False), ate=False)

    current = replace(state, time_ms=time_ms, acc=state.acc + dt_ms)
    ate = False
    guard = SNAKE_COLS * SNAKE_ROWS
    while current.acc >= snake_step_ms(current.score) and guard > 0:
        guard -= 1
        current = replace(current, acc=current.acc - snake_step_ms(current.score))
        moved = _move_once(current, rng)
        current = moved.state
        ate = ate or moved.ate
        if not current.alive:
            break
    return SnakeStep(state=current, ate=ate)
