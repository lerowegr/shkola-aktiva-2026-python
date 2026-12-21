from datetime import UTC, datetime

from app.domain.site.landing import days_left, latest_events, timeline

# Анкета закрывается 15 октября в 23:59 по Москве.
CLOSES = datetime(2026, 10, 15, 20, 59, tzinfo=UTC)


def test_days_left_declension() -> None:
    assert days_left(CLOSES, datetime(2026, 10, 14, 9, 0, tzinfo=UTC)) == "остался 1 день"
    assert days_left(CLOSES, datetime(2026, 10, 13, 9, 0, tzinfo=UTC)) == "осталось 2 дня"
    assert days_left(CLOSES, datetime(2026, 10, 10, 9, 0, tzinfo=UTC)) == "осталось 5 дней"
    assert days_left(CLOSES, datetime(2026, 10, 4, 9, 0, tzinfo=UTC)) == "осталось 11 дней"
    assert (
        days_left(datetime(2026, 11, 15, 20, 59, tzinfo=UTC), datetime(2026, 10, 25, 9, 0, tzinfo=UTC))
        == "остался 21 день"
    )


def test_days_left_moscow_closing_day() -> None:
    # 15 октября, 00:30 по Москве = 14 октября, 21:30 UTC.
    assert days_left(CLOSES, datetime(2026, 10, 14, 21, 30, tzinfo=UTC)) == "последний день"
    assert days_left(CLOSES, datetime(2026, 10, 14, 20, 30, tzinfo=UTC)) == "остался 1 день"


def test_days_left_closed_or_missing() -> None:
    assert days_left(CLOSES, datetime(2026, 10, 15, 21, 0, tzinfo=UTC)) is None
    assert days_left(None) is None


def test_history_order() -> None:
    items = [
        {"year": "2023", "title": "a"},
        {"year": "без года", "title": "b"},
        {"year": "2025", "title": "c"},
        {"year": "2024–2025", "title": "d"},
        {"year": "2025", "title": "e"},
    ]
    assert [item["title"] for item in latest_events(items)] == ["c", "e", "d"]
    assert [item["title"] for item in timeline(items)] == ["a", "d", "c", "e", "b"]
