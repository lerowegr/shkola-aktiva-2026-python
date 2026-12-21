"""«Тетрис»: стакан 10×20, семь фигур, партия две минуты."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from app.domain.games.rules import TETRIS_SECONDS, js_round
from app.games.rng import Rng, shuffled

COLS = 10
ROWS = 20
#: Длина партии в миллисекундах — из правил (app/domain/games/rules.py).
TETRIS_MS = TETRIS_SECONDS * 1000

PieceType = Literal["I", "O", "T", "S", "Z", "J", "L"]
PIECE_TYPES: list[PieceType] = ["I", "O", "T", "S", "Z", "J", "L"]

Cell = tuple[int, int]

_BASE: dict[PieceType, list[Cell]] = {
    "I": [(0, 1), (1, 1), (2, 1), (3, 1)],
    "O": [(1, 0), (2, 0), (1, 1), (2, 1)],
    "T": [(1, 0), (0, 1), (1, 1), (2, 1)],
    "S": [(1, 0), (2, 0), (0, 1), (1, 1)],
    "Z": [(0, 0), (1, 0), (1, 1), (2, 1)],
    "J": [(0, 0), (0, 1), (1, 1), (2, 1)],
    "L": [(2, 0), (0, 1), (1, 1), (2, 1)],
}


def cells_of(piece_type: PieceType, rot: int) -> list[Cell]:
    """Клетки фигуры после поворота: крутим в квадрате 4×4 и сдвигаем к нулю."""
    cells = list(_BASE[piece_type])
    for _ in range(((rot % 4) + 4) % 4):
        cells = [(3 - y, x) for x, y in cells]
    min_x = min(x for x, _y in cells)
    min_y = min(y for _x, y in cells)
    return [(x - min_x, y - min_y) for x, y in cells]


@dataclass(frozen=True)
class Active:
    type: PieceType
    rot: int
    x: int
    y: int


@dataclass(frozen=True)
class TetrisState:
    #: Стакан построчно: 0 — пусто, иначе номер фигуры (1…7).
    board: list[int]
    active: Active | None
    bag: list[PieceType]
    score: int
    lines: int
    level: int
    time_ms: int
    fall_acc: int
    over: bool


@dataclass(frozen=True)
class TickResult:
    state: TetrisState
    locked: bool
    cleared: int


_KICKS: tuple[Cell, ...] = ((0, 0), (-1, 0), (1, 0), (0, -1), (-1, -1), (1, -1))
_LINE_POINTS = [0, 100, 300, 500, 800]


def fall_interval(level: int) -> int:
    """Интервал падения в миллисекундах: выше уровень — быстрее."""
    return max(60, js_round(800 * (0.85 ** (level - 1))))


def level_for(lines: int) -> int:
    return lines // 10 + 1


def _fits(board: list[int], piece_type: PieceType, rot: int, x: int, y: int) -> bool:
    for dx, dy in cells_of(piece_type, rot):
        col = x + dx
        row = y + dy
        if not (0 <= col < COLS and 0 <= row < ROWS):
            return False
        if board[row * COLS + col] != 0:
            return False
    return True


def _take_from_bag(bag: list[PieceType], rng: Rng) -> tuple[list[PieceType], PieceType]:
    full = list(shuffled(PIECE_TYPES, rng)) if not bag else list(bag)
    return full[1:], full[0]


def _spawn(state: TetrisState, rng: Rng) -> TetrisState:
    """Поставить следующую фигуру; не влезла — партия окончена."""
    bag, piece_type = _take_from_bag(state.bag, rng)
    active = Active(type=piece_type, rot=0, x=3, y=0)
    if not _fits(state.board, piece_type, 0, active.x, active.y):
        return replace(state, bag=bag, active=None, over=True)
    return replace(state, bag=bag, active=active, fall_acc=0)


def create_tetris(rng: Rng) -> TetrisState:
    return _spawn(
        TetrisState(
            board=[0] * (COLS * ROWS),
            active=None,
            bag=[],
            score=0,
            lines=0,
            level=1,
            time_ms=0,
            fall_acc=0,
            over=False,
        ),
        rng,
    )


def try_move(state: TetrisState, dx: int, dy: int) -> TetrisState:
    """Сдвинуть фигуру; стена или куча — стоим на месте."""
    active = state.active
    if state.over or active is None:
        return state
    if not _fits(state.board, active.type, active.rot, active.x + dx, active.y + dy):
        return state
    return replace(state, active=replace(active, x=active.x + dx, y=active.y + dy))


def try_rotate(state: TetrisState, direction: Literal[1, -1]) -> TetrisState:
    """Повернуть фигуру; рядом стена — пробуем подножки."""
    active = state.active
    if state.over or active is None:
        return state
    rot = (((active.rot + direction) % 4) + 4) % 4
    for kick_x, kick_y in _KICKS:
        if _fits(state.board, active.type, rot, active.x + kick_x, active.y + kick_y):
            return replace(
                state,
                active=replace(active, rot=rot, x=active.x + kick_x, y=active.y + kick_y),
            )
    return state


def _lock(state: TetrisState, rng: Rng) -> tuple[TetrisState, int]:
    active = state.active
    if active is None:
        return state, 0
    board = list(state.board)
    value = PIECE_TYPES.index(active.type) + 1
    for dx, dy in cells_of(active.type, active.rot):
        row = active.y + dy
        col = active.x + dx
        if 0 <= row < ROWS and 0 <= col < COLS:
            board[row * COLS + col] = value
    cleared = 0
    # Собираем несгоревшие ряды заново.
    rows: list[list[int]] = []
    for row in range(ROWS):
        line = board[row * COLS : row * COLS + COLS]
        if all(cell != 0 for cell in line):
            cleared += 1
        else:
            rows.append(line)
    while len(rows) < ROWS:
        rows.insert(0, [0] * COLS)
    lines = state.lines + cleared
    scored = replace(state, board=[cell for line in rows for cell in line], lines=lines, level=level_for(lines))
    scored = replace(scored, score=state.score + _LINE_POINTS[min(cleared, 4)] * state.level)
    return _spawn(scored, rng), cleared


def hard_drop(state: TetrisState, rng: Rng) -> TetrisState:
    """Мгновенно уронить фигуру: +2 очка за клетку."""
    if state.over or state.active is None:
        return state
    target_y = ghost_y(state)
    dist = target_y - state.active.y
    locked, _cleared = _lock(replace(state, active=replace(state.active, y=target_y)), rng)
    return replace(locked, score=locked.score + dist * 2)


def ghost_y(state: TetrisState) -> int:
    """На сколько рядов вниз фигура долетит сама."""
    active = state.active
    if active is None:
        return 0
    y = active.y
    while _fits(state.board, active.type, active.rot, active.x, y + 1):
        y += 1
    return y


def tick(state: TetrisState, dt_ms: int, rng: Rng, soft: bool = False) -> TickResult:
    """Один шаг времени: dtMs — миллисекунд, soft — держать «вниз» (+1 за клетку)."""
    if state.over or state.active is None:
        return TickResult(state=state, locked=False, cleared=0)
    time_ms = min(state.time_ms + dt_ms, TETRIS_MS)
    if time_ms >= TETRIS_MS:
        return TickResult(state=replace(state, time_ms=time_ms, over=True), locked=False, cleared=0)

    current = replace(state, time_ms=time_ms, fall_acc=state.fall_acc + dt_ms * (20 if soft else 1))
    locked = False
    cleared = 0
    guard = ROWS + 2
    while current.fall_acc >= fall_interval(current.level) and guard > 0:
        guard -= 1
        current = replace(current, fall_acc=current.fall_acc - fall_interval(current.level))
        active = current.active
        if active is None:
            break
        if _fits(current.board, active.type, active.rot, active.x, active.y + 1):
            current = replace(
                current,
                active=replace(active, y=active.y + 1),
                score=current.score + (1 if soft else 0),
            )
        else:
            current, cleared = _lock(current, rng)
            locked = True
            if current.over:
                break
    return TickResult(state=current, locked=locked, cleared=cleared)
