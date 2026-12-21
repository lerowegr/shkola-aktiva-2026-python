"""«Лови»: сверху падают стеклянные объекты, маскот внизу ловит их."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from app.domain.games.rules import CATCH_SECONDS
from app.games.rng import Rng

ItemKind = Literal["heart", "asterisk", "moon", "star", "bolt"]


@dataclass(frozen=True)
class FallingItem:
    id: int
    kind: ItemKind
    x: float
    y: float
    speed: float
    spin: float


@dataclass(frozen=True)
class CatchState:
    time: float
    score: int
    player: float
    items: list[FallingItem]
    next_spawn: float
    next_id: int
    over: bool


@dataclass(frozen=True)
class CatchStep:
    state: CatchState
    events: list[ItemKind]


POINTS: dict[ItemKind, int] = {"heart": 1, "asterisk": 1, "moon": 1, "star": 3, "bolt": -3}
PLAYER_Y = 0.88
PLAYER_WIDTH = 0.2
ITEM_SIZE = 0.11
_PLAYER_SPEED = 2.4
_ITEMS: tuple[ItemKind, ...] = ("heart", "asterisk", "moon")


def create_catch() -> CatchState:
    return CatchState(time=0.0, score=0, player=0.5, items=[], next_spawn=0.4, next_id=1, over=False)


def _pick_kind(rng: Rng) -> ItemKind:
    roll = rng()
    if roll < 0.22:
        return "bolt"
    if roll < 0.3:
        return "star"
    return _ITEMS[int(rng() * 3)]


def step_catch(state: CatchState, dt: float, target: float, rng: Rng) -> CatchStep:
    """Один шаг: dt — секунды, target — куда тянется маскот (0…1)."""
    if state.over:
        return CatchStep(state=state, events=[])

    time = min(state.time + dt, CATCH_SECONDS)
    progress = time / CATCH_SECONDS
    reach = _PLAYER_SPEED * dt
    half = PLAYER_WIDTH / 2
    goal = min(1 - half, max(half, target))
    player = state.player + max(-reach, min(reach, goal - state.player))

    next_spawn = state.next_spawn
    next_id = state.next_id
    items = [replace(item, y=item.y + item.speed * dt) for item in state.items]
    next_spawn -= dt
    while next_spawn <= 0:
        kind = _pick_kind(rng)
        x = ITEM_SIZE / 2 + rng() * (1 - ITEM_SIZE)
        y = -ITEM_SIZE
        speed = 0.32 + progress * 0.38 + rng() * 0.12
        spin = (rng() - 0.5) * 3
        items.append(FallingItem(id=next_id, kind=kind, x=x, y=y, speed=speed, spin=spin))
        next_id += 1
        next_spawn += 0.85 - progress * 0.45

    # Пойман — центр объекта на уровне маскота и над его шириной.
    events: list[ItemKind] = []
    kept: list[FallingItem] = []
    for item in items:
        caught = abs(item.y - PLAYER_Y) < ITEM_SIZE * 0.6 and abs(item.x - player) < half + ITEM_SIZE * 0.3
        if caught:
            events.append(item.kind)
        if not caught and item.y < 1 + ITEM_SIZE:
            kept.append(item)

    score = state.score + sum(POINTS[kind] for kind in events)
    return CatchStep(
        state=CatchState(
            time=time,
            score=score,
            player=player,
            items=kept,
            next_spawn=next_spawn,
            next_id=next_id,
            over=time >= CATCH_SECONDS,
        ),
        events=events,
    )
