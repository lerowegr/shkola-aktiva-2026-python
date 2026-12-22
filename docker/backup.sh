#!/bin/sh
# Ночные копии базы и загруженных файлов (домашки, фото сайта, аватары) и
# восстановление из них.
#
# Отдельным контейнером, а не cron на сервере: cron хоста живёт вне compose,
# и при переезде его забывают. Здесь копии переезжают вместе со всем.
#
# Копия базы проверяется сразу после снятия: пустой или обрезанный дамп —
# худшая копия, она есть, и поэтому никто не проверяет, что её нет.
# Формат — pg_dump --format=custom (pg_restore --single-transaction
# --exit-on-error), как на репетиции переноса тикета 30.
#
# Режимы:
#   /backup.sh                                   — первая копия и цикл в 06:30 МСК
#   /backup.sh snapshot                          — одна копия сейчас
#   /backup.sh restore <db.dump> [--uploads <uploads.tar.gz>]
#       Только с RESTORE_CONFIRM=1. ОСТОРОЖНО: удаляет схему public и файлы
#       /uploads и восстанавливает их из копии. Перед запуском остановите
#       app, worker, bot; база должна быть запущена.

set -eu
umask 077

KEEP_DAYS="${KEEP_DAYS:-14}"
DIR="${BACKUP_DIR:-/backups}"
log() { echo "[$(date '+%F %T')] $1"; }
fail() { log "ОШИБКА: $1" >&2; exit 1; }

snapshot() {
  mkdir -p "$DIR"
  chmod 700 "$DIR" 2>/dev/null || true
  stamp=$(date +%Y-%m-%d_%H-%M)
  file="$DIR/sha-db-$stamp.dump"
  tmp="$file.part"
  log "снимаю копию базы → $file"

  if ! pg_dump --format=custom --no-owner --no-privileges --file="$tmp"; then
    rm -f "$tmp"
    log "ОШИБКА: pg_dump не отработал" >&2
    return 1
  fi
  size=$(wc -c < "$tmp")
  if [ "$size" -lt 4096 ] || ! pg_restore --list "$tmp" 2>/dev/null | grep -q " TABLE "; then
    rm -f "$tmp"
    log "ОШИБКА: копия базы пустая или битая ($size б), удаляю" >&2
    return 1
  fi
  mv "$tmp" "$file"
  log "база: готово, $size б"

  # Файлы — архивом целиком: их немного (PDF домашек, фото сайта, аватары).
  status=0
  if [ -d /uploads ]; then
    files="$DIR/sha-uploads-$stamp.tar.gz"
    files_tmp="$files.part"
    if tar -czf "$files_tmp" -C /uploads . 2>/dev/null && tar -tzf "$files_tmp" >/dev/null 2>&1; then
      mv "$files_tmp" "$files"
      log "файлы: готово, $(wc -c < "$files") б"
    else
      rm -f "$files_tmp"
      log "ОШИБКА: архив файлов не собрался" >&2
      status=1
    fi
  fi

  find "$DIR" -name 'sha-*' -type f -mtime "+$KEEP_DAYS" -delete
  return "$status"
}

restore() {
  [ "${RESTORE_CONFIRM:-}" = "1" ] || fail "восстановление разрушительно: задайте RESTORE_CONFIRM=1"
  [ "$#" -ge 1 ] || fail "укажите файл базы: restore <db.dump> [--uploads <uploads.tar.gz>]"

  db_file="$1"
  shift
  uploads_file=""
  uploads_flag=""
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --uploads)
        [ "$#" -ge 2 ] || fail "после --uploads нужен файл"
        uploads_file="$2"
        uploads_flag="--uploads"
        shift 2
        ;;
      *) fail "неизвестный аргумент restore: $1" ;;
    esac
  done

  [ -f "$db_file" ] || fail "нет файла копии базы: $db_file"
  pg_restore --list "$db_file" >/dev/null 2>&1 || fail "файл не читается pg_restore: $db_file"
  if [ -n "$uploads_flag" ]; then
    [ -f "$uploads_file" ] || fail "нет архива файлов: $uploads_file"
    tar -tzf "$uploads_file" >/dev/null 2>&1 || fail "битый архив файлов: $uploads_file"
  fi

  log "восстанавливаю базу из $db_file (схема public будет пересоздана)"
  psql -v ON_ERROR_STOP=1 -c 'DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;'
  pg_restore --single-transaction --exit-on-error --no-owner --no-privileges --dbname="$PGDATABASE" "$db_file"
  log "база восстановлена"

  if [ -n "$uploads_file" ]; then
    log "восстанавливаю файлы из $uploads_file"
    mkdir -p /uploads
    find /uploads -mindepth 1 -maxdepth 1 -exec rm -rf {} +
    tar -xzf "$uploads_file" -C /uploads
    log "файлы восстановлены"
  fi
}

# Секунды до ближайших 03:30 UTC (06:30 МСК). Арифметикой, а не `date -d`:
# date из BusyBox не понимает ни GNU, ни BSD. Ведущие нули убираем: «09» в
# арифметике оболочки — восьмеричное число.
seconds_until_0330() {
  h=$(date +%H); h=${h#0}; h=${h:-0}
  m=$(date +%M); m=${m#0}; m=${m:-0}
  s=$(date +%S); s=${s#0}; s=${s:-0}
  passed=$(( h * 3600 + m * 60 + s ))
  target=$(( 3 * 3600 + 30 * 60 ))
  if [ "$passed" -lt "$target" ]; then echo $(( target - passed )); else echo $(( 86400 - passed + target )); fi
}

case "${1:-daemon}" in
  daemon)
    # Первую копию — сразу: если что-то настроено не так, узнать надо сейчас.
    snapshot || true
    while true; do
      sleep "$(seconds_until_0330)"
      snapshot || true
    done
    ;;
  snapshot)
    snapshot
    ;;
  restore)
    shift
    restore "$@"
    ;;
  *)
    echo "Использование: $0 [daemon|snapshot|restore <db.dump> [--uploads <uploads.tar.gz>]]" >&2
    exit 2
    ;;
esac
