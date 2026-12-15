"""Контракт действий.

Старая обёртка defineAction: тело читается без падения на битом JSON,
ошибка схемы → HTTP 200 {ok:false,message}, отказ в правах → 403
{ok:false,message}, всё остальное → лог и 500 с общим текстом.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, Request
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.core.errors import ActionValidationError
from app.db.session import get_db

GENERIC_ACTION_ERROR = "Не получилось. Попробуйте ещё раз или обновите страницу."


def russian_message(error: ValidationError) -> str:
    """Переводит первые типовые ошибки Pydantic на русский."""
    first = error.errors()[0]
    kind = str(first.get("type", ""))
    context = first.get("ctx") or {}
    if kind == "missing":
        return "Заполните обязательное поле."
    if kind == "string_too_short":
        return f"Слишком коротко: нужно не меньше {context.get('min_length')} знаков."
    if kind == "string_too_long":
        return f"Слишком длинно: не больше {context.get('max_length')} знаков."
    if kind in {"int_parsing", "int_type", "int_from_float"}:
        return "Нужно целое число."
    if kind in {"float_parsing", "float_type", "decimal_parsing"}:
        return "Нужно число."
    if kind in {"bool_parsing", "bool_type"}:
        return "Нужно значение «да» или «нет»."
    if kind in {"list_type", "tuple_type"}:
        return "Нужен список значений."
    if kind in {"dict_type", "model_attributes_type"}:
        return "Нужен объект."
    if kind == "enum":
        return "Недопустимое значение."
    if kind in {"value_error", "assertion_error"}:
        return str(first.get("msg", "Проверьте поле.")).removeprefix("Value error, ").removeprefix("Assertion failed, ")
    if kind == "json_invalid":
        return "Тело запроса указано неверно."
    return str(first.get("msg", "Проверьте поля."))


@dataclass
class ActionPayload[T: BaseModel]:
    body: T
    request: Request
    session: Session


def action[T: BaseModel](schema: type[T]) -> Callable[..., Any]:
    """FastAPI-зависимость: разбор тела по схеме с контрактом старого defineAction."""

    async def dependency(request: Request, session: Session = Depends(get_db)) -> ActionPayload[T]:
        request.state.is_action = True
        raw: dict[str, Any] = {}
        try:
            parsed = await request.json()
            if isinstance(parsed, dict):
                raw = parsed
        except Exception:  # битое тело не роняет запрос: считаем его пустым
            raw = {}
        try:
            body = schema.model_validate(raw)
        except ValidationError as error:
            raise ActionValidationError(russian_message(error)) from error
        return ActionPayload(body=body, request=request, session=session)

    return dependency
