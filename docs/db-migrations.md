# Миграции базы

Единственный инструмент изменения схемы в Python-версии — Alembic. Физическая схема PostgreSQL сохраняет имена и типы исходной платформы.

## Baseline

`alembic/versions/0001_baseline.py` выполняет SQL, снятый `pg_dump --schema-only` с базы, построенной всеми 38 Prisma-миграциями. DML из семи миграций в baseline не входит.

Проверка на восстановленной базе (уже содержит данные и `_prisma_migrations`):

```sh
pg_dump --schema-only --no-owner --no-privileges --exclude-table=_prisma_migrations \
  "$SOURCE" > /tmp/source.sql
pg_dump --schema-only --no-owner --no-privileges --exclude-table=alembic_version \
  "$TARGET" > /tmp/target.sql
diff <(grep -vE '^\\|^--|^$|set_config\(.search_path' /tmp/source.sql) \
     <(grep -vE '^\\|^--|^$|set_config\(.search_path' /tmp/target.sql)
```

Если diff пуст, на восстановленной базе выполняется:

```sh
alembic stamp 0001_baseline
alembic current   # 0001_baseline (head)
```

`_prisma_migrations` сохраняется: это история и страховка для отката.

## Проверка моделей

```sh
alembic check
```

Должно выводиться `No new upgrade operations detected.` Сравнение типов включено; сравнение server default использует нормализацию из `alembic/env.py`.

## Правила новых ревизий

1. Одна ревизия — одно смысловое изменение.
2. Сгенерированный файл ревьюится вручную: автогенерация не видит переименований, изменений enum и части ограничений.
3. Новое значение enum добавляется отдельной ревизией; нельзя использовать его в той же транзакции, где оно добавлено.
4. DML в ревизии допускается только как одноразовая операция с аудитом и тестом на копии; обычные данные переносит сид/CLI.
5. `downgrade` не является способом отката боевой базы: откат делается восстановлением снимка.
6. Ревизии создаются и сливаются строго по одной; общий файл `alembic/versions` меняет только интегратор.
7. CI проверяет `upgrade head` на пустой базе и `alembic check`.
