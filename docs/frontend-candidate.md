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
  ежечасная проверка обновлений; регистрация `/sw.js`, если её ещё нет
  (после интеграции тикета 27 второй регистрации не будет). Подписка на пуши —
  `usePush` в настройках (состояния `loading/off/on/denied/needs-install/unsupported`).
- **Telegram Mini App:** `frontend/shared/telegram-entry.ts` подключается на всех
  страницах (подпись `initData` в `sessionStorage`, `ready()`, `expand()`),
  ссылка «Открыть мини-приложение в Telegram» на `/login`, `miniapp-entry.ts`
  для `/tg?to=` (оболочка `/tg` — тикет 29).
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

## Как встроить

`app/main.py` в этой ветке не изменялся (по условию тикета). Добавьте роутер
страниц после подключения общих страниц тикета 27:

```python
from app.web.candidate_pages import router as candidate_pages_router

app.include_router(candidate_pages_router)
```

Что нужно со стороны тикета 27:

1. **Сборка фронтенда:** `cd frontend && npm ci && npm run build` кладёт бандл и
   `manifest.json` в `.frontend-dist/`. Путь можно переопределить
   `FRONTEND_DIST_DIR`. FastAPI должен раздавать `.frontend-dist/assets/*` по
   пути `/assets/*` (в манифесте Vite файлы уже с префиксом `assets/`).
2. **Публичная статика:** `/brand/*`, `/fonts/*`, `/icons/*`, `/favicon-32.png`,
   `/manifest.webmanifest`, `/sw.js`, `/offline.html`,
   `/participation/parent-consent.docx` — из тикета 27. В этой ветке их нет.
3. **Шаблоны:** наши шаблоны наследуют `app/templates/cabinet/_base.html.j2`
   (блоки `title`, `description`, `head`, `content`) и используют контекст
   `page_title`, `entry`, `initial`, `user`, `config` и функции
   `vite_script(entry)` / `vite_styles(entry)`. Если каркас 27 вводит свой
   `base.html.j2` с другими именами блоков — перенесите содержимое
   `{% block content %}` и `{% block head %}` (шапка/мета/подключение
   `entries/*.ts` и стилей) или замените `_base.html.j2` на общий partial;
   контракт `data-island`, `data-island-props`, `data-sha-config`,
   `data-sha-user` сохраните.
4. **Дубли с 27 (свести к одному источнику):**
   - `frontend/styles/candidate.css` ↔ `frontend/src/styles/main.css` (токены и
     `@theme static` одинаковые; оставьте один файл);
   - `frontend/islands/ui/*` ↔ общие `Ui*` тикета 27;
   - `frontend/shared/{action,autosave,session,push,stopwatch,telegram-login}.ts`,
     `moscow.ts`, `calendar.ts`, `avatar.ts`, `rich-help.ts`, `telegram.ts` ↔
     `frontend/src/shared/*` тикета 27;
   - `frontend/games/*` ↔ `frontend/src/games/*` тикета 27 (логика и тесты уже
     перенесены, тесты зелёные);
   - `PwaCandidate.vue` и регистрация SW в `frontend/shared/shell.ts` ↔
     `AppUpdateBar`/`entries/pwa.ts` тикета 27: если `entries/pwa.ts` уже
     регистрирует `/sw.js`, наша регистрация ничего не делает (проверяет
     `getRegistration()`); полосу обновления оставьте одну (наша шлёт
     `SKIP_WAITING` и перезагружает страницу, либо отключите её блок обновления).
5. **Общие компоненты для 29:** `AppHeader.vue`, `NotificationBell.vue`,
   `StageTimeline.vue`, `Chat.vue`, `Ui*`, `telegram.ts`/`telegram-entry.ts`
   переиспользуются кабинетом организатора и Mini App. Оболочка `/tg`
   (тикет 29) должна использовать `frontend/shared/lib/auth/miniapp-entry.ts`
   (`miniAppTarget` для `?to=`/`?screen=`) и наш `telegram-entry.ts`.
6. **Тикет 25 (игры, задание дня, рейтинг, тест):** в этой ветке ещё нет
   доменных функций 25, поэтому загрузчики `_load_daily`, `_load_rating`,
   `_load_games`, `_load_test` в `app/web/candidate_pages.py` возвращают `None`,
   а острова догружают данные через API (`/api/cabinet/daily`,
   `/api/cabinet/rating`, `/api/cabinet/games`, `/api/cabinet/test`). После
   слияния 25 подставьте в эти четыре функции вызовы `daily_status`,
   `overallBoard`, `standings`, `loadCandidateTest` (и `game_board` для
   `/cabinet/games/{game}`), чтобы начальные данные совпадали с API без
   клиентского запроса.
7. **Контракты API (замечания для 30):** FastAPI-маршруты
   `GET /api/cabinet/assessment` и `GET /api/cabinet/interview` отдают объект
   напрямую, старый Nuxt — `{assessment}`/`{interview}`; клиент понимает оба
   варианта (`unwrapKey`), а загрузчики страниц отдают старый конверт.
   `GET /api/cabinet/messages` в FastAPI не содержит `telegram` — загрузчик
   страницы добавляет `telegram: user.has_telegram`, клиент тоже умеет без него.
   Серверные маршруты не менялись.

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

## Что не сделано / открытые вопросы

- **Не изменён `app/main.py`** (запрет условия): роутер `candidate_pages` нужно
  подключить одной строкой; без этого маршруты страниц не появятся.
- **Тикет 27 не в этой ветке:** нет `public/*` (шрифты, иконки, бренд,
  `offline.html`), `manifest.webmanifest`, `sw.js`, общего `base.html.j2` и
  `entries/pwa.ts`. Наш `PwaCandidate` и `shell.ts` готовы работать поверх них;
  в `frontend/e2e/preview_server.py` для тестов подставлены минимальные
  заглушки манифеста/SW/офлайна. Изображения `/brand/*` в превью отдают 404 —
  визуальная сверка с эталоном требует ассетов 27.
- **Тикет 25:** загрузчики страниц игр/рейтинга/задания дня/теста — заглушки
  `None` + клиентская догрузка API (см. выше).
- **Тикет 29:** оболочка `/tg` и Mini App как страница не реализованы (наша
  часть — telegram-entry, ссылка `/tg`, `miniapp-entry.ts` для `?to=`).
- **Визуальная сверка:** эталонные скриншоты старого кабинета не сняты (старый
  Nuxt-стенд с БД в этой ветке недоступен); матрица экранов/состояний и
  инструкция — в `docs/visual-baseline/cabinet/README.md`. Ручная проверка на
  реальном телефоне и в Telegram не проводилась.
- **Серверные интеграционные/DB-тесты** (`/api/*` под реальной сессией) не
  запускались: в окружении нет PostgreSQL с тестовой базой; запускались
  модульные/рендер-тесты без БД и браузерные сценарии на стенде-превью.
- **Диалоги/тосты/таблицы** из старого `ui/*`, не используемые кандидатом,
  отдельными компонентами не переносились (табы рейтинга, модалка колокольчика
  и тосты реализованы по месту).
