#!/bin/sh
# Сравнить схему базы, построенной Alembic, с базой, построенной Prisma.
# Использование: scripts/compare_schema.sh <prisma_db_url> <alembic_db_url>
set -eu
SOURCE="${1:?нужен URL базы Prisma}"
TARGET="${2:?нужен URL базы Alembic}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
pg_dump --schema-only --no-owner --no-privileges --exclude-table=_prisma_migrations "$SOURCE" > "$TMP/source.sql"
pg_dump --schema-only --no-owner --no-privileges --exclude-table=alembic_version "$TARGET" > "$TMP/target.sql"
for f in source target; do
  grep -vE '^\\|^--|^$|set_config\(.search_path' "$TMP/$f.sql" > "$TMP/$f.norm"
done
if diff -q "$TMP/source.norm" "$TMP/target.norm" >/dev/null; then
  echo "Схемы совпадают"
else
  echo "Расхождения:"
  diff -u "$TMP/source.norm" "$TMP/target.norm" || true
  exit 1
fi
