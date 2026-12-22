# Итоговая приёмка и репетиция (run1/qa) — 2026-12-22

- Ветка/база: `run1/qa` от `main` `105cebe`.
- Коммит исправлений: `be1b182` («Приёмка 30: исправления сверки с Nuxt, Alembic и E2E в CI»);
  этот отчёт добавляется следующим коммитом (код приложения и workflow в нём не меняются).
- Окружение: macOS, Python 3.13.2, PostgreSQL 16.14 (Homebrew), Node 24.19, npm 11.17,
  Playwright 1.66.1, uv 0.14.0 (во временном venv), Docker CLI 29.9.1 / Colima 29.5.2.
- Реальные боевые доступы, дампы, uploads, VAPID и `TELEGRAM_BOT_TOKEN` отсутствуют.
  Все проверки выполнены на синтетических данных; временные БД/артефакты создавались
  вне репозитория и очищены после приёмки.

## 1. Выполненные проверки

| Проверка | Команда (сокращённо) | Результат |
|---|---|---|
| Backend на чистой БД `sha_qa_final` (ICU `ru-RU`, template0) | `alembic upgrade head && alembic current && alembic check` | `0001_baseline (head)`, `No new upgrade operations detected.` |
| Линтер/формат/типы | `ruff check .`, `ruff format --check .`, `mypy app` | чисто; 346 файлов отформатировано; mypy 266 файлов без ошибок |
| Полный pytest | `pytest -q -rs` на чистой `sha_qa_final` | **447 passed, 2 skipped**; skip: (1) A/B seed без `SEED_AB_SOURCE_URL`/`SEED_AB_TARGET_URL`, (2) реальный Telegram без `TELEGRAM_BOT_TOKEN`/`BOT_SMOKE=1` |
| Frontend lock/сборка | `npm ci`; `npm run typecheck`; `npm test`; `npm run build` | `npm ci` 437 пакетов; typecheck чисто; vitest 40 файлов / 270 тестов + node `--test` 24 теста — все passed; build успешен (`.frontend-dist`, precache 218 файлов) |
| Интегрированный E2E-стенд | `sha_qa_final_e2e` (ICU `ru-RU`), `alembic upgrade head`, `frontend/e2e/fixtures.py`, `uvicorn` :8017, `npx playwright test` | **111 passed, 0 failed, 0 skipped** по 5 проектам (`public-desktop`, `cabinet-desktop`, `cabinet-mobile`, `staff-desktop`, `quality`), ~3.6–4.9 мин |
| PWA/legacy | `frontend/e2e/check_pwa_legacy.py` на финальной БД стенда | `OK`: тот же VAPID, `/_nuxt/*`/`/_fonts/*` и защита traversal, старые cookie, сохранение старой push-подписки и payload/TTL/VAPID |
| Репетиция дампа/восстановления | `pg_dump --format=custom --no-owner --no-privileges`; `pg_restore --single-transaction --exit-on-error` в новую пустую БД ICU `ru-RU` | dump 173 426 Б, SHA-256 `179f8831…16ddd`, 344 TOC-записи; dump 0.49 с, restore 0.19 с, повторный restore 0.23 с |
| Сверка снимка | `scripts/verify_snapshot.py source target --format json` | **exit 0**, расхождений нет; 53 таблицы; последовательности (`users_seq_seq` и др.) совпали; BYTEA `participation.consentScan` (1 не-NULL, 65 536 Б) совпал по длине и SHA-256; агрегаты совпали |
| Ошибка при восстановлении | восстановление обрезанного dump с `--single-transaction --exit-on-error` | exit 1, схема осталась пустой (0 таблиц) |
| Восстановленная «старая» база без `alembic_version` | restore с отфильтрованным TOC без `alembic_version`, затем `alembic stamp 0001_baseline`, `upgrade head`, `current`; `alembic check`/`check-schema` | restore 0.21 с; stamp 0.74 с; upgrade 0.72 с; `0001_baseline (head)`; `_prisma_migrations` сохранена; после исправления `alembic check`/`check-schema` — `No new upgrade operations detected.` |
| Репетиция файлов | синтетические `uploads` + `legacy-public` (upload, unreferenced, avatar, 4 варианта site image); `scripts/verify_uploads.py source target --source-db … --target-db …` | **exit 0**; 7 файлов / 5 373 Б, манифест совпал; 1 файл без ссылки из БД перечислен; 20 внешних ссылок только хешами; в отчёте нет email/URL/ПДн; подмена с отсутствующим аватаром даёт exit 1 |
| A/B сида со старым Prisma | временная копия старого проекта (read-only источник), `prisma migrate deploy` (38 миграций) + `tsx prisma/seed.ts` → `sha_qa_old`; Alembic + `app.cli seed` → `sha_qa_new`; `pytest app/tests/seed/test_equivalence.py` с `SEED_AB_SOURCE_URL`/`SEED_AB_TARGET_URL` | **2 passed** (включая A/B с реальными URL); `scripts/compare_schema.sh` — «Схемы совпадают»; старый проект запускается только из временной копии вне репозитория |
| Контрактное сравнение (тикет 26) | старая Nuxt (свежая сборка из temp-копии, :3100) и новый FastAPI (:8100) на одной БД `sha_qa_contract` с синтетикой (демо-отбор + анкеты/оценки/ЦО/собесы/решения/выборка участия + тест/игры/сообщения/очередь); `scripts/contract_compare.py` | **84 проверки, 0 расхождений, exit 0**: JSON дашбордов 10/10, CSV 73/73 (14 отчётов × фильтры + selection.csv + quiz CSV), XLSX 1/1 (13 листов, значения/стили/ширины/автофильтр) |
| Нагрузка | временная БД `sha_qa_load`: seed + `tools.loadtest.loadtest seed` (60 кандидатов, 3 организатора, 60 файлов, слоты, уведомления), `uvicorn` :8200, `loadtest run --scenario all --rate 10 --duration 15 --concurrency 20 --seed 42 --require-login-ok --max-error-rate 0.02 --max-p95-ms 3000` | **exit 0**, 235 запросов, 0 ошибок (error rate 0), p50 10.66 мс, p95 72.47 мс, p99 149.51 мс, max 222.67 мс, 15.66 rps; по сценариям: login 30/0 err, application 30/0, booking 55/0, files 30/0, notifications 90/0; `queue` — 60 доставок за 0.024 с (2 522 rows/s); в отчёте нет токенов/email |
| Очистка нагрузки | `loadtest clean` + проверка БД/каталога | удалены 63 `@loadtest.local` пользователя, 60 слотов, 60 файлов; 0 синтетических пользователей/файлов/доставок осталось; временная БД удалена |
| Docker/CI | `docker compose config` прод и демо (с временным env-файлом, удалён); YAML-парсинг workflow/compose; `bash -n`/`sh -n`; `uv lock --check`; `uv sync --frozen` (temp venv); import приложения не от root | prod/demo compose config OK; YAML OK; скрипты синтаксически валидны; `uv lock --check rc=0`; `uv sync --frozen` rc=0; `uv run` зависимости импортируются; `app.main` импортируется с недоступной БД на non-root uid, как в CI docker-job |
| Предпросмотр-стенд CI | `frontend/e2e/preview_server.py` smoke | `/login` 200; выявлено, что `/`, `/test`, staff/Mini App он не обслуживает — CI e2e переведён на интегрированный стенд с PostgreSQL (см. дефекты) |
| Git/секреты/ПДн | `git ls-files`, `git log --all --name-only`, grep секретов | в дереве нет `.env` (кроме `.env.example`/`.env.production.example`), дампов, uploads, реальных xlsx/pdf; в истории — только примеры env; секретных токенов/ключей не найдено; тестовые/фикстурные адреса — только синтетические домены (`@demo.local`, `@loadtest.local`, `@e2e.test`, `@example.test`, `@example.com`, `@example.ru`, `@mail.ru` в unit-тестах; реальных пользователей нет) |
| Заголовки/права/куки | существующие pytest + curl на стенде | `X-Robots-Tag: noindex` на приватных, `Cache-Control`/`no-store` и `X-Content-Type-Options: nosniff` на файлах/сканах/выгрузках проверяются тестами; cookie `sha_session` `HttpOnly; Path=/; SameSite=lax` на HTTP (на HTTPS — `__Secure-sha_session` + Secure); аноним/кандидат на `/api/staff/dashboards` и выгрузках получают 403; чужие Origin и заблокированные пользователи отклоняются (тесты `test_origin.py`, `test_action_contract.py`, `test_exports_api.py`, `test_permissions.py`) |

## 2. Найденные и исправленные дефекты (коммит `be1b182`)

1. **`alembic check`/`check-schema` на восстановленной боевой базе** падали с предложением удалить `_prisma_migrations` (таблица должна сохраняться). В `alembic/env.py` добавлен `include_object`, исключающий `_prisma_migrations` из autogenerate; проверено на восстановленной БД без `alembic_version`.
2. **Контракт CSV `flow`**: старый Nuxt передаёт `now` третьим аргументом `milestonesByDay` (это `from`), поэтому в дневные строки попадает только текущий московский день, а итоги — по всему сезону. Новый код использовал 30-дневный период и расходился. Приведено к исходнику, тест обновлён и закрепляет поведение.
3. **Контракт CSV `faculty`**: старый Nuxt передаёт в `facultyOutcomes` весь объект фильтров, и `finalRows` реально фильтрует по факультету. Новый `faculty_outcomes` игнорировал факультет. Добавлен фильтр `faculty` в сервис и CSV-билдер; JSON дашборда по-прежнему получает только курс (как в исходнике); тесты дополнены.
4. **Порядок строк листов XLSX «Оценки» и «Маркеры»**: расходился со старой Prisma-выборкой. Добавлена детерминированная сортировка отзывов/оценок/маркеров по id (порядок вставки), как в старой выдаче.
5. **`scripts/contract_compare.py`**: сравнение ширин колонок XLSX не учитывало групповые `<col min..max>` ExcelJS (openpyxl хранит их под первой колонкой диапазона), из-за чего возникали ложные 41 расхождение по ширинам. `_width_of` исправлен, добавлен тест.
6. **CI e2e-job**: использовал `preview_server.py`, который обслуживает только страницы кабинета кандидата; публичные страницы `/` и `/test`, staff и Mini App отдавали 404, и `npx playwright test` по всем проектам не мог быть зелёным. Job переведён на интегрированный стенд (PostgreSQL 16 `sha_e2e` ICU `ru-RU`, Alembic, `fixtures.py`, `uvicorn`, Chromium); обновлены `docs/deploy.md` и README.

## 2а. Повторная приёмка после независимого аудита

Независимый финальный аудитор подтвердил закрытие заявленных дыр первой волны, но
нашёл два функциональных блокера и несколько минорных расхождений. Они исправлены
отдельными ветками и повторно проверены на итоговом дереве:

- **Тикет 18, XLSX-выгрузка собеседований** (`507703e`): книга снова строится по
  дням (листы вида `пн 02.11`), строкам-мастерам и слотам, с объединением ячеек,
  оформлением, заморозкой, ширинами и автофильтром старого `export-workbook.ts`;
  добавлены тесты формата, пустого дня и HTTP-аудита `interview.export` с
  `ip`/`userAgent`.
- **Тикет 14/13, группы и оценки ЦО** (`17e3b29`): восстановлена синхронизация
  заготовок `Review` этапа `ASSESSMENT` для пар эксперт × кандидат (создание,
  удаление только пустых, сохранение начатых), проверки `save_group`/`set_experts`/
  `place_member`, автоотметка явки, чистка при удалении группы, права заметок без
  обхода владельца, вместимость первого резервного сбора и текст/сезон
  `set_attended`. Добавлены 12 интеграционных тестов.
- Потребление Telegram-кода входа проверено: атомарное условное обновление уже
  выполняет сайтовый `telegram_login`, поведение эквивалентно старому; добавлен
  тест на повторный обмен и единственную сессию.

Итоговые проверки после этих исправлений (чистое дерево, локальный стенд):

| Проверка | Результат |
|---|---|
| `ruff check .`, `ruff format --check .`, `mypy app` | чисто; 349 файлов отформатировано; mypy 268 файлов без ошибок |
| `alembic upgrade head`, `alembic check` на чистой БД ICU `ru-RU` | `0001_baseline (head)`, `No new upgrade operations detected.` |
| Полный `pytest` на чистой БД | **466 passed, 2 skipped** (те же два внешних skip: реальный A/B без URL и реальный Telegram без токена) |
| Frontend `npm ci`; `typecheck`; `test`; `build` | typecheck чисто; 270 vitest + 24 node passed; build успешен (218 файлов precache) |
| Playwright, интегрированный стенд с env `DEMO_MODE=true`, `TELEGRAM_BOT_USERNAME`, `NOTIFICATION_WORKER=off` | **111 passed, 0 failed, 0 skipped** |
| `frontend/e2e/check_pwa_legacy.py` | `OK` (VAPID, legacy `/_nuxt`/`/_fonts`, cookie, старая push-подписка) |
| Docker/compose/CI/секреты | без изменений: `compose config`, YAML, shell, `uv lock --check`, `uv sync --frozen` — OK; секретов/дампов/uploads в git нет |

## 3. Внешние gates — не проверено локально (нужны боевые доступы/решение владельца)

- **Боевые БД/uploads**: нет доступа к `sha-site`/`sha-demo`, реальным дампам и томом `sha-site_uploads`; не выполнены финальный снимок, сверка боевых данных/файлов, сохранение внешних ссылок участников в закрытый архив, переключение и откат на боевом/демо. Профили libpq `sha_snapshot_source`/`sha_rehearsal_target` и закрытые каталоги на сервере не создавались.
- **VAPID/старые push-подписки**: реальных ключей нет; проверен только локальный синтетический сценарий `check_pwa_legacy.py`. Нужна отправка тестового пуша на существующую подписку с боевыми ключами.
- **Telegram/устройства**: нет `TELEGRAM_BOT_TOKEN` и реального Telegram; не проверены бот (`/start`, `/password`, `!собес`, callback `iv:*`, `ivc:*`, `arrive:*`, группы), Mini App на iOS/Android/Desktop и реальная установленная PWA на устройствах 375 px. Соответствующий pytest-skip зафиксирован.
- **Сервер/deploy/прокси**: нет SSH-доступа к серверу и секретов GitHub; не проверены `deploy/apply.sh`, `bootstrap.sh`, `quick-tunnel.sh`, `demo.sh` на сервере, healthcheck контейнеров, edge-nginx (TLS/HSTS/редиректы/заголовки), DNS/сертификаты, GHCR и публикация репозитория `lerowegr/shkola-aktiva-2026-python`/secret scanning. В приложении HSTS/CSP не задаются — по `docs/deploy.md`/`SECURITY.md` они относятся к edge-nginx.
- **Docker daemon (локально)**: `docker compose config` работает, но `docker build`/`docker pull` падают на извлечении слоёв: `failed to extract layer (application/vnd.oci.image.layer.v1.tar+gzip ...): failed to get stream processor for ...: fork/exec /usr/bin/unpigz: input/output error` (BuildKit и legacy builder; `docker run hello-world` тоже). Это неисправность локального Colima/Docker, а не Dockerfile; сборка образа и `docker run` проверки из CI-job `docker` локально не подтверждены. YAML/команды/пути workflow проверены статически, интеграционный стенд и импорт приложения — локально.
- **Мониторинг/окно/откат**: окно переключения с организаторами, пороги наблюдения, срок наблюдения, репетиция отката на боевой паре и само переключение не выполнялись — только репетиция backup/restore и сверки.
- **Лицензии шрифтов**: в репозитории нет `LICENSE`; по `docs/tickets/27`/`docs/brand.md` для Konkovo, Bickham Script One (неофициальная кириллизация) и Retrogression нужны решение владельца/юридическая проверка до публикации. Файлы шрифтов не удалялись.
- **Прочее**: `npm audit` после `npm ci` сообщает 4 уязвимости (3 moderate, 1 high) в зависимостях фронтенда; обновление lock-файла не выполнялось, требует отдельного решения. Реальные внешние ссылки участников не проверялись (`--check-external`/`--archive-external` не запускались на боевых данных).

## 4. Что осталось сделать владельцу

1. Заполнить реестр боевых окружений/хранилищ и создать профили доступа; снять и сверить боевой снимок БД и тома файлов по `docs/migration/rehearsal.md`/`verification.md` (включая внешние ссылки и закрытый архив).
2. Проверить `check_pwa_legacy` с боевыми VAPID-ключами и реальной подпиской, Mini App/бота/устройства, старую установленную PWA; включить Telegram-секреты.
3. Проверить CI на GitHub (включая новый e2e-job и docker-job) и собрать образ в CI; локальный Docker daemon требует починки/перезапуска Colima.
4. Настроить сервер (`/root/sha-site`, `.env.production` chmod 600, edge-nginx/TLS/HSTS/redirects), выполнить пробный деплой/healthcheck, затем — боевое переключение и откат по отдельной команде владельца; демо переключить отдельно.
5. Решить вопросы из тикетов 26/27/30: лицензии шрифтов, дополнительные индексы дашбордов (по замеру на боевом объёме), публикация публичного репозитория только после проверки истории/secret scanning, срок и пороги наблюдения.
