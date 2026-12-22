"""Общая ошибка команд переноса: сообщение показывается пользователю CLI."""

from __future__ import annotations


class LegacyError(Exception):
    """Понятная человеку ошибка без технического стека."""
