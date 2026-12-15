from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session


def database_url() -> str:
    return os.environ.get("TEST_DATABASE_URL") or os.environ["DATABASE_URL"]


@pytest.fixture(scope="session")
def engine() -> Engine:
    return create_engine(database_url(), pool_pre_ping=True)


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    """Сессия в транзакции, которая всегда откатывается: тесты не копят данные."""
    connection = engine.connect()
    transaction = connection.begin()
    # Коммиты сервисов становятся release savepoint, а не концом транзакции
    # фикстуры: после теста внешний rollback убирает всё.
    session = Session(bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()
