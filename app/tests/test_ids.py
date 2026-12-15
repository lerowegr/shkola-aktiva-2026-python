import re

from app.core.ids import new_cuid


def test_format() -> None:
    value = new_cuid()
    assert re.fullmatch(r"c[0-9a-z]{24}", value)
    assert len(value) == 25


def test_unique() -> None:
    values = {new_cuid() for _ in range(20_000)}
    assert len(values) == 20_000


def test_time_prefix_is_ordered() -> None:
    first = new_cuid()
    second = new_cuid()
    # Время в base36 идёт первым: внутри одной миллисекунды порядок держит счётчик.
    assert first[:9] <= second[:9]
