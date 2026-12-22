# Визуальный эталон кабинета кандидата

Скриншоты сняты на интегрированном приложении (FastAPI + PostgreSQL 16 +
`.frontend-dist`) с синтетическими данными из `frontend/e2e/fixtures.py`:
десктоп 1280×900 и мобильный 375×812, `prefers-reduced-motion: reduce`
(анимации отключены для стабильного эталона), без service worker.

Прежняя матрица экранов и состояний сохранена в `inventory.json`; ниже —
фактически снятые файлы и сценарии.

## Сценарии и данные

| Кто | Аккаунт | Состояние |
|---|---|---|
| Гость | — | `/login`: демо-вход, форма пароля, Telegram-кнопка |
| Новый кандидат | `masha@demo.local` | `/cabinet/welcome`: знакомство |
| Кандидат (черновик) | `anya@demo.local` | `/cabinet`, `/cabinet/application` (DRAFT), `/test`, пустые ЦО/собеседование/участие, сообщения, профиль, уведомления, рейтинг, задание дня, мини-игры, «Пары», тест про ША |
| Кандидат с записью на ЦО | `dasha@demo.local` | `/cabinet/assessment` — место и время сбора |
| Кандидат с записью на собеседование | `zhenya@demo.local` | `/cabinet/interview` — запись и срок перезаписи |
| Кандидат PASSED | `kira@demo.local` | `/cabinet/interview` — поздравление, `/cabinet/participation` — анкета участника |

## Файлы

Десктоп (`*-desktop.png`, 1280×900) и мобильный (`*-375.png`, 375×812):
`login`, `welcome`, `cabinet`, `application`, `test`, `assessment`,
`interview`, `participation`, `messages`, `profile`, `settings`, `rating`,
`daily`, `games`, `game-memory`, `game-quiz`, `assessment-booked`,
`interview-booked`, `interview-passed`, `participation-form`.

## Как переснять

```sh
cd "/Users/egor/ША сайт + отбор питон/.worktrees/g-e2e"
export DATABASE_URL="postgresql+psycopg://egor@localhost:5432/sha_run1_g"
export OWNER_EMAIL="owner@e2e.test" DEMO_MODE=true NOTIFICATION_WORKER=off
export APP_URL="http://127.0.0.1:8017" TELEGRAM_BOT_USERNAME="school_bot"
.venv/bin/python frontend/e2e/fixtures.py
cd frontend && npm run build && cd ..
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8017 &
E2E_BASE_URL=http://127.0.0.1:8017 npm --prefix frontend run screenshots
```

Скрипт съёмки — `frontend/e2e/capture-baseline.mjs` (`npm run screenshots` в
`frontend/`). Он не заменяет ручную сверку с исходным Nuxt-кабинетом, но
фиксирует эталон текущего состояния. Проверки 375 px (без горизонтальной
прокрутки), 0 critical/serious по axe, reduced-motion и PWA — в
`frontend/e2e/**`; общие команды и внешние gates — в
`docs/visual-baseline/README.md`.
