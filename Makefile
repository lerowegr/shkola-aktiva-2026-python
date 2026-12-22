.PHONY: setup lock lint format format-check typecheck test check \
	db-up db-down db-test-create db-migrate db-migrate-test seed seed-dry \
	web worker bot user-password \
	frontend-install frontend-typecheck frontend-test frontend-build \
	docker-build compose-config

setup:
	uv sync --frozen

lock:
	uv lock

lint:
	uv run ruff check .

format:
	uv run ruff format .

format-check:
	uv run ruff format --check .

typecheck:
	uv run mypy app

test:
	uv run pytest

check: lint format-check typecheck test

db-up:
	docker compose -f compose.dev.yml up -d db

db-down:
	docker compose -f compose.dev.yml down

db-test-create:
	createdb -h localhost -U sha --locale-provider=icu --icu-locale=ru-RU --encoding=UTF8 --template=template0 sha_test || true

db-migrate:
	uv run alembic upgrade head

db-migrate-test:
	DATABASE_URL="$${TEST_DATABASE_URL:-postgresql+psycopg://sha:sha@localhost:5432/sha_test}" uv run alembic upgrade head

seed:
	uv run python -m app.cli seed

seed-dry:
	uv run python -m app.cli seed --dry-run

web:
	uv run uvicorn app.main:app --reload --port 8000

worker:
	uv run python -m app.workers.notifications

bot:
	uv run python -m app.bot.main

user-password:
	uv run python -m app.cli user-password "$(LOGIN)"

frontend-install:
	cd frontend && npm ci

frontend-typecheck:
	cd frontend && npm run typecheck

frontend-test:
	cd frontend && npm test

frontend-build:
	cd frontend && npm run build

docker-build:
	docker build -f docker/Dockerfile -t sha-platform:local .

compose-config:
	@set -e; \
	cleanup=""; \
	if [ ! -f .env.production ]; then cp .env.production.example .env.production; cleanup="rm -f .env.production"; fi; \
	trap "$$cleanup" EXIT; \
	docker compose -f compose.yml --env-file .env.production config --quiet; \
	DEMO_ENV_FILE="$(CURDIR)/deploy/env.demo.example" \
		docker compose -f deploy/compose.demo.yml --env-file deploy/env.demo.example config --quiet
