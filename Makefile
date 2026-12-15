.PHONY: setup lint format typecheck test check db-up db-test-create db-migrate web worker bot

setup:
	uv sync

lint:
	uv run ruff check .

format:
	uv run ruff format .

typecheck:
	uv run mypy app

test:
	uv run pytest

check: lint typecheck test

db-up:
	docker compose -f compose.dev.yml up -d db

db-test-create:
	createdb -h localhost -U sha --locale-provider=icu --icu-locale=ru-RU --encoding=UTF8 --template=template0 sha_test || true

db-migrate:
	uv run alembic upgrade head

web:
	uv run uvicorn app.main:app --reload --port 8000

worker:
	uv run python -m app.workers.notifications

bot:
	uv run python -m app.bot
