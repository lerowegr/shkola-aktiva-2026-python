"""Нагрузочный стенд платформы «Школа Актива»."""

from __future__ import annotations

__all__ = ["SCENARIOS", "main"]

from tools.loadtest.scenarios import SCENARIOS


def main(argv: list[str] | None = None) -> int:
    from tools.loadtest.loadtest import main as _main

    return _main(argv)
