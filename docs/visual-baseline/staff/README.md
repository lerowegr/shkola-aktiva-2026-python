# Визуальный эталон кабинета организатора (тикет 29)

Скриншоты сняты на интегрированном приложении (FastAPI + PostgreSQL 16 +
`.frontend-dist`) с синтетическими данными из `frontend/e2e/fixtures.py`
(владелец `owner@demo.local`, только `@demo.local`), `prefers-reduced-motion:
reduce`, без service worker.

## Файлы

| Файл | Экран | Размер |
|---|---|---|
| `dashboard-1440.png` | `/staff/dashboards` (все секции) | 1440×900 |
| `dashboard-375.png` | `/staff/dashboards` (без горизонтальной прокрутки) | 375×812 |
| `applications-1440.png` | `/staff` — «Мои анкеты» | 1440×900 |
| `application-card-1440.png` | `/staff/applications/{id}` — карточка и оценка | 1440×900 |
| `assessment-1440.png` | `/staff/assessment` — сессии ЦО | 1440×900 |
| `assessment-375.png` | `/staff/assessment` | 375×812 |
| `assessment-group-1440.png` | `/staff/assessment/{id}` — подгруппа | 1440×900 |
| `interviews-1440.png` | `/staff/interviews` | 1440×900 |
| `decisions-1440.png` | `/staff/decisions` | 1440×900 |
| `admin-forms-1440.png` | `/staff/admin/forms` | 1440×900 |
| `admin-site-1440.png` | `/staff/admin/site` | 1440×900 |
| `admin-people-1440.png` | `/staff/admin/people` | 1440×900 |
| `admin-audit-1440.png` | `/staff/admin/audit` | 1440×900 |
| `tg-375.png` | `/tg` — состояние «вне Telegram» | 375×812 |
| `tg-message-375.png` | `/tg` — ошибка входа по неверному `initData` | 375×812 |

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

Проверки 375 px, клавиатурной доступности графиков, прав и noindex —
в `frontend/e2e/staff/*.spec.ts`; 0 critical/serious по axe, PWA и
reduced-motion — в `frontend/e2e/quality/*.spec.ts`. Общие команды, результаты
Lighthouse и внешние gates (реальный Telegram/старая PWA/пуши) — в
`docs/visual-baseline/README.md`.
