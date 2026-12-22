#!/usr/bin/env python3
"""Контрактное сравнение выгрузок старой (Nuxt) и новой (FastAPI) версий.

Запускается на одной копии базы данных и сравнивает:

* JSON дашбордов ``/api/staff/dashboards`` на наборе фильтров;
* 14 CSV дашбордов ``/api/staff/dashboards/export`` побайтно;
* XLSX ``/api/staff/decisions/export`` по листам, значениям ячеек и оформлению;
* CSV выборок ``/api/staff/decisions/selection.csv`` (completed/participation);
* JSON и CSV итогов теста ``/api/admin/quiz/results`` и ``results.csv``.

Отчёт не содержит персональных данных и содержимого ячеек: только имена
проверок/листов, координаты/индексы, размеры, статусы и SHA-256.

Коды возврата:
  0 — все проверки совпали;
  1 — найдены расхождения или ошибки HTTP;
  2 — неверные аргументы/невозможно записать отчёт;
  3 — не удалось подключиться к одной из версий.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
from openpyxl import load_workbook  # type: ignore[import-untyped]
from openpyxl.utils import get_column_letter  # type: ignore[import-untyped]

DASHBOARD_REPORTS = (
    "funnel",
    "seats",
    "not_booked",
    "backlog",
    "agreement",
    "speed",
    "gaps",
    "final",
    "faculty",
    "deliveries",
    "engagement",
    "today",
    "flow",
    "faculties",
)
CSV_DASHBOARD_ENDPOINT = "/api/staff/dashboards/export"
DASHBOARD_JSON_ENDPOINT = "/api/staff/dashboards"
DECISIONS_XLSX_ENDPOINT = "/api/staff/decisions/export"
SELECTION_ENDPOINT = "/api/staff/decisions/selection.csv"
QUIZ_JSON_ENDPOINT = "/api/admin/quiz/results"
QUIZ_CSV_ENDPOINT = "/api/admin/quiz/results.csv"
COMPARED_HEADERS = ("content-type", "content-disposition", "cache-control")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hash_value(value: Any) -> str:
    """Хеш значения для отчёта: само значение в отчёт не попадает."""
    if isinstance(value, bytes):
        return sha256_bytes(value)
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def safe_url(url: str) -> str:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if parsed.port:
        host = f"{host}:{parsed.port}"
    return urlunsplit((parsed.scheme, host, parsed.path.rstrip("/"), "", ""))


def normalize_cookie(raw: str | None, base_url: str) -> str | None:
    if not raw:
        return None
    value = raw.strip()
    if not value:
        return None
    if "=" in value or ";" in value:
        return value
    name = "__Secure-sha_session" if base_url.startswith("https://") else "sha_session"
    return f"{name}={value}"


# ---------------------------------------------------------------------------
# JSON


def diff_json(old: Any, new: Any, *, path: str = "$", max_diffs: int = 50) -> tuple[list[dict[str, Any]], int]:
    diffs: list[dict[str, Any]] = []
    total = 0

    def add(item: dict[str, Any]) -> None:
        nonlocal total
        total += 1
        if len(diffs) < max_diffs:
            diffs.append(item)

    def _is_number(value: Any) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    def walk(left: Any, right: Any, current: str) -> None:
        if _is_number(left) and _is_number(right):
            try:
                if math.isclose(float(left), float(right), rel_tol=0.0, abs_tol=1e-12):
                    return
            except (TypeError, ValueError, OverflowError):
                pass
            add(
                {
                    "path": current,
                    "kind": "value",
                    "old_type": type(left).__name__,
                    "new_type": type(right).__name__,
                    "old_sha256": hash_value(left),
                    "new_sha256": hash_value(right),
                }
            )
            return
        if type(left) is not type(right):
            add(
                {
                    "path": current,
                    "kind": "type",
                    "old_type": type(left).__name__,
                    "new_type": type(right).__name__,
                    "old_sha256": hash_value(left),
                    "new_sha256": hash_value(right),
                }
            )
            return
        if isinstance(left, dict):
            for key in sorted(set(left) | set(right)):
                child = f"{current}.{key}"
                if key not in left:
                    add({"path": child, "kind": "missing_in_old", "new_sha256": hash_value(right[key])})
                elif key not in right:
                    add({"path": child, "kind": "missing_in_new", "old_sha256": hash_value(left[key])})
                else:
                    walk(left[key], right[key], child)
            return
        if isinstance(left, list):
            if len(left) != len(right):
                add(
                    {
                        "path": current,
                        "kind": "length",
                        "old_len": len(left),
                        "new_len": len(right),
                    }
                )
            for index, (a, b) in enumerate(zip(left, right, strict=False)):
                walk(a, b, f"{current}[{index}]")
            return
        if isinstance(left, float) and isinstance(right, float) and math.isnan(left) and math.isnan(right):
            return
        if left != right:
            add(
                {
                    "path": current,
                    "kind": "value",
                    "old_type": type(left).__name__,
                    "new_type": type(right).__name__,
                    "old_sha256": hash_value(left),
                    "new_sha256": hash_value(right),
                }
            )

    walk(old, new, path)
    return diffs, total


def compare_json_payload(old: Any, new: Any, *, max_diffs: int = 50) -> dict[str, Any]:
    diffs, total = diff_json(old, new, max_diffs=max_diffs)
    return {
        "ok": total == 0,
        "diff_count": total,
        "diffs": diffs,
        "old_sha256": hash_value(old),
        "new_sha256": hash_value(new),
    }


# ---------------------------------------------------------------------------
# CSV


def compare_csv_bytes(old: bytes, new: bytes, *, max_diffs: int = 50) -> dict[str, Any]:
    old_lines = old.split(b"\r\n")
    new_lines = new.split(b"\r\n")
    total = 0
    diffs: list[dict[str, Any]] = []
    for index in range(max(len(old_lines), len(new_lines))):
        left = old_lines[index] if index < len(old_lines) else None
        right = new_lines[index] if index < len(new_lines) else None
        if left == right:
            continue
        total += 1
        if len(diffs) < max_diffs:
            diffs.append(
                {
                    "line": index,
                    "old_sha256": sha256_bytes(left) if left is not None else None,
                    "new_sha256": sha256_bytes(right) if right is not None else None,
                    "old_len": len(left) if left is not None else None,
                    "new_len": len(right) if right is not None else None,
                }
            )
    return {
        "ok": old == new,
        "old_size": len(old),
        "new_size": len(new),
        "old_sha256": sha256_bytes(old),
        "new_sha256": sha256_bytes(new),
        "diff_count": total,
        "diffs": diffs,
    }


# ---------------------------------------------------------------------------
# XLSX


def normalize_cell_value(value: Any) -> tuple[str, Any]:
    """Нормализует значение ячейки XLSX для сравнения старых и новых книг."""
    if value is None:
        return ("empty", "")
    if isinstance(value, str):
        return ("empty", "") if value == "" else ("string", value)
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return ("number", str(value))
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            return ("number", str(value))
        if number == 0:
            number = Decimal(0)
        normalized = number.normalize()
        if normalized == normalized.to_integral_value():
            return ("number_int", int(normalized))
        return ("number", format(float(normalized), ".12g"))
    if isinstance(value, datetime):
        return ("datetime", value.isoformat())
    if isinstance(value, date):
        return ("date", value.isoformat())
    return (type(value).__name__, str(value))


def cell_value_signature(value: Any) -> str:
    kind, normalized = normalize_cell_value(value)
    return f"{kind}:{normalized}"


def cell_values_equal(left: Any, right: Any) -> bool:
    left_kind, left_value = normalize_cell_value(left)
    right_kind, right_value = normalize_cell_value(right)
    if left_kind == right_kind:
        if left_kind in ("number", "number_int"):
            try:
                return abs(float(left_value) - float(right_value)) <= 1e-9
            except ValueError:
                return left_value == right_value
        return bool(left_value == right_value)
    if {left_kind, right_kind} == {"number", "number_int"}:
        try:
            return abs(float(left_value) - float(right_value)) <= 1e-9
        except ValueError:
            return False
    return False


def _color_rgb(color: Any) -> str:
    if color is None:
        return ""
    rgb = getattr(color, "rgb", None)
    if rgb:
        text = str(rgb)
        return text[-6:].upper()
    indexed = getattr(color, "indexed", None)
    if indexed is not None:
        return f"indexed:{indexed}"
    theme = getattr(color, "theme", None)
    if theme is not None:
        return f"theme:{theme}"
    return ""


def cell_style(cell: Any) -> dict[str, Any]:
    fill = cell.fill
    fill_type = getattr(fill, "fill_type", None) or ""
    alignment = cell.alignment
    return {
        "bold": bool(cell.font.bold),
        "font_color": _color_rgb(cell.font.color),
        "fill": str(fill_type),
        "fill_color": _color_rgb(fill.fgColor) if fill_type else "",
        "wrap": bool(alignment.wrap_text),
        "vertical": str(alignment.vertical or ""),
        "number_format": str(cell.number_format or "General"),
    }


def _width_of(ws: Any, column: int) -> float | None:
    letter = get_column_letter(column)
    dim = ws.column_dimensions.get(letter)
    if dim is not None and dim.width is not None:
        return round(float(dim.width), 2)
    # ExcelJS (старая Nuxt-версия) группирует соседние колонки одинаковой
    # ширины в один <col min..max>; openpyxl хранит такую запись под ключом
    # первой колонки диапазона, а не каждой колонки по отдельности.
    for candidate in ws.column_dimensions.values():
        minimum = getattr(candidate, "min", None)
        maximum = getattr(candidate, "max", None)
        if minimum is not None and maximum is not None and minimum <= column <= maximum and candidate.width is not None:
            return round(float(candidate.width), 2)
    return None


def _height_of(ws: Any, row: int) -> float | None:
    dim = ws.row_dimensions.get(row)
    if dim is None or dim.height is None:
        return None
    return round(float(dim.height), 2)


def compare_xlsx_bytes(old: bytes, new: bytes, *, max_diffs: int = 50) -> dict[str, Any]:
    try:
        old_book = load_workbook(BytesIO(old), data_only=False)
        new_book = load_workbook(BytesIO(new), data_only=False)
    except Exception as exc:  # noqa: BLE001 - повреждённый XLSX фиксируем в отчёте
        return {
            "ok": False,
            "error": f"invalid_xlsx:{type(exc).__name__}",
            "old_size": len(old),
            "new_size": len(new),
            "old_sha256": sha256_bytes(old),
            "new_sha256": sha256_bytes(new),
            "diffs": [],
            "diff_count": 1,
        }

    diffs: list[dict[str, Any]] = []
    total = 0

    def add(item: dict[str, Any]) -> None:
        nonlocal total
        total += 1
        if len(diffs) < max_diffs:
            diffs.append(item)

    old_names = list(old_book.sheetnames)
    new_names = list(new_book.sheetnames)
    if old_names != new_names:
        add(
            {
                "kind": "sheet_names",
                "old_sheets": old_names,
                "new_sheets": new_names,
                "old_sha256": hash_value(old_names),
                "new_sha256": hash_value(new_names),
            }
        )

    for index, name in enumerate(old_names):
        if index >= len(new_names):
            break
        old_ws = old_book[name]
        new_ws = new_book[new_names[index]]
        if old_ws.title != new_ws.title:
            # Имя уже отражено выше; сравниваем листы по позиции.
            pass
        if str(old_ws.freeze_panes or "") != str(new_ws.freeze_panes or ""):
            add(
                {
                    "kind": "freeze_panes",
                    "sheet": name,
                    "old_sha256": hash_value(str(old_ws.freeze_panes or "")),
                    "new_sha256": hash_value(str(new_ws.freeze_panes or "")),
                }
            )
        old_filter = str(old_ws.auto_filter.ref or "")
        new_filter = str(new_ws.auto_filter.ref or "")
        if old_filter != new_filter:
            add(
                {
                    "kind": "auto_filter",
                    "sheet": name,
                    "old_sha256": hash_value(old_filter),
                    "new_sha256": hash_value(new_filter),
                }
            )
        max_row = max(old_ws.max_row or 0, new_ws.max_row or 0)
        max_col = max(old_ws.max_column or 0, new_ws.max_column or 0)
        if (old_ws.max_row, old_ws.max_column) != (new_ws.max_row, new_ws.max_column):
            add(
                {
                    "kind": "dimensions",
                    "sheet": name,
                    "old_rows": old_ws.max_row,
                    "old_columns": old_ws.max_column,
                    "new_rows": new_ws.max_row,
                    "new_columns": new_ws.max_column,
                    "old_sha256": hash_value([old_ws.max_row, old_ws.max_column]),
                    "new_sha256": hash_value([new_ws.max_row, new_ws.max_column]),
                }
            )
        for column in range(1, max_col + 1):
            old_width, new_width = _width_of(old_ws, column), _width_of(new_ws, column)
            if old_width != new_width:
                add(
                    {
                        "kind": "column_width",
                        "sheet": name,
                        "column": get_column_letter(column),
                        "old_sha256": hash_value(old_width),
                        "new_sha256": hash_value(new_width),
                    }
                )
        for row in range(1, max_row + 1):
            old_height, new_height = _height_of(old_ws, row), _height_of(new_ws, row)
            if old_height != new_height:
                add(
                    {
                        "kind": "row_height",
                        "sheet": name,
                        "row": row,
                        "old_sha256": hash_value(old_height),
                        "new_sha256": hash_value(new_height),
                    }
                )
        for row in range(1, max_row + 1):
            for column in range(1, max_col + 1):
                old_cell = old_ws.cell(row=row, column=column)
                new_cell = new_ws.cell(row=row, column=column)
                if not cell_values_equal(old_cell.value, new_cell.value):
                    add(
                        {
                            "kind": "cell_value",
                            "sheet": name,
                            "cell": f"{get_column_letter(column)}{row}",
                            "row": row,
                            "column": column,
                            "old_type": normalize_cell_value(old_cell.value)[0],
                            "new_type": normalize_cell_value(new_cell.value)[0],
                            "old_sha256": hash_value(cell_value_signature(old_cell.value)),
                            "new_sha256": hash_value(cell_value_signature(new_cell.value)),
                        }
                    )
                old_style = cell_style(old_cell)
                new_style = cell_style(new_cell)
                for field in old_style:
                    if old_style[field] != new_style[field]:
                        add(
                            {
                                "kind": "cell_style",
                                "sheet": name,
                                "cell": f"{get_column_letter(column)}{row}",
                                "field": field,
                                "old_sha256": hash_value(old_style[field]),
                                "new_sha256": hash_value(new_style[field]),
                            }
                        )
    return {
        "ok": total == 0,
        "old_sheets": old_names,
        "new_sheets": new_names,
        "old_size": len(old),
        "new_size": len(new),
        "old_sha256": sha256_bytes(old),
        "new_sha256": sha256_bytes(new),
        "zip_equal": old == new,
        "diff_count": total,
        "diffs": diffs,
    }


# ---------------------------------------------------------------------------
# HTTP и сценарии


def compare_header_maps(
    old_headers: Mapping[str, str],
    new_headers: Mapping[str, str],
    names: Sequence[str] = COMPARED_HEADERS,
) -> list[dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    for name in names:
        left = old_headers.get(name)
        right = new_headers.get(name)
        if left != right:
            diffs.append(
                {
                    "header": name,
                    "old_sha256": hash_value(left),
                    "new_sha256": hash_value(right),
                    "old_type": type(left).__name__,
                    "new_type": type(right).__name__,
                }
            )
    return diffs


def derive_filter_matrix(payload: Any) -> list[dict[str, str]]:
    """Собирает набор фильтров по доступным данным старого дашборда."""
    cases: list[dict[str, str]] = [{}]
    if not isinstance(payload, dict):
        return cases

    faculties = payload.get("faculties")
    if isinstance(faculties, list):
        first_faculty: str | None = None
        has_none = False
        for row in faculties:
            if not isinstance(row, dict):
                continue
            faculty = row.get("faculty")
            if faculty:
                if first_faculty is None:
                    first_faculty = str(faculty)
            else:
                has_none = True
        if first_faculty:
            cases.append({"faculty": first_faculty})
        if has_none:
            cases.append({"faculty": "none"})

    cases.append({"course": "1"})

    assessment = payload.get("assessment")
    if isinstance(assessment, dict) and isinstance(assessment.get("options"), list):
        option = next((item for item in assessment["options"] if isinstance(item, dict) and item.get("day")), None)
        if option:
            cases.append({"assessmentDay": str(option["day"])})
    interviews = payload.get("interviews")
    if isinstance(interviews, dict) and isinstance(interviews.get("options"), list):
        option = next((item for item in interviews["options"] if isinstance(item, dict) and item.get("day")), None)
        if option:
            cases.append({"interviewDay": str(option["day"])})

    today = payload.get("today")
    if isinstance(today, dict):
        if today.get("day"):
            cases.append({"day": str(today["day"])})
        places = today.get("places")
        if isinstance(places, list):
            place = next((row for row in places if isinstance(row, dict) and row.get("location")), None)
            if place:
                cases.append({"building": str(place["location"])})

    masters = payload.get("masters")
    if isinstance(masters, list):
        master = next((row for row in masters if isinstance(row, dict) and row.get("id")), None)
        if master:
            cases.append({"master": str(master["id"])})

    daily = payload.get("daily")
    if isinstance(daily, list) and len(daily) >= 2:
        days = [str(row["day"]) for row in daily if isinstance(row, dict) and row.get("day")]
        if len(days) >= 2:
            cases.append({"from": days[0], "to": days[-1]})

    unique: list[dict[str, str]] = []
    seen: set[tuple[tuple[str, str], ...]] = set()
    for case in cases:
        key = tuple(sorted(case.items()))
        if key not in seen:
            seen.add(key)
            unique.append(case)
    return unique


def project_csv_filters(filter_cases: Sequence[Mapping[str, str]]) -> list[dict[str, str]]:
    projected: list[dict[str, str]] = []
    seen: set[tuple[tuple[str, str], ...]] = set()
    for case in filter_cases:
        item = {key: str(case[key]) for key in ("faculty", "course", "day") if key in case}
        key = tuple(sorted(item.items()))
        if key not in seen:
            seen.add(key)
            projected.append(item)
    if not projected:
        projected.append({})
    return projected


class HttpClient:
    def __init__(self, base_url: str, cookie: str | None, timeout: float) -> None:
        self.base_url = base_url.rstrip("/")
        headers = {"User-Agent": "sha-contract-compare/1", "Accept": "*/*"}
        resolved_cookie = normalize_cookie(cookie, base_url)
        if resolved_cookie:
            headers["Cookie"] = resolved_cookie
        self._client = httpx.Client(headers=headers, timeout=timeout, follow_redirects=False)

    def get(self, path: str, params: Mapping[str, str] | None = None) -> httpx.Response:
        return self._client.get(self.base_url + path, params=dict(params or {}))

    def close(self) -> None:
        self._client.close()


def _response_headers(response: httpx.Response) -> dict[str, str]:
    return {key.lower(): value for key, value in response.headers.items()}


def _filter_label(case: Mapping[str, str]) -> str:
    if not case:
        return ""
    parts = [f"{key}={hash_value(value)[:12]}" for key, value in sorted(case.items())]
    return " filters:" + ",".join(parts)


def compare_endpoint(
    check_name: str,
    kind: str,
    old_client: HttpClient,
    new_client: HttpClient,
    path: str,
    *,
    params: Mapping[str, str] | None = None,
    max_diffs: int = 50,
) -> dict[str, Any]:
    check: dict[str, Any] = {
        "name": check_name,
        "kind": kind,
        "path": path,
        "params": {key: hash_value(value) for key, value in sorted((params or {}).items())},
        "ok": False,
    }
    try:
        old_response = old_client.get(path, params)
        new_response = new_client.get(path, params)
    except httpx.HTTPError as exc:
        check["error"] = f"http_error:{type(exc).__name__}"
        return check
    old_headers = _response_headers(old_response)
    new_headers = _response_headers(new_response)
    check["old_status"] = old_response.status_code
    check["new_status"] = new_response.status_code
    header_diffs = compare_header_maps(old_headers, new_headers)
    if header_diffs:
        check["header_diffs"] = header_diffs
    status_ok = old_response.status_code == new_response.status_code == 200
    if not status_ok:
        check["old_sha256"] = sha256_bytes(old_response.content)
        check["new_sha256"] = sha256_bytes(new_response.content)
        check["ok"] = False
        return check

    old_bytes, new_bytes = old_response.content, new_response.content
    if kind == "csv":
        comparison = compare_csv_bytes(old_bytes, new_bytes, max_diffs=max_diffs)
    elif kind == "json":
        try:
            old_payload = json.loads(old_bytes)
            new_payload = json.loads(new_bytes)
        except ValueError:
            comparison = {
                "ok": False,
                "error": "invalid_json",
                "old_sha256": sha256_bytes(old_bytes),
                "new_sha256": sha256_bytes(new_bytes),
            }
        else:
            comparison = compare_json_payload(old_payload, new_payload, max_diffs=max_diffs)
    elif kind == "xlsx":
        comparison = compare_xlsx_bytes(old_bytes, new_bytes, max_diffs=max_diffs)
    else:
        comparison = {
            "ok": old_bytes == new_bytes,
            "old_sha256": sha256_bytes(old_bytes),
            "new_sha256": sha256_bytes(new_bytes),
        }
    check.update(comparison)
    check["ok"] = bool(comparison.get("ok")) and not header_diffs
    return check


def _load_filters(filters: Sequence[Mapping[str, str]] | None, old_payload: Any) -> list[dict[str, str]]:
    if filters is not None:
        result: list[dict[str, str]] = []
        for item in filters:
            if not isinstance(item, Mapping):
                raise ValueError("Фильтры должны быть объектами JSON")
            result.append({str(key): str(value) for key, value in item.items()})
        return result or [{}]
    return derive_filter_matrix(old_payload)


def run_comparison(
    old_url: str,
    new_url: str,
    *,
    old_cookie: str | None = None,
    new_cookie: str | None = None,
    timeout: float = 60.0,
    max_diffs: int = 50,
    filters: Sequence[Mapping[str, str]] | None = None,
    csv_filter_mode: str = "projected",
    include_dashboard_json: bool = True,
    include_xlsx: bool = True,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "ok": False,
        "old_url": safe_url(old_url),
        "new_url": safe_url(new_url),
        "checks": [],
        "summary": {},
        "problems": [],
    }
    old_client = HttpClient(old_url, old_cookie, timeout)
    new_client = HttpClient(new_url, new_cookie, timeout)
    try:
        # Один пробный запрос нужен только для выбора осмысленных фильтров.
        old_payload: Any = None
        try:
            probe = old_client.get(DASHBOARD_JSON_ENDPOINT)
            if probe.status_code == 200:
                old_payload = probe.json()
        except (httpx.HTTPError, ValueError):
            old_payload = None
        filter_cases = _load_filters(filters, old_payload)

        if include_dashboard_json:
            for case in filter_cases:
                report["checks"].append(
                    compare_endpoint(
                        "dashboard_json" + _filter_label(case),
                        "json",
                        old_client,
                        new_client,
                        DASHBOARD_JSON_ENDPOINT,
                        params=case,
                        max_diffs=max_diffs,
                    )
                )

        if csv_filter_mode == "default":
            csv_cases = [{}]
        elif csv_filter_mode == "all":
            csv_cases = filter_cases
        else:
            csv_cases = project_csv_filters(filter_cases)
        for case in csv_cases:
            for name in DASHBOARD_REPORTS:
                params = {"report": name, **case}
                report["checks"].append(
                    compare_endpoint(
                        f"dashboard_csv {name}{_filter_label(case)}",
                        "csv",
                        old_client,
                        new_client,
                        CSV_DASHBOARD_ENDPOINT,
                        params=params,
                        max_diffs=max_diffs,
                    )
                )

        for kind in ("completed", "participation"):
            report["checks"].append(
                compare_endpoint(
                    f"selection_csv {kind}",
                    "csv",
                    old_client,
                    new_client,
                    SELECTION_ENDPOINT,
                    params={"kind": kind},
                    max_diffs=max_diffs,
                )
            )

        report["checks"].append(
            compare_endpoint(
                "quiz_results_json",
                "json",
                old_client,
                new_client,
                QUIZ_JSON_ENDPOINT,
                max_diffs=max_diffs,
            )
        )
        report["checks"].append(
            compare_endpoint(
                "quiz_results_csv",
                "csv",
                old_client,
                new_client,
                QUIZ_CSV_ENDPOINT,
                max_diffs=max_diffs,
            )
        )

        if include_xlsx:
            report["checks"].append(
                compare_endpoint(
                    "decisions_xlsx",
                    "xlsx",
                    old_client,
                    new_client,
                    DECISIONS_XLSX_ENDPOINT,
                    max_diffs=max_diffs,
                )
            )
    finally:
        old_client.close()
        new_client.close()

    failed = [check for check in report["checks"] if not check.get("ok")]
    report["summary"] = {
        "checks": len(report["checks"]),
        "failed": len(failed),
        "by_kind": {
            kind: {
                "total": sum(1 for check in report["checks"] if check["kind"] == kind),
                "failed": sum(1 for check in report["checks"] if check["kind"] == kind and not check.get("ok")),
            }
            for kind in sorted({check["kind"] for check in report["checks"]})
        },
    }
    report["ok"] = not failed
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Сравнить выгрузки и дашборды старой (Nuxt) и новой (FastAPI) версий на одной копии БД.",
        epilog=(
            "Коды возврата: 0 — всё совпало; 1 — есть расхождения/ошибки HTTP; "
            "2 — неверные аргументы или ошибка записи отчёта; 3 — сервис недоступен."
        ),
    )
    parser.add_argument("--old-url", required=True, help="Базовый URL старой версии")
    parser.add_argument("--new-url", required=True, help="Базовый URL новой версии")
    parser.add_argument("--out", required=True, type=Path, help="Файл JSON-отчёта (без ПДн)")
    parser.add_argument(
        "--old-cookie",
        default=None,
        help="Cookie старой версии (полный заголовок или токен сессии); по умолчанию SHA_OLD_COOKIE",
    )
    parser.add_argument(
        "--new-cookie",
        default=None,
        help="Cookie новой версии (полный заголовок или токен сессии); по умолчанию SHA_NEW_COOKIE",
    )
    parser.add_argument("--cookie", default=None, help="Общая cookie/токен для обеих версий (SHA_COOKIE)")
    parser.add_argument("--timeout", type=float, default=60.0, help="Таймаут HTTP-запроса, сек")
    parser.add_argument("--max-diffs", type=int, default=50, help="Сколько различий сохранять в отчёте")
    parser.add_argument(
        "--filters-file",
        type=Path,
        help="JSON-список наборов query-фильтров для дашбордов (по умолчанию выводятся из данных)",
    )
    parser.add_argument(
        "--csv-filter-mode",
        choices=("default", "projected", "all"),
        default="projected",
        help="Наборы фильтров для 14 CSV: только пустой, проекция или все (по умолчанию projected)",
    )
    parser.add_argument("--skip-dashboard-json", action="store_true", help="Не сравнивать JSON дашбордов")
    parser.add_argument("--skip-xlsx", action="store_true", help="Не сравнивать XLSX итоговых списков")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    old_cookie = args.old_cookie or args.cookie or os.environ.get("SHA_OLD_COOKIE")
    new_cookie = args.new_cookie or args.cookie or os.environ.get("SHA_NEW_COOKIE")
    if args.cookie is None and old_cookie is None:
        old_cookie = os.environ.get("SHA_COOKIE")
    if args.cookie is None and new_cookie is None:
        new_cookie = os.environ.get("SHA_COOKIE")
    filters: list[dict[str, str]] | None = None
    if args.filters_file:
        try:
            loaded = json.loads(args.filters_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"Не удалось прочитать файл фильтров: {type(exc).__name__}", file=sys.stderr)
            return 2
        if not isinstance(loaded, list):
            print("Файл фильтров должен содержать JSON-список объектов.", file=sys.stderr)
            return 2
        filters = [{str(key): str(value) for key, value in item.items()} for item in loaded if isinstance(item, dict)]
    try:
        report = run_comparison(
            args.old_url,
            args.new_url,
            old_cookie=old_cookie,
            new_cookie=new_cookie,
            timeout=args.timeout,
            max_diffs=args.max_diffs,
            filters=filters,
            csv_filter_mode=args.csv_filter_mode,
            include_dashboard_json=not args.skip_dashboard_json,
            include_xlsx=not args.skip_xlsx,
        )
    except ValueError as exc:
        print(f"Ошибка аргументов: {exc}", file=sys.stderr)
        return 2
    try:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"Не удалось записать отчёт: {type(exc).__name__}", file=sys.stderr)
        return 2
    summary = report["summary"]
    print(f"Проверок: {summary['checks']}, расхождений: {summary['failed']}. Отчёт: {args.out}")
    if summary["checks"] == 0:
        return 2
    unreachable = sum(
        1
        for check in report["checks"]
        if isinstance(check.get("error"), str) and check["error"].startswith("http_error:")
    )
    if unreachable == summary["checks"]:
        return 3
    if summary["failed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
