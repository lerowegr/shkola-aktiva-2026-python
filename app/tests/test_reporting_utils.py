from __future__ import annotations

from datetime import UTC, datetime

from app.services.dashboards_export import csv_escape
from app.services.exports.common import csv_cell, csv_value, safe_export_cell, telegram_page
from app.services.reporting.timefmt import (
    bot_when,
    mean1,
    median,
    msk_day_key,
    msk_day_range,
    pct_round,
    round1,
    round_js,
    ru_sort_key,
)


def test_msk_day_range_fixed_offset() -> None:
    start, end = msk_day_range("2026-10-26")
    assert start == datetime(2026, 10, 25, 21, 0, tzinfo=UTC)
    assert end == datetime(2026, 10, 26, 21, 0, tzinfo=UTC)
    summer_start, summer_end = msk_day_range("2026-07-01")
    assert summer_start == datetime(2026, 6, 30, 21, 0, tzinfo=UTC)
    assert summer_end == datetime(2026, 7, 1, 21, 0, tzinfo=UTC)
    assert msk_day_key(datetime(2026, 10, 8, 23, 30, tzinfo=UTC)) == "2026-10-09"
    assert msk_day_key(datetime(2026, 10, 9, 20, 59, tzinfo=UTC)) == "2026-10-09"
    assert msk_day_key(datetime(2026, 10, 9, 21, 0, tzinfo=UTC)) == "2026-10-10"


def test_js_rounding_and_stats() -> None:
    assert round_js(0.5) == 1
    assert round_js(1.5) == 2
    assert round_js(-0.5) == 0
    assert round1(8 / 3) == 2.7
    assert round1(3.0) == 3 and isinstance(round1(3.0), int)
    assert pct_round(2, 3) == 67
    assert pct_round(100, 3) == 3333
    assert pct_round(None, 3) is None
    assert pct_round(1, 0) is None
    assert median([]) is None
    assert median([30]) == 30
    assert median([1, 3]) == 2
    assert median([1, 2, 3, 4]) == 2.5
    assert median([1, 2, 3]) == 2
    assert mean1([]) is None
    assert mean1([4, 2]) == 3


def test_csv_escaping_variants() -> None:
    assert csv_escape("Иванов; Иван") == '"Иванов; Иван"'
    assert csv_escape('Он сказал "да"') == '"Он сказал ""да"""'
    assert csv_escape("строка\nвторая") == '"строка\nвторая"'
    assert csv_escape("строка\rвторая") == "строка\rвторая"
    assert csv_escape(None) == ""
    assert csv_escape(2.5) == "2.5"
    assert csv_escape(3.0) == "3"

    assert csv_cell("Иванов; Иван") == '"Иванов; Иван"'
    assert csv_cell('Он сказал "да"') == '"Он сказал ""да"""'
    assert csv_cell("=HYPERLINK()") == "'=HYPERLINK()"
    assert csv_cell("+79991234567") == "+79991234567"
    assert csv_cell("+cmd") == "'+cmd"
    assert csv_cell("\t=1") == "'\t=1"
    assert csv_cell(None) == ""

    assert safe_export_cell(" =1+1") == "' =1+1"
    assert safe_export_cell("https://drive.google.com/folder") == "https://drive.google.com/folder"
    assert safe_export_cell('=HYPERLINK("bad")') == '\'=HYPERLINK("bad")'
    assert safe_export_cell("+7 (999) 111-22-33") == "'+7 (999) 111-22-33"
    assert safe_export_cell("-1") == "'-1"
    assert safe_export_cell("@user") == "'@user"
    assert safe_export_cell("стр\x00ока\x1f\n\t") == "строка\n\t"
    assert safe_export_cell(None) == ""
    assert safe_export_cell(4) == 4


def test_csv_value_booleans_arrays_objects() -> None:
    assert csv_value(None) == ""
    assert csv_value(True) == "Да"
    assert csv_value(False) == "Нет"
    assert csv_value(" =1+1") == "' =1+1"
    assert csv_value(["Анна", "Борис"]) == "Анна, Борис"
    assert csv_value([True, False]) == "Да, Нет"
    assert csv_value({"a": 1}) == '{"a":1}'
    assert csv_value(12) == 12


def test_telegram_page_and_bot_when() -> None:
    assert telegram_page("@maria_26") == "https://t.me/maria_26"
    assert telegram_page("t.me/maria_26") == "https://t.me/maria_26"
    assert telegram_page("https://telegram.me/maria_26/") == "https://t.me/maria_26"
    assert telegram_page("https://t.me/maria_26?start=1") == "https://t.me/maria_26"
    assert telegram_page("ab") == "ab"
    assert telegram_page("") == ""
    assert bot_when(datetime(2026, 11, 3, 7, 0, tzinfo=UTC)) == "03.11.2026, 10:00"
    assert bot_when(datetime(2026, 11, 3, 21, 30, tzinfo=UTC)) == "04.11.2026, 00:30"


def test_russian_sort_order() -> None:
    names = ["Мария", "Анна", "ёлка", "Елка", "Илья", "Катя", "МЭО", "ЮФ", "ФЭБ"]
    ordered = sorted(names, key=ru_sort_key)
    assert ordered == ["Анна", "Елка", "ёлка", "Илья", "Катя", "Мария", "МЭО", "ФЭБ", "ЮФ"]
