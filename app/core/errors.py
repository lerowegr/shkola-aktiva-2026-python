"""Ошибки прикладного слоя.

ForbiddenError в действии превращается в 403 с русским текстом, как в старой
обёртке defineAction. Остальные исключения обрабатываются общими
обработчиками FastAPI.
"""

from __future__ import annotations


class ForbiddenError(Exception):
    """Отказ в правах или в условиях доступа."""

    status_code = 403
    status_message: str
    data: dict[str, str]

    def __init__(self, message: str = "Недостаточно прав для этого действия.") -> None:
        super().__init__(message)
        self.status_message = message
        self.data = {"message": message}


class ActionValidationError(Exception):
    """Неверное тело действия. Наружу уходит HTTP 200 и {ok: false, message}."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ThrottledError(Exception):
    """Слишком много попыток: 429 с русским текстом, как в старом входе."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(Exception):
    def __init__(self, message: str = "Не найдено.") -> None:
        super().__init__(message)
        self.message = message
