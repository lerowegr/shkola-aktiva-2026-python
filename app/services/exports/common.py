"""Общие утилиты выгрузок: CSV-экранирование, XLSX-оформление, даты и ссылки."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

from openpyxl import Workbook  # type: ignore[import-untyped]
from openpyxl.styles import Alignment, Font, PatternFill  # type: ignore[import-untyped]
from openpyxl.utils import get_column_letter  # type: ignore[import-untyped]

from app.services.reporting.timefmt import bot_when, js_string

HEADER_FILL = "FF242424"
STRIPE_FILL = "FFF6F7FA"


def csv_cell(value: Any) -> str:
    """Ячейка CSV как ``csvCell`` из ``sha-test.ts``."""
    text = "" if value is None else js_string(value)
    if re.match(r"^[=@\t\r]", text) or re.match(r"^[+-][^0-9]", text):
        text = f"'{text}"
    if re.search(r'[";\n\r]', text):
        return '"' + text.replace('"', '""') + '"'
    return text


def _js_number(value: float) -> int | float:
    return int(value) if value.is_integer() else value


def _js_json_value(value: Any) -> Any:
    if isinstance(value, float):
        return _js_number(value)
    if isinstance(value, dict):
        return {key: _js_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_js_json_value(item) for item in value]
    return value


def json_stringify(value: Any) -> str:
    """``JSON.stringify`` с числами как в JS (1.0 → 1)."""
    return json.dumps(_js_json_value(value), ensure_ascii=False, separators=(",", ":"))


def csv_value(value: Any) -> str | int | float:
    """Значение для CSV как ``csvValue`` из ``participation/export.ts``."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Да" if value else "Нет"
    if isinstance(value, float):
        return _js_number(value)
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return f"'{value}" if re.match(r"^\s*[=+@-]", value) else value
    if isinstance(value, (list, tuple)):
        return ", ".join(js_string(csv_value(item)) for item in value)
    return json_stringify(value)


def safe_export_cell(value: Any) -> str | int | float | bool:
    """Обеззараживание ячейки XLSX как ``safeExportCell``."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return bot_when(value)
    if isinstance(value, date):
        return bot_when(datetime(value.year, value.month, value.day))
    if not isinstance(value, str):
        return value if isinstance(value, (int, float, bool)) else str(value)
    clean = "".join(char for char in value if ord(char) >= 32 or char in ("\n", "\t"))
    return f"'{clean}" if re.match(r"^\s*[=+\-@]", clean) else clean


def answer_text(value: Any) -> str:
    """Текст ответа анкеты как ``answerText`` в итоговой выгрузке."""
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        return ", ".join(answer_text(item) for item in value)
    if value is None:
        return ""
    return json_stringify(value)


def json_value(value: Any) -> str:
    """Значение ячейки как ``value`` в кандидатской выгрузке."""
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    return json_stringify(value)


def telegram_page(raw: str) -> str:
    """Ссылка на страницу Telegram из ника или ссылки."""
    if not raw:
        return ""
    name = re.sub(r"^(?:https?://)?(?:t\.me|telegram\.me)/", "", raw, flags=re.IGNORECASE)
    name = re.sub(r"^@", "", name)
    name = re.split(r"[/?#]", name, maxsplit=1)[0]
    return f"https://t.me/{name}" if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", name) else raw


def create_workbook() -> Workbook:
    workbook = Workbook()
    workbook.remove(workbook.active)
    workbook.properties.creator = "Школа Актива"
    return workbook


def _header_style(cell: Any, wrap: bool = True) -> None:
    cell.font = Font(bold=True, color="FFFFFFFF")
    cell.fill = PatternFill(fill_type="solid", start_color=HEADER_FILL, end_color=HEADER_FILL)
    cell.alignment = Alignment(vertical="center", wrap_text=wrap)


def _zebra_fill(cell: Any) -> None:
    cell.fill = PatternFill(fill_type="solid", start_color=STRIPE_FILL, end_color=STRIPE_FILL)


def add_sheet(
    workbook: Workbook,
    name: str,
    headings: Sequence[str],
    rows: Sequence[Sequence[Any]],
    *,
    widths: Sequence[int] | None = None,
    detail: bool = False,
) -> Any:
    """Лист в стиле исходника: закрепление 1/2, шапка, ширины, зебра, автофильтр."""
    sheet = workbook.create_sheet(name)
    sheet.freeze_panes = "C2"

    sheet.append(list(headings))
    for column in range(1, len(headings) + 1):
        _header_style(sheet.cell(row=1, column=column))
    sheet.row_dimensions[1].height = 30
    if widths is not None:
        for index, width in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
    else:
        for column in range(1, len(headings) + 1):
            sheet.column_dimensions[get_column_letter(column)].width = 27 if column <= 2 else 42

    for index, row in enumerate(rows):
        values = [safe_export_cell(value) for value in row]
        excel_row = index + 2
        for column, value in enumerate(values, start=1):
            sheet.cell(row=excel_row, column=column, value=value)
        fill_row = excel_row % 2 == 0 if detail else index % 2 == 1
        for column in range(1, len(headings) + 1):
            cell = sheet.cell(row=excel_row, column=column)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if fill_row:
                _zebra_fill(cell)

    last_row = max(1, len(rows) + 1)
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(headings))}{last_row}"
    return sheet
