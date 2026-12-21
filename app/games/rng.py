"""Случайность с сидом: одна и та же партия воспроизводится в тестах."""

from __future__ import annotations

from collections.abc import Callable, Sequence

Rng = Callable[[], float]

_MASK = 0xFFFFFFFF


def _imul(a: int, b: int) -> int:
    return ((a & _MASK) * (b & _MASK)) & _MASK


def seeded(seed: int) -> Rng:
    """mulberry32 — маленький и достаточно ровный генератор."""
    state = seed & _MASK

    def next_value() -> float:
        nonlocal state
        state = (state + 0x6D2B79F5) & _MASK
        t = state
        t = _imul(t ^ (t >> 15), t | 1)
        t = (t ^ ((t + _imul(t ^ (t >> 7), t | 61)) & _MASK)) & _MASK
        return ((t ^ (t >> 14)) & _MASK) / 4294967296.0

    return next_value


def shuffled[T](items: Sequence[T], rng: Rng) -> list[T]:
    result = list(items)
    for index in range(len(result) - 1, 0, -1):
        other = int(rng() * (index + 1))
        result[index], result[other] = result[other], result[index]
    return result
