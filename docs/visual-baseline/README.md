# Визуальный эталон и E2E-проверки (тикеты 27–29)

Здесь лежат эталонные скриншоты кабинета кандидата (`cabinet/`) и кабинета
организатора (`staff/`), снятые на интегрированном приложении (FastAPI +
PostgreSQL 16 + собранный `.frontend-dist`). Все данные синтетические:
`@demo.local`, выдуманные имена и ответы, никаких реальных ПДн.

## Подготовка стенда

Скрипт `frontend/e2e/fixtures.py` идемпотентно выполняет seed, пересоздаёт
демо-отбор (`app.cli demo-reset`), создаёт служебные E2E-аккаунты с известными
паролями и живое приглашение с токеном `e2e-invite-token`.

```sh
cd "/Users/egor/ША сайт + отбор питон/.worktrees/g-e2e"
export DATABASE_URL="postgresql+psycopg://egor@localhost:5432/sha_run1_g"
export OWNER_EMAIL="owner@e2e.test"
export DEMO_MODE=true NOTIFICATION_WORKER=off
export APP_URL="http://127.0.0.1:8017"
export TELEGRAM_BOT_USERNAME="school_bot"

.venv/bin/python frontend/e2e/fixtures.py
cd frontend && npm run build && cd ..

.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8017
```

Служебные аккаунты (только для стенда):
`owner@demo.local` / `master@demo.local` / `decider@demo.local` /
`assigner@demo.local` / `interviewer@demo.local` — пароль `Demo-password-123`;
кандидаты `anya@demo.local`, `masha@demo.local`, `dasha@demo.local`,
`zhenya@demo.local`, `kira@demo.local` и др. — пароль `Candidate-password-123`.

## E2E (Playwright)

```sh
cd frontend
E2E_BASE_URL=http://127.0.0.1:8017 npx playwright test
```

Проекты `frontend/playwright.config.ts`:
- `public-desktop` — лендинг `/`, `/test`, Telegram Mini App `/tg`;
- `cabinet-desktop` и `cabinet-mobile` (375×812) — вход/демо, приглашения, PWA,
  сообщения/уведомления, анкета, ЦО, собеседование, участие, игры, профиль;
- `staff-desktop` — кабинет организатора, админка, ЦО, собеседования,
  решения, дашборды, права, 375 px;
- `quality` — axe (0 critical/serious), `prefers-reduced-motion`, PWA
  (precache, офлайн, обновление SW, старые cookie/сессии).

## PWA-совместимость со старой установкой

```sh
DATABASE_URL=... .venv/bin/python frontend/e2e/check_pwa_legacy.py
```

Скрипт сам генерирует временные VAPID-ключи и временный `LEGACY_PUBLIC_DIR`,
поднимает отдельный экземпляр приложения и проверяет: тот же публичный VAPID
ключ на страницах, выдачу `/_nuxt/*` и `/_fonts/*` (immutable) с защитой от
path traversal, совместимость cookie `sha_session`/`__Secure-sha_session`,
сохранение старой записи `push_subscriptions` после подписки нового
устройства и прежний payload/TTL/VAPID при отправке пуша. Ключи и legacy-файлы
создаются во временном каталоге и удаляются, в репозиторий не попадают.

## Lighthouse (мобильный профиль, локальный стенд)

```sh
CHROME_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
npx lighthouse http://127.0.0.1:8017/ \
  --only-categories=performance,accessibility,best-practices,seo \
  --output=json --output-path=/tmp/lighthouse-home.json \
  --chrome-flags="--headless=new --no-sandbox --disable-gpu"
# /test — с cookie сессии синтетического кандидата в --extra-headers
```

Результаты прогона 2026-12-22 на `sha_run1_g`:

| Страница | Performance | Accessibility | Best practices | SEO |
|---|---:|---:|---:|---:|
| `/` | 86 | 100 | 100 | 100 |
| `/test` (кандидат) | 87 | 100 | 100 | 100 |

## Итоги проверок (2026-12-22, стенд `sha_run1_g`)

- Playwright: **111 passed** (0 failed, 0 skipped) по всем проектам.
- Backend: `ruff check .`, `ruff format --check .`, `mypy app` — чисто;
  полный `pytest` на отдельной тестовой БД — 466 passed, 2 skipped
  (после исправлений независимого аудита; см. `docs/migration/run1-qa-report.md`, раздел 2а).
- Frontend: `npm run typecheck`, `npm test`, `npm run build` — успешно.
- axe: 0 critical/serious на публичных страницах, в кабинете кандидата,
  кабинете организатора и админке.
- Lighthouse: `/` — 86/100/100/100, `/test` — 87/100/100/100
  (performance/accessibility/best-practices/seo).

## Внешние gates (нужны реальные ключи/устройства)

В репозитории и локальном стенде нет `TELEGRAM_BOT_TOKEN`, боевых VAPID-ключей
и реального Telegram. Перед приёмкой (тикет 30) вручную проверяются:

1. **Telegram Mini App**: открыть `/tg` из бота (`?screen=test`, `?screen=site`,
   `?to=/cabinet/application`) на iOS, Android и Telegram Desktop; убедиться в
   вызове `ready()/expand()`, сохранении `initData` и входе по подписи; неверная
   подпись показывает экран ошибки.
2. **Старая установленная PWA**: на устройстве со старой установкой открыть
   сайт после релиза — обновляется тот же `/sw.js`/manifest, вторая иконка не
   появляется; старые `/_nuxt/*` из `LEGACY_PUBLIC_DIR` отвечают 200; офлайн
   показывает `/offline.html`; в Cache Storage нет HTML/API/приватных ответов.
3. **Старая push-подписка**: с боевыми `VAPID_PUBLIC_KEY`/`VAPID_PRIVATE_KEY`
   отправить тестовый пуш на существующую запись `push_subscriptions` — приходит
   с прежним payload `{title, body, url}`, клик открывает нужный экран.
4. **Реальные устройства**: 375 px на телефоне, установка PWA с нуля,
   уведомления и офлайн-режим.
