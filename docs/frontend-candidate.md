# Клиент входа и кабинета кандидата (тикет 28)

Страницы входа, пароля, приглашения и все страницы кабинета кандидата перенесены
на Jinja2 + Vite + Vue 3-острова. Сервер рендерит HTML и начальные данные
(`<script type="application/json" data-island-props="…">`), Vue-остров монтируется
в `[data-island="…"]` и дальше работает через API тикетов 06–15, 21–25.

## Что сделано

- **Страницы (18 маршрутов):** `/login`, `/password`, `/invite/{token}`,
  `/cabinet`, `/cabinet/welcome`, `/cabinet/application`, `/cabinet/homework`
  (редирект на `/cabinet/application`), `/cabinet/assessment`,
  `/cabinet/interview`, `/cabinet/messages`, `/cabinet/participation`,
  `/cabinet/profile`, `/cabinet/settings`, `/cabinet/rating`, `/cabinet/daily`,
  `/cabinet/games`, `/cabinet/games/{game}` (слаги `memory`, `puzzle`, `catch`,
  `tetris`, `pixels`, `snake`, `quiz`, `merge`), `/cabinet/arrival/{id}`.
- **Шаблоны:** `app/templates/auth/*`, `app/templates/cabinet/*` (включая
  `cabinet/games/*`, общий `cabinet/_base.html.j2` и `cabinet/error.html.j2`).
  В каждом шаблоне есть серверный fallback (заголовок, текст, ссылки,
  `<noscript>`-подсказка) и JSON начальных данных.
- **Острова:** `frontend/islands/auth/*`, `frontend/islands/cabinet/*` (страницы
  и используемые компоненты: шапка, колокольчик, лента этапов, карточки анкеты/
  ЦО/собеседования, чат, демо-вход, приглашение участия, PWA-интерфейс),
  `frontend/islands/form/*` (Wizard, Question, RichHelp), `frontend/islands/game/*`
  (11 игровых компонентов + `ShaTest.vue`), `frontend/islands/ui/*` (Button,
  Input, Notice, Select, DateTime, AppMark).
- **Composables и утилиты:** `frontend/shared/` — `useAction`, `useAutosave`,
  `session` (`useSession`/`signOut`/`homeFor`), `usePush`, `useStopwatch`,
  `useTelegramLogin`, `moscow`, `calendar`, `avatar`, `rich-help`, `telegram`,
  `telegram-entry`, `auth` (порт `auth.global.ts`), `faculty-filter`, `api`,
  `runtime`, `mount`, `shell`.
- **Чистые модули:** `frontend/shared/lib/*` (правила анкеты, ЦО, знакомства,
  пароля, входа, игр, участия, mini app, отображения/факультетов) и
  `frontend/games/*` (логика игр вместе с исходными тестами).
- **PWA-интерфейс кандидата:** `PwaCandidate.vue` — установка
  (`beforeinstallprompt` + инструкция iOS «Поделиться → На экран „Домой“»),
  обновление service worker с подтверждением посреди формы (`SKIP_WAITING`,
  `controllerchange`, событие `sha:update-available`), офлайн-полоса,
  ежечасная проверка обновлений; общая регистрация `/sw.js` из тикета 27
  (`entries/pwa.ts`), повторной регистрации нет. Подписка на пуши —
  `usePush` в настройках (состояния `loading/off/on/denied/needs-install/unsupported`).
- **Telegram Mini App:** `frontend/shared/telegram-entry.ts` подключается на всех
  страницах (подпись `initData` в `sessionStorage`, `ready()`, `expand()`),
  ссылка «Открыть мини-приложение в Telegram» на `/login`, `miniapp-entry.ts`
  для `/tg?to=` (оболочка `/tg` реализована в тикете 29).
- **Доступность и 375 px:** подписи полей, `aria-invalid`, `aria-live`, роли
  `radiogroup/tablist/switch/dialog`, фокус-visible, клавиатура в Select/
  DateTime/играх/Wizard, `prefers-reduced-motion` для переходов и анимаций,
  `overflow-x: clip` и адаптивные сетки; на 375 px горизонтальной прокрутки нет.
- **Состояния:** загрузка, пусто, ошибка с повтором, отказ, успех, сохранение
  (автосохранение), истёкший этап/закрытая запись, отправленная анкета, отмена,
  нет прав/сессия истекла (редирект на `/login?from=…`), двойной submit
  блокируется (`useAction` возвращает тот же промис, кнопки `pending`).
- **Тесты:**
  - `frontend/tests/*` — 12 файлов, 75 тестов (правила входа/редиректов,
    `useAction` без дублей, очередь автосохранения, Москва, календарь,
    rich-help, игры, отсутствие серверных импортов в клиентских модулях);
  - `app/tests/test_candidate_pages.py` — 5 тестов (матрица редиректов, 200 под
    ролью, 303 для гостя/временного пароля/знакомства, контракт начальных
    данных, приглашение/ arrival);
  - `frontend/e2e/cabinet/*.spec.ts` — Playwright-сценарии (вход, знакомство,
    анкета, ЦО/собеседование, сообщения, игра, тест, участие, 375 px, PWA,
    Mini App, приглашение).

## Таблица экранов

| URL | Шаблон | Остров / вход Vite | Начальные данные (`initial`) |
|---|---|---|---|
| `/login` | `auth/login.html.j2` | `LoginPage` / `entries/login.ts` | `{from}` |
| `/password` | `auth/password.html.j2` | `PasswordPage` / `entries/password.ts` | `{user}` |
| `/invite/{token}` | `auth/invite.html.j2` | `InvitePage` / `entries/invite.ts` | `{token, invite}` |
| `/cabinet/welcome` | `cabinet/welcome.html.j2` | `WelcomePage` / `entries/welcome.ts` | `{onboarding, next}` |
| `/cabinet` | `cabinet/index.html.j2` | `CabinetIndexPage` / `entries/cabinet-index.ts` | `{user, season:{season}, application:{data}, assessment:{assessment}, interview:{interview}, daily, participation:{form}, demo}` |
| `/cabinet/application` | `cabinet/application.html.j2` | `CabinetApplicationPage` / `entries/application.ts` | `{user, application:{data}}` |
| `/cabinet/homework` | `cabinet/homework.html.j2` | редирект 303 на `/cabinet/application` | — |
| `/cabinet/assessment` | `cabinet/assessment.html.j2` | `CabinetAssessmentPage` / `entries/assessment.ts` | `{user, assessment:{assessment}}` |
| `/cabinet/interview` | `cabinet/interview.html.j2` | `CabinetInterviewPage` / `entries/interview.ts` | `{user, interview:{interview}}` |
| `/cabinet/messages` | `cabinet/messages.html.j2` | `CabinetMessagesPage` / `entries/messages.ts` | `{user, messages, telegram}` |
| `/cabinet/participation` | `cabinet/participation.html.j2` | `CabinetParticipationPage` / `entries/participation.ts` | `{user, form}` |
| `/cabinet/profile` | `cabinet/profile.html.j2` | `CabinetProfilePage` / `entries/profile.ts` | `{user, profile}` |
| `/cabinet/settings` | `cabinet/settings.html.j2` | `CabinetSettingsPage` / `entries/settings.ts` | `{user, rows, telegram, pushDevices}` |
| `/cabinet/rating` | `cabinet/rating.html.j2` | `CabinetRatingPage` / `entries/rating.ts` | `{user, overall}` (пока `null` — остров догружает `/api/cabinet/rating`) |
| `/cabinet/daily` | `cabinet/daily.html.j2` | `CabinetDailyPage` / `entries/daily.ts` | `{user, daily}` (пока `null` — остров догружает `/api/cabinet/daily`) |
| `/cabinet/games` | `cabinet/games/index.html.j2` | `CabinetGamesPage` / `entries/games.ts` | `{user, games, test}` (пока `null` — остров догружает `/api/cabinet/games` и `/api/cabinet/test`) |
| `/cabinet/games/{game}` | `cabinet/games/game.html.j2` | `CabinetGamePage` / `entries/game.ts` | `{user, game, board}` (топ игры догружается `/api/cabinet/games/board`) |
| `/cabinet/arrival/{id}` | `cabinet/arrival.html.j2` | `CabinetArrivalPage` / `entries/arrival.ts` | `{user, notificationId, poll, error}` |

`user` в JSON — тот же объект, что отдаёт `GET /api/session` (`user.to_dict()`).
`config` и `user` дополнительно лежат в `<script data-sha-config>` и
`<script data-sha-user>` для оболочки.

## Редиректы (зеркало старого `auth.global.ts`)

Правила продублированы в `app/web/auth_guard.py` и `frontend/shared/auth.ts`
(тесты с обеих сторон):

1. `/password`: без сессии → 303 `/login`.
2. `/login`: уже вошёл → 303 `homeFor(user)`: организатор → `/staff`, иначе
   `/cabinet`. (Дальше `/cabinet` сам уведёт на `/password` при временном пароле.)
3. Страницы `/cabinet/**`: временный пароль → `/password`; гость →
   `/login?from=<полный путь>`; кандидат без знакомства (кроме
   `/cabinet/welcome`) → `/cabinet/welcome?next=<полный путь>`.
4. `/cabinet/homework` → `/cabinet/application` (после проверки ворот).
5. Неизвестная игра → HTML 404 «Такой игры нет».
6. Все страницы отдают `X-Robots-Tag: noindex` и `Cache-Control: private, no-store`.

## Интеграция (выполнена)

Роутеры страниц подключены в `app/main.py`: `include_web(app)` (тикет 27),
`candidate_pages_router` (28) и `staff_pages_router` (29); API-маршруты
тикетов 06–26 также на месте. Сборка клиента (`cd frontend && npm ci && npm
run build`) кладёт бандл и manifest в `.frontend-dist/` (переопределяется
`FRONTEND_DIST_DIR`); веб-слой раздаёт `/assets/*`, `/sw.js`,
`/manifest.webmanifest`, `/offline.html`, `/brand/*`, `/fonts/*`, `/icons/*`,
`/participation/*` и старые `/_nuxt/*`, `/_fonts/*` из read-only
`legacy-public` (переменная `LEGACY_PUBLIC_DIR`, см. `docs/deploy.md`).

Что сведено при интеграции:

1. **Тикет 25:** загрузчики `_load_daily`, `_load_rating`, `_load_games`,
   `_load_test`, `_load_game_board` в `app/web/candidate_pages.py` вызывают
   доменные функции `daily_status`, `overallBoard`, `standings`,
   `loadCandidateTest`, `game_board`; при ошибке данных остров догружает API.
2. **Тикет 27:** общий `base.html.j2`, `entries/pwa.ts`, `entries/shared.ts`,
   единые `public/*`, Tailwind-токены и общие компоненты используются
   кабинетом кандидата и staff; превью-стенд для e2e остаётся отдельным
   (`frontend/e2e/preview_server.py`).
3. **Тикет 29:** оболочка `/tg` использует `miniapp-entry.ts` и
   `telegram-entry.ts`; общие `AppHeader`, `NotificationBell`,
   `StageTimeline`, `Chat` переиспользуются staff-страницами.
4. **Контракты API:** `GET /api/cabinet/assessment` и `GET /api/cabinet/interview`
   отдают объект напрямую (клиент понимает оба варианта через `unwrapKey`), а
   загрузчики страниц отдают конверт старого Nuxt `{assessment}`/`{interview}`;
   `GET /api/cabinet/messages` не содержит `telegram` — загрузчик страницы
   добавляет `telegram: user.has_telegram`, клиент работает и без него.

## PWA и Mini App

- **Установка:** `beforeinstallprompt` → кнопка «Установить» в нижней полосе;
  iOS Safari без standalone → инструкция «Поделиться → На экран „Домой“»;
  «Не сейчас» запоминается в `localStorage`.
- **Обновление:** при `waiting`-воркере или событии `sha:update-available` /
  `sha:sw-update` показывается полоса «Доступна новая версия приложения».
  Кнопка «Обновить»: если фокус в поле формы, в анкете есть заполненные поля
  или идёт автосохранение — `window.confirm`; затем `postMessage({type:
  "SKIP_WAITING"})` и перезагрузка по `controllerchange` (с запасным таймером).
- **Офлайн:** полоса «Нет соединения…» при `offline` с кнопкой «Повторить»;
  полная офлайн-страница `/offline.html` — из тикета 27.
- **Пуши:** `settings` → `usePush` (`/api/push/subscribe`, `/api/push/unsubscribe`),
  состояния и подсказка для iOS.
- **Mini App:** `initTelegramWebApp()` на всех страницах входа/кабинета,
  cookie-сессия (SameSite=None на HTTPS из тикета 05), ссылка на `/tg` на
  странице входа; deep link `?to=` обрабатывает оболочка `/tg` тикета 29 через
  `miniAppTarget()`.

## Тесты и проверки

```sh
cd frontend
npm ci
npm run typecheck          # vue-tsc --noEmit — чисто
npm run build              # Vite + Tailwind 4, .frontend-dist/
npm test                   # vitest: 12 файлов, 75 тестов
# Playwright против локального стенда-превью (синтетические данные, без БД):
cd ..
.venv/bin/python frontend/e2e/preview_server.py --port 8931 &
cd frontend
E2E_BASE_URL=http://127.0.0.1:8931 \
E2E_LOGIN=candidate@demo.local E2E_PASSWORD=preview-password-2026 \
npx playwright test        # 36 passed, 4 skipped (приглашение/живой токен)
```

Python-проверки (в `.venv` установлены зависимости проекта):

```sh
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/mypy app
.venv/bin/pytest app/tests/test_candidate_pages.py -q   # 5 passed
```

Playwright против реального стенда запускается с `E2E_BASE_URL` (и
`E2E_LOGIN`/`E2E_PASSWORD` синтетического кандидата); для сценариев приглашения —
`E2E_DB=1` и/или `E2E_INVITE_URL`.

## Что осталось / открытые вопросы

- **Визуальная сверка:** эталонные скриншоты старого кабинета не сняты; матрица
  экранов/состояний и инструкция — в
  `docs/visual-baseline/cabinet/README.md`. Ручная проверка на реальном
  телефоне и в Telegram — на приёмке (тикет 30).
- **Сценарии с живой базой:** `frontend/e2e/cabinet` в CI идёт против
  стенда-превью с синтетическими данными; сценарии приглашения требуют
  `E2E_DB=1`/`E2E_INVITE_URL` на стенде с БД. Серверные интеграционные и
  DB-тесты (`app/tests/*`) выполняются в CI на PostgreSQL 16 с ICU `ru-RU`.
- **Диалоги/тосты/таблицы** из старого `ui/*`, не используемые кандидатом,
  отдельными компонентами не переносились (табы рейтинга, модалка колокольчика
  и тосты реализованы по месту).
- **Публикация и переключение:** перенос данных, legacy-ассеты и публикация
  репозитория — по отдельной команде владельца; инфраструктура описана в
  `docs/deploy.md` и `SECURITY.md`.
