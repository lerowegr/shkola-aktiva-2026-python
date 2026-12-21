"""«Пары»: найти одинаковые карточки. Ход — открыть вторую карточку пары."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from app.games.rng import Rng, shuffled

FlipEvent = Literal["open", "match", "miss", "ignored"]


@dataclass(frozen=True)
class MemoryCard:
    id: int
    face: str
    matched: bool


@dataclass(frozen=True)
class MemoryState:
    cards: list[MemoryCard]
    #: Открытые, но ещё не угаданные карточки: 0, 1 или 2 индекса.
    open: list[int]
    moves: int
    pairs: int


@dataclass(frozen=True)
class FlipResult:
    state: MemoryState
    event: FlipEvent


def create_memory(faces: Sequence[str], rng: Rng) -> MemoryState:
    faces_list = list(faces)
    cards = [
        MemoryCard(id=index, face=face, matched=False)
        for index, face in enumerate(shuffled([*faces_list, *faces_list], rng))
    ]
    return MemoryState(cards=cards, open=[], moves=0, pairs=0)


def is_open(state: MemoryState, index: int) -> bool:
    return index in state.open or state.cards[index].matched


def settle(state: MemoryState) -> MemoryState:
    """Закрыть несовпавшую пару."""
    if len(state.open) == 2:
        return MemoryState(cards=state.cards, open=[], moves=state.moves, pairs=state.pairs)
    return state


def flip(state: MemoryState, index: int) -> FlipResult:
    if index < 0 or index >= len(state.cards):
        return FlipResult(state, "ignored")
    card = state.cards[index]
    if card.matched:
        return FlipResult(state, "ignored")
    # Открытую карточку второй раз не открыть — кроме несовпавшей пары: нажатие
    # на любую карточку после промаха закрывает пару и начинает новую попытку.
    if len(state.open) < 2 and index in state.open:
        return FlipResult(state, "ignored")

    base = settle(state)
    if not base.open:
        return FlipResult(MemoryState(cards=base.cards, open=[index], moves=base.moves, pairs=base.pairs), "open")

    first = base.cards[base.open[0]]
    moves = base.moves + 1
    if first.face == card.face:
        cards = [
            MemoryCard(id=item.id, face=item.face, matched=True) if item.face == card.face else item
            for item in base.cards
        ]
        return FlipResult(
            MemoryState(cards=cards, open=[], moves=moves, pairs=base.pairs + 1),
            "match",
        )
    return FlipResult(
        MemoryState(cards=base.cards, open=[base.open[0], index], moves=moves, pairs=base.pairs),
        "miss",
    )


def memory_done(state: MemoryState) -> bool:
    return all(card.matched for card in state.cards)
