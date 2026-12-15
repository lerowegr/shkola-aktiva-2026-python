# 01 — Фиксация базовой версии, каркас репозитория и инженерная среда

## 1. Цель и результат

Создать рабочий каркас нового Python-репозитория, в котором можно писать код, запускать тесты и открывать PR, и зафиксировать исходное состояние старой платформы как неизменяемую базу сравнения. Результат: `uv sync`, `ruff`, `mypy`, `pytest` и сборка клиента проходят локально и в CI, а поднятый PostgreSQL 16 использует ICU `ru-RU`.

## 2. Источник в старом проекте

- `package.json` — скрипты `dev`, `build`, `check`, `db:migrate`, `db:seed`, `db:demo`, `db:reset`, `user:password`, `bot`, `share`, `loadtest`; версии Node-зависимостей.
- `nuxt.config.ts` — модули, Tailwind через Vite-плагин, PWA, шрифты, runtimeConfig.
- `vitest.config.mts`, `eslint.config.mjs`, `.prettierrc`, `tsconfig.json`, `tsconfig.scripts.json` — настройки качества.
- `.github/workflows/deploy.yml` — проверки в CI, PostgreSQL 16-сервис, создание `sha_test` с ICU `ru-RU`, сборка двух образов, деплой по ssh.
- `docker/Dockerfile` — node:24-slim, цели `runtime` и `tools`.
- `compose.yml`, `deploy/compose.demo.yml`, `deploy/*.sh`, `docs/deploy.md` — топология окружений.
- `.env.example` — перечень переменных (см. [`../inventory/source-map.md`](../inventory/source-map.md)).
- `AGENTS.md`, `CLAUDE.md`, `.specify/memory/constitution.md` — правила проекта.

## 3. Текущее поведение и контракт

- Проверка перед коммитом: `npm run check` = `nuxt typecheck` + `tsc -p tsconfig.scripts.json`, ESLint, Vitest. Красная проверка блокирует деплой.
- Тесты работают на отдельной базе `sha_test` с русской ICU-сортировкой; `npm run db:migrate` накатывает схему и на неё.
- Сборка образов выполняется в GitHub Actions: на боевом сервере мало памяти и два десятка чужих проектов.
- Пуш в `main` запускает автодеплой; секреты деплоя живут в GitHub.
- Локальный `.env` содержит секреты и в репозиторий не попадает.

Новый репозиторий повторяет эти инженерные гарантии на другом стеке, но **не** копирует Nuxt-структуру.

## 4. Входит в объём

1. Каталог `/Users/egor/ША сайт + отбор питон` с `git init -b main` (выполнено в подготовке).
2. Структура каталогов из плана: `app/` (core, db, models, domain, api, web, integrations, workers, bot, cli, templates, tests), `frontend/`, `public/`, `alembic/`, `docs/`, `scripts/`, `deploy/`.
3. `pyproject.toml` (PEP 621) с зависимостями: fastapi, uvicorn[standard], jinja2, python-multipart, pydantic, pydantic-settings, sqlalchemy, psycopg[binary], alembic, aiogram, httpx, pywebpush, pillow, openpyxl, typer; dev-группа: pytest, pytest-cov, ruff, mypy, types-*.
4. `uv.lock`, зафиксированный `uv`.
5. Настройки `ruff` (lint + format) и `mypy` (strict для `app/`, исключения для `alembic/env.py` и тестовых фикстур).
6. `pytest`-конфигурация с маркерами `unit`, `integration`, `db`, `contract`, `e2e` и общим фикстурным набором.
7. Каркас `frontend/`: `package.json`, `package-lock.json`, `vite.config.ts` (entry points из `app/web` и `frontend/`), `tsconfig.json`, Tailwind 4 через `@tailwindcss/vite`, зависимости three, gsap, vue (острова), workbox-*.
8. `compose.dev.yml` с `postgres:16-alpine`, ICU `ru-RU`, healthcheck и томом; скрипт создания `sha_test`.
9. `.github/workflows/ci.yml`: checkout, uv, Python 3.13, PostgreSQL 16-сервис, создание `sha_test` с ICU, `uv sync --frozen`, `ruff check`, `ruff format --check`, `mypy`, `pytest`, Node 24, `npm ci` и сборка клиента в `frontend/`.
10. `docs/adr/` с шестью ADR: стек; синхронный SQLAlchemy; Jinja2 + Vite (Vue-острова); сохранение физической схемы и baseline Alembic; процессы без Redis/Celery; публичный репозиторий и правила данных.
11. `Makefile` (или `justfile`) с командами `setup`, `lint`, `typecheck`, `test`, `db-up`, `db-test-create`, `web`, `worker`, `bot`.
12. Проверка отсутствия секретов: `.env*` игнорируются, в индексе нет ключей и дампов.

## 5. Не входит в объём

- SQLAlchemy-модели, Alembic-ревизии, сид и CLI-команды — тикеты 02–03.
- Runtime-ядро, обёртка действий, работа с датами — тикет 04.
- Аутентификация, права, аудит — тикет 05.
- Dockerfile боевого образа, compose боевого/демо и workflow деплоя — тикет 30.
- Перенос страниц и клиентских модулей — тикеты 27–29.

## 6. Зависимости

- Требует: ничего. Это корень графа.
- Даёт: 02–30 (структура, инструменты, CI, правила).

## 7. Пошаговый план реализации

1. Проверить, что `/Users/egor/ША сайт + отбор питон` не содержит чужих файлов; исходный репозиторий оставить нетронутым.
2. Создать дерево каталогов и пустые `__init__.py` там, где нужны пакеты.
3. Написать `pyproject.toml`; выполнить `uv lock` и `uv sync`.
4. Настроить `ruff` и `mypy` в `pyproject.toml`; прогнать на пустом каркасе.
5. Настроить `pytest`, написать smoke-тесты:
   - `app` импортируется, настройки читаются из переменных окружения;
   - подключение к тестовой базе работает;
   - проверка ICU-локали тестовой базы (`datlocprovider='i'`, `daticulocale='ru-RU'`).
6. Создать `compose.dev.yml`; поднять базу; создать `sha_dev` и `sha_test`; проверить локаль запросом к `pg_database`.
7. Создать каркас `frontend/`: минимальный `index.ts`, пустая страница-заглушка не нужна; сборка должна выдавать артефакт.
8. Написать ADR.
9. Написать `ci.yml` и проверить его локальным прогоном тех же команд.
10. Заполнить `.env.example` (уже создан) и README ссылками на ADR.
11. Прогнать `git status`, убедиться, что нет `.env`, дампов и `uploads`.

## 8. Схема данных и Alembic

Изменения схемы не требуются: Alembic-среда и первая ревизия относятся к тикету 02. Здесь только каталог `alembic/` как место для будущих ревизий и зависимость `alembic` в `pyproject.toml`.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

Не относится. Каркас не выполняет прикладных запросов и не меняет данные.

## 10. Интерфейс, PWA, Telegram

- Создаётся только конвейер сборки Vite: Tailwind 4 через плагин, точки входа, каталог `public/` под статику. Страницы, компоненты и PWA переносятся в 27–29.
- Telegram и Mini App не затрагиваются.

## 11. Тесты

- Модульные: чтение настроек, разбор env, импорт пакета.
- Интеграционные: подключение к `sha_test`, проверка ICU-локали и кодировки UTF8.
- Контрактные: не относятся к каркасу.
- Гонки и повторные запросы: не относятся.
- Браузерные: не относятся.
- Ручная проверка: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy app`, `uv run pytest`, `npm --prefix frontend run build`.

## 12. Измеримые критерии приёмки

- [ ] `git -C '/Users/egor/ША сайт + отбор питон' branch --show-current` выводит `main`.
- [ ] `uv sync --frozen` завершается без ошибок.
- [ ] `uv run ruff check .` и `uv run ruff format --check .` завершаются с кодом 0.
- [ ] `uv run mypy app` завершается с кодом 0.
- [ ] `uv run pytest` проходит; тест ICU-локали выполняется против базы `sha_test`.
- [ ] `npm --prefix frontend ci && npm --prefix frontend run build` проходит.
- [ ] `docker compose -f compose.dev.yml up -d db` поднимает здоровый контейнер; запрос `SELECT datlocprovider, daticulocale FROM pg_database WHERE datname = 'sha_test'` возвращает `i` и `ru-RU`.
- [ ] В репозитории шесть ADR, и каждый содержит контекст, решение, последствия и отклонённые альтернативы.
- [ ] В индексе нет `.env`, ключей, дампов, `uploads/`, `node_modules/`, `venv/`.
- [ ] CI-воркфлоу проходит на первом PR; деплой-воркфлоу отсутствует до тикета 30.
- [ ] Исходный репозиторий не изменён: `git -C '/Users/egor/ША сайт + отбор' status --short` показывает те же четыре записи, что и до начала.

## 13. Артефакты и документация

`pyproject.toml`, `uv.lock`, `compose.dev.yml`, `.github/workflows/ci.yml`, `frontend/package.json`, `frontend/vite.config.ts`, `frontend/tsconfig.json`, `Makefile`, `docs/adr/0001…0006`, тесты каркаса, обновлённый `README.md`.

## 14. Риски и открытые вопросы

- Риск: версия Python на сервере и в образе может отличаться от 3.13. Мера: версия фиксируется в `.python-version`, Dockerfile и CI; в тикете 30 она проверяется на сервере.
- Риск: нативные зависимости (Pillow, psycopg) требуют колес под linux/amd64. Мера: `uv.lock` с platform-specific wheels и проверка в CI.
- Риск: память сервера. Мера: сборка только в GitHub Actions, как сейчас.
- Риск: авторы могут начать менять общие файлы каркаса. Мера: граница «общие файлы меняет только интегратор» из README.
- Открытый вопрос: нужен ли ESLint/Prettier для `frontend/` или достаточно `tsc --noEmit` и сборки Vite. По умолчанию: `tsc --noEmit` + сборка, без второго линтера. Требует решения владельца только при желании единого стиля JS/TS.

## 15. Чек-лист покрытия

- Маршруты API: не относятся к каркасу (регистрация роутеров начинается в 04–06).
- Публичные маршруты: нет.
- Страницы: нет (страницы в 27–29).
- Таблицы / enum: нет (02).
- Команды и callback-кнопки бота: нет (19–20).
- Задания worker: нет (21).
- Скрипты: заменяются командами `Makefile`; перенос скриптов проекта — 03.
- Тесты-источники: инженерная модель `npm run check` из `package.json` и `deploy.yml`.

## 16. Оценка

3–4 человеко-дня. Основная стоимость — согласовать инструменты и CI один раз, чтобы следующие 29 тикетов не спорили об этом.
