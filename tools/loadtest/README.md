# Нагрузочный стенд (tools/loadtest)

Синтетические сценарии для проверки производительности после переноса:
вход по паролю (scrypt), работа с анкетой, запись на собеседование, выдача
загруженного файла, уведомления и очередь. Используется `httpx`/`asyncio`,
новых зависимостей не требуется. Реальные персональные данные не
создаются: все пользователи — `@loadtest.local`, имена/телефоны тестовые.

## Команды

```sh
# Справка по всем подкомандам
.venv/bin/python -m tools.loadtest.loadtest --help
.venv/bin/python -m tools.loadtest.loadtest run --help

# Завести синтетику в ЛОКАЛЬНУЮ копию БД (нужен выполненный сид,
# текущий сезон и этапы). Файл токенов закрытый, не коммитить.
.venv/bin/python -m tools.loadtest.loadtest seed \
  --database-url "$DATABASE_URL" \
  --candidates 100 --staff 5 --run-id run1 \
  --uploads-dir ./uploads --open-application --with-slots --with-notifications \
  --out /tmp/sha-loadtest-tokens.json

# Нагрузка: сценарии, пороги, JSON-отчёт (в отчёте нет ПДн и токенов)
.venv/bin/python -m tools.loadtest.loadtest run \
  --base-url http://127.0.0.1:8000 \
  --scenario all --rate 5 --duration 30 --concurrency 50 --seed 42 \
  --seed-file /tmp/sha-loadtest-tokens.json \
  --max-error-rate 0.05 --max-p95-ms 3000 --min-rps 0 \
  --out /tmp/sha-loadtest-report.json

# Замерить разбор синтетической очереди уведомлений (только @loadtest.local)
.venv/bin/python -m tools.loadtest.loadtest queue \
  --database-url "$DATABASE_URL" --limit 1000 --out /tmp/sha-loadtest-queue.json

# Убрать всё, что завёл seed (пользователи @loadtest.local, слоты, файлы)
.venv/bin/python -m tools.loadtest.loadtest clean \
  --database-url "$DATABASE_URL" --uploads-dir ./uploads
```

## Сценарии

- `login` — `POST /api/auth/password-login` с scrypt-хешем. Без
  `--seed-file` идут уникальные несуществующие адреса (проверка стоимости
  отказа); с файлом seed — реальные синтетические аккаунты и
  `--require-login-ok` для строгой проверки `ok:true`.
- `application` — `GET /api/cabinet/application`, затем автосохранение
  ответа `POST /api/cabinet/application/answer` (если приём открыт).
- `booking` — `GET /api/cabinet/interview` и, если есть свободный слот,
  `POST /api/cabinet/interview/book` (нужен `seed --with-slots --staff >= 1`).
- `files` — `GET /api/files/{id}` по синтетической загрузке из seed.
- `notifications` — чтение колокольчика, отметка прочтения, настройки.

`seed`/`clean`/`queue` по умолчанию работают только с локальной БД
(`--allow-remote` — осознанное исключение). `--open-application` разрешён
только для локальной БД.

## Пороги и отчёт

Пороги: `--max-error-rate` (доля HTTP/сетевых ошибок), `--max-p95-ms`,
`--min-rps` (опционально). Код возврата `run`: `0` — пороги пройдены,
`1` — нарушены, `2` — ошибка аргументов/запуска. JSON-отчёт содержит
конфигурацию, длительность, общее число запросов/ошибок, p50/p95/p99,
разбивку по сценариям и статусам, пропущенные сценарии и нарушения
порогов. Токены, cookie, тела ответов и синтетические email в отчёт не
попадают.
