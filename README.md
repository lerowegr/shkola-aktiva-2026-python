# Школа Актива 2026 — Python-версия

Платформа «Школа Актива» на Python: FastAPI, Jinja2 + Vite (Vue 3-острова),
SQLAlchemy 2, Alembic, PostgreSQL 16 (ICU `ru-RU`), Telegram-бот на aiogram 3,
worker уведомлений и PWA-клиент. Исходная Nuxt-версия —
`/Users/egor/ША сайт + отбор` — используется только как источник истины и не
изменяется.

## Статус

- Тикеты 01–29 реализованы и интегрированы: API, страницы кандидата и
  организатора, админка, дашборды, игры, бот, переписка, пуши, worker,
  CLI/сид, PWA и Mini App (`app/main.py` подключает все роутеры и веб-слой).
- Инфраструктура тикета 30 готова: `uv.lock`, Dockerfile, боевой и демо
  compose, backup/restore, скрипты деплоя, CI/CD и документация
  (`docs/deploy.md`, `SECURITY.md`).
- Перенос боевых данных, переключение домена, публикация публичного
  репозитория и включение защиты/secret scanning выполняются только по
  отдельной команде владельца (см. `docs/tickets/30-data-migration-qa-cutover-release.md`).

## Быстрый старт (разработка)

Нужны Python 3.13, [uv](https://docs.astral.sh/uv/), Node 24 и Docker.

```bash
cp .env.example .env
uv sync --frozen
docker compose -f compose.dev.yml up -d db
createdb -h localhost -U sha --locale-provider=icu --icu-locale=ru-RU \
  --encoding=UTF8 --template=template0 sha_test || true
uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg://sha:sha@localhost:5432/sha_test uv run alembic upgrade head
uv run python -m app.cli seed --dry-run   # посмотреть, затем без --dry-run
cd frontend && npm ci && npm run build && cd ..
uv run uvicorn app.main:app --reload --port 8000
```

Открыть `http://localhost:8000` (лендинг и `/test`), в другом терминале при
необходимости — `uv run python -m app.workers.notifications` и
`uv run python -m app.bot.main`. Основные команды дублированы в `Makefile`:
`make setup`, `make db-up`, `make db-migrate`, `make seed`, `make web`,
`make worker`, `make bot`, `make check`.

Настройки — переменные окружения из `.env.example` (локально) и
`.env.production.example` (сервер, копируется в `/root/sha-site/.env.production`
с `chmod 600`). Старые имена `NUXT_PUBLIC_*` для `APP_URL`, демо и Telegram
ещё принимаются на переходный период.

## Проверки

```bash
# Backend (нужна база sha_test с ICU ru-RU из быстрого старта)
uv run ruff check .
uv run ruff format --check .
uv run mypy app
uv run pytest

# Frontend
cd frontend
npm run typecheck
npm test
npm run build

# E2E (Playwright + Chromium, интегрированный стенд с PostgreSQL 16 ICU ru-RU)
createdb -h localhost -U sha --locale-provider=icu --icu-locale=ru-RU \
  --encoding=UTF8 --template=template0 sha_test || true
DATABASE_URL=postgresql+psycopg://sha:sha@localhost:5432/sha_test uv run alembic upgrade head
DATABASE_URL=postgresql+psycopg://sha:sha@localhost:5432/sha_test \
  OWNER_EMAIL=owner@e2e.test DEMO_MODE=true NOTIFICATION_WORKER=off \
  APP_URL=http://127.0.0.1:8000 TELEGRAM_BOT_USERNAME=school_bot \
  uv run python frontend/e2e/fixtures.py
cd frontend && npm ci && npm run build && cd ..
DATABASE_URL=postgresql+psycopg://sha:sha@localhost:5432/sha_test \
  OWNER_EMAIL=owner@e2e.test DEMO_MODE=true NOTIFICATION_WORKER=off \
  APP_URL=http://127.0.0.1:8000 TELEGRAM_BOT_USERNAME=school_bot \
  uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 &
cd frontend
npx playwright install chromium   # один раз
E2E_BASE_URL=http://127.0.0.1:8000 npx playwright test

# Образ и compose
docker build -f docker/Dockerfile -t sha-platform:local .
docker compose -f compose.yml --env-file .env.production.example config --quiet
DEMO_ENV_FILE="$PWD/deploy/env.demo.example" docker compose \
  -f deploy/compose.demo.yml --env-file deploy/env.demo.example config --quiet
```

CI (`.github/workflows/ci.yml`) повторяет те же шаги: PostgreSQL 16 с ICU
`ru-RU`, Alembic на `sha_dev`/`sha_test`, линтер/формат/типы/тесты, пробный
сид, сборка клиента, Playwright и сборка Docker-образа. Деплой
(`.github/workflows/deploy.yml`) запускается только из `main` после зелёных
проверок, публикует образ в GHCR по ssh обновляет сервер и откатывается на
прошлую версию при неудаче.

## Структура

```
app/            FastAPI: API, веб-страницы, доменные сервисы, модели, бот, worker, CLI
app/templates/  Jinja2-шаблоны (лендинг, кабинет, staff, Mini App)
app/static/     Прогрессивные JS/CSS кабинета организатора
frontend/       Vite + TypeScript + Tailwind 4 + Vue 3-острова, PWA, e2e
alembic/        Baseline-схема (физическая схема PostgreSQL сохранена)
scripts/        Служебные скрипты сверки
docker/         Dockerfile и backup/restore
deploy/         Скрипты деплоя, демо-compose, примеры окружения
docs/           Архитектура, ADR, тикеты, деплой, фронтенд, PWA
```

## Документация

- [Деплой, сервер, бэкапы, откат, лимиты памяти](docs/deploy.md)
- [Безопасность и секреты](SECURITY.md)
- [Архитектурные решения (ADR)](docs/adr/0001-stack.md)
- [Миграции и Alembic](docs/db-migrations.md)
- [Файлы, медиа и публичные маршруты](docs/files.md)
- [Фронтенд: Jinja2 + Vite](docs/reference/frontend.md), [PWA](docs/reference/pwa.md)
- [Кабинет кандидата](docs/frontend-candidate.md),
  [кабинет организатора и админка](docs/frontend-staff.md)
- [Карта тикетов](docs/tickets/README.md) и [реестр](docs/tickets/INDEX.md)

## Правила репозитория

- Секреты, `.env`, дампы, резервные копии, загруженные файлы и реальные
  персональные данные не коммитятся.
- Тестовые данные — только синтетические (`@demo.local`).
- Схема PostgreSQL сохраняет имена и типы исходной платформы; изменения — только
  ревизиями Alembic по одной, ревью вручную.
- Публикация в GitHub, push, деплой и переключение боевых данных — только по
  отдельной команде владельца.
