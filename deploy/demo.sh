#!/usr/bin/env bash
#
# Демо-копия сайта (deploy/compose.demo.yml). Версия — та же, что у боевого.
#
#   demo.sh up      поднять или обновить: миграции, сид, сайт; в первый раз — демо-отбор
#   demo.sh reset   пересоздать демо-отбор с нуля
#   demo.sh ps|logs …  — как docker compose
#
# Настройки — /root/sha-demo/.env.demo (POSTGRES_PASSWORD, DATABASE_URL,
# APP_URL, DEMO_MODE=true, NOTIFICATION_WORKER=off). Без файла — тихо ничего
# не делает: демо не обязано быть на каждом сервере.
set -euo pipefail
SITE=/root/sha-site
DEMO=/root/sha-demo
[ -f "$DEMO/.env.demo" ] || { echo "Демо не настроено ($DEMO/.env.demo нет) — пропускаю."; exit 0; }

TAG=$(sed -n 's/^IMAGE_TAG=//p' "$SITE/.deployed")
[ -n "$TAG" ] || { echo "Нет $SITE/.deployed — сначала боевой деплой." >&2; exit 1; }
dc() { IMAGE_TAG="$TAG" DEMO_ENV_FILE="$DEMO/.env.demo" docker compose -p sha-demo -f "$SITE/deploy/compose.demo.yml" --env-file "$DEMO/.env.demo" "$@"; }

reset() {
  dc run --rm -T -e DEMO_RESET_CONFIRM=1 migrate python -c '
from datetime import UTC, datetime
from app.db.session import get_session_factory
from app.domain.demo.scenario import reset_demo

with get_session_factory()() as session:
    result = reset_demo(session, datetime.now(UTC))
print("Демо пересоздано:", result)
'
}

wait_healthy() {
  status=""
  for _ in $(seq 1 30); do
    status=$(docker inspect -f '{{.State.Health.Status}}' sha-demo-app-1 2>/dev/null || echo нет)
    [ "$status" = healthy ] && return 0
    sleep 2
  done
  echo "Демо не поднялось (состояние: $status). Лог:" >&2
  dc logs --tail 60 app >&2 || true
  return 1
}

case "${1:-up}" in
  up)
    dc up -d db
    dc run --rm -T migrate
    if [ ! -f "$DEMO/.seeded" ]; then reset && touch "$DEMO/.seeded"; fi
    # --no-deps: migrate уже отработал выше.
    dc up -d --no-deps app
    wait_healthy
    ;;
  reset) reset ;;
  *) dc "$@" ;;
esac
