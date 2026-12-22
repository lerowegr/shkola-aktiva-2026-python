from __future__ import annotations

import os
import secrets
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.db.base import Base

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def cli_database_url() -> Iterator[str]:
    base = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not base:
        pytest.skip("нужна PostgreSQL: DATABASE_URL/TEST_DATABASE_URL")
    url = make_url(base)
    name = f"sha_cli_{os.getpid()}_{secrets.token_hex(3)}"
    admin_url = url.set(database="postgres")
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    test_url = url.set(database=name).render_as_string(hide_password=False)
    env = {**os.environ, "DATABASE_URL": test_url, "APP_ENV": "development"}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=env,
        check=True,
        capture_output=True,
    )
    try:
        yield test_url
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def cli_env(cli_database_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Чистая temp-база и окружение разработки для каждого CLI-теста."""
    engine = create_engine(cli_database_url)
    tables = [table.name for table in Base.metadata.sorted_tables]
    with engine.begin() as connection:
        connection.execute(
            text("TRUNCATE TABLE " + ", ".join(f'"{name}"' for name in tables) + " RESTART IDENTITY CASCADE")
        )
        connection.execute(text("SELECT setval('users_seq_seq', 1, false)"))
    engine.dispose()
    monkeypatch.setenv("DATABASE_URL", cli_database_url)
    monkeypatch.setenv("TEST_DATABASE_URL", cli_database_url)
    monkeypatch.setenv("APP_ENV", "development")
    for name in ("OWNER_EMAIL", "DEMO_MODE", "NUXT_PUBLIC_DEMO", "NODE_ENV", "DEMO_RESET_CONFIRM"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    try:
        yield cli_database_url
    finally:
        get_settings.cache_clear()
