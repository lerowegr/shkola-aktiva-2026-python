"""Движок и сессии SQLAlchemy.

Правило Unit of Work: зависимость get_db никогда не коммитит сама. Коммит
делает сценарий записи, который знает границы своей операции. Исключение
откатывает всё, что успело записаться в этой сессии.
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from typing import Any

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
    )


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False, autoflush=False)


def get_db() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


class transaction:  # noqa: N801 - контекстный менеджер как в исходном коде
    """Граница транзакции сценария записи: commit при успехе, rollback при ошибке."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self._context: Any = None

    def __enter__(self) -> Session:
        self._context = self.session.begin()
        self._context.__enter__()
        return self.session

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool:
        assert self._context is not None
        return bool(self._context.__exit__(exc_type, exc, tb))
