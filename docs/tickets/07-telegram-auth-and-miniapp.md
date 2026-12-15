# 07 — Вход через Telegram, одноразовые коды, подтверждение, привязка, Mini App `initData` и совместимость

## 1. Цель и результат

В Python-версии работают: выдача и опрос одноразового кода входа через Telegram, подтверждение входа в боте с явным вопросом «это вы?», вход на сайт по подтверждённому коду, вход внутри Telegram Mini App по подписанному `initData`, привязка Telegram к аккаунту, вошедшему по почте/логину, и вход в Mini App с приветствием и кнопками. Все старые записи `telegram_login_codes`, `telegram_link_codes`, старые callback-кнопки `login:`/`login_no`, `/start login_*`/`link_*` и старые сессии продолжают работать после переключения.

## 2. Источник в старом проекте

- Маршруты API:
  - `POST /api/auth/telegram-code` — `server/api/auth/telegram-code.post.ts`;
  - `GET /api/auth/telegram-status` — `server/api/auth/telegram-status.get.ts`;
  - `POST /api/auth/telegram-login` — `server/api/auth/telegram-login.post.ts`;
  - `POST /api/auth/telegram-miniapp` — `server/api/auth/telegram-miniapp.post.ts`;
  - `POST /api/telegram/link` — `server/api/telegram/link.post.ts`.
- Публичные HTTP-маршруты: не относятся. `/tg` — страница приложения (тикет 28); публичные маршруты вне `/api` — тикет 24.
- Серверные утилиты:
  - `server/utils/session.ts`: `startSession`, `currentUser`, `requireSignedIn`, `requireUser`, `requirePermission`, `requireProfile` (используются совместно с 05/06);
  - `server/utils/action.ts`: `defineAction`; `server/utils/audit.ts`: `audit`; `server/middleware/origin.ts` (05).
- Модули `lib`:
  - `lib/auth/telegram-init-data.ts`: `INIT_DATA_MAX_AGE_SECONDS = 86400`, `checkInitData(initData, botToken, now)`, типы `TelegramWebAppUser`, `InitDataCheck`;
  - `lib/auth/telegram-users.ts`: `upsertTelegramUser`, `claimInvitedStaff` (внутренняя), `confirmLoginCode`, `linkTelegram`;
  - `lib/auth/miniapp-entry.ts`: `miniAppSitePath`, `miniAppTarget`, `testNextAction`;
  - `lib/auth/actor.ts`: `loadUser`, `CurrentUser` (для `/api/session`, `/tg`).
- Таблицы и enum:
  - `telegram_login_codes` (`id`, `code` уникальный, `telegramId`, `userId`, `consumedAt`, `expiresAt`, `createdAt`);
  - `telegram_link_codes` (`id`, `code` уникальный, `userId`, `expiresAt`, `consumedAt`, `createdAt`);
  - `users` (`id`, `telegramId` уникальный, `telegramUsername`, `firstName`, `lastName`, `status`, `isOwner`, `onboardedAt`, `mustChangePassword`, `email`, `login`);
  - `sessions` (создаётся через `startSession`, тикет 05/06);
  - `audit_logs`;
  - `roles`, `user_roles` (проверка `roles: some {}` при захвате приглашённого организатора; права для `isStaff`/`needsProfile`);
  - enum `UserStatus` (`ACTIVE`, `BLOCKED`).
- Страницы и компоненты (контракт; вёрстка/клиент — тикеты 27/28):
  - `app/pages/tg.vue` — точка входа Mini App;
  - `app/pages/login.vue` — кнопка «Регистрация и вход через Telegram» и ссылка на бота;
  - `app/composables/useTelegramLogin.ts` — получение кода, ссылка `https://t.me/<bot>?start=login_<code>`, опрос раз в 2 секунды, вызов `telegram-login`;
  - `app/utils/telegram.ts` — `inTelegram`, `telegramInitData`, `stashInitData`, `loadTelegramSdk`, `haptic`; ключ sessionStorage `sha:tg-init-data`;
  - `app/plugins/telegram.client.ts` — `ready()`, `expand()`, сохранение `initData`;
  - `app/middleware/auth.global.ts` (редиректы); `app/composables/useSession.ts`.
- Бот / worker / скрипты:
  - `bot/main.ts`: `telegramUser(ctx)`, `createBot(token)`, `bot.command("start")` (payload `login_`, `link_`, `reset` — 06, `parent_consent` — 15, пустой payload — приветствие), `bot.callbackQuery(/^login:(.+)$/)`, `bot.callbackQuery("login_no")`, `main()` с `bot.api.setMyCommands([...])`; `APP_URL` из `NUXT_PUBLIC_APP_URL` (в Python — `APP_URL`);
  - `bot/entry.ts`: `entryKeyboard(appUrl)`, `entryGreeting(appUrl)`;
  - worker: не относится (вход и привязка синхронны; уведомления — 21);
  - скрипты: `scripts/import-bot-test.ts` — тикет 03; `scripts/demo-applications.ts`/`loadtest-seed.ts` создают пользователей с Telegram — тикет 03; собственных скриптов у 07 нет.
- Существующие тесты:
  - `lib/auth/telegram-init-data.test.ts`, `lib/auth/telegram-users.test.ts`, `lib/auth/miniapp-entry.test.ts`;
  - `bot/entry.test.ts`;
  - косвенно `lib/auth/actor.test.ts`, `lib/auth/origin.test.ts` (05), `server/api/cabinet/test/submit.test.ts` (проверяет `mustChangePassword`/`needsProfile`).

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

**`POST /api/auth/telegram-code`**
- Без авторизации, без схемы тела (тело игнорируется).
- Удаляет все `telegram_login_codes` с `expiresAt < now` (включая уже когда-то использованные/протухшие).
- Создаёт запись: `code = randomBytes(24).toString("base64url")` (32 символа URL-safe base64), `expiresAt = now + 5 минут`; `telegramId`, `userId`, `consumedAt` — `NULL`.
- Возвращает HTTP 200 `{ code: string, expiresIn: 300 }` (секунды, целое число).
- Аудит не пишется.

**`GET /api/auth/telegram-status?code=...`**
- Query: `code: string.min(1)`. В исходнике используется `query.parse(getQuery(event))`, поэтому отсутствие/невалидный `code` приводит к необработанному ZodError (в Nuxt — ошибка 500 в формате h3); см. открытые вопросы — рекомендуется контрактный тест на текущее поведение и решение владельца/интегратора о 4xx; в базовом варианте переноса достаточно сохранить чтение только валидного `code`, а при отсутствии — вернуть ошибку в формате, зафиксированном контрактным тестом.
- Ищет строку `telegram_login_codes` по `code` (`userId`, `expiresAt`, `consumedAt`).
- Если строки нет, либо `consumedAt !== null`, либо `expiresAt < now` → HTTP 200 `{ done: false, expired: true }`.
- Иначе → HTTP 200 `{ done: row.userId !== null, expired: false }`.
- Сам `code` в ответе не возвращается; `userId`/`telegramId` наружу не отдаются.

**`POST /api/auth/telegram-login`**
- Тело: `{ code: string.min(1) }`; ошибка валидации — HTTP 200 `{ ok:false, message:"Проверьте поля" }` (первый issue zod; для пустой строки zod сообщение по умолчанию, зафиксировать контрактным тестом).
- Найти `telegram_login_codes` по `code` (`userId`, `expiresAt`, `consumedAt`).
- Если нет строки / `consumedAt` / `expiresAt < now` / `userId` пуст → HTTP 200 `{ ok:false, message:"Код устарел. Получите новый." }`.
- Найти пользователя по `userId` (`id`, `status`); если нет или `status === "BLOCKED"` → `{ ok:false, message:"Доступ закрыт. Если это ошибка — напишите организаторам." }` (код при этом не гасится!).
- Погасить код условно: `UPDATE telegram_login_codes SET consumedAt = now WHERE code = :code AND consumedAt IS NULL`; если затронуто 0 строк → `{ ok:false, message:"Код устарел. Получите новый." }`.
- `startSession(event, user.id)` (cookie/сессия из 05/06); аудит `auth.telegram_login`, `actorId=user.id`, `entityType="user"`, `entityId=user.id`, `ip`/`userAgent` из запроса; ответ HTTP 200 `{ ok:true, message:"Здравствуйте!" }`.

**`POST /api/auth/telegram-miniapp`**
- Тело: `{ initData: string.min(1) }`.
- Токен бота: `TELEGRAM_BOT_TOKEN?.trim()` (в исходнике `process.env.TELEGRAM_BOT_TOKEN`). Если пуст → HTTP 200 `{ ok:false, message:"Вход через Telegram сейчас недоступен." }`.
- `checkInitData(initData, token)`:
  - разобрать `initData` как `application/x-www-form-urlencoded` (`URLSearchParams`): `hash = params.get("hash")`;
  - если `hash` пуст или токен пуст → `{ok:false, reason:"no_signature"}`;
  - собрать все пары `key=value` кроме `key === "hash"`, сохранить порядок значений URLSearchParams (декодированных), отсортировать строки по JS-сортировке (по кодовым единицам UTF-16; для стабильности реализовать сортировку по `s.encode("utf-16-be")`), соединить `\n`;
  - `secret = HMAC_SHA256(key="WebAppData", data=botToken)` (в Node: `createHmac("sha256", "WebAppData").update(botToken).digest()`);
  - `expected = hex(HMAC_SHA256(key=secret, data=pairs.join("\n")))`;
  - сравнить `expected` и `hash` за постоянное время; при различии/невалидном hex → `bad_signature`;
  - только после проверки подписи: `authDate = Number(params.get("auth_date"))`; если не конечное число → `expired`; `age = floor(now/1000) - authDate`; если `age > 86400` или `age < -60` → `expired` (допускается опережение до 60 секунд);
  - `user` из `params.get("user")`: если нет/не JSON/`typeof id !== "number"` → `no_user`; иначе вернуть `{ id: String(person.id), firstName: person.first_name ?? null, lastName: person.last_name ?? null, username: person.username ?? null }`, `authDate = new Date(authDate * 1000)`.
- Маршрут при отказе проверки:
  - `reason === "expired"` → `{ ok:false, message:"Telegram передал устаревшие данные. Закройте приложение и откройте заново." }`;
  - любой другой `reason` → `{ ok:false, message:"Telegram не подтвердил, кто вы. Откройте приложение заново из бота." }`.
- При успехе: `upsertTelegramUser(checked.user)` (см. ниже); если `status === "BLOCKED"` → `{ ok:false, message:"Доступ закрыт. Если это ошибка — напишите организаторам." }`; иначе `startSession(event, user.id)`, аудит `auth.telegram_miniapp` (`actorId=user.id`, `entityType="user"`, `entityId=user.id`, `ip`/`userAgent`), ответ `{ ok:true, message:"Здравствуйте!" }`.

**`upsertTelegramUser(tg)`**
- Если `tg.username` задан — сначала `claimInvitedStaff(tg.id, tg.username)`:
  - если уже есть пользователь с `telegramId = tg.id` — ничего не делать;
  - найти первого пользователя: `telegramId IS NULL`, `lower(telegramUsername) = lower(tg.username)` (в Prisma `equals` + `mode:"insensitive"`), и у него есть хотя бы одна строка `user_roles` (`roles: { some: {} }`); если найден — `UPDATE users SET telegramId = tg.id WHERE id = :id AND telegramId IS NULL`; ошибки уникальности при гонке игнорировать (после этого сработает обычный upsert).
- `upsert` по уникальному `telegramId`:
  - `create`: `telegramId`, `telegramUsername` (может быть `null`), `firstName`, `lastName`;
  - `update`: только `telegramUsername = tg.username` (имя/фамилия из Telegram не затирают уже исправленные человеком);
  - вернуть `{ id, status }`.
- Если Telegram уже привязан к другому аккаунту, `upsert` находит его по `telegramId`; новый кандидат не создаётся. Одновременные входы (бот и Mini App, два Mini App) не создают двух пользователей благодаря уникальному `telegramId` (`INSERT ... ON CONFLICT ("telegramId") DO UPDATE SET "telegramUsername" = EXCLUDED...` с сохранением существующих `firstName`/`lastName`; при захвате приглашённого — см. раздел 9).

**`confirmLoginCode(code, tg)`** (бот, callback `login:<code>`)
- Найти `telegram_login_codes` по `code` (`expiresAt`, `consumedAt`); если нет/`consumedAt`/`expiresAt < now` → `{ ok:false, reason:"stale" }`.
- `upsertTelegramUser(tg)`; если `status === "BLOCKED"` → `{ ok:false, reason:"blocked" }` (код не изменяется).
- `UPDATE telegram_login_codes SET telegramId = tg.id, userId = user.id WHERE code = :code` (без условия `consumedAt IS NULL`; повторное подтверждение тем же/другим Telegram до погашения сайтом перезаписывает значения — сохранить как в исходнике либо задокументировать в открытом вопросе).
- Вернуть `{ ok:true, userId }`.

**`POST /api/telegram/link`**
- Требует `requireSignedIn` (любой вошедший, включая `mustChangePassword`; ошибка — `ForbiddenError("Нужно войти.")` → 403 `{ok:false,message:"Нужно войти."}`).
- Тело: `{}` (пустой объект; лишние поля игнорируются zod).
- Username бота: `TELEGRAM_BOT_USERNAME` (в исходнике `NUXT_PUBLIC_TELEGRAM_BOT_USERNAME`) trim, без ведущего `@`. Если пуст → `{ ok:false, message:"Бот ещё не подключён — привязка заработает, когда его настроят." }`.
- Если `user.hasTelegram` (в БД `users.telegramId !== null`) → `{ ok:false, message:"Telegram уже привязан." }`.
- Удалить `telegram_link_codes` с `expiresAt < now`; создать код `randomBytes(24).toString("base64url")` (32 знака), `userId = user.id`, `expiresAt = now + 10 минут`.
- Ответ HTTP 200 `{ ok:true, link: "https://t.me/<bot>?start=link_<code>" }`. Аудит не пишется.

**`linkTelegram(code, tg)`** (бот, `/start link_<code>`)
- Найти `telegram_link_codes` по `code` с пользователем (`status`, `firstName`, `telegramId`); нет/`consumedAt`/`expiresAt < now` → `{ ok:false, reason:"stale" }`.
- Если `user.status === "BLOCKED"` → `blocked`.
- Если `row.user.telegramId !== tg.id`: найти пользователя с `telegramId = tg.id`; если найден и его `id !== row.userId` → `taken`.
- Условно погасить код: `UPDATE telegram_link_codes SET consumedAt = now WHERE code = :code AND consumedAt IS NULL`; если 0 строк → `stale`.
- Обновить `users` строки `row.userId`: `telegramId = tg.id`, `telegramUsername = tg.username`.
- Вернуть `{ ok:true, name: row.user.firstName }` (`name` может быть `null`).

**Бот (`bit/main.ts` → Python `app/bot/...`)**
- `telegramUser(ctx)`: `id = String(ctx.from.id)`, `firstName = from.first_name ?? null`, `lastName = from.last_name ?? null`, `username = from.username ?? null`.
- `/start` с payload `login_<code>`:
  - ответ: `На сайте Школы Актива нажали «Войти через Telegram». Это вы?\n\nЕсли вы сейчас не входили на сайт — нажмите «Нет»: кто-то пытается войти под вашим Telegram.`;
  - inline-кнопки: «Да, это я» → callback `login:<code>`, «Нет» → callback `login_no`.
- Callback `login:<code>`: вызвать `confirmLoginCode(code, telegramUser(ctx))`; всегда `answerCallbackQuery()`; затем `editMessageText`:
  - успех: `Готово — возвращайтесь на сайт, вход произойдёт сам.`;
  - `blocked`: `Доступ закрыт. Если это ошибка — напишите организаторам.`;
  - `stale`: `Ссылка устарела. Нажмите «Войти через Telegram» на сайте ещё раз.`.
- Callback `login_no`: `answerCallbackQuery()`, `editMessageText("Хорошо, вход отменён. Никто не вошёл под вашим Telegram.")`.
- `/start` с payload `link_<code>`: вызвать `linkTelegram(code, telegramUser(ctx))`; ответы:
  - успех: `${name ? `${name}, готово` : "Готово"}! Теперь новости отбора и ответы организаторов будут приходить сюда.`;
  - `stale`: `Ссылка устарела. Нажмите «Привязать Telegram» на сайте ещё раз.`;
  - `taken`: `Этот Telegram уже привязан к другому аккаунту Школы Актива. Напишите организаторам — они объединят аккаунты.`;
  - `blocked`: `Доступ закрыт. Если это ошибка — напишите организаторам.`.
- `/start` без payload: приветствие `entryGreeting(APP_URL)` и клавиатура `entryKeyboard(APP_URL)`:
  - если `APP_URL` начинается с `https://` — две inline `web_app` кнопки: «Пройти тест про ША» → `${APP_URL}/tg?screen=test`, новая строка, «Сайт / личный кабинет» → `${APP_URL}/tg?screen=site`;
  - иначе клавиатура `undefined` (Telegram не принимает web_app на http), а в тексте приветствия добавляются строки `Тест: ${APP_URL}/tg?screen=test\nСайт: ${APP_URL}/tg?screen=site`;
  - текст приветствия: `Привет! Это бот Школы Актива 2026.\n\nЧто хочешь открыть?\n• Тест про ША — проверь, насколько хорошо ты знаешь Школу Актива.\n• Сайт / личный кабинет — узнай о ША, зарегистрируйся или продолжи участие в отборе.\n\nЗдесь также приходят новости отбора и ответы организаторов. Есть вопрос — просто напиши его сюда.`;
  - если пользователь — мастер собеседований (`interviewBotActor(String(ctx.from.id))`, тикет 19), добавляется строка `\n\n/help — собеседования прямо здесь, без сайта.` и кнопка в клавиатуре `.row().text("Собеседования — меню мастера", "iv:menu")`; иначе приписывается `\n\n!собес — записаться или один раз перезаписаться на собеседование прямо в боте.` (реализация условия — в 19).
- `setMyCommands` (полный список команд из `bot/main.ts`; 07 отвечает за регистрацию меню, команды 19/06/15/22 подключают свои обработчики):
  - `start` — «Открыть Школу Актива»;
  - `help` — «Помощь и меню собеседований»;
  - `today` — «Собеседования на сегодня»;
  - `tomorrow` — «Собеседования на завтра»;
  - `interviews` — «Меню собеседований»;
  - `cancel` — «Отменить ввод сообщения или изменения»;
  - `password` — «Забыли пароль — временный на 24 часа».
- `/password` и `start=reset` — тикет 06 (регистрируются в общем `create_bot`); `parent_consent` — 15; текстовые сообщения/документы — 15/22; `iv:`/`ivc:`/`arrive:` — 19/20/15. Этот тикет не должен конфликтовать с их регистрацией: `createBot(token)` создаёт бота и подключает обработчики в порядке, где auth-обработчики (`start` auth payloads, callbacks `login:`, `login_no`) не перехватывают чужие команды (в grammY порядок регистрации и regex callback важны; в aiogram — фильтры по точному payload).

**Mini App вход (`/tg`, контракт клиента, реализация — 28)**
- Страница `/tg`:
  - если `initData` нет (не из Telegram и нет в `sessionStorage` `sha:tg-init-data`) → «Эта страница открывается из Telegram-бота.» и кнопка «Войти на сайте» на `/login`;
  - иначе сохраняет `initData` в sessionStorage под ключом `sha:tg-init-data`, вызывает `POST /api/auth/telegram-miniapp`, при ошибке показывает сообщение и кнопку «Попробовать ещё раз»;
  - при успехе обновляет `/api/session`; если пользователь не получен — сообщение «Не получилось сохранить вход. Закройте приложение и откройте заново из бота.»; если `mustChangePassword` — переход на `/password`;
  - запрашивает `requestWriteAccess`, если у Telegram-пользователя `allows_write_to_pm === false` и метод доступен;
  - вычисляет цель `miniAppTarget(route.query.screen, route.query.to, user)`:
    - если `to` — строка, начинающаяся с `/`, не `//`, без `\` и символов с кодом `<= 32`, и не `/tg` (и не `/tg?...`/`/tg#...`) → вернуть `to`;
    - иначе `screen === "test"` → `/test`;
    - иначе `screen === "site"` → `miniAppSitePath(user)`: `null`/`needsProfile` → `/`, `isStaff` → `/staff`, иначе `/cabinet`;
    - иначе `null`;
    - при цели — редирект `replace`, иначе экран выбора: «Тест про ША» → `/test` и «Сайт / личный кабинет» → `sitePath` с подписью «Открыть личный кабинет» (если пользователь есть и `!needsProfile`) или «Открыть сайт ША»;
  - `testNextAction(user)`: `null` → `{href:"/", label:"Перейти на сайт ША"}`; `isStaff` → `{href:"/staff", label:"В кабинет организатора"}`; `needsProfile` → `{href:"/cabinet/welcome", label:"Зарегистрироваться на ША"}`; иначе `{href:"/cabinet", label:"В личный кабинет"}`.
- `useTelegramLogin` (страница `/login`, реализация 28):
  - если username бота задан (`TELEGRAM_BOT_USERNAME` без `@`), заранее запрашивает `POST /api/auth/telegram-code`, строит `link = https://t.me/<bot>?start=login_<code>`, обновляет код за 15 секунд до истечения (`expiresIn - 15`); ошибка подготовки — «Не получилось подготовить вход через Telegram. Обновите страницу.»;
  - после нажатия «Регистрация и вход через Telegram» опрашивает `GET /api/auth/telegram-status?code=...` каждые 2 секунды: `expired` → сообщение «Ссылка устарела. Нажмите кнопку ещё раз.» и новый код; `done` → остановить опрос и вызвать `POST /api/auth/telegram-login`; при `ok` — обновить сессию и перейти; при ошибке — показать `message` и подготовить новый код;
  - если username бота пуст — текст «Регистрация — через Telegram. Бот вот-вот заработает, загляните чуть позже.».

### 3.2 Выход и ошибки

- `defineAction`-маршруты (`telegram-login`, `telegram-miniapp`, `telegram/link`): ошибки валидации — HTTP 200 `{ok:false,message}`; `ForbiddenError` — HTTP 403 `{ok:false,message}`; непредвиденная ошибка — HTTP 500 `{ok:false,message:"Не получилось. Попробуйте ещё раз или обновите страницу."}` с логом.
- `telegram-code` и `telegram-status` — `defineEventHandler`, всегда 200 при валидных данных; `telegram-code` не читает тело; `telegram-status` при отсутствующем `code` — исключение (см. 3.1 и открытые вопросы).
- `telegram-miniapp` при отсутствии токена бота — не 500, а 200 `{ok:false, message:"Вход через Telegram сейчас недоступен."}`.
- Даты в JSON не отдаются (кроме `expiresIn` — секунды). Cookie сессии — по контракту 05/06.
- В боте ошибки не меняют сообщения кроме предусмотренных `stale`/`taken`/`blocked`; исключения ловятся общим `bot.catch` (лог «Ошибка в боте»), ответ пользователю не гарантируется — сохранить поведение/добавить безопасный лог.

### 3.3 Права и условия доступа

- Анонимные: `telegram-code`, `telegram-status`, `telegram-login`, `telegram-miniapp`; в боте `/start` и `/password` доступны любому частному чату; callback `login:`/`login_no` — любой пользователь Telegram, подтвердивший код.
- `POST /api/telegram/link` — только `requireSignedIn`; заблокированный не имеет сессии (`currentUser` → null) → 403 `"Нужно войти."`. Повторная привязка запрещена (`hasTelegram` → отказ).
- Заблокированный пользователь: `confirmLoginCode` и `upsertTelegramUser` + `telegram-miniapp`/`telegram-login` не создают сессию и отвечают текстом про закрытый доступ; код входа не гасится в `telegram-login` при `BLOCKED` (важно для диагностики; после разблокировки код ещё жив до срока).
- Привязка Telegram не переносит аккаунт и не сливает пользователей: если `telegramId` уже принадлежит другому пользователю → `taken`; если у пользователя уже есть другой Telegram и он использует ранее выданный `link_`-код — поведение исходника (проверка только `taken` по новому `tg.id` и `row.user.telegramId !== tg.id`) описано в открытых вопросах.
- Захват приглашённого организатора: только пользователь с `telegramId IS NULL`, совпадающим `telegramUsername` без учёта регистра и хотя бы одной ролью (`roles: some {}`); обычный кандидат с тем же ником не захватывается (`telegram-users.test.ts`).
- `checkInitData` не доверяет `auth_date` до проверки подписи; возраст — не старше 24 часов и не в будущем более чем на 60 секунд; отсутствие/неверный токен → отказ.

### 3.4 Побочные эффекты и аудит

- `telegram-code`: удаление протухших `telegram_login_codes` (`expiresAt < now`), вставка нового кода. Аудит не пишется.
- `telegram-status`: только чтение.
- `telegram-login`: обновление `telegram_login_codes.consumedAt`, вставка `sessions` (через `startSession`), аудит `auth.telegram_login` (`actorId`, `entityType:"user"`, `entityId`, `ip`, `userAgent`).
- `telegram-miniapp`: при необходимости создание/обновление `users` (новый кандидат с `telegramId`, `telegramUsername`, `firstName`, `lastName`; существующему обновляется только `telegramUsername`; при захвате приглашённого — `users.telegramId`), вставка `sessions`, аудит `auth.telegram_miniapp` (`actorId`, `entityType:"user"`, `entityId`, `ip`, `userAgent`).
- `confirmLoginCode` (бот): при необходимости создание пользователя/обновление `telegramUsername`/захват приглашённого; запись `telegram_login_codes.telegramId` и `userId`. Аудит в боте не пишется (аудит будет в `telegram-login` при входе на сайт).
- `POST /api/telegram/link`: удаление протухших `telegram_link_codes`, вставка нового кода. Аудита нет.
- `linkTelegram` (бот): обновление `telegram_link_codes.consumedAt`, обновление `users.telegramId` и `users.telegramUsername`. Аудит в боте не пишется (в исходнике `linkTelegram` не пишет `audit_logs`).
- Уведомления/очередь доставок не затрагиваются; привязка Telegram влияет на будущие доставки (21/22).

## 4. Входит в объём

1. `POST /api/auth/telegram-code`, `GET /api/auth/telegram-status`, `POST /api/auth/telegram-login`, `POST /api/auth/telegram-miniapp`, `POST /api/telegram/link` с точными контрактами.
2. Модули проверки `initData`, upsert пользователя Telegram, захвата приглашённого организатора, подтверждения кода, привязки Telegram и выбора входа Mini App (`miniapp-entry`).
3. Бот-часть: `/start login_*`, `/start link_*`, callback `login:<code>`, `login_no`, приветствие и клавиатура входа Mini App (`entry.ts`), список команд `setMyCommands`, общая сборка `createBot` с точкой подключения обработчиков других тикетов (06/15/19/20/22).
4. Совместимость старых кодов, сессий, callback-кнопок и старых сообщений бота.
5. Тесты модульные, интеграционные, контрактные, гонки и совместимость.

## 5. Не входит в объём

- `/password` и `start=reset` (выдача временного пароля), вход по паролю/приглашению/выход/`/api/session` — тикет 06 (07 только подключает обработчик 06 в общем боте).
- Вёрстка и клиентские компоненты `/login`, `/tg`, `useTelegramLogin`, `telegram.ts`, `telegram.client.ts` — тикет 28 (и 27 для общих макетов/плагинов); здесь зафиксированы только их контракты.
- Входящие текстовые сообщения кандидата в бота и переписка (`receiveFromTelegram`, `bot-inbox`) — тикет 22; приём скана согласия (`parent_consent`) — 15; сценарий собеседований и команды мастера (`/help`, `/today`, `/tomorrow`, `/interviews`, `/cancel`, `iv:`) — 19; кандидатское собеседование (`!собес`, `ivc:`) — 20; опросы явки (`arrive:`) — 15.
- Админская привязка Telegram людям (`POST /api/admin/people/telegram`) — тикет 23.
- Уведомления и доставки — тикет 21; пуши — 22.
- Публичные маршруты и `/tg`-страница как таковая — 24/28.
- Cookie/сессии/Origin/аудит/права как инфраструктура — тикет 05; в 07 используется готовый интерфейс.

## 6. Зависимости

- Требует:
  - **01** — каркас репозитория, Python-пакет, бот-процесс, тестовая инфраструктура;
  - **02** — модели `users`, `telegram_login_codes`, `telegram_link_codes`, `sessions`, `roles`, `user_roles`, `audit_logs`, enum `UserStatus`;
  - **04** — конфигурация (`APP_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME`), Unit of Work, `defineAction`, ошибки, request meta;
  - **05** — `startSession`/сессии/cookie, `currentUser`/`requireSignedIn`/`requireUser`, `loadUser`, права, Origin, аудит;
  - **06** — общие auth-маршруты и сессия, регистратор бот-команды `/password`/`start=reset`, чтобы 07 мог собрать общий `createBot` без дублирования `/start`; общие тексты входа при необходимости.
- Даёт другим тикетам:
  - **08** — `upsertTelegramUser`/тип `TelegramWebAppUser`? (профилю нужен только `CurrentUser`/`hasTelegram` из 05/06; при необходимости 08 использует поле `users.telegramId`);
  - **15** — общий `createBot`/точка регистрации handler'а `parent_consent` и `/start` payload (15 подключает свой обработчик, не перехватывая `login_`/`link_`);
  - **19**, **20** — точка регистрации обработчиков команд/`callback` (`iv:`, `ivc:`, `arrive:`), `interviewBotActor` из 19 в `/start` приветствии;
  - **22** — `upsertTelegramUser` и `TelegramWebAppUser` для `lib/messages/bot-inbox.ts`;
  - **23** — расширение привязки Telegram в админке (использует существующие поля/формат);
  - **28** — контракты кнопки входа через Telegram, `/tg`, `useTelegramLogin`, `miniAppTarget`/`miniAppSitePath`/`testNextAction`, ключ `sha:tg-init-data`;
  - **29** — Mini App внутри Telegram (открытие из бота, `requestWriteAccess`);
  - **30** — совместимость старых кодов/сессий/кнопок.
- Циклов нет: 07 зависит от 01/02/04/05/06; обработчики других тикетов подключаются к `createBot` регистрацией (они зависят от 07), а 07 не импортирует их модули.

## 7. Пошаговый план реализации

Пути — предлагаемая раскладка `app/` (см. тикет 01/04); сохранить имена функций и контракты.

1. `app/domain/auth/telegram_init_data.py` — `INIT_DATA_MAX_AGE_SECONDS`, `TelegramWebAppUser`, `check_init_data(init_data, bot_token, now=None)` с точной формулой HMAC, сортировкой пар в JS-порядке (UTF-16), проверкой длины/hex `hash` без исключений, возрастом только после подписи; результат `InitDataCheck` с причинами `no_signature`/`bad_signature`/`expired`/`no_user`.
2. `app/domain/auth/telegram_users.py` — `upsert_telegram_user(tg)`, `claim_invited_staff(telegram_id, username)`, `confirm_login_code(code, tg)`, `link_telegram(code, tg)`:
   - `claim_invited_staff`: SQL `SELECT id FROM users WHERE "telegramId" IS NULL AND lower("telegramUsername") = lower(:username) AND EXISTS (SELECT 1 FROM user_roles ur WHERE ur."userId" = users.id) LIMIT 1`; затем `UPDATE users SET "telegramId" = :tg WHERE id = :id AND "telegramId" IS NULL` с перехватом `IntegrityError`/unique violation и продолжением;
   - `upsert`: `INSERT INTO users ("id","telegramId","telegramUsername","firstName","lastName", ... defaults) VALUES (...) ON CONFLICT ("telegramId") DO UPDATE SET "telegramUsername" = EXCLUDED."telegramUsername", "updatedAt" = now RETURNING id, status` (cuid/seq/createdAt/updatedAt — по правилам тикета 02; `id` генерировать совместимым CUID до вставки, `seq` — sequence/BIGSERIAL default из baseline); важно: при `INSERT` не задавать `firstName`/`lastName`, если они `null`? В Prisma create передаёт `null`, сохранить `null`; при `update` не трогать `firstName`/`lastName` и другие поля;
   - `confirm_login_code`: найти код; при необходимости `upsert`; проверить `BLOCKED`; `UPDATE telegram_login_codes SET "telegramId" = :tg, "userId" = :uid WHERE code = :code` (как в исходнике); вернуть `{ok:true,userId}`/`{ok:false,reason}`;
   - `link_telegram`: найти код с пользователем; проверить `stale`/`blocked`/`taken`; условный `UPDATE telegram_link_codes SET "consumedAt" = now WHERE code = :code AND "consumedAt" IS NULL`; при 0 → `stale`; `UPDATE users SET "telegramId" = :tg, "telegramUsername" = :username WHERE id = :uid`; вернуть `{ok:true,name}`.
3. `app/domain/auth/miniapp_entry.py` — `mini_app_site_path`, `mini_app_target`, `test_next_action`; при проверке `to` повторить точные условия: `isinstance(str)`, `startswith("/")`, `not startswith("//")`, нет `\` и символов `ord(ch) <= 32`, не regex `^/tg(?:[/?#]|$)`; вернуть `None` при неподходящей/нестроковой цели.
4. `app/api/schemas/auth_telegram.py` — Pydantic-схемы с точными текстами zod (`code.min(1)`, `initData.min(1)`, пустой объект для link); маппинг ошибок валидации в 200 `{ok:false,message}`.
5. `app/api/routers/auth_telegram.py`:
   - `POST /api/auth/telegram-code`: delete expired (`expiresAt < now`), insert, `{code, expiresIn:300}`; воспользоваться генератором `secrets.token_urlsafe(24)` (проверить, что даёт 32 символа base64url без `=`; при необходимости обрезать/повторить как Node `randomBytes(24).toString("base64url")`, который даёт ровно 32 символа без padding);
   - `GET /api/auth/telegram-status`: разбор query; поведение при отсутствии `code` — по контрактному тесту/решению (см. открытые вопросы; безопасный вариант — 400/422 в формате ошибок 04, но зафиксировать отличие от h3 500, если оно есть; по умолчанию воспроизвести фактический ответ старого приложения, измеренный тестом);
   - `POST /api/auth/telegram-login`;
   - `POST /api/auth/telegram-miniapp`;
   - `POST /api/telegram/link`: `requireSignedIn`, username бота из настроек (`TELEGRAM_BOT_USERNAME`, trim + без `@`), проверка `hasTelegram` (из `CurrentUser`), очистка просроченных кодов, создание кода на 10 минут, ссылка `https://t.me/{bot}?start=link_{code}`.
   - Подключить middleware Origin (05) ко всем POST.
6. Бот:
   - `app/bot/entry.py` — `entry_keyboard(app_url)` (InlineKeyboardMarkup с двумя `web_app` кнопками только при `https://`) и `entry_greeting(app_url)` с точным текстом и http-фолбэком; перенести `bot/entry.test.ts` в `tests/unit/bot/test_entry.py`.
   - `app/bot/main.py` (или `create_bot` из 07) — `create_bot(token)` с aiogram 3 `Dispatcher`/`Router`; зарегистрировать обработчики `/start` (payload: `login_`, `link_`, `reset` → 06, `parent_consent` → 15, пустой → приветствие), callbacks `login:<code>` и `login_no`; не регистрировать `message:text`/document/photo здесь (их подключают 15/22), но обеспечить точку `register_*`/router inclusion; `main()` — проверка `TELEGRAM_BOT_TOKEN`, `set_my_commands` с полным списком, логирование «Бот запущен.», long polling; `if __name__ == "__main__"` аналог проверки `process.argv[1]` из исходника.
   - В `create_bot` передать функции 06 (команда `/password`, `send_temp_password`) и 19/20/15/22 зарегистрируют свои роутеры при сборке приложения; порядок: точные команды/`start` payload проверять внутри одного handler'а `/start` по префиксам, как в исходнике, чтобы не было конфликтов.
   - Все вызовы БД/сервисов из async-хендлеров выполнять через `asyncio.to_thread` (требование плана); в тестах использовать фикстуры/фейковый `Message`/`CallbackQuery` aiogram или прямой вызов функций-обработчиков.
7. Подключить роутер в `app/main.py`; добавить проверки, что `/api/telegram/link` не конфликтует с `/api/auth/*`.
8. Совместимость: не менять физические имена таблиц/колонок и формат кодов; старые cookie/сессии читаются через 05/06; старые callback-кнопки `login:`/`login_no` и ссылки `/start login_*`/`link_*` обрабатываются новым ботом при неизменном токене бота; старые сообщения с кнопками остаются валидными.
9. Тесты по разделу 11; контрактные сценарии старый Nuxt ↔ новый FastAPI (можно на общей БД с откатом).

## 8. Схема данных и Alembic

Изменения схемы не требуются. Используются существующие таблицы baseline тикета 02: `"telegram_login_codes"` (`code`, `telegramId`, `userId`, `consumedAt`, `expiresAt`, `createdAt`), `"telegram_link_codes"` (`code`, `userId`, `expiresAt`, `consumedAt`, `createdAt`), `"users"` (`telegramId` уникальный, `telegramUsername`, `firstName`, `lastName`, `status`, `isOwner`, `roles`-связи), `"sessions"`, `"audit_logs"`, `"user_roles"`; enum `"UserStatus"`. Индексы `telegram_login_codes_expiresAt_idx`, `telegram_link_codes_expiresAt_idx`, уникальные индексы `code`, `users_telegramId_key` уже в baseline. DML Prisma-миграций для этих таблиц не меняется; новые ревизии Alembic не создаются. Если тикет 02 ещё не включил какие-то индексы — это дефект 02, а не повод менять схему здесь.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- `telegram-code`: `DELETE` протухших + `INSERT` нового кода без общей транзакции в исходнике; допустимо выполнить в одной транзакции (наблюдаемый результат тот же). Коллизия уникального `code` практически невозможна (192 бита), но при `IntegrityError` можно повторить генерацию (не более 3 раз) — в исходнике повтора нет; зафиксировать в открытых вопросах/реализовать безопасно.
- `telegram-login`: ключевая защита — условный `UPDATE ... WHERE code = :code AND "consumedAt" IS NULL`; проверять `rowcount`: 0 → `"Код устарел. Получите новый."`. Два одновременных запроса с одним кодом: ровно один создаёт сессию, второй получает отказ. Проверка пользователя/`BLOCKED` идёт до погашения кода; при `BLOCKED` код остаётся неиспользованным до срока.
- `telegram-miniapp`: проверка подписи без БД; `upsertTelegramUser` — `INSERT ... ON CONFLICT ("telegramId") DO UPDATE` (атомарно на уровне уникального индекса; два одновременных входа не создают двух пользователей). Захват приглашённого: `SELECT` + условный `UPDATE ... WHERE id=:id AND "telegramId" IS NULL`; при гонке (два Telegram одновременно претендуют на одного приглашённого) один обновит строку, второй получит unique violation/0 строк и должен перейти к обычному upsert (создать/найти пользователя по своему `telegramId`), как в исходнике (там ошибка обёрнута в `try/catch`). После этого upsert по `telegramId` найдёт уже созданного/обновлённого пользователя; проверить, что в итоге нет двух строк с одинаковым `telegramId` и приглашённый не потерян.
- `confirmLoginCode`: `UPDATE` кода без условия `consumedAt IS NULL`; повторное нажатие «Да, это я» до погашения сайтом перезаписывает `telegramId`/`userId`. Транзакция вокруг upsert+update кода не используется; рекомендуется объединить, чтобы не оставить код с `userId` без согласованной записи (наблюдаемый контракт не меняется). Гонка двух разных Telegram по одному коду: последний записавший выигрывает — сохранить как в исходнике или обсудить в открытых вопросах.
- `POST /api/telegram/link`: удаление протухших кодов + вставка; можно в одной транзакции. Несколько действующих `link_`-кодов для одного пользователя не гасятся (в отличие от приглашений) — сохранить.
- `linkTelegram`: условное погашение `consumedAt IS NULL` защищает от двойного `/start` одним кодом; одновременное принятие двух разных кодов двумя Telegram-аккаунтами может привести к перезаписи `users.telegramId` (или unique violation, если новый `telegramId` уже занят) — исходник не блокирует строку пользователя и не проверяет `row.user.telegramId` на «уже другой». Для сохранения контракта выполнять без `FOR UPDATE`; вопрос ужесточения — в разделе 14.
- `GET /api/session` и статус — чтение без блокировок. Advisory-блокировки и `FOR UPDATE`/`FOR SHARE` в тикете не используются (если только `startSession`/05 не вводит их сам).
- Идемпотентность: `telegram-status` идемпотентен; `telegram-code` создаёт новый код на каждый вызов; `telegram-login` идемпотентен только в части «второй запрос не войдёт»; `confirmLoginCode`/`linkTelegram` при повторном использовании кода → `stale`; `upsertTelegramUser` идемпотентен по `telegramId` (кроме обновления username).

## 10. Интерфейс, PWA, Telegram

- `/login` (реализация 28): блок Telegram-входа: кнопка «Регистрация и вход через Telegram» (только если задан username бота) со ссылкой на `https://t.me/<bot>?start=login_<code>`, `target="_blank"`, при ожидании — текст «Подтвердите вход в боте — эта страница обновится сама.» (`aria-live="polite"`), сообщения ошибок; при отсутствии бота — жёлтая плашка «Регистрация — через Telegram. Бот вот-вот заработает, загляните чуть позже.»; кнопка готовит код заранее (до клика), чтобы браузер не блокировал всплывающее окно; `useTelegramLogin` описан в 3.1. После входа — `GET /api/session` и переход по правам/`homeFor` (`isStaff` → `/staff`, иначе `/cabinet`, `mustChangePassword` → `/password` через middleware).
- `/tg` (реализация 28; серверный вход — 07): сценарии и тексты из 3.1; на экране выбора — карточки «Тест про ША» (`/test`) и «Сайт и личный кабинет» (`miniAppSitePath`), мобильный вид 375 px, `aria-live="polite"` для «Входим…» и ошибок; кнопки не меньше 44 px, фокус видимый; `ready()`/`expand()` через `app/plugins/telegram.client.ts`, загрузка SDK только внутри Telegram (`inTelegram()` проверяет `window.Telegram.WebApp.initData`, hash `tgWebAppData`, либо sessionStorage `sha:tg-init-data`).
- PWA/service worker: в этом тикете не меняются (тикет 27); важно не кешировать ответы `/api/auth/telegram-*` и `/tg` (в `service-worker` уже не кешируются API/страницы — проверить в 27). `sessionStorage` ключ `sha:tg-init-data` сохранять для переходов внутри Mini App после истечения сессии.
- Telegram-бот: все тексты, кнопки и callback-контракты — из 3.1/3.2. Язык интерфейса русский; inline-кнопки «Да, это я» / «Нет»; при успехе сообщение редактируется; повторное нажатие старой кнопки после использования/истечения даёт `stale`-текст и не создаёт сессию. На http (локально) web_app-кнопки не создаются, показываются ссылки текстом.
- Доступность/мобильность: `web_app`-кнопки — системные кнопки Telegram; в браузерной части `/tg` и `/login` — семантика кнопок, `role`/`aria-label`, видимый фокус, отсутствие горизонтального скролла на 375 px (реализация 28/29, приёмка в 30).

## 11. Тесты

- Модульные (`tests/unit/auth/`, `tests/unit/bot/`):
  - `test_telegram_init_data.py`: перенос `lib/auth/telegram-init-data.test.ts` полностью — валидная подпись, чужой токен, подмена `user`, вчерашняя строка (`-25ч`), строка из будущего (`+10м`), без подписи/пустой токен, без `user`, битый JSON, `id` не число; дополнительно: `age = -60` допустим, `age = -61` — `expired`, `age = 86400` допустим, `age = 86401` — `expired`, `auth_date` не число → `expired`, невалидный hex в `hash` → `bad_signature` (не исключение), сортировка пар с кириллицей/эмодзи в `user` (UTF-16 порядок) — сравнение с фикстурой, сгенерированной Node-скриптом.
  - `test_miniapp_entry.py`: перенос `lib/auth/miniapp-entry.test.ts` — `miniAppTarget`/`miniAppSitePath`/`testNextAction` для `null`, новичка, кандидата, организатора; отклонение `https://evil`, `//evil`, `/\evil`, `/\nevil`, `/tg`, `/tg?to=/tg`, массива; `now` не используется.
  - `test_telegram_users.py`: перенос `lib/auth/telegram-users.test.ts`: новый кандидат с именем из Telegram; повторный вход не создаёт второго и не затирает исправленное имя, обновляет username; приглашённый организатор с тем же ником (без учёта регистра) получает `telegramId` и не создаёт нового; кандидат с тем же ником без ролей не захватывается; `confirmLoginCode` живой/просроченный/неизвестный/заблокированный; `linkTelegram` привязка/повтор `stale`/чужой Telegram `taken`/просроченный/заблокированный/имя.
  - `test_entry.py`: перенос `bot/entry.test.ts`: web_app-кнопки на https и их порядок/URL, на http `undefined` и ссылки в тексте, текст приветствия.
  - `test_bot_auth_texts.py`: проверка точных текстов `/start login_` (вопрос + кнопки), callback `login:` успех/blocked/stale, `login_no`, `/start link_` все исходы; проверка, что handler `login:` не ловит `login_no` и `iv:`/`arrive:` (если зарегистрированы).
- Интеграционные на PostgreSQL 16 (`tests/integration/auth_telegram/`):
  - `telegram-code` → строка с 32-символьным base64url `code`, `expiresAt = now+5min`, просроченные коды удалены, ответ `{code, expiresIn:300}`;
  - `telegram-status` для свежего/неподтверждённого/подтверждённого `userId`/просроченного/погашенного; ответы `{done,expired}`;
  - `confirmLoginCode` создаёт пользователя по `telegramId`, записывает `userId`; `telegram-login` создаёт сессию и cookie, аудит `auth.telegram_login`, гасит код; повторный login тем же кодом → «Код устарел…»; заблокированный пользователь не входит; код заблокированного не гасится;
  - `telegram-miniapp`: подписанный `initData` нового пользователя создаёт `users` и сессию, аудит `auth.telegram_miniapp`; повторный вход не создаёт дубля; существующему обновляет username, не меняет имя; `BLOCKED` отказ; отсутствие `TELEGRAM_BOT_TOKEN` → «Вход через Telegram сейчас недоступен.»; неверная подпись/просрочка → соответствующие сообщения; `mustChangePassword`/`onboardedAt` через `/api/session` (05/06);
  - `POST /api/telegram/link`: без входа 403; без username бота — отказ; уже привязан — отказ; успех создаёт код на 10 минут и ссылку; `linkTelegram` привязывает, `consumedAt` ставится, повторный `/start link_` → stale; чужой Telegram (уже привязан к другому пользователю) → taken и код не гасится; заблокированный целевой/телеграм; удаление старых кодов при выдаче;
  - проверка, что старые cookie/сессии и пользователи старого приложения работают с новыми маршрутами.
- Контрактные со старой версией (`tests/contract/telegram_*.pytest`):
  - сравнить на одинаковых фикстурах/копиях БД статусы, JSON-ключи/значения/тексты ошибок для `telegram-code`, `telegram-status`, `telegram-login`, `telegram-miniapp`, `telegram/link`; проверить `Set-Cookie` и запись аудита/сессии;
  - для `telegram-status` без `code` и `telegram-login` с пустым кодом зафиксировать фактический ответ старого Nuxt (включая формат ошибки, если это 500/4xx) и сопоставить решение (см. открытые вопросы);
  - проверить подпись `initData`, собранную старым клиентом/`sign()` теста, в новом `checkInitData` и наоборот;
  - проверить код, созданный старым приложением, в новом (статус/логин) и привязку старым `TelegramLinkCode`.
- Гонки и повторные запросы (`tests/integration/auth_telegram/test_telegram_races.py`):
  - 10 параллельных `telegram-login` с одним подтверждённым кодом → ровно один успех и одна сессия, остальные отказ «Код устарел…»;
  - 10 параллельных `telegram-miniapp` с одним `telegramId` → одна строка `users`, все получают один `id`, нет unique violation наружу;
  - два одновременных `linkTelegram` одним кодом → один успех, второй stale;
  - два одновременных `upsertTelegramUser` для приглашённого организатора (его ник) → один аккаунт, `telegramId` один; при гонке с обычным Telegram — нет двух строк с одним `telegramId`;
  - повторное подтверждение кода до погашения (два разных Telegram) — зафиксировать фактическое поведение (перезапись) и отметить в открытых вопросах, если требуется запрет.
- Браузерные / визуальные:
  - не входят в 07 как реализация; сценарии `/login` (Telegram-кнопка, ожидание, ошибка, мобильный 375 px) и `/tg` (вход из Telegram, выбор теста/сайта, `to=`-редирект, `mustChangePassword`, `needsProfile`, `requestWriteAccess`) проверяются в тикетах 28/29 и E2E тикета 30. В 07 — ручная проверка в Telegram-клиенте/эмуляторе с подписанным initData.
- Ручная проверка:
  1. `uv run pytest tests/unit/auth/test_telegram_init_data.py tests/unit/auth/test_miniapp_entry.py tests/unit/auth/test_telegram_users.py tests/unit/bot tests/integration/auth_telegram tests/contract/telegram_*` — зелёные;
  2. В реальном боте: `/start` → кнопки теста/сайта; `/start login_<code>` → вопрос, «Да» → подтверждение, сайт входит; «Нет» → отмена; старые кнопки из истории сообщений работают;
  3. `/start link_<code>` из настроек/личного кабинета → Telegram привязан, повторный клик по той же ссылке → stale, `taken` при занятом Telegram;
  4. Открыть `/tg?screen=test` и `/tg?to=/cabinet/profile` из бота; проверить, что внешние `to=` отклоняются;
  5. Проверить, что `initData` старше 24 часов отклоняется, а подпись чужим токеном — нет.

## 12. Измеримые критерии приёмки

- [ ] Все пять маршрутов доступны по тем же путям/методам: `POST /api/auth/telegram-code` (`{code,expiresIn:300}`), `GET /api/auth/telegram-status` (`{done,expired}`), `POST /api/auth/telegram-login`, `POST /api/auth/telegram-miniapp`, `POST /api/telegram/link` (`{ok:true,link}`); контрактные тесты со старым приложением совпадают по статусам, JSON и текстам.
- [ ] `telegram-code` выдаёт 32-символьный base64url-код, живёт 5 минут, удаляет просроченные коды; `telegram-status` не раскрывает `userId`/`telegramId` и возвращает `expired:true` для отсутствующего/погашенного/просроченного кода.
- [ ] `confirmLoginCode` создаёт/находит пользователя по `telegramId`, не создаёт дублей, не затирает имя при повторном входе, обновляет `telegramUsername`; приглашённый организатор с совпадающим ником (case-insensitive) и ролью получает `telegramId`, кандидат без ролей — нет.
- [ ] `telegram-login` при подтверждённом коде создаёт сессию и аудит `auth.telegram_login`, гасит код условным `consumedAt IS NULL`; повторный/просроченный/пустой `userId` → «Код устарел. Получите новый.»; заблокированный → «Доступ закрыт. Если это ошибка — напишите организаторам.», код не гасится; два параллельных запроса дают ровно одну сессию.
- [ ] `telegram-miniapp` проверяет подпись по точной формуле (HMAC `WebAppData`/токен, сортировка пар, сравнение за постоянное время), отклоняет чужие подписи/подмену/возраст >24ч/будущее >60с/битый JSON/нечисловой `id`; при отсутствии `TELEGRAM_BOT_TOKEN` возвращает «Вход через Telegram сейчас недоступен.»; при успехе создаёт сессию, аудит `auth.telegram_miniapp`, новому пользователю ставит имя/фамилию/username из Telegram, существующему обновляет только username; `mustChangePassword`/`needsProfile` отражаются в `/api/session`.
- [ ] `POST /api/telegram/link` требует входа (иначе 403 `{ok:false,message:"Нужно войти."}`), проверяет наличие username бота и отсутствие привязки, создаёт код на 10 минут и ссылку `https://t.me/<bot>?start=link_<code>`; `linkTelegram` привязывает Telegram, гасит код, возвращает `taken` для чужого Telegram (код не гасится), `stale`/`blocked` по правилам; повторный `/start link_` → stale.
- [ ] Бот обрабатывает `/start` с пустым payload (точный текст приветствия + web_app-кнопки только на https), `login_<code>` (вопрос + кнопки «Да, это я»/«Нет»), callback `login:<code>` (успех/blocked/stale), `login_no`, `link_<code>` (успех/stale/taken/blocked); `/password` и `start=reset` продолжает работать через регистрацию 06; `setMyCommands` содержит все 7 команд с точными описаниями; чужие команды/`iv:`/`arrive:` не перехватываются (проверяется вместе с 19/20/15).
- [ ] `miniAppTarget`/`miniAppSitePath`/`testNextAction` совпадают с тестами исходника; внешние/зацикленные `to`, `/tg`, `//`, `\` и управляющие символы отклоняются; `/tg` сохраняет `initData` в `sha:tg-init-data`, запрашивает `requestWriteAccess` при `allows_write_to_pm === false` (клиент 28).
- [ ] Старые записи `telegram_login_codes`/`telegram_link_codes`, старые callback-кнопки `login:`/`login_no`, `/start login_*`/`link_*` и старые сессии работают после переключения; старый код, подтверждённый старым ботом, входит через новый `telegram-login`.
- [ ] Все POST отклоняют чужой Origin с 403 (05); ошибки валидации — 200 `{ok:false,message}`, непредвиденные — 500 с общим текстом; аудит `auth.telegram_login` и `auth.telegram_miniapp` пишется с `actorId`, `entityType:"user"`, `entityId`, `ip`, `userAgent`; `telegram/link`, код, подтверждение и привязка аудит не пишут (как в исходнике).
- [ ] Модульные тесты исходника перенесены и проходят; новые интеграционные, контрактные и race-тесты проходят на PostgreSQL 16; `uv run ruff check`, `uv run mypy`, `uv run pytest` (из тикета 01) — без ошибок.
- [ ] В `docs/INDEX.md` (интегратор) отражены зависимости 07→01,02,04,05,06 и 07→15,19,20,22,23,28,29,30; отсутствуют циклические импорты (07 не импортирует 15/19/20/22).

## 13. Артефакты и документация

- Код: `app/domain/auth/telegram_init_data.py`, `telegram_users.py`, `miniapp_entry.py`; `app/api/schemas/auth_telegram.py`; `app/api/routers/auth_telegram.py` (и `telegram_link.py`/аналог в структуре 01); `app/bot/entry.py`, `app/bot/main.py` (сборка бота и auth-обработчики); регистрация роутеров в `app/main.py`.
- Тесты: `tests/unit/auth/test_telegram_*.py`, `tests/unit/auth/test_miniapp_entry.py`, `tests/unit/bot/test_entry.py`, `tests/unit/bot/test_bot_auth_texts.py`, `tests/integration/auth_telegram/*`, `tests/contract/telegram_*`.
- Документация: описание контракта кодов/подписи/бот-кнопок в `docs/` (папка по решению 01); при необходимости — короткая памятка по совместимости старых кнопок; запись в `docs/INDEX.md` делает интегратор.
- Миграции Alembic не создаются.

## 14. Риски и открытые вопросы

- Риски:
  - Ошибка в формуле/сортировке `checkInitData` сломает вход Mini App; закрывается полным переносом тестов + вектором из Node и проверкой в реальном Telegram.
  - Порядок обработчиков aiogram: `login:` regex может перехватить `login_no` или другие callback'ы; использовать точные фильтры (`F.data == "login_no"` и `F.data.startswith("login:")` с корректным приоритетом) и тесты.
  - `setMyCommands`/`createBot` общий для многих тикетов; при параллельной реализации легко потерять `/password` или `parent_consent`. Зафиксировать точку сборки и список в этом тикете, остальным тикетам — только регистрация роутеров.
  - Запись `telegram_link_codes`/`telegram_login_codes` без транзакций с пользователем/сессией: при падении процесса возможны частичные состояния; рекомендуется объединять связанные изменения в одну транзакцию там, где это не меняет наблюдаемый контракт.
  - `secrets.token_urlsafe(24)` в Python даёт 32 символа без `=` (24 байта → 32 base64url), совпадает с Node `randomBytes(24).toString("base64url")`; проверить тестом длину/алфавит и отсутствие `=`/`+`/`/`.
  - Проверка `initData` в старом коде отклоняет `hash` не-шестнадцатеричной строкой? В `equalHex` `Buffer.from(a,"hex")`/`timingSafeEqual` при разной длине вернёт false; в Python нельзя допускать исключение `binascii`/`ValueError` — возвращать `bad_signature`.
- Открытые вопросы (требуют решения владельца/интегратора):
  1. **`GET /api/auth/telegram-status` без `code`**: в исходнике `query.parse` бросает ZodError (фактически ошибка 500 h3). В FastAPI сохранить 500-подобный ответ или отдавать 400/422? По умолчанию — воспроизвести фактический ответ, измеренный контрактным тестом; рекомендация — валидировать и отдавать 200/400 в едином формате после согласования (меняет контракт, требует решения).
  2. **Повторное подтверждение кода разными Telegram до погашения сайтом**: исходник перезаписывает `telegramId`/`userId` (кто последний нажал «Да»). Оставить как есть (код — секрет, живущий 5 минут) или запретить перезапись после первого подтверждения? По умолчанию — сохранить поведение исходника; вариант ужесточения — условный `UPDATE ... WHERE userId IS NULL`.
  3. **Несколько активных `link_`-кодов и перепривязка**: `/api/telegram/link` не гасит старые коды, `linkTelegram` не проверяет, что у пользователя уже есть *другой* `telegramId` (только `hasTelegram` при выдаче кода). Возможна перезапись привязки по старому коду или unique violation. Оставить как есть или гасить старые коды/запрещать перепривязку? По умолчанию — сохранить исходное поведение, зафиксировать тестом; ужесточение — отдельное решение.
  4. **Захват приглашённого организатора по `telegramUsername`**: сравнение без учёта регистра, только если у пользователя есть роль и `telegramId` пуст; при нескольких подходящих пользователях берётся первый без сортировки (Prisma `findFirst`). Зафиксировать детерминированный порядок (например, `createdAt asc, id asc`) или воспроизвести неопределённость? Рекомендуется детерминированный порядок с тестом; требует подтверждения, что не меняет ожидания.
  5. **Тексты ошибок валидации zod** для `code`/`initData` (пустая строка) в исходнике — стандартные английские сообщения zod («Too small: expected string to have >=1 characters» и т.п.) или локализованные через `zod-locale`? В исходнике есть `server/plugins/zod-locale.ts`; нужно проверить, применена ли русская локаль, и зафиксировать точные тексты контрактным тестом (не выдумывать перевод). Для FastAPI повторить фактические тексты старого приложения.
  6. **Хранение `initData` в sessionStorage и срок 24ч**: ключ `sha:tg-init-data` и проверка возраста — контракт клиента/сервера; при переходе на новую версию PWA старые записи sessionStorage должны читаться (тикет 28). Подтвердить, что ключ не переименовывается.

## 15. Чек-лист покрытия

- Маршруты API (метод + путь):
  - `POST /api/auth/telegram-code` — закрыт;
  - `GET /api/auth/telegram-status` — закрыт;
  - `POST /api/auth/telegram-login` — закрыт;
  - `POST /api/auth/telegram-miniapp` — закрыт;
  - `POST /api/telegram/link` — закрыт.
  - Вне тикета: `POST /api/auth/password-login` и `password-change`, `invite-*`, `logout`, `GET /api/session` — 06; `POST /api/admin/people/telegram` — 23.
- Публичные маршруты: не относятся (4 публичных маршрута вне `/api` — 24).
- Страницы:
  - `/tg` (`app/pages/tg.vue`) — контракт Mini App входа и клиентские правила; вёрстка/клиент — 28;
  - `/login` (`app/pages/login.vue`) в части Telegram-кнопки и `useTelegramLogin` — контракт; вёрстка — 28;
  - общие `app/utils/telegram.ts`, `app/plugins/telegram.client.ts`, ключ `sha:tg-init-data` — контракт; реализация — 28/27;
  - `app/pages/test.vue` (`testNextAction`) — контракт перехода; реализация — 25/28.
- Таблицы / enum: `telegram_login_codes`, `telegram_link_codes`, `users` (`telegramId`, `telegramUsername`, `firstName`, `lastName`, `status`, `isOwner`), `sessions`, `roles`, `user_roles`, `audit_logs`; enum `UserStatus`.
- Команды и callback-кнопки бота:
  - `/start` (приветствие, клавиатура входа; payloads `login_*`, `link_*`, `reset` — обработчик 06, `parent_consent` — 15);
  - callback `login:<code>`, `login_no`;
  - inline-кнопки «Да, это я», «Нет», «Пройти тест про ША» (`web_app`), «Сайт / личный кабинет» (`web_app`), «Собеседования — меню мастера» (`iv:menu`, добавляет 19);
  - `setMyCommands` (7 команд: `start`, `help`, `today`, `tomorrow`, `interviews`, `cancel`, `password`; реализации команд 19/06 подключаются).
- Задания worker: не относятся (вход/привязка синхронны; уведомления — 21).
- Скрипты: собственных нет; `scripts/import-bot-test.ts`, `demo-applications.ts`, `loadtest-seed.ts` — тикеты 03/30.
- Тесты-источники: `lib/auth/telegram-init-data.test.ts`, `lib/auth/telegram-users.test.ts`, `lib/auth/miniapp-entry.test.ts`, `bot/entry.test.ts`; косвенно `lib/auth/actor.test.ts` (05/06), `server/api/cabinet/test/submit.test.ts`.

## 16. Оценка

Ориентир: 3–4 человеко-дня. Основные риски по срокам: точная реализация `checkInitData` (HMAC/сортировка/валидация), общая сборка `create_bot` с другими тикетами, аккуратные aiogram-фильтры callback'ов и контрактные тесты против старого приложения. Бот-тексты объёмные, но механические; основная сложность — не сломать совместимость старых кнопок и не создать циклов зависимостей между бот-тикетами.
