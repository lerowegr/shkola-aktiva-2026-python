"""Сериализация ответов.

JS отдаёт Date как toISOString(): всегда миллисекунды и Z. Pydantic по
умолчанию делает иначе, поэтому даты приводим явно — иначе фронтенд получит
другой формат и сломается сравнение дат.
"""

from __future__ import annotations

import enum
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi.responses import JSONResponse


def js_iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    value = value.astimezone(UTC)
    return f"{value:%Y-%m-%dT%H:%M:%S}.{value.microsecond // 1000:03d}Z"


def json_ready(value: Any) -> Any:
    if isinstance(value, datetime):
        return js_iso(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Mapping):
        return {key: json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_ready(item) for item in value]
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return [json_ready(item) for item in value]
    return value


def json_response(data: Any, status_code: int = 200) -> JSONResponse:
    return JSONResponse(content=json_ready(data), status_code=status_code)
