# 21 — Уведомления и отдельный worker

## 1. Цель и результат

После выполнения тикета в Python-версии работает единый вход уведомлений `notify()` / `enqueue_notifications()`: колокольчик пишется сразу, внешние доставки (Telegram, позже Push из тикета 22) ставятся в очередь `notification_deliveries`, захватываются отдельным процессом `worker` с повторами, пропуском прочитанного/заблокированного/неактуального и тихими часами 23:00–08:00 по Москве. Работают API колокольчика, прочитанности и настроек категорий, ежедневные материализаторы напоминаний (дедлайн анкеты, открытие этапа, ЦО, собеседования, резервные приглашения, анкета участия) и Telegram-отправитель с кнопками Mini App. Демонстрация: уведомление создаётся одной транзакцией, доставка не уходит через 60 секунд при прочтении на сайте, ночное несрочное переносится на 08:00 МСК, сбой повторяется три раза с паузами 2/4 минуты, а повторный проход worker не отправляет доставку дважды.

## 2. Источник в старом проекте

- Маршруты API:
  - `GET /api/notifications` — `server/api/notifications.get.ts`, `lib/notifications/inbox.ts` (`readInbox`, `INBOX_LIMIT`).
  - `POST /api/notifications/read` — `server/api/notifications/read.post.ts`, `markRead`.
  - `GET /api/notifications/preferences` — `server/api/notifications/preferences.get.ts`, `readPreferences`, `pushSubscription.count`.
  - `POST /api/notifications/preferences` — `server/api/notifications/preferences.post.ts`, `setPreference`.
  - Смежный маршрут (закрывается тикетом 15, здесь только контракт ключей/кнопки): `POST /api/notifications/arrival` — `server/api/notifications/arrival.post.ts`.
- Публичные HTTP-маршруты: нет.
- Серверные утилиты:
  - `server/plugins/notification-worker.ts` — интервал 5000 мс, материализаторы раз в 60 000 мс, флаг `running`, отключение при `NODE_ENV === "test"` или `NOTIFICATION_WORKER === "off"`, лог `[уведомления] отправлено …, не дошло …`.
  - `server/utils/action.ts` (`defineAction`), `server/utils/session.ts` (`requireUser`, `requireSignedIn`), `server/utils/season.ts`, `server/middleware/origin.ts` — общие контракты тикетов 04 и 05.
- Модули `lib`:
  - `lib/notifications/categories.ts` — `CATEGORIES`, `EXTERNAL_CHANNELS`, `channelEnabled`.
  - `lib/notifications/notify.ts` — `notify`, `enqueueNotifications`, `NotifyInput`, `NotifyOptions`.
  - `lib/notifications/schedule.ts` — `DELIVERY_DELAY_MS`, `deliveryTime`.
  - `lib/notifications/inbox.ts` — `readInbox`, `markRead`, `readPreferences`, `setPreference`.
  - `lib/notifications/worker.ts` — `processDeliveries`, `MAX_ATTEMPTS`, `TELEGRAM_GAP_MS`, `OutgoingMessage`, `PushTarget`, `Senders`, `WorkerResult`.
  - `lib/notifications/telegram-sender.ts` — `createTelegramSender`, `telegramText`, `telegramButton`, `miniAppLink`, `appUrl`.
  - `lib/notifications/selection-reminders.ts` — `materializeApplicationDeadline`, `materializeAssessmentReminders`.
  - `lib/notifications/stage-open.ts` — `materializeStageOpen`.
  - `lib/interviews/reminders.ts` — `dueReminders`, `materializeReminders`, `interviewReminderIsCurrent`.
  - `lib/interviews/reserve-invitations.ts` — `previewReserveInvitations`, `scheduleReserveInvitations`, `materializeReserveInvitations`; `lib/interviews/invitations.ts` — `interviewInviteIsCurrent`.
  - `lib/participation/store.ts` — `materializeParticipationReminders`, `participationNotification`, `participationNotificationIsCurrent`; `lib/participation/arrival-poll.ts` — `arrivalPollPath`, `isArrivalPollKey`, `arrivalPollKeyPrefix`.
  - `lib/participation/form.ts` — `PARENT_CONSENT`, `participant` константы для вложения; `lib/participation/parent-consent.ts` — `parentConsentFile`.
  - `lib/interviews/rules.ts` — `changeDeadline`, `interviewPlace`, `BOOKING_LOCK = 918274`; `lib/assessment/rules.ts` — `readPlace`, `placeLine`; `lib/stages.ts` — `stageState`.
  - `lib/notifications/push-sender.ts` — контракт `Senders["push"]`, реализация относится к тикету 22.
- Таблицы и enum:
  - `notifications`, `notification_preferences`, `notification_deliveries`, `push_subscriptions`, `settings` (JSON-задание резервной рассылки), `users`, `roles`, `user_roles`, `seasons`, `stages`, `applications`, `stage_decisions`, `assessment_groups`, `assessment_members`, `assessment_sessions`, `assessment_invites`, `participations`, `interview_slots`, `slot_interviewers`, `interview_bookings`.
  - Enum: `NotificationChannel` (`INAPP`, `TELEGRAM`, `PUSH`), `NotificationCategory` (`SELECTION`, `MESSAGES`, `REVIEW`, `SYSTEM`), `DeliveryStatus` (`PENDING`, `SENT`, `FAILED`, `SKIPPED`).
- Страницы и компоненты:
  - `app/components/app/NotificationBell.vue` (контракт для 27/28).
  - `app/pages/cabinet/settings.vue` (раздел уведомлений — контракт для 27/28, сама страница относится к 08/28).
- Бот / worker / скрипты:
  - worker в старом коде встроен в Nitro-плагин; в новом — отдельный процесс `worker`.
  - Telegram-отправитель использует `TELEGRAM_BOT_TOKEN`, `NUXT_PUBLIC_APP_URL` (в новом `APP_URL`), документ `public/participation/parent-consent.docx`.
  - `scripts/co-reopen-cant.ts` использует `notify()` (перенос скрипта — тикет 03; контракт ключа `assessment-reopen:<inviteId>` сохраняется).
- Существующие тесты:
  - `lib/notifications/notify.test.ts`, `lib/notifications/schedule.test.ts`, `lib/notifications/selection-reminders.test.ts`, `lib/notifications/stage-open.test.ts`, `lib/notifications/telegram-sender.test.ts`.
  - Косвенные контракты: `lib/participation/participation.test.ts` (напоминание участия, вложение заявления, пропуск после отправки), `bot/arrival.test.ts` (опрос приезда, `web_app`-кнопка), `lib/messages/threads.test.ts`, `lib/interviews/invitations.test.ts`, `lib/interviews/booking.ts` (вызовы `notify` из смежных тикетов).

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

- `POST`-маршруты идут через `defineAction`: тело читается как JSON (ошибка чтения → `{}`), валидируется схемой; при ошибке валидации — HTTP 200 `{ "ok": false, "message": "<первое сообщение>" }`.
- `GET /api/notifications`: query/тело не используются; требуется сессия (`requireUser`).
- `POST /api/notifications/read`: `{ "ids"?: string[] }`; каждый id `min(1)`, длина массива `max(100)`; массив может быть пустым (`ids: []` — не отметить ничего); без `ids` (или `ids: undefined`) — отметить все непрочитанные свои уведомления.
- `GET /api/notifications/preferences`: без параметров; требуется `requireUser`.
- `POST /api/notifications/preferences`: `{ "channel": "TELEGRAM" | "PUSH", "category": "SELECTION" | "MESSAGES" | "REVIEW" | "SYSTEM", "enabled": boolean }`; все поля обязательны; `INAPP` каналом не принимается.
- `notify(inputs, options)` / `enqueue_notifications(tx, inputs, options)` (внутренний контракт):
  - `NotifyInput`: `userId: string`, `category: NotificationCategory`, `title: string`, `body?: string | null`, `url?: string | null`, `key?: string | null`, `arrivalOptions?: string[]`.
  - `NotifyOptions`: `urgent?: boolean` (по умолчанию `false`), `now?: datetime` (по умолчанию сейчас, naive UTC), `deliverAt?: datetime` (переопределяет расчёт `scheduledAt` целиком), `forceTelegram?: boolean`, `telegramOnly?: boolean`.
  - Пустой список `inputs` возвращает `0` без запросов в БД.
  - `key` — ключ события; второе уведомление тому же `userId` с тем же непустым `key` не создаётся (уникальность `notifications("userId","key")`; в PostgreSQL `NULL` не конфликтует, значит уведомления без `key` не дедуплицируются).
- `deliveryTime(now, { urgent })`: `at = now + 60s`; если `urgent=true` — вернуть `at`; иначе вычислить московский час `hour = utc_hour(at + 3h)`; если `8 <= hour < 23` — вернуть `at`; если `hour >= 23` — 08:00 следующего московского дня; если `hour < 8` — 08:00 текущего московского дня. Москва фиксированно UTC+3 (без DST). Граница: 22:59:30 → `at=22:59:30+60s=23:00:30` → утро; 22:58:30 → `at=22:59:30` → ещё вечер.
- Материализаторы не имеют HTTP-входа; вызываются worker-процессом с `now` (по умолчанию сейчас).

### 3.2 Выход и ошибки

- `GET /api/notifications` → `200`:
  ```json
  {
    "items": [
      { "id": "…", "category": "SELECTION", "title": "…", "body": "…|null", "url": "…|null", "read": false, "createdAt": "ISO-дата" }
    ],
    "unread": 3
  }
  ```
  - `items`: последние 20 уведомлений пользователя (`orderBy createdAt DESC`, `take 20`), поле `key` в ответ не входит; `read = readAt !== null`; если `key` начинается с `sha-arrival:`, то `url` принудительно `/cabinet/arrival/{encodeURIComponent(id)}` (даже если в БД `url` иной). `unread` — число всех непрочитанных этого пользователя (без ограничения 20). Даты сериализуются как в Nuxt/JS (тикет 04).
  - Без сессии: `401` `{statusCode:401,statusMessage:"Нужно войти."}` (контракт `requireUser`).
- `POST /api/notifications/read` → `200 { "ok": true }`; обновляет `readAt = now` только у своих записей с `readAt IS NULL` и (если `ids` передан) `id IN ids`; чужие id игнорируются. Без сессии `defineAction` превращает `ForbiddenError("Нужно войти.")` в `403 { "ok": false, "message": "Нужно войти." }`.
- `GET /api/notifications/preferences` → `200`:
  ```json
  {
    "rows": [
      { "category": "SELECTION", "label": "Отбор", "description": "Открытие этапов, дедлайны и результаты",
        "channels": { "TELEGRAM": true, "PUSH": true } }
    ],
    "telegram": { "linked": true, "username": "nick|null" },
    "pushDevices": 1
  }
  ```
  - Порядок категорий: `SELECTION`, `MESSAGES`, `REVIEW`, `SYSTEM`; строки `REVIEW` (`staffOnly: true`) скрываются, если `!user.isStaff` (`isStaff = isOwner || является ли владельцем или имеет хотя бы одно право`); не-организатор видит 3 строки, организатор — 4.
  - Значение канала: явная запись `notification_preferences(userId, channel, category)` если есть, иначе значение по умолчанию из таблицы:
    `SELECTION` — `{TELEGRAM:true, PUSH:true}`; `MESSAGES` — `{true,true}`; `SYSTEM` — `{true,true}`; `REVIEW` — `{false,false}`.
  - `telegram.linked = user.telegramId !== null`, `telegram.username = user.telegramUsername`; `pushDevices` — количество строк `push_subscriptions` этого пользователя.
- `POST /api/notifications/preferences` → `200 { "ok": true }`; `INSERT ... ON CONFLICT (userId, channel, category) DO UPDATE SET enabled=...`; без сессии `403` с сообщением `"Нужно войти."`.
- Ошибки действий: `ForbiddenError` → HTTP 403 `{ok:false,message}`; прочие ошибки → HTTP 500 `{ok:false,message:"Не получилось. Попробуйте ещё раз или обновите страницу."}` с записью ошибки в лог (тикет 04).
- `notify()` никогда не бросает наружу: любая ошибка транзакции логируется сообщением `"Не удалось создать уведомления"` и возвращает `0`. `enqueue_notifications()` бросает ошибки (вызывается внутри транзакции доменного действия).
- Worker не имеет HTTP; результат прохода `WorkerResult`: `{ "sent": int, "skipped": int, "failed": int, "retried": int }`. Не отправленные в этот проход пропуски, не прошедшие claim, в счётчики не входят; `failed` — только после 3-й попытки; `retried` — после 1-й/2-й.
- Telegram-сообщение:
  - `telegramText`: `<b>{escapeHtml(title)}</b>` + при наличии `body` `\n\n{escapeHtml(body)}` + при `url` и базе не на `https://` `\n\n{escapeHtml(absolute(url, base))}`; экранируются только `&`, `<`, `>`. Абсолютный URL: начинается с `/` → `base + url`, иначе как есть.
  - `miniAppLink(url, base)`: если `url` начинается с `base`, отрезать `base` (пустой результат → `/`), затем если результат начинается с `/` — `{base}/tg?to={encodeURIComponent(path)}`, иначе вернуть путь без изменений.
  - `telegramButton(message, base)` порядок:
    1. `arrivalNotificationId` и `base` на `https://` → `web_app("Открыть миниапп", miniAppLink(/cabinet/arrival/{id}, base))`.
    2. `url` подходит под `^/staff/interviews\?botSlot=([a-zA-Z0-9-]{1,40})$` → callback-кнопка `"Открыть собеседование / ответить"`, `callback_data = "iv:slot:<slot>"` (работает и на http).
    3. `url === "/cabinet/interview"` → callback-кнопка `"Собеседование в боте"`, `callback_data = "ivc:menu"`.
    4. `url` есть и `base` на `https://` → `web_app(label, miniAppLink(url, base))`, `label = "Открыть анкету"` при `attachment === "parentConsent"`, иначе `"Открыть"`.
    5. иначе кнопки нет.
  - Отправка: `parse_mode = "HTML"`, `link_preview_options.is_disabled = true`. При `attachment === "parentConsent"` отправляется документ `public/participation/parent-consent.docx` с именем `"Заявление для несовершеннолетних.docx"`; `caption = text + "\n\n" + "Заявление для несовершеннолетних. Его нужно подписать у родителя или законного представителя."`; если длина caption ≤ 1024 — одно сообщение `sendDocument` с caption и кнопкой; если > 1024 — сначала `sendMessage` с текстом и кнопкой, затем `sendDocument` с одним caption без кнопки. Без вложения — `sendMessage`.

### 3.3 Права и условия доступа

- Все маршруты требуют действующую сессию (`currentUser`, блокировка пользователя обнуляет доступ сразу — тикет 05). GET используют `requireUser` (401 без сессии), действия — `requireSignedIn` (403 `"Нужно войти."` через `defineAction`). `requireSignedIn` не требует заполненного профиля и не блокирует временный пароль (в старом коде эти проверки только в `requireProfile`/`requirePermission`); сохранить это поведение.
- Чтение и изменение — только своих записей (`WHERE userId = currentUser.id` для чтения/отметки и настроек).
- Категория `REVIEW` не показывается кандидатам в настройках, но запись `notification_preferences` с ней в БД не запрещается (поведение исходника).
- Worker: доставка только пользователям `status = ACTIVE`; при `status != ACTIVE` доставка помечается `SKIPPED` с `error = "Доступ закрыт"`. Получатели без привязанного Telegram (`telegramId IS NULL`) не получают запись доставки `TELEGRAM`; пользователи без подписок `push_subscriptions` не получают запись доставки `PUSH`. `forceTelegram` игнорирует настройки категории, но требует активного пользователя и `telegramId`; `telegramOnly` отбрасывает `PUSH`.
- При создании уведомлений `enqueue_notifications` выбирает пользователей только `status = ACTIVE`; заблокированным колокольчик создаётся, но внешние доставки не ставятся (уведомление всё равно записывается, потому что `createMany` идёт до фильтра активных; см. `lib/notifications/notify.ts`).
- Прочитанность: если у уведомления `readAt IS NOT NULL`, доставка пропускается (`"Прочитано на сайте раньше"`) за двумя исключениями: ключ `sha-participation:*` (напоминания/приглашения участия) и ключ `sha-arrival:*` для канала `TELEGRAM` (опрос приезда открывается кнопкой и должен дойти даже после открытия колокольчика).

### 3.4 Побочные эффекты и аудит

- `notify` / `enqueue_notifications`: создаёт строки `notifications` (с `arrivalOptions` по умолчанию пустой массив, если не передан), затем для каждого созданного уведомления — строки `notification_deliveries` по выбранным каналам (`skipDuplicates` по уникальному `(notificationId, channel)`). Внешние каналы не создают записей для `INAPP` (колокольчик — сама строка `notifications`).
- `POST /api/notifications/read`: массово проставляет `notifications.readAt = now` (свои, непрочитанные; при `ids` — только перечисленные). Уведомления и доставки не удаляются; worker при следующем проходе пропустит прочитанное.
- `POST /api/notifications/preferences`: upsert строки `notification_preferences`; других записей и аудита нет.
- Аудит HTTP-маршрутов уведомлений не пишется (в исходнике `audit()` не вызывается). Материализатор резервных приглашений пишет аудит `interview.reserve_invites_schedule` и `interview.reserve_invites_send` (см. ниже).
- Worker: `notification_deliveries.status` переводится `PENDING → SENT | FAILED | SKIPPED`; `attempts` увеличивается при захвате; `sentAt` при успехе; `error` текст причины/ошибки (обрезка 500 символов для исключений); при повторе меняется `scheduledAt = now + 2*attempt минуты` (после 1-й ошибки +2 мин, после 2-й +4 мин), статус остаётся `PENDING`; при 404/410 от push-провайдера подписка удаляется из `push_subscriptions`.

#### Материализаторы (создают уведомления через `notify`)

1. `materializeStageOpen(now)` (`stage-open`):
   - Стадия: `stage` текущего сезона (`season.isCurrent = true`) с `kind = "APPLICATION"`; если нет или `stageState(stage, now) !== "open"` → `0`.
   - `openedAt = opensAt && opensAt <= now ? opensAt : updatedAt`; `key = "stage-open:{stageId}"`.
   - Получатели: `status = ACTIVE`, `isOwner = false`, нет ролей (`user_roles` отсутствуют), `createdAt < openedAt`, нет заявки (`applications`) этого сезона, нет уведомления с этим `key`.
   - `category = SELECTION`, `title = "Анкета открылась"`, `url = "/cabinet/application"`; `body = "Заполнить и отправить можно до {closesAt: ru-RU, Europe/Moscow, day numeric month long hour 2-digit minute 2-digit} по Москве."` (пример: `"Заполнить и отправить можно до 15 ноября в 23:59 по Москве."`), если `closesAt` есть, иначе `"Заполните её в кабинете."`; `notify(..., { now })`.
2. `materializeApplicationDeadline(now)` (`selection-reminders`):
   - Стадия `APPLICATION` текущего сезона; требуется `closesAt`, `stageState === "open"` и `0 < closesAt - now <= 24h` (строго `>` 0 и `<=` 24 ч); иначе `0`.
   - `key = "application-deadline:{stageId}:{closesAt.toISOString()}:24h"` (перенос дедлайна меняет ключ); дата в теле — `ru-RU, Europe/Moscow, day numeric, month long, hour 2-digit, minute 2-digit`.
   - Получатели: `status = ACTIVE`, `isOwner = false`, без ролей, нет отправленной заявки (`applications` этого сезона со `status = SUBMITTED`) — черновик и отсутствие заявки подходят, нет уведомления с `key`.
   - `category = SELECTION`, `title = "Не забудь отправить анкету и домашнее задание"`, `body = "До дедлайна осталось не больше суток. Дозаполни анкету, добавь домашнее задание и отправь всё до {date} по Москве. Сохранённый черновик ещё не считается отправленной анкетой."`, `url = "/cabinet/application"`, `notify(..., { now })`.
3. `materializeAssessmentReminders(now)` (`selection-reminders`):
   - Группы `assessment_groups` текущего сезона с `notifiedAt IS NOT NULL`; участники — `assessment_members` с заявкой `SUBMITTED` и пользователем `ACTIVE`. Группа без `notified`/`startsAt` или с `0 < startsAt - now <= 24h` — пропустить. `startsAt` берётся только из `group.notified.startsAt` (опубликованный снимок), не из `group.startsAt`.
   - `body = "Центр оценки — {date} по Москве. {placeLine(place)} {place.note}"` с фильтрацией пустых частей через `" "`; `placeLine` = `[building && "корпус {building}", room && "аудитория {room}"].join(", ")` с заглавной первой буквой; `place.note` из снимка; скрытые поля `group.room/title` не попадают.
   - Для каждого участника: `category = SELECTION`, `title = "Напоминание о центре оценки"`, `body`, `url = "/cabinet"`, `key = "assessment:{groupId}:{startsAtISO}:24h"`; `notify(inputs, { now })`.
4. `materializeReminders(now)` (`lib/interviews/reminders`):
   - Выборка записей: `interview_bookings.cancelledAt IS NULL`, слот `archivedAt IS NULL`, `startsAt > now` и `startsAt <= now + 36h`.
   - `changeDeadline(startsAt)` = 18:00 МСК календарного предыдущего дня (день `startsAt + 3h` в UTC→`YYYY-MM-DD`, затем `{day}T18:00:00+03:00` минус 24 ч); `interviewPlace(slot)` = `room ? "{location}, аудитория {room}" : "{location} — аудиторию сообщим дополнительно"`.
   - Перезапись: заявки с `assessmentInvite.attended = true`, `interviewReschedulesUsed < 1`, и `now >= deadline - 2h && now < deadline` → `category = SELECTION`, `title = "Перезапись на собеседование — до 18:00 сегодня"`, `body = "Если хотите выбрать другое время, сделайте это в кабинете до 18:00 по Москве. Самостоятельная перезапись доступна один раз. После 18:00 перенос возможен только через организаторов."`, `url = "/cabinet/interview"`, `key = "booking:{bookingId}:change-deadline"`, `{ urgent: true }`.
   - «Через 5 минут мастеру»: `0 < startsAt - now <= 5 мин` → каждому `slot_interviewer`: `category = SYSTEM`, `title = "Собеседование через 5 минут — напишите участнику"`, `body = "В {HH:mm} МСК, {interviewPlace}. Отправьте участнику точное место и подробности встречи в личные сообщения."` (фактически старый код пишет `В {at}, {place}. ...` без слова МСК; сохранить точный текст из исходника: `В ${at(booking.slot.startsAt)}, ${interviewPlace(booking.slot)}. Отправьте участнику точное место и подробности встречи в личные сообщения.`), `url = "/staff/applications/{applicationId}?stage=INTERVIEW"`, `key = "booking:{bookingId}:meeting-place"`, `{ now, urgent: true }`.
   - За сутки (`dueReminders`: `0 < left <= 24h`): кандидату `category = SELECTION`, `title = "Напоминание о собеседовании"`, `body = "{d MMMM}, в {HH:mm}, {interviewPlace}."` (формат даты `ru-RU, Europe/Moscow, day numeric, month long`, времени `HH:mm`), `url = "/cabinet/interview"`, `key = "booking:{bookingId}:24h"`, `notify(...)` без `urgent`/`now` (сейчас).
   - За час (`0 < left <= 1h`): кандидату `title = "Собеседование через час"`, `body = "В {HH:mm}, {interviewPlace}. Ждём вас!"`, `url = "/cabinet/interview"`, `key = "booking:{bookingId}:1h"`; каждому интервьюеру `category = SYSTEM`, `title = "Собеседование через час"`, `body = "В {HH:mm}, {interviewPlace}"`, `url = "/staff/applications/{applicationId}?stage=INTERVIEW"`, тот же `key`; `{ urgent: true }` для всей пачки.
   - `interviewReminderIsCurrent(key, now)`: если ключ не `^booking:([^:]+):(24h|1h|change-deadline|meeting-place)$` → `true`. Иначе запись должна существовать, `cancelledAt IS NULL`, `slot.startsAt > now`; для `meeting-place` — `startsAt - now <= 5 мин`; для `change-deadline` — `attended = true && interviewReschedulesUsed < 1 && deadline-2h <= now < deadline`; иначе `true`.
   - `interviewInviteIsCurrent(key, userId, now)`: для ключа `^interview-invite:(.+)$` проверяет наличие `applications` с `seasonId = группа 1`, `userId`, `status = SUBMITTED`, `assessmentInvite.attended = true`, нет активной записи (`bookings` с `cancelledAt IS NULL`), нет опубликованного решения `INTERVIEW` (`decisions` с `stageKind = INTERVIEW` и `publishedAt IS NOT NULL`); для остальных ключей `true`.
5. `materializeReserveInvitations(now)` и сервис резервных приглашений (`lib/interviews/reserve-invitations.ts`):
   - `jobId(seasonId) = "interview-reserve-invites:{seasonId}"`; JSON в `settings.data` (схема: `seasonId`, `actorId`, `applicationIds: string[]`, `sendAt: ISO datetime`, `status: "PENDING"|"RUNNING"|"DONE"`, `leaseUntil?: ISO datetime|null`, `sent?: int`).
   - `eligible(seasonId, applicationIds?)`: заявки `seasonId`, при необходимости `id IN applicationIds`, `status = SUBMITTED`, `assessment` — участник группы, чей `session.reserve = true`, `assessmentInvite.attended = true`, нет активных записей (`bookings` с `cancelledAt IS NULL`), нет опубликованного решения `INTERVIEW`, пользователь `ACTIVE`, `isOwner = false`, без ролей, нет уведомления с `key = "interview-invite:{seasonId}"`; сортировка `lastName ASC, firstName ASC`; возвращает `applicationId`, `userId`, ФИО, `user.faculty`.
   - `previewReserveInvitations(seasonId)` → `{ people: [{applicationId,name,faculty}], scheduled: {sendAt,status,count,sent} | null }`.
   - `scheduleReserveInvitations(seasonId, actorId, sendAt, now)`: актор должен быть `ACTIVE` и иметь `interviews.manage`, иначе `{ok:false,message:"Нет права приглашать на собеседования."}`; `sendAt` — валидная дата, `sendAt > now`, разница `<= 7 суток`, московское локальное время ровно 08:00:00 (`sendAt + 3h` в UTC: часы 8, минуты 0, секунды 0), иначе `{ok:false,message:"Выберите будущую дату в 08:00 по Москве в пределах недели."}`; в транзакции `SELECT pg_advisory_xact_lock(918274)`; если существующее задание не `DONE` → `{ok:false,message:"Рассылка резерву уже запланирована. Дождитесь её выполнения."}`; если `eligible` пуст → `{ok:false,message:"Нет новых участников резервного ЦО без записи и приглашения."}`; upsert `settings` с `data`, аудит `interview.reserve_invites_schedule` (`actorId`, `entityType="season"`, `entityId=seasonId`, `meta={count,sendAt,applicationIds}`), вернуть `{ok:true,count,message:"На 08:00 МСК запланировано приглашений: {count}. Перед отправкой допуск и запись проверятся повторно."}`.
   - `materializeReserveInvitations(now)`: текущий сезон; этап `INTERVIEW` текущего сезона (первый в выборке `stages` с `kind=INTERVIEW`); если этап не open (`stageState`) → выход. Прочитать задание; если нет/невалидно/`DONE`/`sendAt > now` → выход. Транзакция с advisory-локом `918274`: повторно прочитать, проверить `status != DONE`, `sendAt <= now`, и не `(status = RUNNING && leaseUntil > now)`; установить `status = RUNNING`, `leaseUntil = now + 120_000`; вернуть job. Вне транзакции: `people = eligible(seasonId, applicationIds)`, `sent = notify(people.map(...), { now, urgent: true, deliverAt: now })` с `category=SELECTION`, `title="Приглашение на собеседование в Школе Актива"`, длинным текстом из исходника (начинается `"Привет!\n\nТы прошёл центр оценки — приглашаем на последний этап отбора, собеседование. ..."`, заканчивается `"Ждём твою запись!"`), `url="/cabinet/interview"`, `key="interview-invite:{seasonId}"`. Пересчитать `remaining = eligible(seasonId, job.applicationIds)`; `data = {...job, sent: (job.sent ?? 0) + sent, status: remaining.length ? "PENDING" : "DONE", leaseUntil: null}`; транзакция: update settings + аудит `interview.reserve_invites_send` (`actorId = job.actorId`, `entityType="season"`, `entityId=seasonId`, `meta={sent, remaining: remaining.length, scheduledAt: job.sendAt}`).
   - Важно: `notify(..., deliverAt: now, urgent: true)` ставит доставки сразу на `now`, без 60-секундной задержки и без тихих часов.
6. `materializeParticipationReminders(now)` и проверки ключей участия (перенести в модуль уведомлений, чтобы не было цикла с тикетом 15):
   - Московский день `day = YYYY-MM-DD` (Europe/Moscow, en-CA); время `due = {day}T09:00:00+03:00`; если `now < due` → `0`.
   - Выборка `participations` с `submittedAt IS NULL`, `invitedAt < due`, заявка `SUBMITTED` и опубликованное решение `INTERVIEW/PASSED` (как `shaAccepted`), сезон текущий, пользователь `ACTIVE`.
   - Для каждой: `category = SYSTEM`, `title = "Заполни анкету участника Школы Актива"`, `body = "Пожалуйста, заполни и отправь анкету в личном кабинете, чтобы подтвердить участие в Школе Актива."`, `url = "/cabinet/participation"` (из `PARTICIPATION_PATH`), `key = "sha-participation:{applicationId}:{day}"`, `options = { forceTelegram: true, telegramOnly: true, deliverAt: now }`.
   - `participationNotification(key)` — regex `^sha-participation:([a-z0-9-]+):(invite|\d{4}-\d{2}-\d{2})$`; `participationNotificationIsCurrent(match, userId, now)`: `occurrence` равно `"invite"` или сегодняшнему московскому дню, иначе `false`; затем существует `participation` с `applicationId`, `submittedAt IS NULL`, заявкой `shaAccepted` (SUBMITTED + опубликованное INTERVIEW/PASSED), `userId`, текущим сезоном.
7. Worker-цикл (`server/plugins/notification-worker.ts` → отдельный процесс):
   - При старте: если `APP_ENV == "test"` или `NOTIFICATION_WORKER == "off"` — не запускаться (в тестах worker вызывается функциями напрямую). Создать `senders = { telegram: createTelegramSender(), push: createPushSender() }` (push-отправитель тикета 22; если ключей нет — `None`).
   - Каждые 5 секунд (первый тик через 5 секунд): защита от наложения (`running`); если с прошлого запуска материализаторов прошло ≥ 60 000 мс — выполнить строго в порядке: `materializeParticipationReminders()`, `materializeReminders()`, `materializeStageOpen()`, `materializeApplicationDeadline()`, `materializeAssessmentReminders()`; затем всегда `materializeReserveInvitations()` и `processDeliveries({ senders })`. Если `sent + failed > 0` — лог `[уведомления] отправлено {sent}, не дошло {failed}`. Любая ошибка тика ловится, логируется `[уведомления] разносчик упал`, `running=false` в `finally`. При завершении процесса таймер/цикл останавливается по SIGTERM/SIGINT.
   - `processDeliveries({senders, now?, limit? = 50, gapMs? = 40})`:
     1. Выбрать `notification_deliveries` где `status = PENDING`, `scheduledAt <= now`, `orderBy scheduledAt ASC`, `take limit`; подтянуть уведомление (`title, body, url, readAt, key`) и пользователя (`telegramId, status`).
     2. Захват: `UPDATE ... SET attempts = attempts + 1 WHERE id = :id AND status = 'PENDING' AND attempts = :oldAttempts`; если `rowcount == 0` — пропустить без счётчика.
     3. `attempt = oldAttempts + 1`. Проверки по порядку (при срабатывании — `SKIPPED`, `error` точный текст, `skipped++`, `continue`):
        - `readAt IS NOT NULL` и ключ не participation и не `(arrival && channel = TELEGRAM)` → `"Прочитано на сайте раньше"`;
        - `user.status != ACTIVE` → `"Доступ закрыт"`;
        - `interviewReminderIsCurrent(key, now) == false` → `"Напоминание о записи больше не актуально"`;
        - `interviewInviteIsCurrent(key, userId, now) == false` → `"Приглашение на собеседование больше не актуально"`;
        - `participationNotification(key)` есть и `participationNotificationIsCurrent` ложно → `"Приглашение или напоминание об анкете участия больше не актуально"`.
     4. Сообщение: `{title, body, url: arrival ? arrivalPollPath(notificationId) : notification.url, arrivalNotificationId?: notificationId (для arrival+TELEGRAM), attachment?: "parentConsent" (если participation occurrence === "invite")}`.
     5. Канал `TELEGRAM`: нет sender → `SKIPPED "Бот не настроен"`; нет `telegramId` → `SKIPPED "Telegram не привязан"`; иначе `sender(chatId, message)` и `sleep(gapMs)`.
     6. Канал `PUSH`: нет sender → `SKIPPED "Пуши не настроены"`; подписки `push_subscriptions` пользователя; если 0 → `SKIPPED "Нет подписки на пуши"`; отправить по каждой: успех `delivered++`; ошибка с `statusCode ∈ {404, 410}` — удалить подписку (ошибку удаления игнорировать); иная ошибка — запомнить `lastError`; если `delivered === 0`: при `lastError` бросить его (уйдёт в retry), иначе `SKIPPED "Подписки устарели"`.
     7. Успех: `status = SENT`, `sentAt = now` (в старом коде `new Date()` фактическое; для тестируемости использовать переданный `now`), `error = NULL`, `sent++`.
     8. Исключение: текст `str(error)[:500]`; если `attempt >= 3` (`MAX_ATTEMPTS`) → `status = FAILED`, `error = text`, `failed++`; иначе `error = text`, `scheduledAt = now + attempt * 2 * 60s`, статус остаётся `PENDING`, `retried++`.

## 4. Входит в объём

1. Перенос модулей уведомлений: категории/умолчания, `notify`/`enqueue_notifications`, `deliveryTime`, inbox/preferences, `processDeliveries`, Telegram-отправитель.
2. HTTP API: `GET /api/notifications`, `POST /api/notifications/read`, `GET/POST /api/notifications/preferences` с точными контрактами и правами.
3. Отдельный процесс `worker` с циклом 5 с/60 с, отключением по `NOTIFICATION_WORKER=off` и `APP_ENV=test`, обработкой сигналов, логами и внедряемыми отправителями.
4. Материализаторы: открытие этапа, дедлайн анкеты, напоминание ЦО, напоминания собеседований (24ч/1ч/5 мин мастеру/дедлайн перезаписи), резервные приглашения (preview/schedule/materialize), напоминание анкеты участия и проверки актуальности ключей.
5. Контракт отправителя Push и подключение его к worker (реализация push-отправителя — тикет 22); при отсутствии отправителя/ключей — предсказуемый `SKIPPED`.
6. Контракты UI для колокольчика и настроек уведомлений (для 27/28) и Telegram-кнопок (Mini App / callback `iv:slot:`, `ivc:menu`).
7. Тесты и документация worker.

## 5. Не входит в объём

- Реализация Web Push (pywebpush), VAPID, `/api/push/subscribe`, `/api/push/unsubscribe`, SMTP, переписка и Telegram-входящие сообщения — тикет 22; 21 только предоставляет протокол `Senders.push` и вызывает его.
- `POST /api/notifications/arrival`, `/api/cabinet/arrival/{id}`, страница `/cabinet/arrival/[id]`, `saveArrivalChoice`/`latestArrivalPoll` — тикет 15; 21 обеспечивает подмену `url` в колокольчике, кнопку `web_app` и исключение из правила «прочитано — не отправлять» для `arrival+TELEGRAM`.
- Отправка приглашений на собеседование по кнопке/HTTP (`/api/staff/interviews/invitations`, `/api/staff/interviews/reserve-invitations`) и превью — маршруты тикета 18; 21 владеет сервисом резервных приглашений и worker-материализатором, чтобы не было цикла; 18 вызывает `previewReserveInvitations`/`scheduleReserveInvitations` и `notify` из 21.
- Доменные правила/маршруты, которые вызывают `notify`: анкеты (10), оценки (11), решения (12), ЦО (13), участие (15), собеседования (16–18), бот (19–20), сообщения (22), рассылки (24), задания дня (25) — они используют API из 21 и проверяются в своих тикетах.
- Страницы и Vue-компоненты (колокольчик, настройки, стили) — 27/28/29; в тикете зафиксированы только контракты данных/поведения.
- Схема БД и Alembic baseline — тикет 02; изменений схемы нет.
- Запуск/оркестрация процессов в Docker/compose — тикеты 01 и 30.

## 6. Зависимости

- Требует:
  - 02 — модели/таблицы `notifications`, `notification_preferences`, `notification_deliveries`, `push_subscriptions`, `settings` и всех referenced таблиц, enum-типы, baseline Alembic.
  - 04 — конфигурация/env (`APP_URL`, `TELEGRAM_BOT_TOKEN`, `NOTIFICATION_WORKER`, `APP_ENV`), сессии SQLAlchemy/UoW, формат дат, `defineAction`, время Москвы/UTC.
  - 05 — `currentUser`/`requireUser`/`requireSignedIn`, `can()`, `ForbiddenError`, Origin middleware, аудит-функция `writeAudit` (для резервных приглашений), модель угроз.
  - 09 — `stageState`, `currentSeason` (чтение этапов/сезона для материализаторов); при отсутствии переноса — те же формулы в модуле уведомлений с тестами.
- Даёт другим тикетам:
  - 22 — `notify`, очередь доставок, протокол `Senders`, worker-цикл для подключения push-отправителя и уведомления о сообщениях.
  - 24 — `notify`/`enqueueNotifications` для рассылок и приглашений участия; формат `arrivalOptions`, `key`.
  - 25 — `notify` для напоминания «Задание дня ждёт».
  - 06–20, 23, 26, 28–30 — единый контракт уведомлений, ключей и доставок; 28/29 — контракты UI; 30 — проверка очереди/worker при переключении.

## 7. Пошаговый план реализации

Пути даны в предлагаемой раскладке (`app/` — Python-пакет, `tests/` — pytest); если тикет 01 зафиксирует другие каталоги, перенести модули без изменения имён и контрактов.

1. `app/notifications/categories.py` — `CATEGORIES`, `EXTERNAL_CHANNELS`, `channel_enabled`, типы/строковые значения enum из 02.
2. `app/notifications/schedule.py` — `DELIVERY_DELAY_MS = 60_000`, `delivery_time(now, urgent)` с фиксированным UTC+3; UTC naive на входе/выходе.
3. `app/notifications/notify.py` — `NotifyInput`, `NotifyOptions`, `enqueue_notifications(tx, inputs, options)`, `notify(inputs, options)`; SQLAlchemy insert с `ON CONFLICT DO NOTHING ... RETURNING` для `notifications` и `notification_deliveries` (уникальные ключи), запросы пользователей/настроек/подписок в той же транзакции; генерация CUID через сервис 02/04.
4. `app/notifications/inbox.py` — `read_inbox`, `mark_read`, `read_preferences`, `set_preference`; обрезка 20 и подмена URL для `sha-arrival:`.
5. `app/notifications/telegram_sender.py` — `escape_html`, `app_url`, `telegram_text`, `mini_app_link`, `telegram_button`, `create_telegram_sender` на `aiogram.Bot`/`httpx` (или aiogram `Bot` API-клиент): HTML-экранирование, `parse_mode="HTML"`, отключение превью, `WebAppInfo`, `InlineKeyboardMarkup`, `FSInputFile`/`BufferedInputFile` для DOCX из `public/participation/parent-consent.docx`, лимит caption 1024.
6. `app/notifications/reminders_selection.py` — `materialize_stage_open`, `materialize_application_deadline`, `materialize_assessment_reminders`; русские форматы дат через явные месяцы/format-функцию (проверить на `Europe/Moscow`, итоговые строки как в тестах).
7. `app/notifications/reminders_interviews.py` — `due_reminders`, `change_deadline`, `interview_place`, `materialize_reminders`, `interview_reminder_is_current`, `interview_invite_is_current`; SQL-выборки по 02.
8. `app/notifications/reminders_participation.py` — `materialize_participation_reminders`, `participation_notification` regex, `participation_notification_is_current`, `arrival_poll_path`, `is_arrival_poll_key`, `saved_arrival_options`/`DEFAULT_ARRIVAL_OPTIONS` (нужны и 15; 21 использует их для URL/проверок; без импорта доменного модуля 15).
9. `app/notifications/reserve_invitations.py` — схема задания (Pydantic или ручная проверка JSON), `preview_reserve_invitations`, `schedule_reserve_invitations`, `materialize_reserve_invitations`, `BOOKING_LOCK = 918274`, advisory-lock через `SELECT pg_advisory_xact_lock(:lock)` в транзакции, lease 120 000 мс.
10. `app/notifications/worker.py` — `process_deliveries` (захват условным `UPDATE ... RETURNING`, ретраи, пропуски, удаление 404/410 подписок, `TELEGRAM_GAP_MS=40`), протоколы `TelegramSender`, `PushSender`, `Senders`; `WorkerResult` (dataclass/pydantic). Для задержки между сообщениями использовать `time.sleep(gap_ms/1000)` в отдельном потоке/процессе worker.
11. `app/worker/main.py` — CLI-точка входа (`python -m app.worker` / скрипт `sha-worker` в `pyproject.toml`): проверка env, создание senders (telegram из 21, push из 22 через фабрику с graceful `None`), цикл 5 с/60 с, флаг `running`, логи, обработка SIGTERM/SIGINT; не запускается в `APP_ENV=test`/`NOTIFICATION_WORKER=off`.
12. `app/routers/api/notifications.py` — 4 маршрута с зависимостями 04/05; `POST` — через обёртку действия; JSON-имена полей ровно как в контракте (`items`, `unread`, `rows`, `telegram`, `pushDevices`, `channels`).
13. `app/routers/api/notifications_arrival.py` — не реализуется здесь (указывается ссылка на 15); убедиться, что роутер 15 не конфликтует по пути.
14. `tests/notifications/...` — перенести и расширить тесты из раздела 11.
15. `docs/runbook/worker.md` — запуск, env, логи, диагностика `PENDING/FAILED/SKIPPED`, ручной запуск одного прохода материализаторов (диагностическая CLI-команда), ротация/очистка не описаны в исходнике — вынести в открытые вопросы.

## 8. Схема данных и Alembic

Изменения схемы не требуются. Используются существующие объекты baseline тикета 02 (52 модели, 14 enum, 38 Prisma-миграций, 7 миграций с DML; физические имена сохраняются):

- `notifications`: `id`, `userId`, `category "NotificationCategory"`, `title`, `body`, `url`, `key`, `readAt`, `createdAt`, `arrivalAnswer`, `arrivalOptions TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[]`, `arrivalChoice`; уникальный индекс `notifications_userId_key_key` (`"userId","key"`), индекс `notifications_userId_readAt_createdAt_idx`.
- `notification_preferences`: `id`, `userId`, `channel "NotificationChannel"`, `category "NotificationCategory"`, `enabled bool DEFAULT true`; уникальный `notification_preferences_userId_channel_category_key`.
- `notification_deliveries`: `id`, `notificationId`, `userId`, `channel "NotificationChannel"`, `status "DeliveryStatus" DEFAULT 'PENDING'`, `attempts int DEFAULT 0`, `scheduledAt`, `sentAt`, `error`, `createdAt`; уникальный `notification_deliveries_notificationId_channel_key`; индекс `notification_deliveries_status_scheduledAt_idx`.
- `push_subscriptions` (чтение количества и получение целей worker): `id`, `userId`, `endpoint unique`, `p256dh`, `auth`, `userAgent`, `createdAt`.
- `users`, `roles`, `user_roles`, `seasons`, `stages`, `applications`, `stage_decisions`, `assessment_groups`, `assessment_members`, `assessment_sessions`, `assessment_invites`, `participations`, `interview_slots`, `slot_interviewers`, `interview_bookings`, `settings` — только чтение/обновление существующих колонок; FK/каскады не меняются.
- Для резервных приглашений `settings.id` — строка `interview-reserve-invites:{seasonId}`, `settings.data` — JSON; новых колонок/таблиц нет.

Первый релиз Python схему не меняет; миграции Alembic в этом тикете не создаются.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- `notify()` открывает одну транзакцию на весь батч: вставка уведомлений (`skipDuplicates` по `(userId,key)`), чтение пользователей/настроек/подписок, вставка доставок (`skipDuplicates` по `(notificationId,channel)`). При ошибке вся транзакция откатывается, `notify` возвращает `0`. `enqueue_notifications(tx, ...)` выполняется в транзакции вызывающего действия (например, приглашение участия в 15).
- Дубликат `key` для того же пользователя: второе уведомление не создаётся, доставки по нему не создаются; повторный вызов идемпотентен. Уведомления с `key IS NULL` не дедуплицируются.
- Захват доставки: условное обновление по `(id, status='PENDING', attempts=старое значение)`. Два пересекающихся прохода worker: только один увеличит `attempts`; второй получит `rowcount=0` и пропустит запись. Дополнительный advisory-lock для доставок не используется (в исходнике нет).
- Один процесс worker (по архитектуре) + локальный флаг `running` против наложения тиков; если в будущем появится несколько воркеров, условный захват всё равно обеспечивает единственную отправку (кроме возможного дубля при падении между отправкой и записью `SENT` — поведение исходника, зафиксировать в рисках).
- Ретраи: `attempts` увеличивается только при захвате; 1-я/2-я ошибка — `PENDING` с новым `scheduledAt = now + attempt*2 мин`; 3-я — `FAILED`. Прочитанность/блокировка/неактуальность проверяются после захвата, поэтому таким доставкам `attempts` уже увеличивается (в исходнике так же).
- Материализаторы идемпотентны за счёт `key`: `stage-open:{stageId}`; `application-deadline:{stageId}:{closesAtISO}:24h`; `assessment:{groupId}:{startsAtISO}:24h`; `booking:{bookingId}:change-deadline|meeting-place|24h|1h`; `sha-participation:{applicationId}:invite|YYYY-MM-DD`; `interview-invite:{seasonId}` (и дедупликация получателей по отсутствию такого уведомления). Повторный запуск раз в минуту не создаёт дублей; при переносе дедлайна/времени меняется ключ и создаётся новая запись.
- Резервные приглашения: общий advisory-lock `pg_advisory_xact_lock(918274)` (тот же `BOOKING_LOCK`, что у расписания/записи собеседований тикетов 16–18) защищает планирование и захват job; lease `RUNNING` 120 с защищает от зависшего воркера; `DONE` терминален; при частичной отправке (`notify` вернул меньше ожидаемого) job возвращается в `PENDING` с `sent` и `remaining` по результату повторной проверки `eligible`. Важно: `scheduleReserveInvitations` и `materializeReserveInvitations` должны использовать один и тот же числовой ключ `918274`.
- `notify` никогда не отменяет доменное действие; при недоступности БД/ошибке сериализации вызывающий код получает `0` и продолжает работу.
- Проверка `stageState`: `mode = OPEN` → open; `mode = CLOSED` → closed; `AUTO`: без `opensAt` или `now < opensAt` → upcoming, `closesAt && now >= closesAt` → closed, иначе open.

## 10. Интерфейс, PWA, Telegram

Страницы и компоненты реализуются в 27/28/29; тикет 21 фиксирует обязательные контракты:

- `AppNotificationBell` (27/28, аналог `app/components/app/NotificationBell.vue`):
  - Загружает `GET /api/notifications` при рендере и опрашивает раз в 30 000 мс, дополнительно обновляет при `visibilitychange` (visible).
  - Кнопка с `aria-label` `"Уведомления: N новых"` или `"Уведомления"`, `aria-expanded`, значок непрочитанных (`9+` при > 9), `aria-hidden`.
  - Панель `role="dialog" aria-label="Уведомления"`; список до 20: точка непрочитанного, заголовок, body (line-clamp 2), относительное время (`formatDistanceToNowStrict` с русской локалью, суффикс «назад»/«через»); пусто — `"Пока ничего нового."`; кнопка `"Прочитать все"` → `POST /api/notifications/read {}`; клик по элементу → отметить его (`{ids:[id]}`) и перейти по `item.url`; ссылка `"Настроить уведомления"` → `/cabinet/settings`. Закрытие по Escape и клику вне; мобильный вид на 375 px (панель фиксированная по ширине экрана сверху).
- `/cabinet/settings` (28, данные из 21):
  - Блок Telegram: статус `telegram.linked/username`; если не привязан — кнопка привязки (вызывает `POST /api/telegram/link` из 23 и открывает ссылку).
  - Блок пушей: состояния `unsupported | needs-install | denied | off | on | loading` из `usePush` (тикет 22/27), тексты как в исходнике; кнопки «Включить»/«Выключить на этом устройстве».
  - Таблица тем: строки `rows` (для кандидата без `REVIEW`), колонки «Тема», «Telegram», «Пуш»; переключатели `role="switch"`, `aria-checked`, `aria-label="{label}: Telegram|пуш"`; клик оптимистично меняет состояние и отправляет `POST /api/notifications/preferences {channel, category, enabled}`.
  - Заголовок «Уведомления», пояснение «На сайте уведомления видны всегда — в колокольчике. Здесь — куда ещё их присылать.»; ссылка «← Кабинет».
- Telegram (21):
  - Сообщения отправляются от бота с HTML-разметкой и inline-кнопкой: `web_app` на `/tg?to=<path>` (для всех уведомлений с `url` и для опроса приезда `arrivalNotificationId`), callback `iv:slot:<slot>` для `/staff/interviews?botSlot=<slot>`, callback `ivc:menu` для `/cabinet/interview`. Локально (`base` не https) кнопок нет, URL добавляется текстом. Обработчики callback — 19/20; 21 гарантирует точные `callback_data` и подписи.
  - При недоступности Telegram API сообщение не доставляется, доставка уходит в retry по правилам worker.
- PWA/service worker: отправка push-показа и клика — 27; 21 передаёт payload `{title, body, url}` через 22. `tg?to=` обрабатывается страницей `/tg` тикетов 07/27.

## 11. Тесты

- Модульные (`tests/notifications/...`, pytest):
  - `test_schedule.py`: все 5 случаев из `schedule.test.ts` (день +60с; 23:30 → 08:00 следующего; 03:00 → 08:00 того же; 22:59:30 → утро; urgent ночью +60с).
  - `test_categories.py`: умолчания 4 категорий, `channel_enabled` с явной настройкой и без, скрытие `REVIEW` для не-staff.
  - `test_telegram_sender.py`: экранирование `< > &`, текст без дубля URL на https, локальная ссылка строкой без кнопки, `mini_app_link`, кнопки для arrival/`botSlot`/`/cabinet/interview`/обычной ссылки, `parentConsent` (документ + caption ≤ 1024 и > 1024, `web_app` на `/tg?to=%2Fcabinet%2Fparticipation`) — мок Telegram API.
  - `test_reminders_selection.py`, `test_stage_open.py`: точные тексты/ключи/получатели/исключения/перенос дедлайна/ночной режим (все сценарии из `selection-reminders.test.ts` и `stage-open.test.ts`).
  - `test_reminders_interviews.py`: `due_reminders` (24h/1h), `change_deadline`, `interview_reminder_is_current` для отменённой/прошедшей/неактуальной перезаписи; тексты `materialize_reminders`; `interview_invite_is_current`.
  - `test_reserve_invitations.py`: валидация 08:00 МСК/неделя/прошлое; advisory-лок и повторное планирование; частичная отправка/`PENDING`/`DONE`; lease; аудит-записи; точный текст приглашения.
  - `test_participation_reminders.py`: 09:00 МСК, `invitedAt < due`, `telegramOnly`, `forceTelegram`, ключ дня, отмена доставки после `submittedAt`, `participation_notification_is_current`.
- Интеграционные на PostgreSQL 16:
  - `test_notify_db.py`: колокольчик сразу и без дублей по `key`; доставки только активным и включённым/доступным каналам; `REVIEW` по умолчанию без внешних доставок; `forceTelegram`/`telegramOnly`/`deliverAt`; `notify` возвращает 0 при ошибке (мок/битая БД) и не бросает.
  - `test_worker_db.py`: пороги `scheduledAt`; прочитанное/заблокированное/неактуальное; нет senders → `SKIPPED` с точными причинами; ретраи 1/2/3 и `FAILED`/`SENT`; удаление подписки при 404/410; `limit`, порядок, `TELEGRAM_GAP_MS`; `WorkerResult`.
  - `test_inbox_prefs_api.py`: HTTP-контракты 4 маршрутов (401/403/200, `items` без `key`, лимит 20, `unread` общий, подмена URL опроса, `ids: []` vs отсутствие `ids`, порядок/скрытие `REVIEW`, `pushDevices`, `telegram`).
  - `test_worker_loop.py`: запуск/остановка, порядок и частота материализаторов (5 с/60 с, первый проход), отключение `APP_ENV=test` и `NOTIFICATION_WORKER=off`, лог ошибок и продолжение работы.
- Контрактные со старой версией:
  - На одной копии БД сравнить JSON `GET /api/notifications`, `GET /api/notifications/preferences`, результат `POST /read`/`POST/preferences`; сравнить сформированные тексты/клавиатуры Telegram для набора сообщений (включая `parentConsent`, `arrivalNotificationId`, `botSlot`) и строки `WorkerResult`/статусы доставок после одинаковой последовательности вызовов.
- Гонки и повторные запросы:
  - Два параллельных `processDeliveries` на одну доставку → отправлено ровно один раз, `attempts` увеличился один раз.
  - Два параллельных `notify` с одним `key` → одна строка `notifications`, один набор доставок.
  - Два параллельных `materializeReserveInvitations` → один захват job (advisory-lock + lease), повторная отправка не дублируется по `key`.
  - Повторный `materializeStageOpen`/`Deadline`/`Assessment` → 0 новых записей.
- Браузерные / визуальные:
  - После реализации 27/28: колокольчик на 375 px (открытие, Escape, клик вне, скролл списка, бейдж 9+), настройки (переключатели, состояния push/telegram), уведомление в Telegram с кнопкой Mini App; проверка в `tests/browser` сценария 28/29.
- Ручная проверка:
  - Запустить `worker`, создать тестовое уведомление в 14:00 МСК → доставка через ~60 с; в 23:30 МСК несрочное → `scheduledAt` 08:00 следующего дня; отключить токен бота → `SKIPPED "Бот не настроен"`; прочитать уведомление за 50 с → `SKIPPED "Прочитано на сайте раньше"`; проверить логи.

## 12. Измеримые критерии приёмки

- [ ] `GET /api/notifications` возвращает последние 20 уведомлений своими, `unread` по всем непрочитанным, `url` опроса приезда = `/cabinet/arrival/{id}`, без `key` в JSON; без сессии — 401.
- [ ] `POST /api/notifications/read` с `{ids: [...]}` отмечает только свои и только перечисленные; с `{}` — все свои непрочитанные; с `{ids: []}` — ничего; без сессии — 403 `{ok:false,message:"Нужно войти."}`.
- [ ] `GET /api/notifications/preferences` отдаёт 3 строки кандидату и 4 организатору, умолчания `REVIEW` = `{TELEGRAM:false,PUSH:false}`, остальные = true; `POST` сохраняет/обновляет запись и возвращает `{ok:true}`.
- [ ] `notify` создаёт уведомление и доставки в одной транзакции; повтор с тем же `key` не создаёт дублей; неактивный пользователь не получает доставок; `forceTelegram` игнорирует настройку категории; `telegramOnly` исключает `PUSH`; ошибка не выбрасывается наружу.
- [ ] `delivery_time`: все 5 тестов `schedule.test.ts` проходят; тихие часы 23:00–08:00 МСК соблюдаются, `urgent` и `deliverAt` их обходят.
- [ ] `processDeliveries`: claim через условное обновление; пропуски с точными причинами; 404/410 удаляют подписку; 3 попытки с задержками 2/4 минуты; статусы `SENT/FAILED/SKIPPED`; два параллельных прохода не отправляют дважды; задержка между Telegram-сообщениями ≥ 40 мс по умолчанию.
- [ ] Telegram-отправитель формирует тексты/кнопки по всем правилам (HTML-экранирование, `web_app` `/tg?to=`, `iv:slot:`, `ivc:menu`, локальный URL строкой, DOCX заявления с caption-лимитом 1024); тесты `telegram-sender.test.ts` воспроизведены и проходят.
- [ ] Материализаторы создают уведомления с точными ключами/текстами/получателями: `stage-open`, `application-deadline`, `assessment`, `booking:*`, `sha-participation:*`, `interview-invite:{seasonId}`; повторный запуск возвращает 0.
- [ ] Резервные приглашения: планирование только на 08:00 МСК в пределах недели, advisory-lock `918274`, lease 120 с, статусы `PENDING/RUNNING/DONE`, аудит `interview.reserve_invites_schedule`/`interview.reserve_invites_send`, частичная отправка корректно переводит в `PENDING`/`DONE`.
- [ ] Отдельный процесс `worker`: интервал 5 с, материализаторы раз в 60 с в заданном порядке, reserve каждый тик, логи, устойчивость к ошибкам, корректное завершение; не запускается при `APP_ENV=test`/`NOTIFICATION_WORKER=off`.
- [ ] Все перечисленные pytest-тесты (модульные, интеграционные на PostgreSQL 16, гонки) проходят; контрактные сравнения со старой версией совпадают.
- [ ] Нет изменений схемы БД и нет новых ревизий Alembic; физические имена таблиц/колонок/enum не изменены.

## 13. Артефакты и документация

- Код: `app/notifications/*`, `app/worker/main.py`, `app/routers/api/notifications.py`, тесты `tests/notifications/*`.
- Документация: `docs/runbook/worker.md` (запуск, env, логи, диагностика); запись о контрактах уведомлений/ключей в `docs/architecture/notifications.md` (если структура docs принята тикетом 01).
- Интегратор после приёмки обновляет `docs/tickets/INDEX.md` (статус 21 и связи); автор тикета README/INDEX/шаблон и чужие тикеты не изменяет.

## 14. Риски и открытые вопросы

Риски:
- Двойная отправка при падении процесса между внешним вызовом и записью `SENT` — свойство исходного дизайна; снижение: ограничить один worker, логировать, при необходимости позже ввести outbox-идемпотентность (вне миграции).
- Большие батчи `notify` (рассылка на сотни/тысячи) — объём одной транзакции; проверить на нагрузочном стенде тикета 30.
- Хрупкость строковых форматов дат (`ru-RU` Intl) — зафиксировать точные строки тестами, не полагаться на системную локаль Python; использовать явный словарь месяцев/формат.
- Рассинхрон дублируемых pure-правил (интервью/участие) с тикетами 15–18 — покрыть тестами и сверить с интегратором.
- Утечка персональных данных в логах ошибок — не логировать тела сообщений/анкет; в `notify` логировать только факт ошибки.

Открытые вопросы:
- Нужен ли в новом процессе worker отдельный диагностический CLI-режим «выполнить материализаторы один раз» и ручной запуск доставки? В исходнике есть только HTTP/плагин; вариант — да, команда `python -m app.worker --once` (требует решения владельца/тикета 01).
- Очистка старых `notification_deliveries`/`notifications`/`skipped` в исходнике отсутствует; оставлять бессрочно или добавить ретеншен? (требует решения владельца; по умолчанию не добавлять).
- Нужно ли несколько реплик worker в эксплуатации? Архитектурный план фиксирует один worker; при нескольких репликах возможны редкие дубли при сбое после отправки (см. риск).
- Единый источник констант `changeDeadline`, `interviewPlace`, `BOOKING_LOCK=918274`, `stageState` между 16–18 и 21: в тикете 21 они реализованы локально ради ацикличности; интегратору решить, вынести ли в общий `app/domain/rules.py` после сведения графа.
- Код ответа при невалидном query у GET-маршрутов (в старом коде необработанный `ZodError`): для `/api/notifications/preferences` параметров нет; для будущих GET-фильтров 22–25 зафиксировать в контрактных тестах отдельно (см. открытые вопросы тикетов 22–25).

## 15. Чек-лист покрытия

- Маршруты API (метод + путь):
  - `GET /api/notifications`
  - `POST /api/notifications/read`
  - `GET /api/notifications/preferences`
  - `POST /api/notifications/preferences`
  - (не закрывает, относится к 15: `POST /api/notifications/arrival`; к 22: `POST /api/push/subscribe`, `POST /api/push/unsubscribe`)
- Публичные маршруты: нет.
- Страницы:
  - Не закрывает; передаёт контракты для 27/28: `/cabinet/settings` (блок уведомлений, состояния push/Telegram, тумблеры категорий) и компонент `AppNotificationBell` (колокольчик в шапке).
- Таблицы / enum:
  - `notifications`, `notification_preferences`, `notification_deliveries`, `push_subscriptions` (чтение/подсчёт, удаление worker при 404/410), `settings` (job резервных приглашений); используемые для материализаторов/проверок: `users`, `roles`, `user_roles`, `seasons`, `stages`, `applications`, `stage_decisions`, `assessment_groups`, `assessment_members`, `assessment_sessions`, `assessment_invites`, `participations`, `interview_slots`, `slot_interviewers`, `interview_bookings`.
  - Enum: `NotificationChannel`, `NotificationCategory`, `DeliveryStatus`; значения enum `StageKind`, `DecisionOutcome`, `StageMode` читаются без изменений.
- Команды и callback-кнопки бота:
  - Команды не закрывает (19/20); формирует inline-кнопки отправителя: `web_app` на `/tg?to=...`, callback `iv:slot:<slot>` (подпись «Открыть собеседование / ответить»), callback `ivc:menu` (подпись «Собеседование в боте»); вложение `parentConsent` для приглашения участия.
- Задания worker:
  - Цикл 5 с / 60 с; `materializeParticipationReminders`, `materializeReminders`, `materializeStageOpen`, `materializeApplicationDeadline`, `materializeAssessmentReminders`, `materializeReserveInvitations`, `processDeliveries`; контракт `createPushSender` из 22.
- Скрипты:
  - Не закрывает; `scripts/co-reopen-cant.ts` (тикет 03) использует `notify` с ключом `assessment-reopen:<inviteId>` и категорией `SELECTION`.
- Тесты-источники:
  - `lib/notifications/notify.test.ts`, `lib/notifications/schedule.test.ts`, `lib/notifications/selection-reminders.test.ts`, `lib/notifications/stage-open.test.ts`, `lib/notifications/telegram-sender.test.ts`, `lib/participation/participation.test.ts` (часть про напоминания/вложение), `bot/arrival.test.ts` (часть про кнопку и доставку опроса), `lib/messages/threads.test.ts` (уведомления о сообщениях — косвенно), `lib/interviews/reminders.ts` (нет отдельного теста; покрыть в 21 и 18).

## 16. Оценка

Ориентир: 4–6 человеко-дней. Основные риски по срокам: точное воспроизведение русских форматов дат/текстов и ключей, аккуратная реализация worker-цикла и advisory-лока резервных приглашений, тесты гонок на PostgreSQL 16, согласование с тикетами 15–18 по общим pure-правилам и ключам уведомлений.
