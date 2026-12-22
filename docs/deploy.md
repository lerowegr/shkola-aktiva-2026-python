# Деплой

Сайт живёт на общем сервере (Ubuntu 22.04, Docker) рядом с другими проектами,
включая портал СНиМК. Главное правило: **ничего чужого не трогать**. Свои —
только папки `/root/sha-site` и `/root/sha-demo`, compose-проекты `sha-site`
и `sha-demo`, их тома и подсети `10.203.0.0/24` / `10.204.0.0/24`, порт
`127.0.0.1:3110` и общая сеть `arkadium_shared`.

## Что где работает

| Окружение | Проект compose | База | Файлы | Особенности |
|---|---|---|---|---|
| Боевое | `sha-site` (`/root/sha-site`) | PostgreSQL 16 `sha`, ICU `ru-RU` | том `sha-site_uploads` | web, worker, bot, backup, миграции; домен `schoolofactivity.ru` |
| Демо | `sha-demo` (`/root/sha-demo`) | PostgreSQL 16 `sha`, ICU `ru-RU` | том `sha-demo_uploads` | `DEMO_MODE=true`, вход «как…», без бота/worker/backup/пушей; `demo.schoolofactivity.ru` |
| Разработка | `compose.dev.yml` | `sha_dev` | локальный `uploads/` | сид и демо вручную |
| Тесты | `compose.dev.yml` | `sha_test` | временные файлы | ICU `ru-RU`, синтетические данные |

Образ один на все процессы — `ghcr.io/lerowegr/shkola-aktiva-2026-python`
(собирается в GitHub Actions, на сервере только `docker pull`):

- `migrate` — `alembic upgrade head && python -m app.cli seed` (одноразово,
  идемпотентно, перед стартом приложения; сид только досоздаёт недостающее);
- `app` (web) — `uvicorn app.main:app` на `0.0.0.0:8000`, наружу только
  `127.0.0.1:3110` и edge-сеть;
- `worker` — `python -m app.workers.notifications`, один процесс;
- `bot` — `python -m app.bot.main`, один long polling; без
  `TELEGRAM_BOT_TOKEN` контейнер спит, сайт работает;
- `backup` — `postgres:16-alpine` с `docker/backup.sh`: первая копия сразу,
  затем ежедневно в 06:30 МСК, хранение 14 дней;
- `restore` — профиль `restore`, ручное восстановление из копии;
- `tunnel` — профиль `quick`, временный `*.trycloudflare.com`.

Внутри образа: Python 3.13, production-зависимости из `uv.lock` (без
pytest/ruff/mypy), собранный Vite-клиент `.frontend-dist`, Alembic, шаблоны и
статика. Процесс работает не от root (UID 10001), данные пользователей лежат
в томе `/data/uploads`. Старые hashed-ассеты Nuxt (`_nuxt/`, `_fonts/`)
раздаются из read-only каталога `/root/sha-site/legacy-public`, смонтированного
в `/app/legacy-public` (переменная `LEGACY_PUBLIC_DIR`).

## Проверки и автодеплой

`.github/workflows/ci.yml` запускается на push (кроме `main`) и pull request,
а также вызывается из деплоя на `main`:

1. **backend** — PostgreSQL 16, создание `sha_test` с ICU `ru-RU`,
   `uv sync --frozen`, `alembic upgrade head` на `sha_dev` и `sha_test`,
   `alembic check`, `ruff check`, `ruff format --check`, `mypy app`, `pytest`,
   `python -m app.cli seed --dry-run`;
2. **frontend** — `npm ci`, `npm run typecheck`, `npm test`, `npm run build`;
3. **e2e** — Playwright + Chromium против интегрированного стенда
   (`uvicorn` + PostgreSQL `sha_e2e` с ICU `ru-RU`, `alembic upgrade head` и
   синтетические данные `frontend/e2e/fixtures.py`, без бота и внешних ключей);
4. **docker** — сборка образа, проверка импорта приложения не от root,
   `docker compose config` для боевого и демо compose.

`.github/workflows/deploy.yml` запускается только из `main`
(`workflow_dispatch` тоже только на `main`) и только после зелёных проверок:

1. **checks** — вызов `ci.yml`;
2. **build** — сборка и пуш `ghcr.io/lerowegr/shkola-aktiva-2026-python:<sha>`
   и `:latest` с кешем GitHub Actions;
3. **deploy** — ssh на сервер ключом из секретов
   `DEPLOY_SSH_KEY` / `DEPLOY_HOST` / `DEPLOY_KNOWN_HOSTS`. Если секретов нет,
   шаг пишет notice и завершается успешно (образы всё равно собраны). На
   сервер отправляются `compose.yml`, `deploy/*.sh`, `deploy/compose.demo.yml`
   и `docker/backup.sh`; вход — `deploy/bootstrap.sh`, привязанный к ключу
   одной командой. Он кладёт только перечисленные файлы и вызывает
   `deploy/apply.sh <sha>`.

Что делает `deploy/apply.sh`:

- скачивает образ версии в отдельный `DOCKER_CONFIG=/root/sha-site/.docker`
  временным токеном реестра и выходит из GHCR;
- поднимает `db`, гоняет `migrate` (Alembic + сид);
- поднимает `app`, `worker`, `bot`, `backup` с `--no-deps`;
- до 90 секунд ждёт `healthy` контейнера `sha-site-app-1` (healthcheck —
  `GET http://127.0.0.1:8000/api/session`);
- при падении миграций/контейнеров/healthcheck возвращает предыдущий
  `IMAGE_TAG` из `.deployed` (`up -d --no-deps app worker bot backup`) и
  выходит с ошибкой — workflow становится красным;
- записывает `.deployed.prev` и `.deployed`, при `TUNNEL=quick` проверяет или
  поднимает туннель, обновляет демо (`deploy/demo.sh up`, сбой демо боевой
  выкат не валит) и удаляет старые образы, оставляя текущий, прошлый и
  `latest`.

Заметки (`*.md`, `docs/**`) деплой не запускают. Вручную — «Run workflow» на
вкладке Actions (ветка `main`).

## Первая настройка сервера (один раз)

1. Создать каталоги и положить вход деплоя:

   ```sh
   mkdir -p /root/sha-site/bin /root/sha-site/legacy-public
   install -m 755 deploy/bootstrap.sh /root/sha-site/bin/deploy
   ```

2. Создать `/root/sha-site/.env.production` по образцу
   `.env.production.example`, сгенерировать секреты на сервере:

   ```sh
   install -m 600 .env.production.example /root/sha-site/.env.production
   openssl rand -hex 24   # POSTGRES_PASSWORD (и тот же в DATABASE_URL)
   ```

   VAPID-ключи перенести из старого `.env.production` без перегенерации.
   Заполнить `APP_URL`, `OWNER_EMAIL`, `TELEGRAM_*`, `SMTP_URL`, `MAIL_FROM`,
   `VAPID_*`. При отсутствии домена — `TUNNEL=quick` и `APP_URL` подставит
   `deploy/quick-tunnel.sh`.

3. Перенести старые ассеты Nuxt на переходный период (не менее 30 дней):

   ```sh
   cp -a <старый релиз>/.output/public/_nuxt /root/sha-site/legacy-public/
   cp -a <старый релиз>/.output/public/_fonts /root/sha-site/legacy-public/
   chmod -R a+rX /root/sha-site/legacy-public
   ```

4. Сгенерировать ключ деплоя и прописать его в `authorized_keys` только на
   одну команду:

   ```sh
   ssh-keygen -t ed25519 -N '' -C 'sha-site deploy' -f /tmp/sha-deploy
   # публичную часть — в /root/.ssh/authorized_keys одной строкой:
   # command="/root/sha-site/bin/deploy",restrict ssh-ed25519 AAAA… sha-site deploy
   ```

   В GitHub Secrets репозитория положить: `DEPLOY_SSH_KEY` — приватный ключ,
   `DEPLOY_HOST` — IP сервера, `DEPLOY_KNOWN_HOSTS` — вывод
   `ssh-keyscan -t ed25519 <IP>`.

5. Запустить workflow «Деплой» (или сделать push в `main`). Первый выкат
   поднимет базу с ICU `ru-RU`, накатит Alembic и сид.

### Боевой перенос данных (по отдельной команде владельца)

Пока идёт перенос, в старую систему не пишут; останавливаются старый сайт,
бот и worker. Порядок:

1. Снять финальный снимок старой базы и тома `uploads` (профили libpq только
   на чтение, закрытый каталог с `umask 077`).
2. Создать пустую базу `sha` (ICU `ru-RU`), восстановить снимок:
   `pg_restore --single-transaction --exit-on-error`; файлы положить в том
   `sha-site_uploads` (или восстановить из архива скриптом backup).
3. Сверить схему и данные, затем на восстановленной базе выполнить
   `alembic stamp 0001_baseline` (схема уже создана Prisma-миграциями):

   ```sh
   ./deploy/dc.sh up -d db
   ./deploy/dc.sh run --rm -T migrate alembic stamp 0001_baseline
   ./deploy/dc.sh run --rm -T migrate alembic current
   ```

4. Запустить `deploy/apply.sh <sha>` (миграции `upgrade head` безопасны,
   сид идемпотентен) либо первый деплой из GitHub Actions. Проверить
   `/api/session`, вход, старые сессии, PWA и push на старой подписке.
5. Переключить edge-nginx на `sha-site-app:8000` (блоки
   `schoolofactivity.ru` в `/root/infra/nginx.conf`, сертификат
   `/root/infra/certs/schoolofactivity/`), проверить `/_nuxt/*`, `sw.js` и
   отсутствие ошибок в логах.

`_prisma_migrations` сохраняется. Откат до записи: вернуть старый релиз на
том же снимке. Откат после начала записи: остановить новый стек, снять
актуальный снимок, запустить старую версию на **актуальной** паре база+файлы
без повторного применения Prisma-миграций и сида. Подробности регламента —
в тикете 30.

## Ручные команды на сервере

Из `/root/sha-site`, через обёртку (подставляет `.env.production` и версию
из `.deployed`):

```bash
./deploy/dc.sh ps
./deploy/dc.sh logs -f app
./deploy/dc.sh logs --tail 100 migrate
./deploy/dc.sh exec db psql -U sha sha
./deploy/dc.sh run --rm -T migrate python -m app.cli seed --dry-run
./deploy/dc.sh run --rm -T migrate python -m app.cli user-password someone@example.com
./deploy/quick-tunnel.sh --check      # ссылка жива? мёртвую заменит новой
./deploy/quick-tunnel.sh              # новая ссылка принудительно
./deploy/apply.sh "$(sed -n 's/^IMAGE_TAG=//p' .deployed.prev)"   # откат
./deploy/demo.sh up                   # обновить демо вручную
./deploy/demo.sh reset                # пересоздать демо-отбор
```

Новый пароль человеку печатается один раз; старые сессии закрываются, в
аудит пишется `user.password_reset`.

## Healthcheck и диагностика

- Web: `GET /api/session` возвращает `200` JSON `{"user": …}`; этот же путь
  использует `HEALTHCHECK` образа и compose (`interval 30s`, `timeout 5s`,
  `start_period 20s`, `retries 3`). Контейнер `sha-site-app-1` должен быть
  `healthy`: `docker inspect -f '{{.State.Health.Status}}' sha-site-app-1`.
- Быстрая проверка с хоста: `curl -fsS http://127.0.0.1:3110/api/session`.
- `migrate` должен завершиться с кодом 0; его лог — `./deploy/dc.sh logs migrate`.
- `worker`, `bot` и `backup` не имеют HTTP-healthcheck (в compose он
  отключён); их состояние — `restart: unless-stopped`, `docker ps` и логи
  `./deploy/dc.sh logs worker|bot|backup`.
- У `worker` и `bot` должен быть ровно один экземпляр на окружение: не
  масштабируйте сервисы (`--scale`), иначе возможны двойные доставки.
- Если приложение не стартует из-за отсутствия `.frontend-dist`, образ
  собран неправильно — проверьте шаг frontend в Dockerfile/CI.

## Бэкапы и восстановление

Ночные копии пишет сервис `backup` в том `sha-site_backups`:

- база — `pg_dump --format=custom` → `/backups/sha-db-YYYY-MM-DD_HH-MM.dump`,
  сразу проверяется `pg_restore --list` и наличием таблиц;
- файлы — `/backups/sha-uploads-YYYY-MM-DD_HH-MM.tar.gz`, проверяется
  целостность архива;
- первая копия снимается сразу при старте, дальше ежедневно в 06:30 МСК;
  файлы старше `BACKUP_KEEP_DAYS` (14) удаляются; каталог `700`, файлы `600`.

Снять копию вне расписания и посмотреть список:

```bash
./deploy/dc.sh run --rm backup snapshot
./deploy/dc.sh exec backup ls -la /backups
```

Восстановление (разрушительно: пересоздаёт схему `public` и содержимое
`/uploads`; требует простоев):

```bash
# 1. Остановить приложение, worker и бота (база и backup не трогаем).
./deploy/dc.sh stop app worker bot
# 2. Убедиться, что файл копии есть в томе backups, и восстановить.
./deploy/dc.sh --profile restore run --rm -e RESTORE_CONFIRM=1 restore \
  restore /backups/sha-db-2026-12-22_03-30.dump \
  --uploads /backups/sha-uploads-2026-12-22_03-30.tar.gz
# 3. Запустить приложение; healthcheck подтвердит готовность.
./deploy/dc.sh up -d --no-deps app worker bot backup
```

`pg_restore` выполняется с `--single-transaction --exit-on-error`: при первой
ошибке база не остаётся частично восстановленной (схема уже пересоздана,
повторяйте восстановление в ту же пустую базу). Восстановление на репетиции
обязательно проверяется на PostgreSQL 16 с ICU `ru-RU`.

## Память и limits

Сервер общий, свободно около 1,5 ГБ. Сборка образов выполняется только в CI.
Лимиты (жёсткий `mem_limit`, не резервирование):

| Сервис | Лимит | Примечание |
|---|---|---|
| `db` | 384m | PostgreSQL 16, небольшая база |
| `migrate` | 256m | одноразово |
| `app` (web) | 512m | один uvicorn worker |
| `worker` | 192m | один процесс |
| `bot` | 192m | один long polling |
| `backup` | 128m | pg_dump + tar |
| `tunnel` | 64m | только профиль `quick` |
| демо `app` | 512m | отдельный проект `sha-demo` |
| демо `db` | 384m | отдельная база |

Сумма лимитов больше свободной памяти, но это потолки на случай утечки;
рабочий набор процессов существенно меньше. Не увеличивайте лимиты без
замера на сервере и не собирайте образы на сервере.

## Демо-контур

`demo.schoolofactivity.ru` — отдельный compose-проект `sha-demo` с той же
версией образа (тег берётся из `/root/sha-site/.deployed`):

- `/root/sha-demo/.env.demo` (chmod 600) по образцу `deploy/env.demo.example`:
  своя база, свой пароль, `DEMO_MODE=true`, `NOTIFICATION_WORKER=off`; Telegram,
  SMTP и VAPID пустые;
- сервисы только `db`, `migrate`, `app` — без бота, worker, backup и пушей;
  уведомления остаются в колокольчике;
- `./deploy/demo.sh up` поднимает/обновляет демо (миграции + сид; при первом
  запуске — демо-отбор), `./deploy/demo.sh reset` пересоздаёт демо-данные;
- обновляется каждым боевым выкатом; сбой демо боевой выкат не валит;
- nginx-блок `demo.schoolofactivity.ru` в конце `/root/infra/nginx.conf`,
  сертификат `/root/infra/certs/sha-demo/`.

## Ограничения и разумные пределы

- На сервере нет сборки: только `docker pull` готового образа из GHCR.
- Наружу открыт только edge-nginx; порт приложения — `127.0.0.1:3110`.
  Проброс на ноутбук: `ssh -L 3110:127.0.0.1:3110 root@сервер`.
- TLS, HSTS и редирект http→https — на edge-nginx; при переключении
  проверяются заголовки и сертификаты.
- Один worker и один бот на окружение; очередь и статусы доставок хранятся в
  PostgreSQL (без Redis/Celery, ADR 0005).
- Старые `/_nuxt/*` и `/_fonts/*` живут в `/root/sha-site/legacy-public` не
  менее 30 дней после переключения или до отдельного решения владельца.
- Секреты, бэкапы, персональные данные и правила публикации — в
  `SECURITY.md` и `docs/adr/0006-public-repo-and-data.md`.
