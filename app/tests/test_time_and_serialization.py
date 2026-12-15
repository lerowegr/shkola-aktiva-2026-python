from datetime import UTC, datetime

from app.core.serialization import js_iso, json_ready
from app.core.time import (
    msk_day,
    msk_day_key,
    msk_from_input,
    msk_input_value,
    msk_time,
)


def test_js_iso_matches_toisoformat() -> None:
    assert js_iso(datetime(2026, 10, 1, 12, 0, 0)) == "2026-10-01T12:00:00.000Z"
    assert js_iso(datetime(2026, 10, 1, 12, 0, 0, 123456)) == "2026-10-01T12:00:00.123Z"
    assert js_iso(datetime(2026, 10, 1, 15, 0, tzinfo=UTC)) == "2026-10-01T15:00:00.000Z"


def test_json_ready_nested() -> None:
    value = {"at": datetime(2026, 1, 2, 3, 4, 5), "rows": [datetime(2026, 1, 2, 3, 4, 5)]}
    assert json_ready(value) == {
        "at": "2026-01-02T03:04:05.000Z",
        "rows": ["2026-01-02T03:04:05.000Z"],
    }


def test_moscow() -> None:
    # 23:30 UTC 31 декабря = 02:30 1 января по Москве.
    value = datetime(2026, 12, 31, 23, 30)
    assert msk_day_key(value) == "2027-01-01"
    assert msk_time(value) == "02:30"
    assert msk_day(value).startswith("пятница, 1 января")


def test_input_roundtrip() -> None:
    source = "2026-10-15T23:59:00.000Z"
    field = msk_input_value(source)
    assert field == "2026-10-16T02:59"
    assert msk_from_input(field) == "2026-10-15T23:59:00.000Z"
