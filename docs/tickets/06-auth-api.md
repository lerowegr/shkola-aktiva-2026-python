# 06 — API входа по паролю и логину, приглашения, временный пароль, обязательная смена, выход и `/api/session`

## 1. Цель и результат

В Python-версии работают все способы входа без Telegram: вход по почте или логину и паролю, вход по временному паролю из бота с обязательной сменой, приём приглашения организатора, смена пароля, выход и `GET /api/session`. Поведение, тексты ошибок, cookie, коды ответов, scrypt-хеши и аудит совпадают с исходным Nuxt-приложением; старые пароли, приглашения и сессии продолжают работать. Контрактные тесты старого и нового приложения на общей копии данных проходят.

## 2. Источник в старом проекте

- Маршруты API:
  - `POST /api/auth/password-login` — `server/api/auth/password-login.post.ts`;
  - `POST /api/auth/password-change` — `server/api/auth/password-change.post.ts`;
  - `GET /api/auth/invite-check` — `server/api/auth/invite-check.get.ts`;
  - `POST /api/auth/invite-accept` — `server/api/auth/invite-accept.post.ts`;
  - `POST /api/auth/logout` — `server/api/auth/logout.post.ts`;
  - `GET /api/session` — `server/api/session.get.ts`.
- Публичные HTTP-маршруты: не относятся. Публичные вне `/api` маршруты (`/robots.txt`, `/sitemap.xml`, `/llms.txt`, `/media/site/...`) принадлежат тикету 24; анонимными являются только перечисленные `/api/auth/*` и `GET /api/session`.
- Серверные утилиты:
  - `server/utils/session.ts`: `useSecureCookies`, `startSession`, `endSession`, `currentUser`, `requirePermission`, `requireSignedIn`, `requireProfile`, `requireUser`;
  - `server/utils/action.ts`: `defineAction` (разбор через zod, 200 при ошибке валидации, 403 при `ForbiddenError`, 500 с общим текстом);
  - `server/utils/audit.ts`: `audit(event, params)`;
  - `server/utils/request-meta.ts`: `requestMeta`;
  - `server/middleware/origin.ts` (проверка Origin для всех небезопасных методов; реализуется в тикете 05, но обязательна для всех POST этого тикета).
- Модули `lib`:
  - `lib/auth/actor.ts`: `loadUser`, `displayName`, `ForbiddenError`;
  - `lib/auth/password.ts`: `hashPassword`, `verifyPassword`, `needsRehash`, константы `COST=14`, `BLOCK_SIZE=8`, `PARALLEL=1`, `KEY_LENGTH=64`, `SALT_LENGTH=16`;
  - `lib/auth/password-rules.ts`: `passwordProblem`, `MIN_LENGTH=8`, `MAX_LENGTH=128`, список `OBVIOUS`;
  - `lib/auth/login.ts`: `normalizeLogin`, `loginProblem`, `loginKind`, `LOGIN_MIN=3`, `LOGIN_MAX=32`;
  - `lib/auth/email.ts`: `normalizeEmail`;
  - `lib/auth/invite.ts`: `INVITE_TTL_DAYS=7`, `createInvite`, `checkInvite`, `acceptInvite`;
  - `lib/auth/temp-password.ts`: `TEMP_PASSWORD_HOURS=24`, `issueTempPassword`, `tempPasswordMatches`;
  - `lib/auth/throttle.ts`: `MAX_ATTEMPTS=5`, `WINDOW_MINUTES=15`, `checkThrottle`, `recordMiss`, `clearMisses`, `forgetOldAttempts`;
  - `lib/permissions.ts`: `can`, `canAny`, `canGrantRole` (используется `loadUser`/`requirePermission`);
  - `lib/audit.ts`: `writeAudit`.
- Таблицы и enum:
  - `users` (`id`, `email`, `login`, `passwordHash`, `tempPasswordHash`, `tempPasswordExpiresAt`, `mustChangePassword`, `passwordSetAt`, `status`, `isOwner`, `createdAt`, `updatedAt`);
  - `sessions` (`id`, `sessionToken`, `userId`, `expires`, `createdAt`);
  - `login_attempts` (`id`, `email`, `ip`, `createdAt`);
  - `staff_invites` (`id`, `tokenHash`, `userId`, `createdById`, `expiresAt`, `usedAt`, `createdAt`);
  - `audit_logs` (`actorId`, `action`, `entityType`, `entityId`, `meta`, `ip`, `userAgent`, `createdAt`);
  - `roles`, `user_roles` (чтение прав в `loadUser`);
  - enum `UserStatus` (`ACTIVE`, `BLOCKED`).
  - Модель `EmailLoginCode` в схеме есть, но в исходном коде маршрутов/сервисов входа по коду почты нет — не реализовывать (см. открытые вопросы).
- Страницы и компоненты (контракт; вёрстка — тикет 28):
  - `app/pages/login.vue`, `app/pages/password.vue`, `app/pages/invite/[token].vue`;
  - `app/composables/useAction.ts`, `app/composables/useSession.ts`, `app/middleware/auth.global.ts`, `app/components/app/Header.vue` (кнопка выхода `signOut`).
- Бот / worker / скрипты:
  - бот: `bot/main.ts` — команда `/password`, обработчик `start=reset`, функция `sendTempPassword`, регистрация `/password` в `setMyCommands` с описанием «Забыли пароль — временный на 24 часа»; ссылка `https://t.me/<bot>?start=reset` формируется на странице входа;
  - worker: не относится (выдача временного пароля идёт в боте напрямую, уборка `login_attempts` — попутно в `password-login`);
  - скрипты: `scripts/set-password.ts` (выдача пароля человеку) — переносится в тикете 03; в этом тикете проверяется совместимость созданного им хеша.
- Существующие тесты:
  - `lib/auth/password.test.ts`, `lib/auth/password-rules.test.ts`, `lib/auth/login.test.ts`, `lib/auth/invite.test.ts`, `lib/auth/temp-password.test.ts`, `lib/auth/actor.test.ts`, `lib/auth/origin.test.ts` (последний относится к 05);
  - API-тестов на маршруты `server/api/auth/*` в исходнике нет; контрактные тесты создаются в этом тикете.

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

Все POST-маршруты ниже проходят через `defineAction`: тело читается как JSON (`readBody`, при ошибке чтения — `{}`), валидируется zod; ошибка валидации — HTTP 200 `{ ok: false, message }`, где `message` — первый issue zod или `"Проверьте поля"`. Все POST обязаны проходить проверку Origin из тикета 05 (небезопасные методы; при чужом Origin — 403 `"Запрос пришёл с чужого сайта и отклонён."`).

**`POST /api/auth/password-login`**
- Тело: `{ email: string (trim, min 1, "Введите почту или логин."), password: string (min 1, "Введите пароль.") }`. Максимальная длина пароля/логина в этой схеме не ограничена.
- `loginKind(email)` — содержит ли строка `@`: почта или логин.
- Ключ лимита и поиска:
  - почта: `normalizeEmail(email)` = `trim().toLowerCase()`;
  - логин: строка ключа `login:${normalizeLogin(email)}`, где `normalizeLogin` = `trim().toLowerCase()`; поиск пользователя по `users.login = normalizeLogin(email)`.
- `ip`: первый элемент `x-forwarded-for` до запятой (trim), иначе IP запроса, иначе `null`.
- Шаги:
  1. `forgetOldAttempts()` — удалить `login_attempts` с `createdAt < now - 24h`.
  2. `checkThrottle(key)` — выбрать попытки `email = key`, `createdAt >= now - 15min`, сортировка по `createdAt asc`. Если попыток `< 5`: `{blocked:false, left: 5 - count, minutes:0}`. Иначе `blocked:true, left:0`, `minutes = max(1, ceil((oldest + 15min - now) / 60000))`.
  3. Если `blocked` — HTTP **429**, `{ ok: false, message: "Слишком много попыток. Попробуйте через N мин." }`.
  4. Найти пользователя по почте или логину, выбрать `id, passwordHash, tempPasswordHash, tempPasswordExpiresAt, status`.
  5. Всегда вычислить `verifyPassword(password, user?.passwordHash ?? ABSENT)`, где `ABSENT = "scrypt$14$8$1$AAAAAAAAAAAAAAAAAAAAAA==$" + "A"*...` (ровно строка из исходника; стоимость 14, r=8, p=1, 16-байтовая соль и 64-байтовый ключ из нулей в base64). Это выравнивает время ответа для несуществующих адресов.
  6. `temporary = !ok && user ? tempPasswordMatches(user, password) : false`.
  7. Если `(!ok && !temporary) || !user`:
     - `recordMiss(key, ip)` — вставка строки в `login_attempts` (`email = key`);
     - повторно `checkThrottle(key)`;
     - если `after.left === 0`: HTTP 200 `{ ok: false, message: "Логин или пароль не подходят, и попытки закончились. Подождите 15 минут или войдите через Telegram." }`;
     - иначе `{ ok: false, message: after.left <= 2 ? `${MISS} Осталось попыток: ${after.left}.` : MISS }`, где `MISS = "Логин или пароль не подходят. Организаторам пароль задаётся по ссылке-приглашению."`.
  8. Если пользователь найден и пароль/временный пароль верен, но `status === "BLOCKED"` — HTTP 200 `{ ok: false, message: "Доступ закрыт. Если это ошибка — напишите главному организатору." }`; попытки не очищаются, сессия не создаётся.
  9. Успех: `clearMisses(key)` (удалить все попытки по ключу); если `ok && needsRehash(passwordHash)` — пересчитать `passwordHash` новым scrypt тем же паролем; если `temporary` — установить `mustChangePassword = true`; `startSession(event, user.id)`; аудит `auth.password_login` (см. 3.4); ответ `{ ok: true, message: "Здравствуйте!" }`.
- Временный пароль действует 24 часа, не заменяет постоянный `passwordHash`; при входе временным выставляется `mustChangePassword = true`; постоянный пароль продолжает работать.

**`POST /api/auth/password-change`**
- Требует `requireSignedIn` (любой вошедший; `mustChangePassword` не блокирует сам этот маршрут).
- Тело: `{ password: string.max(256), repeat: string.max(256) }`.
- Проверки по порядку:
  1. `passwordProblem(body.password, { email: row.email })`;
  2. если `row.login` есть и `body.password.toLowerCase().includes(row.login)` — `{ ok:false, field:"password", message:"Пароль повторяет логин — его угадают с первой попытки." }`;
  3. `body.repeat !== body.password` — `{ ok:false, field:"repeat", message:"Пароли не совпадают." }`.
- При ошибке `passwordProblem` ответ `{ ok:false, field:"password", message: problem }` (HTTP 200).
- Успех: обновить `users`: `passwordHash = hashPassword(password)`, `passwordSetAt = now`, `tempPasswordHash = null`, `tempPasswordExpiresAt = null`, `mustChangePassword = false`; аудит `auth.password_change`; ответ `{ ok:true, message:"Пароль сохранён." }`.

**`GET /api/auth/invite-check?token=...`**
- Query: `token: string.min(1)`. Если query невалиден — HTTP 200 `{ ok:false, message:"Приглашение не найдено. Проверьте, что ссылка скопирована целиком." }` (без исключения).
- `checkInvite(token)`: `tokenHash = sha256(token)` hex; найти `staff_invites` по `tokenHash` с пользователем (`email`, `firstName`, `lastName`, `status`).
  - нет записи или `user.status === "BLOCKED"` → `not_found`;
  - `usedAt !== null` → `used`;
  - `expiresAt <= now` → `expired`;
  - иначе `{ ok:true, userId, email, name }`, где `name = [firstName, lastName].filter(Boolean).join(" ") || null`.
- Ответы с HTTP 200:
  - `{ ok:true, email, name }`;
  - `not_found`: `{ ok:false, message:"Приглашение не найдено. Проверьте, что ссылка скопирована целиком." }`;
  - `used`: `{ ok:false, message:"По этой ссылке пароль уже задан. Войдите на странице входа или попросите новое приглашение." }`;
  - `expired`: `{ ok:false, message:"Приглашение устарело — оно действует неделю. Попросите новое у главного организатора." }`.

**`POST /api/auth/invite-accept`**
- Тело: `{ token: string.min(1), password: string.min(1, "Придумайте пароль.") }`.
- `acceptInvite(token, password)`:
  1. `checkInvite(token)` — при отказе вернуть причину;
  2. `passwordProblem(password, { email: check.email })` — при проблеме `{ ok:false, reason:"weak", message }`;
  3. `hashPassword(password)`;
  4. условно погасить приглашение: `UPDATE staff_invites SET usedAt = now WHERE tokenHash = ? AND usedAt IS NULL`; если затронуто 0 строк — `used` (защита от одновременного второго принятия);
  5. обновить `users`: `passwordHash`, `passwordSetAt = now`.
- Ответы маршрута:
  - `weak` → `{ ok:false, message }` с текстом `passwordProblem`;
  - `not_found` → `{ ok:false, message:"Приглашение не найдено. Проверьте, что ссылка скопирована целиком." }`;
  - `used` → `{ ok:false, message:"По этой ссылке пароль уже задан. Войдите на странице входа." }`;
  - `expired` → `{ ok:false, message:"Приглашение устарело. Попросите новое у главного организатора." }`;
  - успех: `startSession(event, result.userId)`, аудит `invite.accept` (`actorId=result.userId`, `entityType="user"`, `entityId=result.userId`), ответ `{ ok:true, message:"Пароль задан. Добро пожаловать!" }`.
- `createInvite(userId, createdById)` — сервис для тикета 23 (`POST /api/staff/invites`, `POST /api/admin/people/invite`): токен `randomBytes(32).toString("base64url")`, в БД только `sha256(token)` hex; в одной транзакции все неиспользованные приглашения пользователя (`usedAt IS NULL`) гасятся `usedAt = now`, затем создаётся новое с `expiresAt = now + 7 дней`, `createdById`. Возвращает `{ token }`.

**`POST /api/auth/logout`**
- Без схемы и без требования входа. `endSession`: прочитать cookie `__Secure-sha_session` или `sha_session`; если токен есть — удалить строку `sessions` с этим `sessionToken` (`deleteMany`); удалить обе cookie `sha_session` и `__Secure-sha_session` с `path="/"` (`__Secure-` — с `secure=true`); очистить контекст пользователя запроса. Ответ всегда `{ ok:true }`, HTTP 200. Аудит не пишется. Повторный вызов идемпотентен.

**`GET /api/session`**
- Без обязательного входа. Возвращает HTTP 200 `{ user: CurrentUser | null }`.
- `CurrentUser` (из `lib/auth/actor.ts`): `id`, `email`, `firstName`, `lastName`, `name` (`displayName`: `firstName lastName` через пробел, иначе `@telegramUsername`, иначе `email`, иначе `"Без имени"`), `telegramUsername`, `hasTelegram`, `avatar` (`"/api/avatars/<avatarKey>"` или `null`), `status`, `isOwner`, `isActive`, `permissions` (уникальные права всех ролей), `isStaff` (`isOwner || permissions.length > 0`), `needsProfile` (`!(isOwner || permissions.length > 0) && onboardedAt === null`), `mustChangePassword`.
- Сессия читается из БД по cookie; если `expires <= now` — пользователь `null`; если пользователь `BLOCKED` — `null`; кешируется в контексте запроса (`event.context.appUser`) на время запроса. Старые строки `sessions` и старые cookie `sha_session`/`__Secure-sha_session` принимаются.

**`startSession(event, userId)`** (общий контракт с тикетом 05, используется 06 и 07):
- `secure = APP_URL.startsWith("https://")` (в исходнике `NUXT_PUBLIC_APP_URL`).
- Токен `randomBytes(32).toString("base64url")`; `expires = now + 30 дней`; вставка в `sessions` (`sessionToken` уникален, `userId`, `expires`).
- Cookie: имя `__Secure-sha_session` при `secure`, иначе `sha_session`; атрибуты `HttpOnly`, `Path=/`, `SameSite=None` при `secure` и `SameSite=Lax` иначе, `Secure` при `secure`, `Expires` = срок сессии. Ответ не содержит токен в теле.

### 3.2 Выход и ошибки

- Ошибки `defineAction`:
  - валидация zod: HTTP 200 `{ "ok": false, "message": "…" }`;
  - `ForbiddenError` (в том числе `requireSignedIn`): HTTP 403 `{ "ok": false, "message": "…" }`;
  - `mustChangePassword` в `requirePermission`/`requireProfile`: `ForbiddenError("Сначала задайте свой пароль вместо временного.")`;
  - непредвиденная ошибка: HTTP 500 `{ "ok": false, "message": "Не получилось. Попробуйте ещё раз или обновите страницу." }`, подробности только в лог (`console.error`).
- `GET /api/session` всегда 200 (включая анонимного пользователя `{user:null}`); `CurrentUser` сериализуется с полями в camelCase, дат в нём нет.
- `password-login` — HTTP 429 только при уже превышенном лимите на входе; пятая неудачная попытка возвращает HTTP 200 с текстом про закончившиеся попытки.
- Даты в JSON (если появятся в других полях) — в формате Nuxt/JS ISO-8601 UTC (`2026-10-16T10:00:00.000Z`), см. тикет 04.
- Cookie в ответах `password-login`, `password-change` (сессия уже есть, cookie не меняется), `invite-accept`, `telegram-*` — только `startSession` ставит cookie; `logout` удаляет обе.

### 3.3 Права и условия доступа

- Анонимные маршруты: `POST /api/auth/password-login`, `POST /api/auth/telegram-*` (тикет 07), `GET /api/auth/invite-check`, `POST /api/auth/invite-accept`, `POST /api/auth/logout`, `GET /api/session`.
- `POST /api/auth/password-change`: `requireSignedIn` — любой вошедший пользователь (включая `mustChangePassword=true` и кандидата без знакомства); заблокированный пользователь не имеет сессии (05), поэтому получает 403 `"Нужно войти."`.
- `login_attempts` и лимит считаются по введённому ключу (`email` или `login:<логин>`) — не по IP; IP только сохраняется в `ip`.
- Заблокированный (`status = BLOCKED`): вход по паролю/временному/Telegram запрещён; существующие сессии недействительны через `currentUser` (05); выдача приглашения/принятие приглашения заблокированным невозможна (`checkInvite` → `not_found`).
- Приглашение: только владелец хеша токена; одноразовое; последнее созданное гасит предыдущие неиспользованные; срок 7 дней.
- Владелец не обходит ограничения этого тикета: временный пароль и смена пароля работают по общим правилам.

### 3.4 Побочные эффекты и аудит

- `password-login`: `login_attempts` (создание при промахе, удаление по ключу при успехе, попутное удаление старше 24ч); при успехе — `sessions` (новая строка), при необходимости — обновление `users.passwordHash`, `users.mustChangePassword`; аудит `audit_logs`:
  - `action: "auth.password_login"`, `actorId: user.id`, `entityType: "user"`, `entityId: user.id`, `meta: { temporary: boolean }`, `ip`, `userAgent` (из запроса).
- `password-change`: обновление `users` (хеш, `passwordSetAt`, очистка временного пароля, сброс `mustChangePassword`); аудит `action: "auth.password_change"`, `actorId: user.id`, `entityType: "user"`, `entityId: user.id`, `meta` отсутствует, `ip`, `userAgent`.
- `invite-accept`: условное обновление `staff_invites` (`usedAt`), обновление `users` (`passwordHash`, `passwordSetAt`), создание `sessions`, аудит `action: "invite.accept"`, `actorId: user.id`, `entityType: "user"`, `entityId: user.id`, `ip`, `userAgent`.
- `invite-check`, `logout`, `session`: запись в БД не создаётся; `logout` удаляет строку сессии. Аудита нет.
- Временный пароль (`issueTempPassword`, вызывается из бота): обновление `users.tempPasswordHash` и `tempPasswordExpiresAt`; аудит `action: "auth.temp_password"`, `actorId: user.id`, `entityType: "user"`, `entityId: user.id`, `meta: { via: "telegram" }`; `ip`/`userAgent` не заполняются (фоновый вызов бота).
- Уведомления не создаются и в очередь доставок не ставятся.

## 4. Входит в объём

1. Пакет/модули паролей, правил пароля, логина, нормализации почты, приглашений, временного пароля и троттлинга с точными сигнатурами и текстами.
2. Маршруты `password-login`, `password-change`, `invite-check`, `invite-accept`, `logout`, `/api/session` в FastAPI с сохранением путей, методов, схем и кодов ответов.
3. Сервис `createInvite` для использования тикетом 23 и полный контракт `checkInvite`/`acceptInvite`.
4. Поддержка входа временным паролем из бота и обязательной смены (`mustChangePassword`), включая очистку временного пароля при смене.
5. Бот-команда `/password`, `start=reset` и точные тексты/кнопка перехода на сайт (регистрируется в общем боте; тикет 07 подключает регистратор).
6. Совместимая проверка старых scrypt-хешей, пересчёт при старых параметрах, постоянное по времени сравнение, фиктивная проверка `ABSENT`.
7. Тесты: перенос модульных тестов, интеграционные на PostgreSQL 16, контрактные со старым Nuxt, проверка гонок приглашения и троттлинга.
8. Аудит всех перечисленных действий с `ip`/`userAgent` из запроса.

## 5. Не входит в объём

- Telegram-вход по коду, Mini App `initData`, привязка Telegram — тикет 07.
- Страницы `/login`, `/password`, `/invite/[token]` (вёрстка, Vue-острова/формы) — тикет 28; здесь только серверные контракты и требования к ним.
- Выдача приглашений администраторами (`POST /api/staff/invites`, `POST /api/admin/people/invite`) — тикет 23; здесь только сервис `createInvite`.
- Создание/изменение ролей и прав, `loadUser`/`can()`/сессии/Origin/аудит как инфраструктура — тикет 05.
- Рассылка уведомлений и очередь доставок — тикет 21.
- Скрипт `scripts/set-password.ts` — тикет 03 (диспозиция скриптов); здесь проверяется совместимость формата хеша.
- Вход по одноразовому коду на почту (`EmailLoginCode`) — в исходнике отсутствует; не переносится.
- Публичные `/robots.txt`, `/sitemap.xml`, `/llms.txt`, `/media/site/...` — тикет 24.

## 6. Зависимости

- Требует:
  - **01** — структура репозитория, Python-каркас, настройки запуска тестов;
  - **02** — SQLAlchemy-модели `users`, `sessions`, `login_attempts`, `staff_invites`, `audit_logs`, `roles`, `user_roles`, enum `UserStatus`;
  - **04** — конфигурация (`APP_URL`), engine/Session/Unit of Work, `defineAction` с кодами 200/403/500, ошибки, сериализация дат, request meta;
  - **05** — совместимый scrypt (`hash_password`, `verify_password`, `needs_rehash`), `startSession`/`endSession`/`currentUser`, `requireSignedIn`/`requirePermission`/`requireProfile`/`requireUser`, `loadUser`, `can()`, Origin/CSRF, `writeAudit`/`audit`.
- Даёт другим тикетам:
  - **07** — общие маршруты входа/сессии и регистрацию бот-команды `/password`/`start=reset` (07 подключает их в общем боте);
  - **08** — `passwordProblem`, `hashPassword`, `normalizeLogin`, `loginProblem`, `normalizeEmail` для знакомства и смены пароля;
  - **23** — `createInvite`, `checkInvite`/`acceptInvite` и контракт приглашений;
  - **28** — контракты страниц входа, пароля, приглашения и выхода;
  - **30** — контрактные тесты и совместимость старых паролей/сессий.
- Циклов нет: 06 зависит только от 01/02/04/05; все перечисленные потребители идут после 06.

## 7. Пошаговый план реализации

Пути ниже — предлагаемая раскладка Python-пакета `app/` по слоям из README и плана; точный префикс и имена общих модулей фиксирует тикет 01/04/05, при расхождении сохраняются перечисленные функции и контракты.

1. `app/domain/auth/password.py` — перенести `hash_password`, `verify_password`, `needs_rehash`, константы; реализовать `ABSENT_PASSWORD_HASH`; использовать стандартный `hashlib.scrypt` с `n=2**cost, r=block_size, p=parallel, dklen=expected_len` и `maxmem` как в Node; NFKC-нормализация, Base64-соль/ключ, `hmac.compare_digest`; проверка формата (6 частей, `scrypt`, cost 12..20, целые r/p).
2. `app/domain/auth/password_rules.py` — `MIN_LENGTH`, `MAX_LENGTH`, `OBVIOUS` (полный список из исходника), `password_problem(plain, email=None, name=None)` с точными текстами и порядком проверок.
3. `app/domain/auth/login.py` и `app/domain/auth/email.py` — `normalize_login`, `login_problem`, `login_kind`, `normalize_email`.
4. `app/domain/auth/session.py` (или в `app/security/session.py`, если так решит 05) — обёртки над `startSession`/`endSession` для FastAPI Response: чтение cookie `__Secure-sha_session` → `sha_session`, установка/удаление обеих cookie с точными атрибутами, запись `sessions`, `DELETE` по токену. Не дублировать модель `Session`, если 05 уже её реализовал.
5. `app/domain/auth/invite.py` — `INVITE_TTL_DAYS`, `hash_token`, `create_invite`, `check_invite`, `accept_invite`; типы результата `InviteCheck`/`AcceptResult`; для `accept_invite` использовать условный `UPDATE ... WHERE tokenHash=:h AND usedAt IS NULL RETURNING id`.
6. `app/domain/auth/temp_password.py` — `TEMP_PASSWORD_HOURS`, алфавит `abcdefghjkmnpqrstuvwxyz23456789`, `issue_temp_password(telegram_id, now)`, `temp_password_matches`; вызов `write_audit` с `via=telegram`; возврат `IssueResult` (`no_account`/`no_credentials`/`blocked`/успех).
7. `app/domain/auth/throttle.py` — `MAX_ATTEMPTS=5`, `WINDOW_MINUTES=15`, `check_throttle`, `record_miss`, `clear_misses`, `forget_old_attempts` с окном по `createdAt`, расчётом `minutes` от самой старой попытки.
8. `app/api/schemas/auth.py` — Pydantic-модели с сообщениями zod (см. 3.1); учесть, что Pydantic по умолчанию даёт свои тексты — задать кастомные валидаторы сообщений или маппинг кодов ошибок, чтобы вернуть точные русские тексты.
9. `app/api/routers/auth.py`:
   - `POST /api/auth/password-login`;
   - `POST /api/auth/password-change`;
   - `GET /api/auth/invite-check` (невалидный query не роняет 500, а возвращает `ok:false` с текстом `not_found`; в исходнике использован `safeParse`);
   - `POST /api/auth/invite-accept`;
   - `POST /api/auth/logout` (без обязательной авторизации, всегда `{ok:true}`);
   - перенести `GET /api/session` в `app/api/routers/session.py` и подключить в `app/main.py`.
10. Обёртка действий: использовать `define_action` из тикета 04; для `password-login` и других маршрутов проверить, что `ForbiddenError` → 403, неожиданная ошибка → 500 с общим текстом, ошибка валидации → 200.
11. Бот (`app/bot/auth_password.py`): `send_temp_password(ctx)` и регистратор `register_password_bot(router/bot)` с командой `password` и payload `reset`; использовать `asyncio.to_thread` для вызовов БД/хеширования; тексты 1:1 из `bot/main.ts`; часовой пояс `Europe/Moscow`, формат даты `д MMMM, HH:mm`; URL-кнопка «Открыть сайт» только при `APP_URL.startswith("https://")`. Зарегистрировать команду в общем списке `setMyCommands` (интеграция с тикетом 07).
12. Подключить роутеры в `app/main.py` (или точке сборки из 04); убедиться, что middleware Origin (05) применяется к новым POST-маршрутам до обработчиков (включая `logout` и анонимные).
13. Перенести модульные тесты в `tests/unit/auth/` и добавить интеграционные/контрактные тесты по разделу 11; настроить фикстуры фиксированного времени (`now`) для троттлинга, приглашений и временного пароля.
14. Добавить фикстуры/утилиты в `tests/conftest.py` только в рамках, согласованных с тикетами 01/02 (не менять чужие файлы без необходимости; если общие фикстуры отсутствуют — локальные в `tests/unit/auth/conftest.py`).

## 8. Схема данных и Alembic

Изменения схемы не требуются. Все таблицы и колонки уже входят в baseline тикета 02 (в том числе поля из Prisma-миграций `20261006010528_profile_nicknames`, `20261009001131_user_onboarding`, `20261009004007_rename_consent`, `20261016094859_user_login`, `20261016100849_temp_password`). Используются существующие физические имена: `"users"`, `"sessions"`, `"login_attempts"`, `"staff_invites"`, `"audit_logs"`, `"roles"`, `"user_roles"`, enum `"UserStatus"`. Новых ревизий Alembic в тикете нет; `alembic stamp baseline` и проверка эквивалентности — тикеты 02/03. DML миграций, относящийся к пользователям (`seq` в `20261006010528_profile_nicknames`), воспроизводится тикетом 03 и проверяется им; тикет 06 читает/пишет только готовые поля.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- `password-login`:
  - в исходнике `checkThrottle` и `recordMiss` — отдельные запросы без общей транзакции и блокировки; при одновременных неверных попытках возможен пропуск сверх лимита (несколько запросов успевают увидеть `< 5` до вставки). Сохранить счётчик в БД (`login_attempts`), уборку старше 24 часов; вопросы ужесточения — в разделе 14. Тест фиксирует последовательное поведение: 5 промахов, затем 429; успешный вход очищает промахи.
  - `clearMisses` удаляет все строки по ключу; `forgetOldAttempts` удаляет старше 24 часов по всем ключам.
  - При успехе создание сессии и обновление пользователя (`mustChangePassword`, rehash) — отдельные операции; в FastAPI допустимо выполнить их в одной транзакции с сессией, если сохраняется наблюдаемый результат; при ошибке создания сессии пользовательские изменения не должны приводить к частичному входу (рекомендуется одна транзакция на успешное обновление + вставку сессии).
- `invite-accept`: ключевая защита — условный `UPDATE staff_invites ... WHERE tokenHash = :h AND usedAt IS NULL`; при `rowcount = 0` вернуть `used`. В исходнике обновление пользователя выполняется после погашения приглашения вне одной транзакции; в Python рекомендуется обернуть погашение и обновление пароля в одну транзакцию с проверкой rowcount, чтобы падение между шагами не «сжигало» приглашение. Два одновременных принятия: ровно одно задаёт пароль, второе получает `used`.
- `createInvite`: одна транзакция: `UPDATE staff_invites SET usedAt=now WHERE userId=:id AND usedAt IS NULL`, затем `INSERT` нового приглашения; уникальность `tokenHash`. Два одновременных вызова создадут два приглашения, но оба погасят предыдущие; допустимое поведение как в исходнике.
- `password-change`: одно обновление `users`; при одновременных сменах побеждает последняя. Очистка временного пароля и сброс `mustChangePassword` происходят в той же строке.
- `logout`: `DELETE FROM sessions WHERE sessionToken=:token`; идемпотентно; повторный вызов возвращает `{ok:true}`.
- `GET /api/session`: чтение без транзакционных изменений; при каждом запросе (если нет кеша контекста) читается `sessions` + `loadUser`.
- Advisory-блокировки, `FOR UPDATE`/`FOR SHARE` в этом тикете не используются.
- Идемпотентность: `invite-accept` и `password-login` не идемпотентны по сессии (каждый успешный вызов создаёт новую сессию); `logout` идемпотентен; повторный `invite-check` не меняет данные.

## 10. Интерфейс, PWA, Telegram

- Страницы `/login`, `/password`, `/invite/[token]` реализуются в тикете 28; серверный контракт для них:
  - `/login`: форма «Логин или почта» + «Пароль», ссылка «Забыли пароль?» на `https://t.me/<TELEGRAM_BOT_USERNAME>?start=reset` (если username задан), вывод сообщения `password-login.result.message`; при `{ok:true}` — `GET /api/session` и переход в `/staff` для организатора или `/cabinet` для кандидата (с учётом `?from=` только внутреннего пути, не начинающегося с `//`); редирект на `/password` при `mustChangePassword` через глобальную проверку (28);
  - `/password`: показывает предупреждение про временный пароль при `user.mustChangePassword`, поля «Новый пароль — от 8 знаков» и «Пароль ещё раз», клиентская проверка `passwordProblem`, вывод ошибок по `field` (`password`/`repeat`) и общего `message`, при успехе — обновление сессии и переход по правам; при отсутствии сессии — на `/login`;
  - `/invite/[token]`: запрос `GET /api/auth/invite-check?token=...`, при `ok:true` показывает имя и почту, форма пароля с подсказкой `passwordProblem` и проверкой совпадения, при успехе `POST /api/auth/invite-accept`, перечитывает сессию и ведёт в `/staff`; при отказе — «Ссылка не работает» с сообщением сервера и кнопкой на `/login`; скрытое readonly поле `type="email"` с почтой для автозаполнения.
- Требования к вёрстке (реализуются в 28): мобильный вид 375 px, `min-height` кнопок не меньше 40–44 px, `aria-live="polite"` для сообщений, подписи полей, состояния загрузки (`pending`) и ошибок сети «Нет связи с сайтом. Проверьте интернет.». PWA/service worker в этом тикете не меняются (тикет 27); офлайн-поведение форм — на усмотрение 27/28, сервер ошибок сети не отдаёт.
- Telegram:
  - `/password` (только личные сообщения; в группах игнорируется): `issueTempPassword(String(ctx.from.id))`; ответы:
    - нет аккаунта: `Аккаунта с этим Telegram пока нет. Зарегистрируйтесь через Telegram на сайте: {APP_URL}/login`;
    - нет логина/почты: `У вас ещё нет логина и пароля — их задают при знакомстве на сайте. Войдите через Telegram: {APP_URL}/login`;
    - заблокирован: `Доступ закрыт. Если это ошибка — напишите организаторам.`;
    - успех: `Временный пароль: {password}\nПочта|Логин: {signIn}\n\nДействует до {until} (МСК). Войдите на сайте во вкладке «Организаторам|Участникам» — сразу после входа сайт попросит придумать новый пароль.\n\nЕсли пароль просили не вы — ничего не делайте: старый пароль продолжает работать.`;
    - `until` — дата по Москве в формате `d MMMM, HH:mm` (например, `16 октября, 13:05`); `staff = isOwner || есть роль хотя бы с одним правом`; inline URL-кнопка «Открыть сайт» на `{APP_URL}/login` только при https.
  - `start=reset` вызывает тот же `sendTempPassword`.
  - Команда `/password` в меню бота: описание `Забыли пароль — временный на 24 часа` (полный список команд собирает тикет 07/19; не потерять).
  - Mini App/`/tg` не относится к 06 (07/28).

## 11. Тесты

- Модульные (`tests/unit/auth/`):
  - `test_password.py`: перенос `lib/auth/password.test.ts` — верный/неверный пароль, разные соли, различие `ё`/`е`, мусор/null/неверный формат, cost вне 12..20 отвергается, старый хеш cost=16 принимается и `needs_rehash=true`, новый хеш `scrypt$14$8$1$...`, `needs_rehash=false`, NFKC-нормализация; фиксированный вектор хеша, сгенерированный Node-версией, проверяется Python-версией и наоборот (через временную БД/фикстуру).
  - `test_password_rules.py`: перенос `password-rules.test.ts` + все границы (`8`, `128`, пробелы, очевидные строки из `OBVIOUS`, один-два знака, локальная часть почты <3 знаков).
  - `test_login.py`: перенос `login.test.ts`; `loginKind`, `normalizeLogin`, `normalizeEmail`.
  - `test_invite.py`: перенос `invite.test.ts` с управляемым временем: свежее приглашение, хеш в БД не равен токену, принятие задаёт пароль и гасит, слабый пароль не гасит, просроченное/чужое, новое гасит старое, заблокированный пользователь → `not_found`, повторное принятие → `used`.
  - `test_temp_password.py`: перенос `temp-password.test.ts`: `no_account`, `no_credentials`, заблокированный, срок 24 часа, хеш не содержит пароль, `tempPasswordMatches` до/после срока, чужой пароль, проверка `meta.staff`/`signIn`, аудит `auth.temp_password`.
  - `test_throttle.py`: окно 15 минут, 5 попыток, `left`, `minutes` от самой старой, успешный вход очищает, уборка старше 24 часов, ключ `login:` для логина.
  - `test_bot_password.py`: проверка текстов `/password` и `reset`, отсутствие ответа в группе, URL-кнопка только на https, формат даты по Москве, ошибки `no_account`/`no_credentials`/`blocked`.
- Интеграционные на PostgreSQL 16 (`tests/integration/auth/`):
  - вход по почте и по логину (регистр логина/почты нормализуется), отсутствие раскрытия существования адреса (одинаковый ответ на неверный пароль/несуществующую почту/пользователя без пароля), 5 промахов → 429, успешный вход после 4 промахов очищает счётчик, 6-й запрос после блокировки ждёт `minutes`, старая попытка вне окна не считается;
  - вход временным паролем выставляет `mustChangePassword=true`, `GET /api/session` отражает флаг, `POST /api/auth/password-change` очищает временный пароль/флаг и меняет хеш, после чего старый временный пароль не проходит;
  - `password-change` валидирует правила/логин/повтор, пишет аудит `auth.password_change`, не требует знакомства;
  - приглашение: `createInvite` → `invite-check` → `invite-accept` создаёт сессию и аудит; повторный `invite-accept` → `used`; просрочка/блокировка/слабый пароль;
  - `logout` удаляет строку `sessions`, очищает cookie, повторный вызов `{ok:true}`; сессия после входа валидна через `/api/session`, заблокированный пользователь получает `user:null`;
  - cookie на http (`sha_session`, `SameSite=Lax`, без Secure) и на https (`__Secure-sha_session`, `Secure`, `SameSite=None`, `HttpOnly`, `Path=/`, срок ~30 дней) — проверить `Set-Cookie`;
  - аудит содержит `ip` из `x-forwarded-for` и `User-Agent`;
  - `GET /api/session` для анонимного — `{user:null}`; для вошедшего — полный набор полей `CurrentUser`, `isStaff`/`needsProfile`/`mustChangePassword` по ролям и `onboardedAt`.
- Контрактные со старой версией (`tests/contract/auth_password_*.json`/pytest):
  - поднять старый Nuxt и новый FastAPI на одинаковой копии `sha_test` (или на двух эквивалентных базах, откатывая состояние между запросами); сравнить для каждого сценария: HTTP-статус, Content-Type, JSON (ключи, значения, порядок не важен), тексты ошибок, наличие/атрибуты `Set-Cookie`, факт и поля записи аудита/сессии/попыток; отдельно сравнить сценарии `invite-check` с невалидным/пустым query, `password-login` на 5-ю неудачу и 6-й запрос (429), `password-login` с временным паролем, `logout` без входа;
  - сравнить хеши: хеш, созданный старым `hashPassword`, проверяется новым `verifyPassword`, и наоборот; проверить приглашение, созданное старым `createInvite`, новым `acceptInvite` (и наоборот).
- Гонки и повторные запросы (`tests/integration/auth/test_auth_races.py`):
  - 10 параллельных `invite-accept` одним токеном → ровно один успех, остальные `used`, пароль установлен один раз;
  - два параллельных `createInvite` одному пользователю → оба токена валидны в БД, но при принятии одного второй остаётся неиспользованным/погашенным согласно правилу «новое гасит старое» (проверить итог: действует только последний созданный; исходный порядок — по `createdAt`/`id`; зафиксировать поведение в тесте и открытом вопросе при равенстве времени);
  - параллельные неверные входы (6 запросов) — задокументировать фактическое число попыток/блокировку на PostgreSQL и зафиксировать контракт (см. открытые вопросы);
  - повторный `password-change` после успеха — новая смена снова работает, старый временный пароль не проходит.
- Браузерные / визуальные: не относятся к серверному тикету 06; сценарии страниц проверяются в тикете 28 (вход по паролю/временному, приглашение, выход, 375 px, состояния загрузки/ошибок, доступность форм). В 06 — ручная проверка через curl/`httpx` и контрактные тесты.
- Ручная проверка:
  1. `uv run pytest tests/unit/auth tests/integration/auth tests/contract/auth_password...` (точные команды — из тикета 01; все тесты зелёные);
  2. Вручную на локальной базе: создать организатора, приглашение, принять, войти по почте и логину, сменить пароль, выйти;
  3. В боте: `/password` и `/start reset` — получить временный пароль, войти на сайте, убедиться в принудительной смене, сменить, проверить, что временный больше не действует;
  4. Проверить, что `curl -X POST` без Origin не отклоняется, а с `Origin: https://evil.example` — 403 (контракт тикета 05).

## 12. Измеримые критерии приёмки

- [ ] Все шесть маршрутов (`POST /api/auth/password-login`, `POST /api/auth/password-change`, `GET /api/auth/invite-check`, `POST /api/auth/invite-accept`, `POST /api/auth/logout`, `GET /api/session`) доступны по тем же путям и методам, что в исходнике; ответы и статусы совпадают с контрактными тестами старого приложения.
- [ ] Неверный пароль, несуществующая почта/логин и пользователь без пароля возвращают один и тот же текст `MISS` (кроме последних двух попыток с суффиксом `Осталось попыток: N.` и исчерпанного лимита); в БД пишутся `login_attempts`, проверка `verifyPassword` выполняется даже без пользователя (`ABSENT`).
- [ ] 5 неудачных попыток за 15 минут по ключу почты/логина: 5-я возвращает HTTP 200 с текстом про исчерпанные попытки, следующий запрос — HTTP 429 с `Слишком много попыток. Попробуйте через N мин.`; успешный вход очищает попытки; записи старше 24 часов удаляются.
- [ ] Заблокированный пользователь не получает сессию и видит точный текст `Доступ закрыт. Если это ошибка — напишите главному организатору.`; `GET /api/session` возвращает `user:null` для заблокированного/просроченного/отсутствующего токена.
- [ ] Временный пароль выдаётся ботом (`/password` и `start=reset`) на 24 часа, хранится только как scrypt-хеш, впускает на сайт, выставляет `mustChangePassword=true`; после смены пароля `tempPasswordHash`, `tempPasswordExpiresAt`, `mustChangePassword` очищаются, старый временный пароль не принимается; обычный пароль остаётся рабочим до смены.
- [ ] `POST /api/auth/password-change` проверяет правила пароля (8–128, NFKC, очевидные, один-два знака, локальная часть почты, повтор логина) и возвращает `field: "password"`/`"repeat"` с точными текстами; пишет аудит `auth.password_change`.
- [ ] Приглашение создаётся с токеном 32 байта base64url и TTL 7 дней, в БД лежит только sha256-хеш; `invite-check` различает `not_found`/`used`/`expired` с точными текстами; `invite-accept` задаёт пароль, гасит приглашение условным обновлением, создаёт сессию и аудит `invite.accept`; одновременное двойное принятие даёт ровно один успех.
- [ ] `POST /api/auth/logout` удаляет сессию из БД и обе cookie, идемпотентен, не пишет аудит; `GET /api/session` возвращает `CurrentUser` с точными 16 полями (см. 3.1) или `null`.
- [ ] Cookie `sha_session`/`__Secure-sha_session` выставляются по правилам `APP_URL` (http: Lax без Secure; https: None, Secure, HttpOnly), срок 30 дней; старые cookie и строки `sessions` принимаются.
- [ ] Все POST-маршруты тикета отклоняют чужой Origin с 403 через middleware тикета 05; ошибки валидации — HTTP 200 `{ok:false,message}`, неавторизованный `password-change` — 403 `{ok:false,message:"Нужно войти."}`, непредвиденная ошибка — 500 с общим текстом без деталей.
- [ ] Аудит `auth.password_login` (meta `{temporary}`), `auth.password_change`, `invite.accept`, `auth.temp_password` (meta `{via:"telegram"}`) пишется с ожидаемыми полями, `actorId`, `entityType`/`entityId`, `ip`/`userAgent` (кроме бота).
- [ ] Модульные тесты исходника перенесены и проходят; новые интеграционные, контрактные и race-тесты проходят на PostgreSQL 16; `uv run ruff check`, `uv run mypy`, `uv run pytest` (из тикета 01) завершаются без ошибок.
- [ ] Старый хеш `scrypt$16$8$1$...` впускает и пересчитывается в `scrypt$14$8$1$...`; новый хеш проверяется старым Node `verifyPassword`; приглашение/сессия/временный пароль, созданные старым приложением, работают в новом.
- [ ] В `docs/INDEX.md` (собирает интегратор) отмечены зависимости 06→01,02,04,05 и обратные связи 06→07,08,23,28,30.

## 13. Артефакты и документация

- Код: `app/domain/auth/{password.py,password_rules.py,login.py,email.py,invite.py,temp_password.py,throttle.py}`, `app/api/schemas/auth.py`, `app/api/routers/{auth.py,session.py}`, `app/bot/auth_password.py` (или эквивалент в структуре тикета 01).
- Тесты: `tests/unit/auth/*`, `tests/integration/auth/*`, `tests/contract/auth_password_*`, общие фикстуры только в согласованных с 01 файлах.
- Документация: раздел в `docs/` или README модуля с контрактом входа/приглашений/временного пароля и списком текстов ошибок (если тикет 01 заводит `docs/architecture/`); запись в `docs/INDEX.md` делает интегратор, автор тикета передаёт статус и зависимости.
- Миграции Alembic не создаются.

## 14. Риски и открытые вопросы

- Риски:
  - Pydantic по умолчанию отдаёт английские тексты валидации; без явного маппинга сломается контракт `{ok:false,message:"Введите почту или логин."}` и т. д. — закрывать тестами на каждое поле/сообщение.
  - Разница scrypt в Node (`maxmem`, нормализация NFKC, Base64) и Python может дать несовместимость — обязательны векторы из старого Node и тест «хеш старого → verify новый».
  - Потеря cookie-атрибутов (`SameSite=None`, `__Secure-` на https) сломает Mini App и прод; проверять оба режима `APP_URL`.
  - `password-login` без ограничения длины пароля/логина в схеме (в отличие от `password-change` max 256): сохранить контракт или ограничить тело запроса на уровне сервера/прокси, не меняя короткие значения; лимит тела — тикет 04.
  - В исходнике `checkThrottle`+`recordMiss` не атомарны: параллельные запросы могут превысить 5 попыток; аналогично `acceptInvite` не в одной транзакции с обновлением пользователя. Рекомендация: в Python использовать транзакцию вокруг погашения приглашения + пароля (наблюдаемый контракт не меняется), а для троттлинга — сохранить поведение или добавить advisory/строковую блокировку по ключу после решения владельца.
  - `login_attempts` растёт и чистится только попутно; при отсутствии входов старые записи остаются — не менять без отдельного тикета (worker 21 может взять уборку, но в исходнике её нет в worker).
- Открытые вопросы (требуют решения владельца/интегратора):
  1. **`EmailLoginCode`**: модель и таблица в схеме есть, но маршрутов/кода использования нет; `.env.example` содержит `AUTH_SECRET`, который в исходном коде приложения не используется (только в deploy/loadtest). Подтвердить, что вход по коду почты не переносится и таблица остаётся пустой/исторической; если функция нужна — отдельный тикет.
  2. **Лимит попыток и IP**: в исходнике лимит только по введённому адресу/логину, IP не участвует; сохранять ли это без изменений или добавить IP-лимит (риск блокировки университетского Wi-Fi)? Вариант по умолчанию — сохранить исходное поведение.
  3. **Атомарность `password-login`**: допустимо ли объединить обновление `users` и вставку `sessions` в одну транзакцию (рекомендуется) или требуется строгое повторение последовательности запросов исходника? Вариант по умолчанию — одна транзакция без изменения ответов.
  4. **Точный JSON ошибок GET** (`/api/session` не падает, но другие GET-маршруты тикета не имеют 4xx, кроме middleware Origin 403): при контрактных тестах зафиксировать формат h3-ошибки (какие ключи тела у 403/401/404) — это общий вопрос тикета 04/05; в 06 использовать единый формат из 04.
  5. **Тексты для `password-change` при пустом теле**: zod `password.max(256)` без `.min(1)` в исходнике даёт `passwordProblem("")` → «Пароль короче 8 знаков…», а не «Введите пароль»; сохранять именно это (подтверждено кодом; тест обязателен). Если владелец хочет отдельное сообщение — менять только по решению.

## 15. Чек-лист покрытия

- Маршруты API (метод + путь):
  - `POST /api/auth/password-login` — закрыт;
  - `POST /api/auth/password-change` — закрыт;
  - `GET /api/auth/invite-check` — закрыт;
  - `POST /api/auth/invite-accept` — закрыт;
  - `POST /api/auth/logout` — закрыт;
  - `GET /api/session` — закрыт;
  - `GET /api/demo/accounts`, `POST /api/demo/login`, `POST /api/demo/reset` — демо-вход под `requireDemo` (на боевом 404).
  - Вне тикета: `POST /api/staff/invites`, `POST /api/admin/people/invite` (23; используют `createInvite` из 06); `POST /api/auth/telegram-*` (07).
- Публичные маршруты: не относятся (4 публичных маршрута вне `/api` — тикет 24).
- Страницы:
  - `/login` (`app/pages/login.vue`) — серверный контракт и сценарий; вёрстка — 28;
  - `/password` (`app/pages/password.vue`) — серверный контракт и сценарий; вёрстка — 28;
  - `/invite/[token]` (`app/pages/invite/[token].vue`) — серверный контракт и сценарий; вёрстка — 28;
  - шапка `Header` с выходом и `auth.global.ts` — контракт сессии/выхода; UI — 27/28.
- Таблицы / enum: `users`, `sessions`, `login_attempts`, `staff_invites`, `audit_logs`, `roles`, `user_roles`; enum `UserStatus`. Модель `EmailLoginCode` не используется (см. открытые вопросы).
- Команды и callback-кнопки бота: `/password`; `/start` payload `reset`; inline URL-кнопка «Открыть сайт» в сообщении временного пароля. Callback-кнопок нет. Команды `/start login_*`, `/start link_*`, `login:`, `login_no` — тикет 07; `parent_consent` — 15.
- Задания worker: не относятся (в исходнике выдача временного пароля идёт в боте, уборка попыток — в запросе; очередь уведомлений — 21).
- Скрипты: `scripts/set-password.ts` — тикет 03; в 06 проверяется совместимость его хеша. Собственных скриптов нет.
- Тесты-источники: `lib/auth/password.test.ts`, `lib/auth/password-rules.test.ts`, `lib/auth/login.test.ts`, `lib/auth/invite.test.ts`, `lib/auth/temp-password.test.ts`, `lib/auth/actor.test.ts` (поле `needsProfile`/`mustChangePassword`/`isStaff`), `lib/auth/origin.test.ts` (05); API-тестов на маршруты нет — создаются контрактные.

## 16. Оценка

Ориентир: 3–5 человеко-дней. Основные риски по срокам: точное совпадение Pydantic-валидации и текстов zod, совместимость scrypt/хешей с Node, cookie-атрибуты на http/https, аккуратные контрактные тесты против старого приложения. Работа с ботом (`/password`) небольшая, но требует согласования точки регистрации с тикетом 07.
