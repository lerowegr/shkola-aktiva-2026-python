"""Окружение Alembic.

Строка подключения берётся из общих настроек (DATABASE_URL). Метаданные —
из app.models: все 52 таблицы должны быть импортированы, иначе autogenerate
решит, что их нужно удалить.
"""

from __future__ import annotations

from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

import app.models  # noqa: F401 - регистрирует все таблицы в metadata
from alembic import context
from app.core.config import get_settings
from app.db.base import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# _prisma_migrations сохраняется на восстановленной боевой базе (см. тикет 30)
# и не является таблицей прикладной схемы: без исключения alembic check /
# check-schema предлагали бы её удалить.
IGNORED_TABLES = {"_prisma_migrations"}


def include_object(
    object: object,
    name: str | None,
    type_: str,
    reflected: bool,
    compare_to: object,
) -> bool:
    return not (type_ == "table" and name in IGNORED_TABLES)


def compare_server_default(
    context: object,
    inspected_column: object,
    metadata_column: object,
    inspected_default: object,
    metadata_default: object,
    rendered_metadata_default: object,
) -> bool:
    """Сравнивает серверные значения по умолчанию без ложных различий.

    PostgreSQL возвращает nextval('users_seq_seq'::regclass) в чуть другой
    записи, чем SQLAlchemy. Нормализуем пробелы и скобки: одинаковый смысл
    не должен порождать ревизию.
    """

    def normalize(value: object) -> str | None:
        if value is None:
            return None
        # Autogenerate передаёт DefaultClause; сравнение идёт по его SQL-аргументу.
        arg = getattr(value, "arg", value)
        text = str(arg)
        return " ".join(text.replace("(", " ").replace(")", " ").split())

    return normalize(inspected_default) != normalize(metadata_default)


def get_url() -> str:
    return get_settings().database_url


def run_migrations_offline() -> None:
    context.configure(
        url=get_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=compare_server_default,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = get_url()
    connectable = engine_from_config(configuration, prefix="sqlalchemy.", poolclass=pool.NullPool)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=compare_server_default,
            include_object=include_object,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
