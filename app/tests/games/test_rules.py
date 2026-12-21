from __future__ import annotations

from app.domain.games.rules import (
    CATCH_SECONDS,
    GAME_KINDS,
    GAMES,
    MERGE_SECONDS,
    RATED_GAMES,
    SNAKE_SECONDS,
    TETRIS_SECONDS,
    ResultInput,
    clock,
    describe_result,
    game_by_slug,
    implausible,
    is_better,
)


def test_game_kinds_slugs_and_rules() -> None:
    assert GAME_KINDS == ("MEMORY", "SLIDE", "CATCH", "TETRIS", "PIXEL", "SNAKE", "QUIZ", "MERGE")
    assert RATED_GAMES == ("MEMORY", "SLIDE", "CATCH", "TETRIS", "PIXEL", "SNAKE", "MERGE")
    assert "QUIZ" not in RATED_GAMES
    assert len(GAMES) == 8
    assert {GAMES[kind].slug for kind in GAME_KINDS} == {
        "memory",
        "puzzle",
        "catch",
        "tetris",
        "pixels",
        "snake",
        "quiz",
        "merge",
    }
    for kind in GAME_KINDS:
        assert game_by_slug(GAMES[kind].slug) == kind
    assert game_by_slug("unknown") is None
    assert (CATCH_SECONDS, TETRIS_SECONDS, SNAKE_SECONDS, MERGE_SECONDS) == (45, 120, 90, 300)
    assert GAMES["QUIZ"].better == "higher"
    assert GAMES["MEMORY"].moves is not None


def test_implausible_rejects_impossible() -> None:
    problem = "Такой результат получиться не мог. Сыграйте ещё раз."
    assert implausible(ResultInput(game="MEMORY", score=5, moves=5, duration_ms=30_000)) == problem
    assert implausible(ResultInput(game="CATCH", score=9000, duration_ms=45_000)) == problem
    assert implausible(ResultInput(game="CATCH", score=40, duration_ms=10_000)) == problem
    assert implausible(ResultInput(game="SLIDE", score=30_000, moves=20, duration_ms=31_000)) == problem
    assert implausible(ResultInput(game="MEMORY", score=12, moves=12, duration_ms=41_000)) is None


def test_implausible_boundaries_and_integers() -> None:
    problem = "Такой результат получиться не мог. Сыграйте ещё раз."
    # MEMORY: ходы и очки 8..400, время 4с..1ч.
    assert implausible(ResultInput(game="MEMORY", score=8, moves=8, duration_ms=4_000)) is None
    assert implausible(ResultInput(game="MEMORY", score=400, moves=400, duration_ms=3_600_000)) is None
    assert implausible(ResultInput(game="MEMORY", score=401, moves=401, duration_ms=4_000)) == problem
    assert implausible(ResultInput(game="MEMORY", score=8, moves=None, duration_ms=4_000)) == problem
    assert implausible(ResultInput(game="MEMORY", score=8, moves=7, duration_ms=4_000)) == problem
    assert implausible(ResultInput(game="MEMORY", score=8, moves=8, duration_ms=3_999)) == problem
    assert implausible(ResultInput(game="MEMORY", score=8, moves=8, duration_ms=3_600_001)) == problem
    assert implausible(ResultInput(game="MEMORY", score=8.0, moves=8, duration_ms=4_000)) == problem  # type: ignore[arg-type]
    assert implausible(ResultInput(game="MEMORY", score=True, moves=8, duration_ms=4_000)) == problem
    assert implausible(ResultInput(game="MEMORY", score=8, moves=8, duration_ms="4000")) == problem  # type: ignore[arg-type]
    # CATCH: время ровно 45с ±1с, очки -500..300.
    assert implausible(ResultInput(game="CATCH", score=-500, duration_ms=44_000)) is None
    assert implausible(ResultInput(game="CATCH", score=300, duration_ms=46_000)) is None
    assert implausible(ResultInput(game="CATCH", score=301, duration_ms=45_000)) == problem
    assert implausible(ResultInput(game="CATCH", score=-501, duration_ms=45_000)) == problem
    assert implausible(ResultInput(game="CATCH", score=0, duration_ms=43_999)) == problem
    assert implausible(ResultInput(game="CATCH", score=0, duration_ms=46_001)) == problem
    # SLIDE: очки = времени, ходы 2..5000.
    assert implausible(ResultInput(game="SLIDE", score=2_000, moves=2, duration_ms=2_000)) is None
    assert implausible(ResultInput(game="SLIDE", score=2_000, moves=1, duration_ms=2_000)) == problem
    assert implausible(ResultInput(game="SLIDE", score=2_000, moves=2, duration_ms=2_001)) == problem
    # TETRIS, SNAKE, PIXEL, QUIZ, MERGE.
    assert implausible(ResultInput(game="TETRIS", score=0, duration_ms=1_000)) is None
    assert implausible(ResultInput(game="TETRIS", score=200_000, duration_ms=125_000)) is None
    assert implausible(ResultInput(game="TETRIS", score=200_001, duration_ms=60_000)) == problem
    assert implausible(ResultInput(game="SNAKE", score=0, duration_ms=1_000)) is None
    assert implausible(ResultInput(game="SNAKE", score=120, duration_ms=95_000)) is None
    assert implausible(ResultInput(game="SNAKE", score=121, duration_ms=30_000)) == problem
    assert implausible(ResultInput(game="PIXEL", score=0, duration_ms=5_000)) is None
    assert implausible(ResultInput(game="PIXEL", score=3_000, duration_ms=305_000)) is None
    assert implausible(ResultInput(game="PIXEL", score=3_001, duration_ms=5_000)) == problem
    assert implausible(ResultInput(game="QUIZ", score=0, duration_ms=5_000)) is None
    assert implausible(ResultInput(game="QUIZ", score=2_500, duration_ms=200_000)) is None
    assert implausible(ResultInput(game="MERGE", score=0, duration_ms=3_000)) is None
    assert implausible(ResultInput(game="MERGE", score=100_000, duration_ms=310_000)) is None
    assert implausible(ResultInput(game="UNKNOWN", score=0, duration_ms=30_000)) == problem


def test_quick_honest_loss_is_not_cheating() -> None:
    # Сбрасывая фигуры подряд, тетрис заканчивается за 3 секунды.
    assert implausible(ResultInput(game="TETRIS", score=202, duration_ms=3_100)) is None
    assert implausible(ResultInput(game="SNAKE", score=0, duration_ms=1_500)) is None


def test_is_better_direction_and_time() -> None:
    lower_a = ResultInput(game="MEMORY", score=12, moves=12, duration_ms=40_000)
    lower_b = ResultInput(game="MEMORY", score=14, moves=14, duration_ms=30_000)
    assert is_better("MEMORY", lower_a, lower_b) is True
    assert is_better("MEMORY", lower_b, lower_a) is False
    assert is_better(
        "MEMORY",
        ResultInput(game="MEMORY", score=12, moves=12, duration_ms=35_000),
        lower_a,
    )
    assert not is_better("MEMORY", lower_a, lower_a)
    high_a = ResultInput(game="CATCH", score=50, duration_ms=45_000)
    high_b = ResultInput(game="CATCH", score=40, duration_ms=44_000)
    assert is_better("CATCH", high_a, high_b) is True
    assert is_better(
        "CATCH",
        ResultInput(game="CATCH", score=50, duration_ms=44_000),
        high_a,
    )


def test_clock_and_describe_result() -> None:
    assert clock(0) == "0:00"
    assert clock(41_000) == "0:41"
    assert clock(65_000) == "1:05"
    # JS Math.round: половина вверх.
    assert clock(500) == "0:01"
    assert clock(1_500) == "0:02"
    assert clock(2_500) == "0:03"
    assert clock(1_499) == "0:01"

    assert (
        describe_result("MEMORY", ResultInput(game="MEMORY", score=12, moves=12, duration_ms=41_000))
        == "12 ходов, 0:41"
    )
    assert (
        describe_result("SLIDE", ResultInput(game="SLIDE", score=65_000, moves=22, duration_ms=65_000))
        == "1:05, 22 хода"
    )
    assert describe_result("SLIDE", ResultInput(game="SLIDE", score=65_000, moves=None, duration_ms=65_000)) == "1:05"
    assert describe_result("CATCH", ResultInput(game="CATCH", score=51, moves=None, duration_ms=45_000)) == "51 очко"
    assert describe_result("CATCH", ResultInput(game="CATCH", score=52, moves=None, duration_ms=45_000)) == "52 очка"
    assert describe_result("CATCH", ResultInput(game="CATCH", score=55, moves=None, duration_ms=45_000)) == "55 очков"
    assert describe_result("SNAKE", ResultInput(game="SNAKE", score=1, moves=None, duration_ms=30_000)) == "1 звёздочка"
    assert describe_result("SNAKE", ResultInput(game="SNAKE", score=2, moves=None, duration_ms=30_000)) == "2 звёздочки"
    assert (
        describe_result("SNAKE", ResultInput(game="SNAKE", score=11, moves=None, duration_ms=30_000)) == "11 звёздочек"
    )
    assert (
        describe_result("MEMORY", ResultInput(game="MEMORY", score=21, moves=21, duration_ms=60_000)) == "21 ход, 1:00"
    )
