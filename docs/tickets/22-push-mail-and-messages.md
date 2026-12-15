# 22 — Web Push, SMTP и переписка

## 1. Цель и результат

После выполнения тикета в Python-версии работают Web Push-подписки и отправка пушей через VAPID, переписка кандидата с организаторами (одна ветка на кандидата в сезоне, общий ящик организаторов, ответы боту и на сайте в одной ветке), входящие текстовые сообщения из Telegram, отметки прочитанности, уведомления о сообщениях и уведомления о new-сообщениях, а также переносимый SMTP-сервис отправки писем. Демонстрируется: сообщение кандидата с сайта появляется в ветке у организаторов и создаёт уведомления нужным получателям; ответ организатора создаёт уведомление кандидату; открытие переписки гасит уведомления и не даёт worker продублировать их в Telegram; подписка браузера сохраняется/переходит другому пользователю при том же endpoint; просроченная подписка (404/410) удаляется worker; без `SMTP_URL` письмо печатается в лог.

## 2. Источник в старом проекте

- Маршруты API:
  - `POST /api/push/subscribe` — `server/api/push/subscribe.post.ts`.
  - `POST /api/push/unsubscribe` — `server/api/push/unsubscribe.post.ts`.
  - `GET /api/cabinet/messages` — `server/api/cabinet/messages.get.ts`.
  - `POST /api/cabinet/messages/send` — `server/api/cabinet/messages/send.post.ts`.
  - `GET /api/staff/messages` — `server/api/staff/messages.get.ts`.
  - `GET /api/staff/messages/[id]` — `server/api/staff/messages/[id].get.ts`.
  - `POST /api/staff/messages/open` — `server/api/staff/messages/open.post.ts`.
  - `POST /api/staff/messages/send` — `server/api/staff/messages/send.post.ts`.
- Публичные HTTP-маршруты: нет.
- Серверные утилиты:
  - `server/utils/action.ts` (`defineAction`), `server/utils/session.ts` (`requireUser`, `requireSignedIn`, `requirePermission`), `server/utils/season.ts` (`requireCurrentSeasonId`), `server/middleware/origin.ts`.
- Модули `lib`:
  - `lib/notifications/push-sender.ts` — `createPushSender` (web-push, VAPID, TTL).
  - `lib/notifications/worker.ts` — протокол `PushTarget`, `PushError`, `Senders.push`, удаление подписок при 404/410 (тикет 21).
  - `lib/mail.ts` — `sendMail`, `Mail`, `transport` (nodemailer, `SMTP_URL`, `MAIL_FROM`).
  - `lib/messages/threads.ts` — `MESSAGE_MAX = 4000`, `threadFor`, `postMessage`, `markThreadRead`, `isUnread`, `listThreads`, `loadMessages`, `notifyCandidate`, `notifyStaffRecipients`, `preview`.
  - `lib/messages/bot-inbox.ts` — `ACK_EVERY_MS = 30 * 60 * 1000`, `ACK_TEXT`, `receiveFromTelegram`.
  - `lib/auth/telegram-users.ts` — `upsertTelegramUser` (тикет 07); `lib/auth/actor.ts` — `displayName` (имя/фамилия/ник Telegram/почта); `lib/auth/miniapp-entry.ts` — переходы Mini App (07).
  - `lib/applications/staff.ts` — `fullName`, `initials` (используются для отображения).
- Таблицы и enum:
  - `push_subscriptions`, `message_threads`, `messages`, `users`, `roles`, `user_roles`, `applications`, `interview_bookings`, `interview_slots`, `slot_interviewers`, `notifications`, `notification_deliveries`, `notification_preferences`.
  - Enum: `MessageAuthor` (`CANDIDATE`, `STAFF`, `BOT`), `MessageVia` (`SITE`, `TELEGRAM`), `NotificationChannel`, `NotificationCategory`, `DeliveryStatus`.
- Страницы и компоненты:
  - `app/pages/cabinet/messages.vue`, `app/components/app/Chat.vue` (контракт для 28).
  - `app/pages/staff/messages.vue`, `app/components/staff/Thread.vue` (контракт для 29).
  - `app/components/app/NotificationBell.vue` — отображение уведомлений о сообщениях (21/28).
  - `app/composables/usePush.ts`, `app/service-worker/sw.ts` — клиентская часть PWA (контракт для 27; серверная часть — здесь).
- Бот / worker / скрипты:
  - `bot/main.ts` — обработчик `bot.on("message:text")`, вызов `receiveFromTelegram`, ответы; порядок регистрации с `bot/interviews.ts` / `bot/candidate-interviews.ts`.
  - Push-отправитель подключается к worker тикета 21 через `Senders`.
  - Скриптов, относящихся к тикету, нет.
- Существующие тесты:
  - `lib/messages/threads.test.ts`, `lib/messages/bot-inbox.test.ts`, `lib/notifications/notify.test.ts` (часть про push и удаление подписки 410), `lib/notifications/telegram-sender.test.ts` (часть про кнопки сообщений/интервью), `bot/interviews.test.ts` (часть про уведомление кандидату при ответе из бота), `lib/notifications/notify.test.ts` (push target/recorder).

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

- `POST /api/push/subscribe` (через `defineAction`, JSON):
  - `{ "endpoint": string (URL, max 1000), "keys": { "p256dh": string min 1 max 200, "auth": string min 1 max 100 } }`; все поля обязательны.
  - Требуется `requireSignedIn` (без сессии — 403 `{ok:false,message:"Нужно войти."}`).
  - `user-agent` запроса обрезается до 300 символов, пустой → `null`; сохраняется только при создании новой строки `push_subscriptions`.
  - Upsert по уникальному `endpoint`: при создании `userId, endpoint, p256dh, auth, userAgent`; при конфликте обновляются `userId`, `p256dh`, `auth` (подписка переходит к текущему вошедшему; `userAgent` не обновляется).
  - Ответ `200 { "ok": true, "message": "Уведомления на этом устройстве включены." }`.
- `POST /api/push/unsubscribe` (через `defineAction`, JSON):
  - `{ "endpoint": string min 1 max 1000 }`; требуется `requireSignedIn`.
  - Удаляет `push_subscriptions` где `endpoint = body.endpoint AND userId = currentUser.id` (чужие endpoint не удаляются).
  - Ответ `200 { "ok": true, "message": "Уведомления на этом устройстве выключены." }`.
- `POST /api/cabinet/messages/send` (через `defineAction`, JSON):
  - `{ "text": string trim min 1 ("Напишите сообщение."), max 4000 ("Не длиннее 4000 знаков.") }`; требуется `requireSignedIn`; текущий сезон через `requireCurrentSeasonId()` (404 `"Сезон ещё не заведён."` на уровне сервиса; см. открытые вопросы о поведении внутри `defineAction`); ветка `threadFor(seasonId, user.id)` создаётся при отсутствии.
  - Автор `CANDIDATE`, `authorId = user.id`, `via = "SITE"`.
  - Ответ `200 { "ok": true }`.
- `POST /api/staff/messages/open` (через `defineAction`, JSON):
  - `{ "applicationId": string min 1 }`; требуется `requirePermission("messages.reply")` + `requireCurrentSeasonId()`.
  - Ищет `application` с `id = applicationId AND seasonId = currentSeasonId`; если нет — `200 { "ok": false, "message": "Анкета не найдена — обновите страницу." }`.
  - Возвращает `threadFor(seasonId, application.userId)` → `200 { "ok": true, "threadId": "…" }`. Сообщение не создаётся, аудит не пишется.
- `POST /api/staff/messages/send` (через `defineAction`, JSON):
  - `{ "threadId": string min 1, "text": string trim min 1 ("Напишите сообщение."), max 4000 ("Не длиннее 4000 знаков.") }`; требуется `requirePermission("messages.reply")`.
  - Проверяет существование `message_threads` по `id` (без ограничения сезоном); нет — `200 { "ok": false, "message": "Переписка не найдена — обновите страницу." }`.
  - Автор `STAFF`, `authorId = actor.id`, `via = "SITE"`; ответ `200 { "ok": true }`. Отдельный аудит не пишется (сообщение с автором — и есть журнал; в исходнике так).
- `GET /api/cabinet/messages`: без query; требуется `requireUser`; сезон ищется `isCurrent = true`. Если сезона нет — `200 { "messages": [], "telegram": user.hasTelegram }`. Если ветки нет — то же. Если ветка есть — `markThreadRead(thread.id, "candidate", now)`, затем `UPDATE notifications SET readAt = now WHERE userId = user.id AND category = 'MESSAGES' AND readAt IS NULL`, ответ `{ "messages": loadMessages(thread.id), "telegram": user.hasTelegram }`. Ветка ищется по `(seasonId, candidateId = user.id)`.
- `GET /api/staff/messages`: query `q?: string max 100` (по умолчанию `""`); требуется `requirePermission("messages.reply")` + `requireCurrentSeasonId()`; ответ `{ "rows": ThreadRow[], "unread": int }` (см. 3.2).
- `GET /api/staff/messages/{id}`: путь `id` (старый `[id]` → FastAPI `{id}`); требуется `requirePermission("messages.reply")`; запись ветки ищется по `id` (без фильтра сезона). Нет ветки — HTTP 404 `"Переписка не найдена."`. Затем `markThreadRead(thread.id, "staff", now)` и `UPDATE notifications SET readAt = now WHERE userId = actor.id AND url = '/staff/messages?thread={thread.id}' AND readAt IS NULL`. Ответ `{ "id", "name", "telegramUsername", "hasTelegram", "application": { "id", "status" } | null, "messages": ChatMessage[] }`.
- Telegram-входящие (`receiveFromTelegram(tg, text, now)`): вызывается из обработчика текста бота для личного чата (`chat.type === "private"`), если текст не начинается с `/` и не перехвачен командами/сценариями собеседований (см. 3.4/10). `tg` — `{ id: string, firstName, lastName, username }` (Telegram ID строкой).
- SMTP: `sendMail({ to, subject, text })`.

### 3.2 Выход и ошибки

- `POST /api/push/*`: ошибки валидации — 200 `{ok:false,message:<первое сообщение>}`; нет сессии — 403 `{ok:false,message:"Нужно войти."}`; внутренняя ошибка — 500 `{ok:false,message:"Не получилось. Попробуйте ещё раз или обновите страницу."}`.
- `ChatMessage`: `{ "id": string, "author": "CANDIDATE"|"STAFF"|"BOT", "authorName": string|null, "text": string, "via": "SITE"|"TELEGRAM", "createdAt": ISO-дата }`. `loadMessages` берёт до 500 сообщений ветки (`orderBy createdAt ASC`); `authorName` = `displayName(authorRef)` (ФИО/ник Telegram/почта) или `null`, если `authorId` пуст/удалён.
- `ThreadRow` (элемент `rows` ответа `GET /api/staff/messages`):
  `{ "id": string, "name": string, "initials": string, "telegramUsername": string|null, "applicationStatus": "none"|"draft"|"submitted", "lastText": string, "lastAuthor": MessageAuthor, "lastMessageAt": ISO, "unread": boolean }`.
  - Ветки: только `seasonId` и с хотя бы одним сообщением (`messages: some {}`), сортировка `lastMessageAt DESC`.
  - `name`: если у заявки кандидата в сезоне есть `lastName` — `fullName(application)` (`lastName firstName middleName` через пробел, пустые опускаются); иначе `displayName(candidate)` (из `lib/auth/actor`: `firstName lastName` → `@telegramUsername` → `email` → `"Без имени"`). `initials`: из заявки `(lastName[0] + firstName[0]).toUpperCase()` или первые 2 символа имени заглавными, или `"?"`.
  - `applicationStatus`: нет заявки этого сезона → `"none"`; `status === "SUBMITTED"` → `"submitted"`; иначе `"draft"`.
  - `lastText`/`lastAuthor`/время непрочитанности считаются по последнему сообщению, у которого `author != "BOT"` (автоответ бота не гасит вопрос); если таких нет — `lastText=""`, `lastAuthor="CANDIDATE"`. `lastText` = первые 140 символов + `…`, если длина > 140.
  - `unread = (last human author === "CANDIDATE") && (staffReadAt IS NULL || last message createdAt > staffReadAt)`.
  - Поиск: `needle = q.trim().toLowerCase().replace(/^@/, "")`; фильтр по `name` и `telegramUsername` (contains, без регистра); если `needle` пуст — все. `unread` в ответе считать по всем веткам сезона (до фильтра поиска), а не только по отфильтрованным.
- `GET /api/cabinet/messages`: `messages` — `ChatMessage[]`, `telegram = user.hasTelegram` (наличие `telegramId`).
- `GET /api/staff/messages/{id}`: `name` — как в списке (по заявке сезона ветки); `hasTelegram = candidate.telegramId !== null`; `application` — заявка кандидата именно с `seasonId = thread.seasonId` (`{id, status}`) или `null`.
- Ошибки GET: нет сессии — 401 `"Нужно войти."`; нет права — 403 (`ForbiddenError`, сообщение по умолчанию `"Недостаточно прав для этого действия."`); нет сезона — 404 `"Сезон ещё не заведён."` (для GET-маршрутов); нет ветки/ресурса — 404 с указанным текстом. Формат тела ошибок GET — общий контракт тикетов 04/05.
- `postMessage`:
  - `text = params.text.trim().slice(0, 4000)`; `now = params.now ?? now`.
  - Транзакция: `INSERT messages(threadId, author, authorId, text, via, createdAt=now)`; `UPDATE message_threads SET lastMessageAt = now`, `staffReadAt = now` при `author = STAFF`, `candidateReadAt = now` при `author = CANDIDATE`; для `BOT` отметки прочитанности не меняются. После коммита:
    - `author = STAFF` → `notifyCandidate(threadId, text)`;
    - `author = CANDIDATE` → `notifyStaffRecipients(threadId, text, now)`;
    - `author = BOT` → уведомления не создаются.
- `notifyCandidate`: находит `thread.candidateId`; `notify([{ userId: candidateId, category: "MESSAGES", title: "Сообщение от Школы Актива", body: text.slice(0, 1500), url: "/cabinet/messages" }])` — **без `key`** (каждый ответ — отдельное уведомление; дедупликации нет), опции по умолчанию (задержка 60 с, тихие часы; `notify` не бросает).
- `notifyStaffRecipients(threadId, text, now)`:
  - Загружает ветку (`seasonId`, кандидат: `firstName`, `lastName`, `telegramUsername`, `email`; заявки кандидата с записями `bookings` где `cancelledAt IS NULL`, слот `archivedAt IS NULL`, с `slot.interviewers.userId`).
  - Карта `interviewSlots`: только заявки кандидата с `application.seasonId === thread.seasonId`; для каждой активной записи — для каждого интервьюера `userId → slotId` (при нескольких слотах у одного мастера — последний в порядке обхода; на практике один активный слот).
  - `staff`: пользователи `status = ACTIVE` и (`isOwner = true` ИЛИ есть роль с `permissions` содержит `messages.reply`); выбираются `id`, `firstName`, `lastName`, `isOwner`, `roles.slug`.
  - Получатели: начинаются с ключей `interviewSlots`; затем добавляются все `staff`, если `isOwner = true` ИЛИ одна из ролей имеет `slug = "admin"` ИЛИ нормализованное имя `"${firstName ?? ""} ${lastName ?? ""}".trim().toLocaleLowerCase("ru-RU").replaceAll("ё", "е")` входит в жёстко зашитый набор `{"мария новоселова", "катерина кизяева", "лера полякова"}`. Мастер анкеты без этих признаков и без слота собеседования уведомление не получает (подтверждено тестом `threads.test.ts`).
  - `notify` для каждого получателя: `category = "MESSAGES"`, `title = "{displayName(candidate)} написал(а)"`, `body`: если пользователь в `interviewSlots` — `text.slice(0, 3500)`, иначе `preview(text)` (первые 140 + `…`); `url`: если в `interviewSlots` — `/staff/interviews?botSlot={slotId}`, иначе `/staff/messages?thread={threadId}`.
  - Опции вызова `notify`: если `interviewSlots.size > 0` (у кандидата есть активная запись с интервьюерами) — `{ urgent: true, now, deliverAt: now }` (доставка сразу, без 60-секундной задержки и без тихих часов); иначе `{}` (обычная задержка/тихие часы). Уведомления без `key` — каждое сообщение создаёт новый набор.
- `receiveFromTelegram(tg, text, now)`:
  - Нет текущего сезона → `{ "ok": false, "reply": "Отбор ещё не начался — напишите чуть позже." }` (сообщение не сохраняется).
  - `upsertTelegramUser(tg)` (тикет 07: находит/создаёт пользователя по `telegramId`, обновляет `telegramUsername`, клеймит приглашённого организатора по username; незнакомый Telegram становится новым кандидатом с именем из Telegram). Если `status === "BLOCKED"` → `{ "ok": false, "reply": "Доступ закрыт. Если это ошибка — напишите организаторам." }` (сообщение не сохраняется).
  - `threadFor(season.id, user.id)`; `postMessage({ threadId, author: "CANDIDATE", authorId: user.id, text, via: "TELEGRAM", now })`.
  - Проверка автоответа: есть ли в этой ветке сообщение `author = "BOT"` с `createdAt > now - 30 мин`; если есть → `{ "ok": true, "reply": null }`.
  - Иначе `postMessage({ threadId, author: "BOT", authorId: null, text: "Спасибо, сообщение получили — организаторы ответят здесь же.", via: "TELEGRAM", now })` и вернуть `{ "ok": true, "reply": "Спасибо, сообщение получили — организаторы ответят здесь же." }`.
  - Одно подтверждение не чаще раза в 30 минут на ветку (любое BOT-сообщение в ветке сбрасывает таймер; в исходнике проверяется только автор `BOT`, не текст).
- SMTP `sendMail(mail)`:
  - `SMTP_URL` trim; если пусто — письмо не отправляется, печатается в лог в формате `\n[письмо] кому: {to}\n[письмо] тема: {subject}\n{text}\n` и функция завершается успешно.
  - Если `SMTP_URL` задан — отправить plain-text письмо через SMTP (`from = MAIL_FROM.trim() || "Школа Актива <no-reply@example.com>"`, `to`, `subject`, `text`); никаких HTML/вложений/raw-опций; ошибки SMTP пробрасываются вызывающему (в исходнике `sendMail` не обёрнут в try/catch).
  - В проверенном исходнике `sendMail` не вызывается ни из одного маршрута/модуля (см. открытые вопросы).

### 3.3 Права и условия доступа

- Push subscribe/unsubscribe: любой вошедший (`requireSignedIn`, временный пароль и незаполненный профиль не блокируются); операция всегда ограничена своим `userId` (unsubscribe) или переводит endpoint на себя (subscribe).
- Сообщения кандидата: `GET /api/cabinet/messages` — `requireUser` (401 без сессии), только ветка текущего сезона и только своя (`candidateId = user.id`); `POST /api/cabinet/messages/send` — `requireSignedIn` (403 без сессии), ветка создаётся/берётся только для `user.id` (кандидат не может выбрать чужую ветку).
- Сообщения организаторов: все четыре маршрута — `requirePermission("messages.reply")` (проверяет вход, обязательную смену временного пароля `mustChangePassword`, `can(user, "messages.reply")`; владелец проходит всегда; заблокированный не проходит `currentUser`). Без права/сессии — 403 с сообщением из `ForbiddenError` (в `defineAction` — `{ok:false,message}`; в GET — ошибка 403).
- `GET /api/staff/messages/{id}` и `POST /api/staff/messages/send` не проверяют принадлежность ветки текущему сезону: обладатель `messages.reply` может открыть/ответить в ветке любого сезона по её id (поведение исходника; зафиксировать в открытых вопросах как риск).
- Блокировка пользователя: заблокированный кандидат не может писать (сессия не действует; Telegram-бот отклоняет `BLOCKED`); его входящие из Telegram не сохраняются. Заблокированный организатор теряет доступ к маршрутам через `currentUser`.
- `receiveFromTelegram` использует `upsertTelegramUser`, который может создать нового кандидата; заблокированный Telegram не пишет.
- Видимость чужих данных: кандидат видит только свою ветку; организатор с `messages.reply` видит все ветки текущего сезона в списке и любую ветку по id (см. выше).

### 3.4 Побочные эффекты и аудит

- `push/subscribe`: `INSERT ... ON CONFLICT (endpoint) DO UPDATE` в `push_subscriptions`; при создании — `userAgent` обрезанный до 300. `push/unsubscribe`: удаление своих строк. Аудит не пишется (в исходнике нет).
- `POST /api/cabinet/messages/send`: создаёт `message_threads` (если нет) и `messages` (`author=CANDIDATE`, `via=SITE`), обновляет `lastMessageAt` и `candidateReadAt`; создаёт уведомления получателям-организаторам (через `notify`, включая доставки Telegram/Push по их настройкам, если они не отключили `MESSAGES`; срочные при наличии слота). Аудит не пишется (действие кандидата).
- `POST /api/staff/messages/send`: создаёт `messages` (`author=STAFF`, `authorId=actor`, `via=SITE`), обновляет `lastMessageAt` и `staffReadAt`; создаёт уведомление кандидату `category=MESSAGES` (доставки по настройкам кандидата; ключа нет). Аудит не пишется; запись сообщения с автором — журнал.
- `POST /api/staff/messages/open`: создаёт ветку при отсутствии (`threadFor`), аудит не пишется.
- `GET /api/cabinet/messages`: обновляет `message_threads.candidateReadAt = now` (если ветка есть) и `notifications.readAt = now` у всех своих уведомлений категории `MESSAGES` с `readAt IS NULL` (включая уже доставленные/ожидающие — ожидающие worker пометит `SKIPPED "Прочитано на сайте раньше"` при следующем проходе, кроме участия/опроса приезда).
- `GET /api/staff/messages/{id}`: обновляет `message_threads.staffReadAt = now` (общая отметка организаторов: ответил/открыл один — ветка не новая у остальных до нового сообщения кандидата) и гасит только свои уведомления с точным `url = "/staff/messages?thread={id}"`. Уведомления интервьюера с `url = "/staff/interviews?botSlot=…"` этим запросом не гасятся.
- `receiveFromTelegram`: `upsertTelegramUser` (создание пользователя при первом обращении, обновление ника Telegram, возможная привязка приглашённого организатора), `threadFor`, `messages` кандидата (`via=TELEGRAM`), при необходимости `messages` бота (`author=BOT`, `authorId=null`, `via=TELEGRAM`); уведомления организаторам создаются как при любом сообщении кандидата (с `via=TELEGRAM`); автоответ бота уведомлений не создаёт.
- Worker (тикет 21 + этот тикет): для push-доставок берёт все `push_subscriptions` пользователя; при ошибке с кодом 404/410 удаляет подписку; при отсутствии подписок/ключа VAPID — `SKIPPED`; payload пуша `{"title": title, "body": body, "url": url}` (body/url могут быть `null`), TTL `86400` секунд. `PushTarget` = `{endpoint, p256dh, auth}`.
- Аудит: тикет 22 не добавляет записей в `audit_logs`.

## 4. Входит в объём

1. Модуль push-отправителя `create_push_sender()` на `pywebpush` с VAPID из env (`VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`, дефолт subject `mailto:no-reply@example.com`), TTL 86400; возврат `None` при отсутствии ключей; маппинг ошибок `WebPushException` в код статуса для worker (404/410).
2. Маршруты `POST /api/push/subscribe` и `POST /api/push/unsubscribe` с точным upsert/delete и сообщениями.
3. Модуль `lib/messages` → Python-сервис переписки: `thread_for`, `post_message`, `mark_thread_read`, `is_unread`, `list_threads`, `load_messages`, уведомления кандидату и организаторам (включая жёстко зашитых получателей и срочность при слоте).
4. Маршруты сообщений кандидата и организаторов: `GET/POST /api/cabinet/messages`, `GET /api/staff/messages`, `GET /api/staff/messages/{id}`, `POST /api/staff/messages/open`, `POST /api/staff/messages/send`.
5. Входящие из Telegram: `receive_from_telegram` и обработчик текстовых сообщений бота (личные чаты, не команды/не перехваченные сценариями), автоответ раз в 30 минут, тексты отказов.
6. SMTP-сервис `send_mail` с поведением «пусто `SMTP_URL` → лог».
7. Контракты UI для страниц/компонентов сообщений и `usePush` (для 27/28/29).
8. Тесты и документация.

## 5. Не входит в объём

- `notify`, очередь доставок, worker-цикл, Telegram-отправитель и его кнопки, `GET/POST /api/notifications*` — тикет 21; 22 только подключает push-отправитель к `Senders` и вызывает `notify` для сообщений.
- `upsertTelegramUser`, `linkTelegram`, вход через Telegram, Mini App `initData`, одноразовые коды — тикет 07; 22 вызывает `upsert_telegram_user` из 07.
- Команды/сценарии бота мастера и кандидата (`/start`, `/help`, `/password`, `/cancel`, `/today`, `/tomorrow`, `/interviews`, `!помощь`, `!собес`, callback `login:`, `login_no`, `iv:`, `ivc:`, `arrive:`) — тикеты 07, 19, 20; 22 владеет только обработкой обычного текста как сообщения организаторам и порядком передачи текста (см. 10).
- Приём скана родительского согласия и сообщения о документе — тикеты 15/20; 22 не перехватывает документы/фото.
- Страницы/компоненты и service worker/манифест/PWA — тикеты 27, 28, 29; 22 фиксирует только API и контракты.
- Таблицы/схема — тикет 02; изменений схемы нет.
- Реальные SMTP-учётные данные и почтовый провайдер — эксплуатация/30.

## 6. Зависимости

- Требует:
  - 02 — модели/таблицы `push_subscriptions`, `message_threads`, `messages`, `notifications`, `notification_deliveries`, `notification_preferences`, `users`, `roles`, `user_roles`, `applications`, `interview_*`, enum-типы; baseline Alembic.
  - 04 — конфигурация/env (`VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`, `SMTP_URL`, `MAIL_FROM`, `APP_URL`), SQLAlchemy/UoW, `defineAction`, сериализация дат, логирование.
  - 05 — `currentUser`/`requireUser`/`requireSignedIn`/`requirePermission`, `ForbiddenError`, Origin middleware (включая multipart не нужен здесь, но все POST проходят).
  - 07 — `upsertTelegramUser` и правила Telegram-пользователей; `isStaff`/сессия.
  - 09 — `requireCurrentSeasonId`/текущий сезон (или общий helper из 04/09).
  - 21 — `notify`, `enqueue_notifications`, очередь и worker, протокол `Senders.push`/`PushTarget`, правило пропуска прочитанного/заблокированного, Telegram-отправитель (кнопки перехода из уведомлений).
  - 19/20 — точка входа бота и порядок обработчиков текста (22 предоставляет обработчик `receive_from_telegram`, который должен вызываться после обработчиков мастера/кандидата).
- Даёт другим тикетам:
  - 23 — `listThreads(...).unread` для счётчика в `/api/staff/nav` (или 23 использует сервис 22).
  - 27 — контракт push-подписки/VAPID/payload и `usePush` (frontend).
  - 28/29 — контракты переписки и уведомлений о сообщениях.
  - 30 — проверка пушей, подписок и переписки при переключении.

## 7. Пошаговый план реализации

Пути в предлагаемой раскладке (`app/`, `frontend/`, `tests/`); при иной структуре тикета 01 сохранить имена модулей и контракты.

1. `app/services/push_sender.py` — `create_push_sender()`: читать `VAPID_PUBLIC_KEY`/`VAPID_PRIVATE_KEY`/`VAPID_SUBJECT`; если ключей нет — `None`; иначе функция отправки через `pywebpush.webpush(subscription_info, data=json.dumps({"title":…,"body":…,"url":…}), vapid_private_key=…, vapid_claims={"sub": subject}, ttl=86400)`; исключение `WebPushException` обернуть/пробросить так, чтобы worker мог получить `status_code` (свой `PushError` с полем `status_code` или адаптер в worker 21).
2. `app/routers/api/push.py` — `POST /api/push/subscribe`, `POST /api/push/unsubscribe` через action-обёртку; SQLAlchemy upsert по `endpoint` (`INSERT ... ON CONFLICT ("endpoint") DO UPDATE SET "userId"=EXCLUDED."userId", "p256dh"=..., "auth"=...`, без обновления `userAgent`); `DELETE` с фильтром `endpoint` и `userId`.
3. `app/services/messages.py` — константа `MESSAGE_MAX = 4000`; `thread_for`, `post_message`, `mark_thread_read`, `is_unread`, `list_threads`, `load_messages`, `preview`; хелперы `full_name`, `initials`, `display_name` (из общего модуля 05/10; если ещё нет — локальные чистые функции с теми же правилами); уведомления `notify_candidate`, `notify_staff_recipients` с точными строками/ключами/опциями.
4. `app/services/bot_inbox.py` — `ACK_EVERY_MS`, `ACK_TEXT`, `receive_from_telegram(tg, text, now)`; вызвать `upsert_telegram_user` из 07.
5. `app/services/mail.py` — `Mail` dataclass/pydantic, `send_mail(mail)`: `SMTP_URL`/`MAIL_FROM` из конфига; при пустом URL — лог в формате исходника; иначе `smtplib.SMTP`/`SMTP_SSL` по URL (поддержать `smtps://`/`smtp://`, логин/пароль из URL, порт по умолчанию 465/25/587 — см. открытый вопрос о точном парсинге; минимально повторить `nodemailer.createTransport(url)`), `sendmail(from_addr, [to], message)` с `Subject`/`From`/`To`/plain text UTF-8 (заголовки корректно кодировать); ошибки не глотать.
6. `app/routers/api/messages_cabinet.py` — `GET /api/cabinet/messages`, `POST /api/cabinet/messages/send`; отметить прочитанность уведомлений категории `MESSAGES`; отсутствие сезона — вернуть `{messages:[],telegram:...}` для GET и обработать контракт для POST (см. открытые вопросы).
7. `app/routers/api/messages_staff.py` — 4 маршрута; query-валидация `q`; 404; отметки прочитанности; `open` и `send`.
8. `app/bot/handlers/messages.py` — обработчик `message:text` для личных чатов: если текст начинается с `/` → ответ `"Такой команды нет. Есть вопрос — напишите его обычным сообщением."` (команды уже обработаны отдельными хендлерами; неизвестная команда именно так, как в `bot/main.ts`); иначе вызвать `receive_from_telegram`, при `reply` ответить. Подключение в `app/bot/main.py` в порядке после `interviews`/`candidate_interviews` (тикеты 19/20).
9. `tests/messages/*`, `tests/push/*`, `tests/mail/*` — тесты из раздела 11.
10. `docs/runbook/notifications.md` / `docs/architecture/messages.md` — правила ветки, получатели, 30-минутный автоответ, push/VAPID env, SMTP fallback.

## 8. Схема данных и Alembic

Изменения схемы не требуются. Используются существующие объекты baseline тикета 02 (52 модели, 14 enum, 38 Prisma-миграций, 7 DML; физические имена сохраняются):

- `push_subscriptions`: `id`, `userId`, `endpoint UNIQUE`, `p256dh`, `auth`, `userAgent`, `createdAt`; индекс `push_subscriptions_userId_idx`; FK на `users` `ON DELETE CASCADE`.
- `message_threads`: `id`, `seasonId`, `candidateId`, `lastMessageAt`, `staffReadAt`, `candidateReadAt`, `createdAt`; уникальный `message_threads_seasonId_candidateId_key` (`"seasonId","candidateId"`); индекс `message_threads_seasonId_lastMessageAt_idx`; FK `seasonId → seasons ON DELETE CASCADE`, `candidateId → users ON DELETE CASCADE`.
- `messages`: `id`, `threadId`, `author "MessageAuthor"`, `authorId`, `text`, `via "MessageVia" DEFAULT 'SITE'`, `createdAt`; индекс `messages_threadId_createdAt_idx`; FK `threadId → message_threads ON DELETE CASCADE`, `authorId → users ON DELETE SET NULL`.
- `users` (telegramId, telegramUsername, status, isOwner, etc.), `roles` (`slug`, `permissions`), `user_roles`, `applications`, `interview_bookings`, `interview_slots`, `slot_interviewers`, `notifications`, `notification_deliveries`, `notification_preferences` — чтение/обновление существующих колонок.
- Enum: `MessageAuthor`, `MessageVia`, `NotificationChannel`, `NotificationCategory`, `DeliveryStatus`.

Новых таблиц/колонок/индексов нет; ревизия Alembic не создаётся.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- `threadFor`: `INSERT INTO message_threads (seasonId, candidateId) VALUES (...) ON CONFLICT ("seasonId","candidateId") DO NOTHING`, затем `SELECT` строки; уникальный индекс не даёт создать две ветки при одновременных запросах. В Prisma это был `upsert`, в PostgreSQL допустим `INSERT ... ON CONFLICT DO NOTHING` + чтение (в одной транзакции/через `RETURNING` с fallback).
- `postMessage`: одна транзакция на `INSERT message` + `UPDATE message_thread` (атомарно меняются `lastMessageAt` и отметка прочитанности своей стороны). Уведомления создаются после коммита отдельной транзакцией `notify` (21) и не откатывают сообщение. Возможная гонка `lastMessageAt` при одновременных сообщениях двух сторон: побеждает последний коммит; отдельного лока нет (поведение исходника).
- Повторная отправка сообщения с тем же текстом не дедуплицируется (ключа события нет); каждое нажатие — новое сообщение и новое уведомление. Защита от двойного клика — только UI (`pending`).
- `notifyCandidate`/`notifyStaffRecipients` без `key`: повторный вызов после сбоя на уровне `notify` мог бы создать дубли, но `notify` сам транзакционен и возвращает 0 при ошибке; повторной попытки внутри `postMessage` нет. `notify` не бросает исключений, поэтому сообщение сохраняется даже при сбое уведомлений.
- `receiveFromTelegram`: `upsertTelegramUser` использует upsert по `telegramId` (тикет 07), `threadFor` — upsert по уникальной паре; двойное одновременное сообщение Telegrams создаёт два сообщения (это два события), автоответ: проверка последнего BOT-сообщения и вставка BOT-сообщения не защищены отдельным уникальным ключом/локом; при редкой гонке два одновременных первых сообщения могут получить два подтверждения (поведение исходника; зафиксировать в рисках).
- `push/subscribe`: upsert по `endpoint`; при одновременной подписке двух пользователей на один endpoint побеждает последний `UPDATE` (без лока) — подписка принадлежит последнему, как в исходнике. `unsubscribe` удаляет только свои строки (`endpoint AND userId`).
- `processDeliveries` (21) удаляет подписку при 404/410; если подписка уже удалена другим проходом — операция идемпотентна (удаление по id, ошибка игнорируется).
- Чтение переписки и обновление `readAt`: массовые `UPDATE` без лока; повторный GET идемпотентен.

## 10. Интерфейс, PWA, Telegram

Страницы/компоненты реализуются в 27/28/29; тикет 22 фиксирует контракты:

- `/cabinet/messages` (28, аналог `app/pages/cabinet/messages.vue`):
  - Полноэкранная колонка: `AppHeader`, ссылка «← Кабинет», заголовок «Сообщения», подпись «Вопрос организаторам — сюда или боту в Telegram, это одна и та же переписка.»
  - Данные `GET /api/cabinet/messages`; на `onMounted` обновить колокольчик (`inbox`), т.к. сервер погасил уведомления; опрос `refresh` раз в 10 000 мс; при отправке `POST /api/cabinet/messages/send`, очистка поля только при `ok`.
  - `AppChat` (`side="candidate"`): пузыри по дням (группировка по московскому дню `mskDayKey`, заголовок дня `mskFormat(day, "EEEE, d MMMM")`), свои справа акцентным цветом, чужие слева, `BOT` — фиолетовый фон с подписью «Бот» и иконкой; для `STAFF` подпись «Организаторы»; время по Москве `mskTime`, префикс «через Telegram · » при `via=TELEGRAM`; пусто — «Сообщений пока нет.»; автоскролл вниз при новых; поле `textarea maxlength=4000` с автоувеличением до 160 px, Enter отправляет, Shift+Enter — перенос (не при `isComposing`), кнопка с `aria-label="Отправить"`, `disabled` при пустом/pending; `hint` = «Ответ придёт сюда и в Telegram.» при `telegram=true`, иначе «Ответ придёт сюда. Привяжите Telegram в настройках, чтобы получать его и там.»; ошибка действия показывается под полем.
- `/staff/messages` (29, аналог `app/pages/staff/messages.vue` + `Thread.vue`):
  - Двухколоночный макет (`md:grid-cols-[320px_1fr]`), на мобильном по очереди: список → ветка по query `?thread=<id>`, кнопка «К списку»; выбор ветки `router.replace({query:{...route.query, thread:id}})`, возврат очищает query.
  - Левая колонка: поиск `q` (debounce 250 мс, placeholder «Поиск по имени или Telegram»), список `rows`: аватар (инициалы/seed), имя, время (сегодня — `HH:mm`, иначе `d MMM`), последний текст с префиксом «Вы: » для `lastAuthor=STAFF`, точка непрочитанного (`aria-label="новое"`), строка `@username · статус анкеты` (`без анкеты`, `анкета: черновик`, `анкета отправлена`); пусто — «Никого не нашли.» / «Кандидаты ещё ничего не писали.»; опрос списка раз в 10 000 мс и обновление `staff-nav` после прочтения.
  - Правая колонка `Thread`: `GET /api/staff/messages/{id}`, шапка (имя, `@username · `, ссылка «открыть анкету» на `/staff/applications/{id}?from=all` для `SUBMITTED`, иначе «анкета: черновик»/«без анкеты»), `AppChat side="staff"` (свои `STAFF` справа, подпись автора `authorName ?? "Вы"`, `hint` = «Придёт кандидату от бота с подписью «Организаторы ША».» при `hasTelegram`, иначе «Telegram не привязан — кандидат увидит ответ на сайте.»); при монтировании `read` (обновить список/nav/колокольчик), опрос ветки раз в 10 000 мс; отправка `POST /api/staff/messages/send` и очистка поля при `ok`.
- `usePush` (27, контракт из `app/composables/usePush.ts`):
  - `state`: `unsupported | needs-install | denied | off | on | loading`; `message: string|null`; `enable()`, `disable()`.
  - `publicKey` из публичной конфигурации (`VAPID_PUBLIC_KEY`); если пуст — `unsupported`; без `serviceWorker`/`PushManager`/`Notification` — `needs-install` на iOS (iPhone/iPad/iPod или MacIntel с touch > 1) вне standalone, иначе `unsupported`; `Notification.permission === "denied"` → `denied`; есть подписка → `on`, иначе `off`.
  - `enable`: получить регистрацию SW (если нет — сообщение «Приложение ещё загружается. Обновите страницу и попробуйте снова.»), запросить разрешение, подписаться `pushManager.subscribe({userVisibleOnly:true, applicationServerKey: base64url→Uint8Array})`, отправить `POST /api/push/subscribe {endpoint, keys}` (JSON из `subscription.toJSON()`), состояние `on`; ошибка — сообщение «Не получилось включить уведомления. Попробуйте ещё раз или в другом браузере.».
  - `disable`: найти подписку, отправить `POST /api/push/unsubscribe {endpoint}` (ошибки игнорировать), `subscription.unsubscribe()`, состояние `off`.
- Service worker/PWA (27): обработчик `push` читает JSON `{title, body, url}`, показывает `showNotification` (иконки `/icons/icon-192.png`, `lang:"ru"`, `data:{url}`); `notificationclick` открывает/фокусирует вкладку на своём origin (URL только своего origin, иначе `/cabinet`); страницы не кешируются, API не кешируются. Сервер 22 даёт payload и TTL 86400; VAPID-ключ должен быть доступен фронтенду (публичная конфигурация/эндпоинт или Jinja-переменная — решить в 27/04; см. открытые вопросы).
- Telegram:
  - Порядок обработки входящего текста в личном чате: (1) команды (`/help`, `/interviews`, `/today`, `/tomorrow`, `/cancel`, `/start`, `/password`) и сценарии мастера (тикеты 19/20); (2) `!собес` и ожидаемый черновик мастера (19/20); (3) если текст не поглощён — `message:text` → `receive_from_telegram` → ответ `reply`, если не `null`; текст, начинающийся с `/`, в этом обработчике отвечает «Такой команды нет. Есть вопрос — напишите его обычным сообщением.» (неизвестная команда не становится сообщением организаторам).
  - В группах сообщения игнорируются (`chat.type !== "private"`).
  - Документы/фото обрабатываются тикетами 15 (скан заявления по подписи «заявление») и 20 (подсказка про домашнее задание/формат); 22 их не обрабатывает.
  - Уведомления о сообщениях приходят кандидату от бота с кнопкой `web_app` на `/tg?to=%2Fcabinet%2Fmessages` (если `APP_URL` https) или текстом со ссылкой; организаторам-интервьюерам — кнопка `iv:slot:<slot>` (см. 21). В Telegram текст ответа кандидату ограничен `text.slice(0, 1500)` (тело уведомления), полный текст — в кабинете.
- Доступность/мобильность: 375 px — список и ветка по очереди, поле ввода доступно, контрастные состояния, `aria-label` у кнопок, `role="dialog"` у колокольчика; `prefers-reduced-motion` учитывается в анимациях 27/28/29.

## 11. Тесты

- Модульные:
  - `tests/messages/test_threads_logic.py`: `preview` (140 + `…`), `is_unread`, `mark_thread_read`, `thread_for` upsert (повторный вызов возвращает ту же ветку), `post_message` обрезает текст > 4000 и обновляет `lastMessageAt`/read-стороны; `BOT` не меняет read-стороны.
  - `tests/messages/test_recipients.py`: `notifyStaffRecipients` — мастер собеседования + `admin` + владелец + жёстко зашитые имена (нормализация регистра/ё), мастер анкеты и посторонний не получают; тело/URL для интервьюера (`3500`, `/staff/interviews?botSlot=`) vs обычного (`140…`, `/staff/messages?thread=`); срочность/`deliverAt=now` только при наличии слота; `notifyCandidate` — тело 1500, url `/cabinet/messages`, без ключа.
  - `tests/messages/test_bot_inbox.py`: первый текст → ветка + ACK; следующие в 30 минут без ACK; через 40 минут снова ACK; автор/via (`CANDIDATE`/`BOT`, `TELEGRAM`); незнакомый Telegram создаёт пользователя; заблокированный отклоняется (`ok:false`, сообщение не сохранено); нет сезона — отказ с текстом; порядок сообщений; граница 30 минут строго `>` (ровно 30 минут — можно ACK).
  - `tests/push/test_push_sender.py`: без ключей → `None`; с ключами — мок `pywebpush.webpush` получает subscription_info, JSON payload, `ttl=86400`, VAPID subject (дефолт `mailto:no-reply@example.com`); ошибка с `response.status_code=410` доносит код до worker.
  - `tests/mail/test_mail.py`: пустой `SMTP_URL` — запись в лог с точным форматом `[письмо] кому/тема/текст`, без исключения; заданный URL (мок SMTP) — вызов с `from` из `MAIL_FROM` или дефолтом, `to`, `subject`, `text`; ошибка SMTP пробрасывается.
- Интеграционные на PostgreSQL 16:
  - `tests/push/test_push_api_db.py`: `POST /api/push/subscribe` создаёт строку с userAgent (обрезка 300), повторный тот же endpoint другим пользователем меняет `userId` и ключи, не меняет userAgent; `unsubscribe` удаляет только свою запись (чужая остаётся); валидация URL/ключей; без сессии 403.
  - `tests/messages/test_messages_api_db.py`: кандидат пишет с сайта → ветка создана, сообщение `via=SITE`, уведомления получателям; повторный GET кандидата отмечает `candidateReadAt` и гасит все его `MESSAGES`-уведомления; организатор открывает ветку → `staffReadAt`, список `unread=0`, уведомление с точным URL погашено; ответ организатора → сообщение + уведомление кандидату; поиск `@alina`/имя; пустой сезон; 404 ветки; права `messages.reply`.
  - `tests/messages/test_bot_inbox_db.py`: `receive_from_telegram` создаёт/использует ветку и пользователя; не сохраняет заблокированному/без сезона; ACK-запись `BOT` не делает ветку прочитанной и не гасит непрочитанное у организаторов (последнее человеческое сообщение — кандидат); уведомления организаторам создаются с `via=TELEGRAM`.
  - `tests/worker/test_push_delivery_db.py` (расширение тестов 21): доставка Push получает payload из уведомления; 404/410 удаляет подписку, 500 — retry; отсутствие подписки/ключа — SKIPPED.
- Контрактные со старой версией:
  - Сравнить JSON ответов `GET /api/cabinet/messages`, `GET /api/staff/messages?q=…`, `GET /api/staff/messages/{id}` и `ThreadRow`/`ChatMessage` на одной БД-копии.
  - Сравнить последовательность записей `messages`/`message_threads` при одинаковых сценариях (сайт/Telegram/ответ) и тексты/получателей/URL/опции уведомлений; сравнить лог `sendMail` без SMTP.
- Гонки и повторные запросы:
  - Два одновременных `threadFor(seasonId, candidateId)` → одна ветка (уникальный индекс), оба получают один id.
  - Два одновременных `subscribe` на один endpoint разными пользователями → одна строка, принадлежит одному из них (последний), без ошибок.
  - Два одновременных `receiveFromTelegram` от одного пользователя: два сообщения сохраняются; проверить поведение ACK (допустим один/два — зафиксировать контракт; в исходнике без лока возможны два ACK, не считать критичным).
- Браузерные / визуальные:
  - После 27/28/29: `/cabinet/messages` и `/staff/messages` на 375 px (список/ветка, отправка, Enter/Shift+Enter, автоскролл, префикс «через Telegram»), состояния `usePush` (`unsupported`, `needs-install` для iOS Safari не standalone, `denied`, `off`, `on`), подписка/отписка в DevTools, приход тестового пуша через service worker.
- Ручная проверка:
  - Включить пуши в браузере → строка в `push_subscriptions`; отправить уведомление → приходит пуш с заголовком/текстом/url; удалить подписку в браузере и отправить → 410 → строка удалена worker; написать боту текст → ветка и ACK; ответить из кабинета → сообщение в Telegram с кнопкой.

## 12. Измеримые критерии приёмки

- [ ] `POST /api/push/subscribe` валидирует `endpoint`-URL и ключи, сохраняет userAgent ≤ 300 только при создании, при том же endpoint переводит подписку на текущего пользователя и не обновляет userAgent; ответ `{ok:true,message:"Уведомления на этом устройстве включены."}`; без сессии 403.
- [ ] `POST /api/push/unsubscribe` удаляет только запись текущего пользователя по endpoint и отвечает `{ok:true,message:"Уведомления на этом устройстве выключены."}`.
- [ ] `create_push_sender` возвращает `None` без `VAPID_PUBLIC_KEY`/`VAPID_PRIVATE_KEY`; с ключами отправляет `pywebpush` с TTL 86400, JSON `{title, body, url}`, subject из `VAPID_SUBJECT` или `mailto:no-reply@example.com`; 404/410 обрабатываются worker как удаление подписки.
- [ ] `GET /api/cabinet/messages` возвращает только свою ветку текущего сезона, отмечает `candidateReadAt` и гасит все свои `MESSAGES`-уведомления; без сезона/без ветки — `{messages:[],telegram:...}`; без сессии 401.
- [ ] `POST /api/cabinet/messages/send` валидирует текст 1..4000, создаёт/находит ветку, пишет `author=CANDIDATE, via=SITE`, уведомляет организаторов по правилам получателей (интервьюер, владелец, `admin`-роль, три зашитых имени; не мастер анкеты/посторонний), при наличии слота — срочно и сразу (`deliverAt=now`).
- [ ] `GET /api/staff/messages` отдаёт `rows` по правилам (последнее не-BOT сообщение, preview 140, unread по `CANDIDATE` и `staffReadAt`, `applicationStatus`, поиск по имени/telegramUsername, `unread` по всем веткам) и требует `messages.reply`.
- [ ] `GET /api/staff/messages/{id}` отдаёт 404 без ветки, отмечает `staffReadAt` и гасит свои уведомления с точным URL ветки; интервьюерское уведомление с `botSlot` не гасится; поля `id/name/telegramUsername/hasTelegram/application/messages` совпадают.
- [ ] `POST /api/staff/messages/open` создаёт/находит ветку для заявки текущего сезона, возвращает `{ok:true,threadId}`; чужая/несуществующая заявка — `{ok:false,message:"Анкета не найдена — обновите страницу."}`.
- [ ] `POST /api/staff/messages/send` отвечает `{ok:true}`, пишет сообщение `STAFF` и уведомление кандидату `title="Сообщение от Школы Актива"`, `body=text[:1500]`, `url="/cabinet/messages"`; без ветки — `{ok:false,message:"Переписка не найдена — обновите страницу."}`.
- [ ] `receiveFromTelegram`: нет сезона/заблокирован — точные отказы без сохранения; иначе создаёт/находит пользователя и ветку, сохраняет сообщение `CANDIDATE`, ACK не чаще раза в 30 минут на ветку (текст точный), BOT-сообщение не меняет отметки прочитанности.
- [ ] `sendMail`: пустой `SMTP_URL` печатает `[письмо] кому/тема/текст` в лог без исключения; с `SMTP_URL` отправляет plain-text с `from = MAIL_FROM || "Школа Актива <no-reply@example.com>"`.
- [ ] Все перечисленные pytest-тесты (модульные, интеграционные PostgreSQL 16, контрактные, гонки) проходят; JSON-контракты и записи БД совпадают со старой версией на одинаковой копии данных.
- [ ] Нет изменений схемы БД и ревизий Alembic.

## 13. Артефакты и документация

- Код: `app/services/push_sender.py`, `app/routers/api/push.py`, `app/services/messages.py`, `app/services/bot_inbox.py`, `app/services/mail.py`, `app/routers/api/messages_cabinet.py`, `app/routers/api/messages_staff.py`, `app/bot/handlers/messages.py`.
- Тесты: `tests/push/*`, `tests/messages/*`, `tests/mail/*`, дополнения в `tests/worker/*`.
- Документация: раздел о переписке/получателях/AC к в `docs/architecture/messages.md`; env VAPID/SMTP в `docs/runbook/notifications.md`; контракт payload пуша для 27.
- Интегратор после приёмки обновляет `docs/tickets/INDEX.md` (статус 22 и связи); другие файлы не изменяются автором.

## 14. Риски и открытые вопросы

Риски:
- Пересылка тела ответа/вопроса в уведомления (до 1500/3500 символов) может утекать в логи при ошибках или в ненастроенные каналы; не логировать тексты, соблюдать права/настройки.
- Жёстко зашитые имена получателей и `slug = "admin"` в `notifyStaffRecipients` — хрупкость при переименовании ролей/людей; переносить дословно для совместимости, вынести в конфиг — отдельное решение владельца.
- Отсутствие лока на автоответ и на проверку `lastMessageAt` при гонках — допустимые редкие дубли (см. 9).
- Ветка любого сезона доступна по id обладателю `messages.reply` — утечка/ошибка навигации; сохранить или ограничить сезоном? (открытый вопрос).
- SMTP-парсер URL/портов должен соответствовать `nodemailer.createTransport(url)`; без реальной проверки на боевом SMTP возможны расхождения TLS/порта.
- Ключ VAPID должен быть тем же, что у существующих подписок в БД; ротация ключей сломает старые подписки (они начнут падать и удаляться worker при 404/410).

Открытые вопросы:
- `lib/mail.ts` (`sendMail`) в проверенном исходнике не имеет ни одного вызова: таблица `email_login_codes` и модель `EmailLoginCode` тоже не используются маршрутами (в `server/api/auth` нет email-маршрутов). Вопрос владельцу: оставить `sendMail` как переносимую утилиту без вызовов или она должна обслуживать какой-то пропущенный/планируемый сценарий (вход по коду на почту)? По умолчанию переносим без подключения к маршрутам.
- `requireCurrentSeasonId()` внутри `defineAction` (`cabinet/messages/send`, `staff/messages/open`) при отсутствии сезона в старом коде превращается в HTTP 500 с общим сообщением (`defineAction` ловит не-`ForbiddenError`); сохранять ли это или отдавать 404 `{ok:false,message:"Сезон ещё не заведён."}`? (требует решения владельца; контрактный тест зафиксировать после решения).
- Нужно ли ограничивать `GET /api/staff/messages/{id}` и `POST /api/staff/messages/send` ветками текущего сезона? В исходнике ограничения нет.
- Как передавать `VAPID_PUBLIC_KEY` во фронтенд (Jinja-переменная, `/api/session`/`/api/config`, статический `manifest`-конфиг)? В исходнике `NUXT_PUBLIC_VAPID_PUBLIC_KEY` был runtimeConfig; в новом env `VAPID_PUBLIC_KEY` — решение 04/27.
- Нужен ли ретрай/очередь для `sendMail` и шаблоны писем? В исходнике их нет.
- Нужно ли обновлять `userAgent` при повторной подписке того же endpoint? В исходнике не обновляется (сохранить по умолчанию).
- Код ответа при невалидном query `GET /api/staff/messages` (`q.max(100)`): старый ZodError не обработан (см. открытые вопросы 21/23–25).

## 15. Чек-лист покрытия

- Маршруты API (метод + путь):
  - `POST /api/push/subscribe`
  - `POST /api/push/unsubscribe`
  - `GET /api/cabinet/messages`
  - `POST /api/cabinet/messages/send`
  - `GET /api/staff/messages`
  - `GET /api/staff/messages/{id}`
  - `POST /api/staff/messages/open`
  - `POST /api/staff/messages/send`
- Публичные маршруты: нет.
- Страницы:
  - Не закрывает; передаёт контракты для 28/29: `/cabinet/messages`, `/staff/messages` (компоненты `AppChat`, `StaffThread`), `usePush` (для 27), поведение колокольчика для уведомлений о сообщениях.
- Таблицы / enum:
  - `push_subscriptions`, `message_threads`, `messages`; чтение/обновление: `users`, `roles`, `user_roles`, `applications`, `interview_bookings`, `interview_slots`, `slot_interviewers`, `notifications`, `notification_deliveries`, `notification_preferences`.
  - Enum: `MessageAuthor`, `MessageVia`, `NotificationChannel`, `NotificationCategory`, `DeliveryStatus`.
- Команды и callback-кнопки бота:
  - Команды не закрывает (07/19/20); закрывает обработчик обычного текста (`message:text`) личного чата → `receive_from_telegram` и ответы (ACK/отказы/«Такой команды нет…»); порядок после команд/сценариев; кнопки `web_app` `/tg?to=%2Fcabinet%2Fmessages` и `iv:slot:<slot>` формируются отправителем 21 по ключам/URL из 22.
- Задания worker:
  - Не создаёт отдельный цикл; подключает `createPushSender` к `Senders.push` worker 21; доставка PUSH с payload `{title,body,url}`, TTL 86400; удаление подписок при 404/410 (21).
- Скрипты:
  - Не относятся.
- Тесты-источники:
  - `lib/messages/threads.test.ts`, `lib/messages/bot-inbox.test.ts`, `lib/notifications/notify.test.ts` (push-часть, 410), `lib/notifications/telegram-sender.test.ts` (кнопки/вложение), `bot/interviews.test.ts` (уведомление при ответе из бота), `lib/auth/telegram-users.ts` (используется, тесты 07), `lib/profile/profile.test.ts` (не относится), `app/composables/usePush.ts` (фронтенд-контракт для 27).

## 16. Оценка

Ориентир: 4–6 человеко-дней. Основные риски по срокам: точное воспроизведение правил получателей и текстов уведомлений, интеграция обработчика текста бота с порядком 19/20, реализация pywebpush/VAPID и парсинга SMTP URL, тесты гонок ветки/подписок.
