# syntax=docker/dockerfile:1

# Единый образ платформы «Школа Актива» (web, worker, bot, migrate/CLI, backup
# использует отдельный postgres:16-alpine). Клиент собирается здесь же, на
# GitHub Actions: на боевом сервере около полутора гигабайт свободной памяти,
# поэтому там образы только скачиваются.
#
# В финальный слой не попадают исходники фронтенда, node_modules, uv, тесты и
# dev-зависимости (pytest/ruff/mypy) — только приложение, Alembic, собранный
# клиент и production-venv из uv.lock.

# --- Сборка клиента ----------------------------------------------------------
FROM node:24-slim AS frontend
WORKDIR /build/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build

# --- Production-зависимости Python -------------------------------------------
FROM python:3.13-slim AS deps
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=0

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

WORKDIR /app
COPY pyproject.toml uv.lock README.md .python-version ./
# --no-dev: без pytest, ruff, mypy; --no-install-project: приложение лежит в /app.
RUN uv sync --frozen --no-dev --no-install-project

# --- Рабочий образ -----------------------------------------------------------
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    APP_ENV=production \
    PORT=8000 \
    UPLOADS_DIR=/data/uploads

# ca-certificates — исходящие HTTPS (Telegram, SMTP, push);
# tzdata — zoneinfo Europe/Moscow в Python.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 10001 sha \
    && useradd --uid 10001 --gid sha --create-home --home-dir /home/sha --shell /usr/sbin/nologin sha

WORKDIR /app

COPY --from=deps /opt/venv /opt/venv
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
COPY frontend/public ./frontend/public
COPY --from=frontend /build/.frontend-dist ./.frontend-dist

# Файлы пользователей живут в томе /data/uploads (переживают пересборку).
# legacy-public монтируется read-only на сервере для старых /_nuxt и /_fonts.
RUN mkdir -p /data/uploads /app/legacy-public \
    && chown -R sha:sha /data/uploads /app/legacy-public

USER sha
EXPOSE 8000

# Живость без curl/wget: Python есть в образе. Для worker/bot/migrate
# healthcheck отключён в compose (у них нет HTTP-порта).
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/session', timeout=3).status == 200 else 1)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
