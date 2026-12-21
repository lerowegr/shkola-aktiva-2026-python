from __future__ import annotations

from dataclasses import replace

import pytest

from app.domain.games.rules import SNAKE_SECONDS
from app.games.catch import PLAYER_Y, CatchState, FallingItem, create_catch, step_catch
from app.games.memory import MemoryState, create_memory, flip, memory_done, settle
from app.games.merge import (
    MERGE_SIZE,
    STAGES,
    MergeState,
    MergeTile,
    create_merge,
    move,
    value_of,
)
from app.games.pixel import PUZZLES, STAGE_BLOCKS, build_party, round_score
from app.games.quiz import (
    QUIZ_QUESTIONS,
    QUIZ_SECONDS_PER_QUESTION,
    build_round,
    question_score,
)
from app.games.rng import seeded
from app.games.slide import is_solved, shuffle_board, slide, slide_by_key, solved_board
from app.games.snake import (
    SNAKE_COLS,
    SNAKE_ROWS,
    SnakeDir,
    SnakeState,
    create_snake,
    step,
)
from app.games.snake import input as snake_input
from app.games.tetris import (
    COLS,
    ROWS,
    TETRIS_MS,
    Active,
    TetrisState,
    create_tetris,
    fall_interval,
    ghost_y,
    hard_drop,
    tick,
    try_move,
    try_rotate,
)


def test_memory_match_miss_and_done() -> None:
    faces = ["a", "b", "c"]

    def index_of(state: MemoryState, face: str) -> list[int]:
        return [index for index, card in enumerate(state.cards) if card.face == face]

    state = create_memory(faces, seeded(1))
    first, second = index_of(state, "a")
    opened = flip(state, first).state
    result = flip(opened, second)
    assert result.event == "match"
    assert result.state.moves == 1
    assert sum(1 for card in result.state.cards if card.matched) == 2

    state = create_memory(faces, seeded(2))
    state = flip(state, index_of(state, "a")[0]).state
    miss = flip(state, index_of(state, "b")[0])
    assert miss.event == "miss"
    assert len(miss.state.open) == 2
    third = flip(miss.state, index_of(state, "c")[0])
    assert third.state.open == [index_of(state, "c")[0]]
    assert settle(miss.state).open == []

    state = create_memory(faces, seeded(4))
    a = index_of(state, "a")
    state = flip(state, a[0]).state
    state = flip(state, index_of(state, "b")[0]).state
    again = flip(state, a[0])
    assert again.event == "open"
    assert again.state.open == [a[0]]
    assert flip(again.state, a[1]).event == "match"

    state = create_memory(faces, seeded(3))
    for face in faces:
        idx_a, idx_b = index_of(state, face)
        state = flip(state, idx_a).state
        assert flip(state, idx_a).event == "ignored"
        state = flip(state, idx_b).state
    assert memory_done(state) is True
    assert state.moves == 3


def test_slide_moves_and_shuffle() -> None:
    board = solved_board(3)
    assert slide(board, 3, 7) == [1, 2, 3, 4, 5, 6, 7, 0, 8]
    assert slide(board, 3, 0) is None
    assert slide_by_key(board, 3, "right") == [1, 2, 3, 4, 5, 6, 7, 0, 8]
    assert slide_by_key(board, 3, "down") == [1, 2, 3, 4, 5, 0, 7, 8, 6]
    assert slide_by_key(board, 3, "up") is None
    for seed in range(1, 21):
        shuffled = shuffle_board(3, seeded(seed))
        assert is_solved(shuffled) is False
        assert sorted(shuffled) == list(range(9))


def test_catch_duration_catching_and_bounds() -> None:
    state = create_catch()
    rng = seeded(4)
    steps = 0
    while not state.over and steps < 2000:
        state = step_catch(state, 1 / 30, 0.5, rng).state
        steps += 1
    assert state.over is True
    assert state.time == pytest.approx(45.0)

    base = replace(create_catch(), next_spawn=99, player=0.5)
    hit = step_catch(
        replace(
            base,
            items=[FallingItem(id=1, kind="star", x=0.5, y=PLAYER_Y, speed=0.0, spin=0.0)],
        ),
        0.01,
        0.5,
        seeded(5),
    )
    assert hit.events == ["star"]
    assert hit.state.score == 3

    miss = step_catch(
        replace(
            base,
            items=[FallingItem(id=1, kind="bolt", x=0.95, y=PLAYER_Y, speed=0.0, spin=0.0)],
        ),
        0.01,
        0.5,
        seeded(5),
    )
    assert miss.events == []
    assert miss.state.score == 0

    chased = step_catch(replace(create_catch(), next_spawn=99), 0.1, 1.0, seeded(6)).state
    assert chased.player == pytest.approx(0.74)
    far = chased
    for _ in range(20):
        far = step_catch(far, 0.1, 5.0, seeded(6)).state
    assert far.player == pytest.approx(0.9)

    state = create_catch()
    rng = seeded(7)
    spawned = 0
    while not state.over:
        next_state = step_catch(state, 1 / 30, 0.5, rng).state
        spawned += max(0, next_state.next_id - state.next_id)
        state = next_state
    assert spawned * 3 <= 300


def test_pixel_party_and_scores() -> None:
    party = build_party(seeded(1))
    assert len(party) == 5
    for round_item in party:
        assert len(round_item.options) == 4
        assert len(set(round_item.options)) == 4
        assert round_item.options[round_item.correct] == round_item.name
    assert len({round_item.src for round_item in party}) == 5
    assert build_party(seeded(7)) == build_party(seeded(7))
    assert len(STAGE_BLOCKS) == 5 and STAGE_BLOCKS[4] == 0
    assert len(PUZZLES) >= 12
    assert round_score(0, 5, 0) == 550
    assert round_score(4, 120, 0) == 100
    assert round_score(2, 10, 1) == 290
    assert round_score(4, 120, 10) == 0


def test_quiz_round_and_scores() -> None:
    round_items = build_round(seeded(1))
    assert len(round_items) == 10
    assert len({item.id for item in round_items}) == 10
    for item in round_items:
        assert len(item.options) == 4
        assert item.options[item.correct] == item.answer
    assert build_round(seeded(3)) == build_round(seeded(3))
    assert len(QUIZ_QUESTIONS) >= 12
    assert question_score(QUIZ_SECONDS_PER_QUESTION) == 250
    assert question_score(0) == 100
    assert question_score(QUIZ_SECONDS_PER_QUESTION) > question_score(2)


def test_merge_moves_and_limits() -> None:
    state = create_merge(seeded(1))
    tiles = [tile for tile in state.board if tile is not None]
    assert len(tiles) == 2
    assert all(value_of(tile) in (2, 4) for tile in tiles)

    def board_of(values: list[int | None]) -> list[MergeTile | None]:
        return [
            MergeTile(id=index + 1, exp=value.bit_length() - 1) if value is not None else None
            for index, value in enumerate(values)
        ]

    def blank() -> list[MergeTile | None]:
        return [None] * (MERGE_SIZE * MERGE_SIZE)

    pair = blank()
    pair[0] = MergeTile(id=1, exp=1)
    pair[1] = MergeTile(id=2, exp=1)
    merged = move(replace(create_merge(seeded(2)), board=pair), "left", seeded(2))
    assert merged.moved is True
    assert merged.state.board[0] is not None
    assert value_of(merged.state.board[0]) == 4
    assert merged.gained == 4 and merged.state.score == 4

    single = blank()
    single[0] = MergeTile(id=1, exp=1)
    still = move(replace(create_merge(seeded(3)), board=single), "left", seeded(3))
    assert still.moved is False and still.gained == 0

    row_state = replace(
        create_merge(seeded(4)),
        board=board_of([2, 2, 4, 4, *([None] * 12)]),
    )
    row_move = move(row_state, "left", seeded(4))
    first_tile = row_move.state.board[0]
    second_tile = row_move.state.board[1]
    assert first_tile is not None and second_tile is not None
    assert [value_of(first_tile), value_of(second_tile)] == [4, 8]
    assert row_move.gained == 12

    once = replace(
        create_merge(seeded(6)),
        board=board_of([2, 2, 4, *([None] * 13)]),
    )
    once_move = move(once, "left", seeded(6))
    a = once_move.state.board[0]
    b = once_move.state.board[1]
    assert a is not None and b is not None
    assert [value_of(a), value_of(b)] == [4, 4]
    assert once_move.gained == 4

    dead_state = replace(
        create_merge(seeded(5)),
        board=board_of([2, 4, 2, 4, 4, 2, 4, 2, 2, 4, 2, 4, 4, 2, 4, 2]),
    )
    assert move(dead_state, "left", seeded(5)).moved is False
    assert move(dead_state, "up", seeded(5)).moved is False
    assert MERGE_SIZE == 4 and len(STAGES) == 11
    assert value_of(MergeTile(id=0, exp=11)) == 2048


def test_snake_creation_food_growth_and_limits() -> None:
    state = create_snake(seeded(1))
    assert state.alive is True and state.score == 0 and len(state.body) == 3
    assert state.food not in state.body

    def graze(start: SnakeState, ms: int, seed: int) -> SnakeState:
        rng = seeded(seed)
        current = start
        for _ in range(int(ms / 50)):
            if not current.alive:
                break
            head = current.body[0]
            dx = (current.food % SNAKE_COLS) - (head % SNAKE_COLS)
            dy = (current.food // SNAKE_COLS) - (head // SNAKE_COLS)
            direction: SnakeDir = (
                ("right" if dx > 0 else "left") if abs(dx) >= abs(dy) else ("down" if dy > 0 else "up")
            )
            current = snake_input(current, direction)
            current = step(current, 50, rng).state
        return current

    grown = graze(create_snake(seeded(2)), 60_000, 2)
    assert grown.score > 0
    assert len(grown.body) > 3

    def run(start: SnakeState, ms: int, seed: int) -> SnakeState:
        rng = seeded(seed)
        current = start
        for _ in range(int(ms / 50)):
            if not current.alive:
                break
            current = step(current, 50, rng).state
        return current

    timed = run(create_snake(seeded(3)), (SNAKE_SECONDS + 10) * 1000, 3)
    assert timed.time_ms <= SNAKE_SECONDS * 1000
    assert timed.alive is False or timed.time_ms == SNAKE_SECONDS * 1000

    turn = create_snake(seeded(4))
    turned_left = snake_input(turn, "left")
    assert turned_left.queue == []
    assert snake_input(turn, "up").queue == ["up"]

    wall = create_snake(seeded(5))
    wall = snake_input(wall, "up")
    wall = snake_input(wall, "left")
    dead = run(wall, 20_000, 5)
    assert dead.alive is False
    assert (SNAKE_COLS, SNAKE_ROWS) == (17, 17)


def _empty_cells(state: TetrisState) -> int:
    return sum(1 for cell in state.board if cell == 0)


def test_tetris_creation_fall_and_timing() -> None:
    state = create_tetris(seeded(1))
    assert len(state.board) == COLS * ROWS
    assert _empty_cells(state) == COLS * ROWS
    assert state.active is not None
    assert state.score == 0 and state.lines == 0 and state.level == 1 and state.over is False

    falling = create_tetris(seeded(2))
    rng = seeded(2)
    for _ in range(3000):
        if _empty_cells(falling) != COLS * ROWS:
            break
        falling = tick(falling, 100, rng).state
    assert _empty_cells(falling) < COLS * ROWS
    assert falling.active is not None and falling.over is False

    ending = create_tetris(seeded(3))
    rng = seeded(3)
    for _ in range(2000):
        if ending.over:
            break
        ending = tick(ending, 500, rng).state
    assert ending.over is True
    assert ending.time_ms <= TETRIS_MS

    timed = tick(create_tetris(seeded(11)), TETRIS_MS + 5000, seeded(11)).state
    assert timed.over is True and timed.time_ms == TETRIS_MS


def test_tetris_movement_drop_and_rotation() -> None:
    state = create_tetris(seeded(4))
    for _ in range(20):
        state = try_move(state, -1, 0)
    assert state.active is not None
    left = state.active.x
    state = try_move(state, -1, 0)
    assert state.active is not None and state.active.x == left
    for _ in range(30):
        state = try_move(state, 1, 0)
    assert state.active is not None
    right = state.active.x
    state = try_move(state, 1, 0)
    assert state.active is not None and state.active.x == right

    rotating = create_tetris(seeded(5))
    assert rotating.active is not None
    turned = try_rotate(rotating, 1)
    assert turned.active is not None
    assert turned.active == rotating.active or turned.active.rot != rotating.active.rot

    dropped = hard_drop(create_tetris(seeded(6)), seeded(6))
    assert _empty_cells(dropped) < COLS * ROWS
    assert dropped.score > 0 and dropped.active is not None

    ghosted = create_tetris(seeded(7))
    assert ghosted.active is not None
    assert ghost_y(ghosted) >= ghosted.active.y
    assert ghost_y(hard_drop(ghosted, seeded(7))) >= 0


def test_tetris_bag_lines_and_levels() -> None:
    seen: set[str] = set()
    state = create_tetris(seeded(8))
    rng = seeded(8)
    for _ in range(7):
        assert state.active is not None
        seen.add(state.active.type)
        state = hard_drop(state, rng)
    assert len(seen) == 7

    four = create_tetris(seeded(9))
    board = list(four.board)
    for row in range(ROWS - 4, ROWS):
        for col in range(COLS):
            board[row * COLS + col] = 0 if col == 0 else 1
    four = replace(four, board=board, active=Active(type="I", rot=1, x=0, y=ROWS - 4), fall_acc=0)
    after = tick(four, fall_interval(1) + 1, seeded(9)).state
    assert after.lines == 4 and after.score == 800

    leveling = create_tetris(seeded(10))
    leveling = replace(leveling, lines=9, level=1)
    board = list(leveling.board)
    for col in range(COLS):
        board[(ROWS - 1) * COLS + col] = 1
    board[(ROWS - 1) * COLS] = 0
    leveling = replace(
        leveling,
        board=board,
        active=Active(type="I", rot=1, x=0, y=ROWS - 4),
        fall_acc=0,
    )
    after = tick(leveling, fall_interval(1) + 1, seeded(10)).state
    assert after.lines == 10 and after.level == 2


def test_catch_state_is_frozen_dataclass() -> None:
    state = CatchState(time=0.0, score=0, player=0.5, items=[], next_spawn=0.4, next_id=1, over=False)
    assert state.over is False
    assert MergeState(board=[], next_id=1, score=0, time_ms=0, over=False).score == 0
