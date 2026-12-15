# 18 — Приглашения, резервные приглашения, напоминания, актуальность доставки и выгрузки

## 1. Цель и результат

После выполнения тикета в Python-версии работают приглашения на собеседование (предпросмотр и ручная отправка), отложенные резервные приглашения на 08:00 МСК (предпросмотр, планирование, материализация с lease), материализаторы напоминаний (за 24 часа, за час, мастеру за 5 минут, о дедлайне перезаписи с 16:00 до 18:00), проверки актуальности доставок для worker, выгрузка расписания собеседований в Excel, операционная выгрузка кандидатов в Excel и сервис анонса записи через бота. Тексты приглашений, ключи уведомлений, получатели, исключения (заблокированные, организаторы, уже записавшиеся, опубликованные итоги) и формат файлов совпадают с исходником. Результат демонстрируется через `/api/staff/interviews/invitations`, `/invite`, `/reserve-invitations`, `/export`, компоненты страницы `/staff/interviews` и бота мастера (`!выгрузка`, `iv:export-candidates`, `iv:announce-preview/send`).

## 2. Источник в старом проекте

- Маршруты API:
  - `GET /api/staff/interviews/invitations` — `server/api/staff/interviews/invitations.get.ts` → `previewInvitations`.
  - `POST /api/staff/interviews/invite` — `server/api/staff/interviews/invite.post.ts` → `sendInvitations`.
  - `GET /api/staff/interviews/reserve-invitations` — `server/api/staff/interviews/reserve-invitations.get.ts` → `previewReserveInvitations`.
  - `POST /api/staff/interviews/reserve-invitations` — `server/api/staff/interviews/reserve-invitations.post.ts` → `scheduleReserveInvitations`.
  - `GET /api/staff/interviews/export` — `server/api/staff/interviews/export.get.ts` → `interviewExportFile`; заголовки `Content-Type`, `Content-Disposition`, `Cache-Control`; аудит.
- Публичные HTTP-маршруты: нет.
- Серверные утилиты: `server/utils/action.ts` (`defineAction`), `server/utils/session.ts` (`requirePermission`), `server/utils/season.ts` (`requireCurrentSeasonId`), `server/utils/audit.ts` (`audit`), `server/utils/request-meta.ts`.
- Модули `lib`:
  - `lib/interviews/invitations.ts` — `interviewInvitationText`, `previewInvitations`, `sendInvitations`, `interviewInviteIsCurrent`.
  - `lib/interviews/reserve-invitations.ts` — `previewReserveInvitations`, `scheduleReserveInvitations`, `materializeReserveInvitations`, `jobSchema`, `jobId`.
  - `lib/interviews/reminders.ts` — `dueReminders`, `materializeReminders`, `interviewReminderIsCurrent`.
  - `lib/interviews/export.ts` — `buildInterviewExport`, типы `InterviewExportSlot`, `InterviewExportDay`.
  - `lib/interviews/export-data.ts` — `interviewExportFile`.
  - `lib/interviews/export-workbook.ts` — `createInterviewWorkbook`.
  - `lib/interviews/candidate-export.ts` — `candidateExportFile`, `safeExportCell`.
  - `lib/interviews/bot-announcement.ts` — `BOT_INTERVIEW_ANNOUNCEMENT`, `previewBotInterviewAnnouncement`, `sendBotInterviewAnnouncement`.
  - `lib/interviews/rules.ts` — `changeDeadline`, `canBook`, `interviewPlace`; `lib/interviews/eligibility.ts` — `ASSESSMENT_REQUIRED` (не вызывается в этих функциях, кроме семантики).
  - `lib/notifications/notify.ts` — `notify()`; `lib/notifications/worker.ts` — `processDeliveries`, вызовы `interviewReminderIsCurrent`/`interviewInviteIsCurrent` и тексты `SKIPPED`; `lib/notifications/telegram-sender.ts` — кнопки для уведомлений; `lib/notifications/schedule.ts` — `deliveryTime`.
  - `lib/stages.ts` — `stageState`; `lib/auth/actor.ts` — `loadUser`, `displayName`; `lib/applications/staff.ts` — `fullName`; `lib/applications/review.ts` — `reviewSummary` (для candidate-export не нужен); `lib/admin/interview-guide.ts` — не здесь; `app/utils/moscow.ts` — `mskDayKey`, `mskTime`.
- Таблицы и enum: приглашения/резерв/напоминания — `notifications` (`key`, `userId`, `category`, `title`, `body`, `url`, `readAt`, `arrival*`), `notification_deliveries`, `notification_preferences`, `push_subscriptions`, `settings` (ключ `interview-reserve-invites:<seasonId>`, JSON-данные job), `interview_slots`, `slot_interviewers`, `interview_bookings`, `applications`, `assessment_invites` (`attended`), `assessment_members`, `assessment_groups`, `assessment_sessions` (`reserve`), `stage_decisions` (`stageKind=INTERVIEW`, `publishedAt`), `stages`, `seasons`, `users`, `roles`, `user_roles`, `audit_logs`. Выгрузка расписания читает `interview_slots`, `slot_interviewers`, `users`, `interview_bookings`, `applications`. Candidate-export читает: `applications`, `users`, `answers`, `form_questions`, `submissions`, `uploads`, `reviews`, `review_scores`, `criteria`, `review_markers`, `markers`, `stage_decisions`, `assessment_invites`, `assessment_sessions`, `assessment_members`, `assessment_groups`, `assessment_task_notes`, `assessment_tasks`, `interview_bookings`, `interview_slots`, `slot_interviewers`, `interview_notes`, `interview_questions`, `final_decision_comments`. Enum: `StageKind` (`INTERVIEW`), `StageMode`, `ApplicationStatus`, `DecisionOutcome`, `NotificationCategory` (`SELECTION`, `SYSTEM`), `NotificationChannel` (`INAPP`, `TELEGRAM`, `PUSH`), `DeliveryStatus`, `MessageVia` (при необходимости candidate-export).
- Страницы и компоненты: `app/pages/staff/interviews.vue` (кнопка «Скачать Excel» `href /api/staff/interviews/export`; подключение `StaffInterviewInvitations`, `StaffReserveInterviewInvitations`), `app/components/staff/InterviewInvitations.vue`, `app/components/staff/ReserveInterviewInvitations.vue`; `app/components/staff/InterviewScheduleImport.vue` (18/16).
- Бот / worker / скрипты:
  - `server/plugins/notification-worker.ts`: интервал 5 с; раз в минуту вызывает `materializeReminders()`, `materializeStageOpen()`, `materializeApplicationDeadline()`, `materializeAssessmentReminders()`, `materializeParticipationReminders()`; на каждом проходе — `materializeReserveInvitations()` и `processDeliveries({senders})`. Флаг `NOTIFICATION_WORKER=off` и `NODE_ENV=test` отключают worker.
  - `lib/notifications/worker.ts`: перед отправкой проверяет `interviewReminderIsCurrent(key, now)` (skip `"Напоминание о записи больше не актуально"`) и `interviewInviteIsCurrent(key, userId, now)` (skip `"Приглашение на собеседование больше не актуально"`).
  - `bot/interviews.ts`: `exportInterviews()` (`!выгрузка`), `iv:export-candidates`, `iv:announce-preview`, `iv:announce-send` (UI и тексты — тикет 19; сервисы выгрузок/анонса и аудит экспорта — здесь/согласованы).
  - Скриптов нет.
- Существующие тесты: `lib/interviews/invitations.test.ts`, `lib/interviews/breaks.test.ts` (резервные приглашения: 08:00, один раз, исключение записавшегося), `lib/interviews/interviews.test.ts` (напоминания: `dueReminders`, 24h/1h, дедлайн 16–18, место за 5 минут, актуальность, дедупликация), `lib/interviews/export.test.ts`, `lib/interviews/candidate-export.test.ts`, `lib/interviews/bot-staff.test.ts` (кнопка Telegram `iv:slot`, текст уведомления), `bot/interviews.test.ts` (`!выгрузка`, `iv:export-candidates`, `iv:announce-*`).

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

**GET `/api/staff/interviews/invitations`.** Без тела/query. `requirePermission("interviews.manage")`, `requireCurrentSeasonId` (404 `"Сезон ещё не заведён."`). Возвращает `{ "invitation": {count, availableSlots, state, opensAt, text} | null }`. `previewInvitations(seasonId, now)`:
- этап `stages` по `(seasonId, kind="INTERVIEW")`; нет этапа → `null`;
- адресаты (`people`): `applications` сезона, `status=SUBMITTED`, `assessmentInvite.attended=true`, нет активной записи (`bookings none cancelledAt null`), нет опубликованного решения INTERVIEW (`decisions none stageKind=INTERVIEW, publishedAt not null`), пользователь `status=ACTIVE`, `isOwner=false`, нет ролей (`roles none`), нет уведомления с ключом `interview-invite:<seasonId>` (у данного пользователя); выбирается `userId`; сортировки нет;
- `availableSlots`: активные слоты сезона (`archivedAt null`), `capacity=1`, `startsAt > now`, с интервьюерами и счётчиком активных записей; считаются те, где `canBook(startsAt, now)` и `interviewers.length===1` и активных записей `===0`;
- `state = stageState(stage, now)`; `text = interviewInvitationText(opensAt, state)`; `opensAt` — дата или `null`.
- Текст `interviewInvitationText(opensAt, state)` (дословно, с московским форматом `d MMMM, HH:mm` при наличии `opensAt`):
  - `timing`: `state==="open"` → `""`; `state==="upcoming" && opening` → `"\n\nЗапись откроется ${opening} по Москве."`; иначе → `"\n\nЗапись сейчас закрыта. О доступном времени сообщат организаторы."`;
  - итог: `"Привет!\n\nОстался последний этап отбора — собеседование.${timing}\n\nОтправь этому боту !собес и выбери удобный корпус, день и время кнопками. Можно записаться и в личном кабинете.\nОграничений по факультетам нет — приходи туда, где тебе удобно.\n\nУчти: перезаписаться (поменять время) можно только один раз и не позднее 18:00 по Москве накануне собеседования.\n\nЗаписаться на 02.11 (понедельник) возможно до 02:00 ночи 2 ноября по Москве. На другие дни запись заканчивается в 20:00 по Москве за день до собеседования.\n\nТочное место проведения собеседования (аудитория и подробности) тебе отпишут в личные сообщения за 5 минут до встречи!\n\nЖдём твою запись!"`.

**POST `/api/staff/interviews/invite`.** Схема `{}`; `requirePermission("interviews.manage")`; `sendInvitations(seasonId, actorId, now)`: актор `loadUser` активен и `can(interviews.manage)`, иначе `{ok:false,message:"Нет права приглашать на собеседования."}`; `invitationContext` отсутствует → `{ok:false,message:"Этап собеседования не создан."}`; пишет аудит `interview.invites_send` (`entityType "stage"`, `entityId stage.id`, `meta {requestedCount: people.length, state}`) **до** вызова `notify` (вне транзакции); вызывает `notify(people.map(...), {now, urgent:true})` с `category SELECTION`, `title "Приглашение на собеседование в Школу Актива"`, `body ctx.text`, `url "/cabinet/interview"`, `key "interview-invite:<seasonId>"`; возвращает `{ok:true, message:"Создано приглашений: N.", count}` — `count` равен числу реально созданных уведомлений (повтор/частичное пересечение ключей даёт 0/меньше).

**GET `/api/staff/interviews/reserve-invitations`.** Без тела/query; `requirePermission("interviews.manage")`; текущий сезон (404). Возвращает `{people: [{applicationId, name, faculty}], scheduled: {sendAt, status, count, sent} | null}`. `previewReserveInvitations(seasonId)`:
- `eligible(seasonId, applicationIds?)`: `applications` сезона, если `applicationIds` задан — `id in [...]`; `status=SUBMITTED`; есть `assessmentMember.group.session.reserve = true` (участник резервной подгруппы резервного сбора); `assessmentInvite.attended=true`; нет активной записи; нет опубликованного решения INTERVIEW; пользователь `ACTIVE`, `isOwner=false`, `roles none`, нет уведомления с ключом `interview-invite:<seasonId>`; сортировка `lastName asc, firstName asc`;
- `people` маппится `{applicationId: id, name: fullName, faculty: user.faculty}`;
- `settings` по id `interview-reserve-invites:<seasonId>`; JSON-схема job: `{seasonId, actorId, applicationIds: string[], sendAt: ISO datetime, status: "PENDING"|"RUNNING"|"DONE", leaseUntil?: ISO datetime|null, sent?: number}`; если схема валидна — `scheduled = {sendAt, status, count: applicationIds.length, sent: job.sent ?? 0}`, иначе `null`.

**POST `/api/staff/interviews/reserve-invitations`.** Схема `{sendAt: z.string().datetime({offset: true})}` (строка ISO с явным смещением/`Z`; иначе ошибка валидации `defineAction` 200 `{ok:false,message}`). `requirePermission("interviews.manage")`; `scheduleReserveInvitations(seasonId, actorId, new Date(sendAt))`:
- актор активен и `can(interviews.manage)`, иначе `"Нет права приглашать на собеседования."`;
- проверка времени: `local = new Date(sendAt + 3ч)`; должно быть `Number.isFinite`, `sendAt > now`, `sendAt - now <= 7 * 86400_000`, `local.getUTCHours() === 8 && getUTCMinutes() === 0 && getUTCSeconds() === 0`; иначе `"Выберите будущую дату в 08:00 по Москве в пределах недели."` (миллисекунды тоже должны быть 0 — `getUTCSeconds()===0`, но миллисекунды не проверяются явно; фактически `new Date(...)` с `.000`; сохранить проверку как в коде);
- в транзакции под advisory-lock `918274`: читает существующий job; если валиден и `status !== "DONE"` → `{ok:false,message:"Рассылка резерву уже запланирована. Дождитесь её выполнения."}`;
- `eligible(seasonId)`; пусто → `"Нет новых участников резервного ЦО без записи и приглашения."`;
- `data = {seasonId, actorId, applicationIds: people.map(id), sendAt: sendAt.toISOString(), status: "PENDING"}`; `settings` upsert по id; аудит `interview.reserve_invites_schedule` (`entityType "season"`, `entityId seasonId`, `meta {count, sendAt, applicationIds}`) в той же транзакции;
- ответ `{ok:true, count: people.length, message:"На 08:00 МСК запланировано приглашений: N. Перед отправкой допуск и запись проверятся повторно."}`.

**POST `/api/staff/interviews/export`.** Без тела/query; `requirePermission("interviews.manage")`; текущий сезон (404). См. 3.2 и 3.4.

**Сервис `materializeReserveInvitations(now = new Date())`** (вызывается worker каждые 5 секунд тикетом 21):
1. Находит текущий сезон с этапом INTERVIEW; если этапа нет или `stageState(stage, now) !== "open"` — выход.
2. Читает job из `settings`; если не валиден, `status==="DONE"` или `sendAt > now` — выход.
3. В транзакции под advisory-lock `918274`: повторно читает и парсит job; если не валиден/`DONE`/`sendAt > now` или (`status==="RUNNING"` и `leaseUntil > now`) → ничего не делает; иначе обновляет job: `status="RUNNING"`, `leaseUntil = now + 120_000` (ISO), возвращает job.
4. После claim: `people = eligible(job.seasonId, job.applicationIds)`; вызывает `notify(people.map(...), {now, urgent:true, deliverAt: now})`: `category SELECTION`, `title "Приглашение на собеседование в Школу Актива"`, `url "/cabinet/interview"`, `key "interview-invite:<seasonId>"`, `body`: дословно `"Привет!\n\nТы прошёл центр оценки — приглашаем на последний этап отбора, собеседование. Выбери в личном кабинете удобный корпус, день и время на этой неделе, с 3 по 8 ноября. Ограничений по факультетам нет.\n\nЗапись на каждый день закрывается в 20:00 по Москве накануне. Перезаписаться можно только 1 раз и не позднее 18:00 по Москве накануне собеседования.\n\nТочное место встречи и подробности тебе напишут в личные сообщения за 5 минут до начала.\n\nЖдём твою запись!"`;
5. `remaining = eligible(job.seasonId, job.applicationIds)` (повторная проверка после отправки); `data = {...job, sent: (job.sent ?? 0) + sent, status: remaining.length ? "PENDING" : "DONE", leaseUntil: null}`; в новой транзакции обновляет `settings` и пишет аудит `interview.reserve_invites_send` (`entityType "season"`, `entityId seasonId`, `meta {sent, remaining: remaining.length, scheduledAt: job.sendAt}`) — аудит в той же транзакции обновления settings.
   Примечание: если job после отправки снова `PENDING` (остались не отправленные), следующий проход worker снова возьмёт его (lease снят), повторно проверит `eligible` и отправит оставшимся; ключ уведомления защищает от дублей.

**Сервис `dueReminders(bookings, now)`.** Для каждой записи `left = startsAt - now`; если `left <= 0` — пропуск; если `left <= 24ч` — элемент `{bookingId, kind:"24h"}`; если `left <= 1ч` — `{bookingId, kind:"1h"}` (для записи через 40 минут будут оба элемента).

**Сервис `materializeReminders(now = new Date())`** (worker раз в минуту):
- Выборка: активные записи (`cancelledAt IS NULL`), слот не архивирован (`archivedAt IS NULL`), `startsAt > now` и `startsAt <= now + 36ч`; поля: `id` записи, `application {id, userId, interviewReschedulesUsed, assessmentInvite.attended}`, `slot {startsAt, location, room, interviewers.userId}`.
- **Дедлайн перезаписи**: отбираются записи, где `attended===true`, `interviewReschedulesUsed < 1`, `now >= changeDeadline(slot.startsAt) - 2ч` и `now < changeDeadline(slot.startsAt)`. Уведомление кандидату: `SELECTION`, title `"Перезапись на собеседование — до 18:00 сегодня"`, body `"Если хотите выбрать другое время, сделайте это в кабинете до 18:00 по Москве. Самостоятельная перезапись доступна один раз. После 18:00 перенос возможен только через организаторов."`, url `"/cabinet/interview"`, key `booking:<bookingId>:change-deadline`, `{urgent:true}`.
- **Мастеру за 5 минут**: записи с `0 < startsAt - now <= 5 мин`; каждому интервьюеру слота: `SYSTEM`, title `"Собеседование через 5 минут — напишите участнику"`, body `"В ${at}, ${interviewPlace(slot)}. Отправьте участнику точное место и подробности встречи в личные сообщения."`, url `/staff/applications/${applicationId}?stage=INTERVIEW`, key `booking:<bookingId>:meeting-place`, `{now, urgent:true}`. `at` — `HH:mm` по Москве.
- `due = dueReminders(bookings, now)`; если пуст — выход после предыдущих уведомлений.
- **За 24 часа** (`kind 24h`): кандидату `SELECTION`, title `"Напоминание о собеседовании"`, body `"${день и месяц по Москве, например «3 ноября»}, в ${at}, ${interviewPlace(slot)}."`, url `"/cabinet/interview"`, key `booking:<bookingId>:24h`, вызов `notify` без `urgent`/`now` (по умолчанию `deliveryTime(now, {urgent:false})` → задержка 60 с и тихие часы 23:00–08:00 МСК).
- **За час** (`kind 1h`): кандидату `SELECTION`, title `"Собеседование через час"`, body `"В ${at}, ${interviewPlace(slot)}. Ждём вас!"`, url `"/cabinet/interview"`, key `booking:<bookingId>:1h`; каждому интервьюеру `SYSTEM`, title `"Собеседование через час"`, body `"В ${at}, ${interviewPlace(slot)}"`, url `/staff/applications/${applicationId}?stage=INTERVIEW`, key `booking:<bookingId>:1h`; вызов `{urgent:true}`.
- Идемпотентность обеспечивается уникальностью `notifications(userId, key)` и `skipDuplicates` в `notify`; ключи привязаны к `booking.id`; при переносе/смене времени слота старые записи отменяются и создаётся новая с `booking.id` → новые ключи.

**Проверки актуальности (вызываются worker тикета 21 перед доставкой):**
- `interviewReminderIsCurrent(key, now)`: если `key` не матчит `^booking:([^:]+):(24h|1h|change-deadline|meeting-place)$` → `true` (не относится к собеседованиям). Иначе находит `interview_bookings` по id с `cancelledAt`, `slot.startsAt`, `application {interviewReschedulesUsed, assessmentInvite.attended}`. Нет записи, `cancelledAt != null` или `slot.startsAt <= now` → `false`. Для `meeting-place`: `slot.startsAt - now <= 5 минут` (и `> 0` уже гарантировано `startsAt <= now` → false); для `24h`/`1h` → `true`; для `change-deadline`: `attended===true && used < 1 && now >= changeDeadline(startsAt) - 2ч && now < changeDeadline(startsAt)`.
- `interviewInviteIsCurrent(key, userId, _now)`: если `key` не матчит `^interview-invite:(.+)$` → `true`; иначе ищет анкету `seasonId = match[1]`, `userId`, `status=SUBMITTED`, `assessmentInvite.attended=true`, нет активной записи, нет опубликованного решения INTERVIEW; возвращает `Boolean(app)`. Используется для ключа `interview-invite:<seasonId>`; при снятии явки/появлении записи/публикации решения/отмене анкеты приглашение не доставляется.
- В worker (тикет 21) при `false` доставка получает `status = SKIPPED`, `error = "Напоминание о записи больше не актуально"` / `"Приглашение на собеседование больше не актуально"`; это контракт с 21.

**Сервис `previewBotInterviewAnnouncement(seasonId, now)` / `sendBotInterviewAnnouncement(seasonId, actorId, now)`** (анонс команды `!собес`; вызывается из бота 19):
- аудитория: `applications` сезона `SUBMITTED`, `assessmentInvite.attended=true`, нет опубликованного решения INTERVIEW, пользователь `ACTIVE`, `telegramId IS NOT NULL`, `isOwner=false`, `roles none`, нет уведомления с ключом `interview-bot-access:<seasonId>`; одно из: у анкеты вообще нет записей (`bookings none`) ИЛИ есть активная запись со слотом `startsAt > now`. (Анкеты с отменённой записью и без активной тоже попадают в «нет записей»? Условие `OR [{bookings:{none:{}}}, {bookings:{some:{cancelledAt:null, slot:{startsAt:{gt:now}}}}}]`: при наличии только отменённых записей `bookings none` ложно, второй false → не попадает; сохранить.)
- `preview...` возвращает число людей.
- `send...`: `notify(people, {category:"SELECTION", title:"Запись на собеседование в боте", body: BOT_INTERVIEW_ANNOUNCEMENT, url:"/cabinet/interview", key:"interview-bot-access:<seasonId>"}, {urgent:true, now, deliverAt:now})`; текст `BOT_INTERVIEW_ANNOUNCEMENT` дословно: `"Привет! На собеседование теперь можно записаться прямо здесь, без сайта. Отправь боту !собес и выбери корпус, день и время кнопками. Если ты уже записан, в том же меню можно один раз изменить время до 18:00 по Москве накануне встречи. Новая запись закрывается в 20:00 накануне. Факультет не ограничивает выбор корпуса. Аудиторию сообщим отдельно перед встречей."`; затем аудит `interview.bot_announcement` (`entityType "season"`, `entityId seasonId`, `meta {requested: people.length, created}`) вне транзакции `notify`; возвращает `created`. Права актора проверяются вызывающим кодом бота (`botCanManageAll`, тикет 19); сам сервис `actorId` не проверяет.

### 3.2 Выход и ошибки

- Все три POST-маршрута (`invite`, `reserve-invitations`, `export` — GET) используют `defineAction` для POST и `requirePermission`; ошибки валидации — HTTP 200 `{ok:false,message}`; `ForbiddenError` — 403 `{ok:false,message}`; внутренняя — 500 `{ok:false,message:"Не получилось. Попробуйте ещё раз или обновите страницу."}`; отсутствие сезона — 404 `"Сезон ещё не заведён."`.
- `GET invitations`: `{invitation: null | {count, availableSlots, state, opensAt, text}}`; `opensAt` — ISO-строка/null; при отсутствии этапа `invitation: null`.
- `POST invite`: `{ok:true,message,count}` или `{ok:false,message}`.
- `GET reserve-invitations`: `{people:[{applicationId,name,faculty}], scheduled: {sendAt,status,count,sent}|null}`; `faculty` может быть `null`.
- `POST reserve-invitations`: `{ok:true,count,message}` или `{ok:false,message}`; ошибка схемы (`sendAt` без offset/не дата) — `{ok:false,message}` 200.
- `GET /api/staff/interviews/export`: 200, тело — бинарный XLSX; заголовки:
  - `Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`
  - `Content-Disposition: attachment; filename="sha-interviews.xlsx"`
  - `Cache-Control: private, no-store`
  - аудит `interview.export` (`entityType "season"`, `entityId seasonId`, `meta {days: file.days, slots: file.slots}` + `ip`/`userAgent`), затем запись тела; 403 без `interviews.manage`, 404 без сезона.
- **Формат книги расписания (`buildInterviewExport` + `createInterviewWorkbook`)**:
  - Вход: слоты сезона с `archivedAt IS NULL`, сортировка `startsAt asc, id asc`; для каждого слота — для каждого интервьюера и для каждой активной записи (или одной пустой строки, если записей нет): `{startsAt, endsAt, location, room, master: displayName(интервьюер), candidate: fullName(анкеты) | null}`. Если у слота несколько интервьюеров, строки дублируются для каждого; если интервьюеров нет — слот не попадает в выгрузку.
  - Группировка по московскому дню `mskDayKey(startsAt)`, сортировка дней по возрастанию ключа `YYYY-MM-DD`. Для дня: `times` — уникальные строки `${mskTime(startsAt)}–${mskTime(endsAt)}` (через en dash `–`), сортировка строковая; `masters` — уникальные `master`, сортировка `localeCompare(..., "ru")`; `cells` — ключ `${master}\0${time}` (NUL-символ), значение `${candidate ?? "Свободно"}\n${location}${room ? ` · ${room}` : ""}`, при нескольких значениях по одному ключу добавляется через `\n\n`.
  - `name` листа: `${weekday[new Date(`${date}T12:00:00Z`).getUTCDay()]} ${DD}.${MM}`, массив `["вс","пн","вт","ср","чт","пт","сб"]`, например `"пн 02.11"`.
  - Книга: creator `"Школа Актива"`; если дней нет — один лист `"Нет слотов"` с пустыми `times/masters`. Лист: `views = [{state: "frozen", xSplit: 1, ySplit: 1}]`; первая строка `["Мастер отбора / время", ...times]`; высота строки 1 = 30; заголовки bold, белый шрифт `FFFFFFFF`, заливка `FF242424`, vertical middle, wrapText; ширина столбца 1 = 29, остальных = 42; строки мастеров: `[master, ...times.map(cell || "")]`, высота `max(46, min(110, 15 * число строк в ячейке))` (пустая ячейка считается 1 строкой), alignment top/wrap, колонка 1 bold, нечётные (по 0-базе: 1,3,5… — вторая строка таблицы) строки с заливкой `FFF6F7FA`; `autoFilter` от A1 до `(max(1, masters.length+1), max(1, times.length+1))`.
  - Возвращает `{bytes: Buffer, days: days.length, slots: slots.length}`.
- **Формат книги кандидатов (`candidateExportFile(seasonId, {applicationIds?, workbook?})`)**:
  - Анкеты сезона (если `applicationIds` — только они), сортировка `lastName asc, firstName asc, id asc`; книга создаётся новая или переданная (для склейки книг); creator `"Школа Актива"`; возвращает `{bytes, candidates: apps.length}`.
  - `safeExportCell(input)`: `null/undefined` → `""`; `Date` → `botWhen(date)` (московский формат `DD.MM.YYYY, HH:MM`); не строка (число/boolean) — без изменений; строка: удаляются символы с кодом `< 32`, кроме `\n` и `\t`; если после этого строка матчит `/^\s*[=+\-@]/` — добавляется префикс `'` (защита Google Sheets от формул); возвращает строку.
  - Оформление листа: `views [{state:"frozen", ySplit:1, xSplit:2}]`, первая строка — заголовки (bold, белый `FFFFFFFF`, заливка `FF242424`, wrap, height 30); ширины колонок 1–2 = 27, остальных = 42; все строки данных alignment top/wrap; чётные (по номеру строки в таблице: 2,4…) — заливка `FFF6F7FA`; `autoFilter` A1 до `(max(1, rowCount), headings.length)`.
  - Листы и заголовки (порядок и названия дословно):
    1. `"Кандидаты"`: `["ID анкеты","ФИО","Статус анкеты","Отправлена","Факультет","Курс","Студбилет","Телефон","Telegram","Telegram ID","Почта","Логин","Статус аккаунта","Явка ЦО","Ответ на ЦО","Собес: дата и время","Корпус собеса","Перезаписей"]`; строка: `id, fullName, status, when(submittedAt), user.faculty, user.course, application.studentId ?? user.studentId, user.phone, telegramUsername ? "@"+username : "", telegramId, email, login, user.status, attended ? "Да" : "Нет", answer ?? "", when(activeBooking?.slot.startsAt), activeBooking?.slot.location, interviewReschedulesUsed`; активная запись — первая с `cancelledAt==null`; `answer` — значение enum строкой.
    2. `"Ответы анкеты"`: `["ID анкеты","ФИО","Этап","Раздел","№","Вопрос","Ответ"]`; ответы сортируются по `question.order`; значение `answer.value`: строка как есть, иначе `""` для null/undefined или `JSON.stringify`.
    3. `"Домашние задания"`: `["ID анкеты","ФИО","Этап","Текст или ссылка","Файл","Отправлено","Заменено"]`; по всем submissions.
    4. `"Оценки"`: `["ID анкеты","ФИО","Этап","Мастер","Критерий","Балл","Максимум","Комментарий к критерию","Общий комментарий","Назначено","Освобождено"]`; по reviews; если у review нет scores — одна строка с пустыми полями критерия/балла.
    5. `"Маркеры"`: `["ID анкеты","ФИО","Этап","Мастер","Маркер","Комментарий"]`.
    6. `"ЦО"`: `["ID анкеты","ФИО","Приглашение","Ответ","Явка","Резервная очередь","Резерв предложен","Сбор","Время сбора","Корпус","Аудитория","Подгруппа","Время подгруппы","Корпус подгруппы"]`.
    7. `"Комментарии ЦО"`: `["ID анкеты","ФИО","Задание","Эксперт","Комментарий"]`.
    8. `"Собеседования"`: `["ID анкеты","ФИО","Дата и время","Конец","Корпус","Аудитория","Мастер","Записан","Отменён"]`; по всем bookings (включая отменённые), для каждого интервьюера слота (или одна строка без мастера, если интервьюеров нет).
    9. `"Комментарии собесов"`: `["ID анкеты","ФИО","Блок","Вопрос","Мастер","Комментарий"]`.
    10. `"Решения"`: `["ID анкеты","ФИО","Этап","Решение","Кто принял","Принято","Опубликовано"]`.
    11. `"Комментарии итогов"`: `["ID анкеты","ФИО","Организатор","Комментарий","Добавлен"]`; комментарии сортируются `createdAt asc`; автор отсутствует → `"Организатор"`.
  - HTTP-маршрута у candidate-export нет: сервис вызывается из бота (`iv:export-candidates`, `!выгрузка` — тикет 19); аудит `candidate.export` пишет обработчик бота.

### 3.3 Права и условия доступа

- HTTP `GET invitations`, `POST invite`, `GET/POST reserve-invitations`, `GET export`: `requirePermission("interviews.manage")`; владелец проходит через `can`; `mustChangePassword` → 403 `"Сначала задайте свой пароль вместо временного."`; сезон — текущий (`requireCurrentSeasonId`, 404).
- Дополнительно `sendInvitations`/`scheduleReserveInvitations` проверяют в сервисе `actor.status === ACTIVE && can(actor, "interviews.manage")` (на случай вызова из кода/скрипта); `previewInvitations`, `previewReserveInvitations`, `materializeReserveInvitations`, `materializeReminders`, `interviewExportFile`, `candidateExportFile`, `previewBotInterviewAnnouncement`, `sendBotInterviewAnnouncement` прав не проверяют — права обязан проверить вызывающий слой. Для HTTP это `requirePermission`; для бота анонс/выгрузки кандидатов — `botCanManageAll(actor)` (`interviews.manage`, тикет 19); для `!выгрузка` — то же.
- Аудитория приглашений и резерва: только `SUBMITTED`, явка ЦО `true`, без активной записи, без опубликованного решения INTERVIEW, активные пользователи-кандидаты без ролей и не владелец, без уведомления с ключом `interview-invite:<seasonId>`. Факультет не ограничивает. Резервные приглашения дополнительно требуют участие в подгруппе сбора с `reserve=true` (через `assessment_members → assessment_groups → assessment_sessions`).
- Анонс бота: дополнительно требуется `user.telegramId != null` (доставка только в Telegram; in-app уведомление всё равно создаётся для пользователя с Telegram) и отсутствие уведомления `interview-bot-access:<seasonId>`; не попадают кандидаты с отменённой записью без активной.
- Candidate-export: только через бота с правом `interviews.manage` (тикет 19); передаёт персональные данные (почта, логин, телефон, Telegram ID, ответы, оценки, заметки) — не публиковать, не логировать, тесты только на синтетике.
- Заблокированный пользователь (`status=BLOCKED`) исключается из адресатов; доставки заблокированным пропускает worker 21.

### 3.4 Побочные эффекты и аудит

- `sendInvitations`: аудит `interview.invites_send` (`actorId`, `action`, `entityType "stage"`, `entityId stage.id`, `meta {requestedCount, state}` + `ip`/`userAgent` из `audit(event)`? маршрут вызывает сервис без `requestMeta`, сервис пишет `writeAudit` без ip/UA — сохранить); затем `notify` создаёт `notifications` и `notification_deliveries` (INAPP всегда, Telegram/PUSH по настройкам и наличию), при ошибке `notify` возвращает 0 и действие всё равно успешно с `count:0`; повтор не дублирует уведомления (уникальность `userId+key`).
- `scheduleReserveInvitations`: транзакция обновляет/создаёт `settings` job и пишет аудит `interview.reserve_invites_schedule` (`meta {count, sendAt, applicationIds}`); уведомления не создаются.
- `materializeReserveInvitations`: обновляет `settings` (claim `RUNNING` + lease 120с, затем итоговый `status/leaseUntil/sent`), создаёт уведомления `interview-invite:<seasonId>` (INAPP + доставки; `urgent:true, now, deliverAt:now`), пишет аудит `interview.reserve_invites_send` (`meta {sent, remaining, scheduledAt}`); ошибка `notify` не отменяет job (sent += 0, remaining пересчитывается, при наличии remaining job остаётся/становится PENDING). При `stageState != open` job не обрабатывается.
- `materializeReminders`: создаёт уведомления с ключами `booking:<id>:change-deadline`, `booking:<id>:meeting-place`, `booking:<id>:24h`, `booking:<id>:1h` (unicity `userId+key` защищает от дублей); `notify` вызывается по группам (deadline, meetingSoon, daily, hourly) — при сбое одной группы остальные продолжаются; аудита нет; БД-записи слотов/записей не меняются.
- `interviewExportFile`/`export.get.ts`: чтение, генерация XLSX, аудит `interview.export` (`entityType "season"`, `entityId seasonId`, `meta {days, slots}` + `ip`/`userAgent`), затем ответ.
- `candidateExportFile`: чтение всех перечисленных таблиц, генерация XLSX; аудит не пишет (его пишет обработчик бота `candidate.export`, `meta {via:"TELEGRAM", candidates, messageId}`).
- `sendBotInterviewAnnouncement`: `notify` с `urgent:true, now, deliverAt:now`; аудит `interview.bot_announcement` (`meta {requested, created}`) после `notify`; при сбое `notify` created=0, действие не бросает.
- Проверки актуальности сами ничего не пишут; worker 21 пишет `status=SKIPPED`/`error` на доставке.

## 4. Входит в объём

1. Перенос `invitations.ts`: контекст адресатов, предпросмотр, текст приглашения, отправка, `interviewInviteIsCurrent`, аудит.
2. Перенос `reserve-invitations.ts`: выбор адресатов (резервный сбор/подгруппа/явка/запись/решение/ключ), схема job в `settings`, предпросмотр, валидация 08:00 МСК/неделя/будущее, планирование под замком, материализация с claim/lease/sent/remaining, аудит.
3. Перенос `reminders.ts`: `dueReminders`, `materializeReminders` (24h, 1h, 5min мастеру, change-deadline 16–18), `interviewReminderIsCurrent`.
4. Перенос `export.ts`, `export-data.ts`, `export-workbook.ts` и маршрута `GET /api/staff/interviews/export` с точными заголовками и структурой XLSX.
5. Перенос `candidate-export.ts` (11 листов, `safeExportCell`, защита от формул, стили) как сервиса для бота.
6. Перенос `bot-announcement.ts` (аудитория, текст, ключ, предпросмотр, отправка, аудит).
7. Связка с worker 21: регистрация `materializeReminders` (раз в минуту) и `materializeReserveInvitations` (каждый проход 5 с), подключение проверок актуальности и текстов `SKIPPED` в `processDeliveries` (сам worker — 21; здесь спецификация точек подключения и тесты).
8. Контракты для UI компонентов страницы `/staff/interviews` и бота (`!выгрузка`, `iv:export-candidates`, `iv:announce-*`).
9. Тесты (раздел 11).

## 5. Не входит в объём

- Создание/импорт/пересчёт/архивирование слотов, аудитория, передача слота — тикет 16.
- Запись/перенос/отмена/допуск/дедлайны — тикет 17 (здесь используются `changeDeadline`, `canBook`, `loadInterview`-семантика).
- Сценарий собеседования, заметки, админка сценария, мастер-бот (команды/кнопки/черновики/подтверждения) — тикет 19; в этом тикете только сервисы выгрузок/анонса и их тексты; сами Telegram-обработчики — 19/20.
- `notify()`, категории/настройки, очередь доставок, захват/ретраи, тихие часы, Telegram-сендер, push/mail, worker-процесс — тикет 21 (и 22 для push/mail/сообщений); здесь только контракт и точки подключения.
- Вёрстка `InterviewInvitations.vue`, `ReserveInterviewInvitations.vue`, страницы `/staff/interviews`, ссылки скачивания — тикет 29; здесь контракт данных/состояний.
- Сид/демо-данные и DML — тикет 03; baseline — 02.

## 6. Зависимости

- Требует:
  - 01 — каркас, зависимости (`openpyxl` и др.), тесты, CI.
  - 02 — модели всех таблиц (включая `notifications`, `notification_deliveries`, `settings`, `assessment_*`, все таблицы candidate-export), baseline Alembic, naive UTC, JSONB.
  - 03 — seed/DML и синтетические тестовые данные; проверка `settings`/последовательностей.
  - 04 — `defineAction`, JSON-сериализация, московское время, формат дат, логирование.
  - 05 — права `interviews.manage`, `loadUser`, `can`, `requirePermission`, `requireCurrentSeasonId`, аудит, request meta.
  - 09 — `stageState` для этапа INTERVIEW.
  - 11 — данные оценок/истории для candidate-export (структура `reviews`/`review_scores`/`review_markers`), `displayName`/`fullName`.
  - 12 — решения/публикация (`stage_decisions.publishedAt`, `DecisionOutcome`) для исключения опубликованных из приглашений и экспорта.
  - 13 — приглашения ЦО/сборы (`assessment_invites`, `assessment_sessions.reserve`, подгруппы).
  - 14 — отметка явки `assessment_invites.attended` (без неё приглашения/резерв/напоминания не работают).
  - 16 — слоты/таблицы расписания, `rules` (`changeDeadline`, `canBook`, `interviewPlace`), формат выгрузки расписания.
  - 17 — записи/актуальность (активная запись, отмена, `interviewReschedulesUsed`, новые booking id).
  - 21 — `notify()`, `processDeliveries`, worker-цикл, тихие часы, `deliveryTime`, точки вызова материализаторов и проверок актуальности; **важно:** 18 требует 21, а 21 не должен импортировать 18 — 21 предоставляет реестр/хуки заданий и проверок, 18 регистрирует в нём `materializeReminders`/`materializeReserveInvitations`/`interviewReminderIsCurrent`/`interviewInviteIsCurrent`; иначе цикл. Если 21 уже включает эти задания по своему тексту, интегратор должен свести зависимости без цикла (например, 21 вызывает job-функции через реестр, реализация — в 18).
- Даёт другим тикетам:
  - 19 — `interviewExportFile`, `candidateExportFile`, `previewBotInterviewAnnouncement`, `sendBotInterviewAnnouncement` для команд/кнопок бота мастера; `BOT_INTERVIEW_ANNOUNCEMENT`.
  - 20 — тексты/кнопки уведомлений (`telegramButton` формирует `ivc:menu` для `/cabinet/interview`, `iv:slot` для `/staff/interviews?botSlot=`; совместимость старых кнопок — 20/21).
  - 21 — конкретные job-функции/предикаты и их контракты для worker; тексты `SKIPPED`.
  - 23/26 — данные выгрузок/аудита при необходимости (без прямых зависимостей).
  - 29 — контракты компонентов `InterviewInvitations`, `ReserveInterviewInvitations`, кнопки скачивания Excel.
  - 30 — эталонные файлы XLSX и проверки выгрузок при приёмке.

## 7. Пошаговый план реализации

Предлагаемые пути:
1. `app/services/interviews/invitations.py` — `interview_invitation_text`, `invitation_context`, `preview_invitations`, `send_invitations`, `interview_invite_is_current`; точные тексты/формат дат (`Europe/Moscow`, `ru-RU`); аудит через `write_audit` без ip/UA (как в исходнике).
2. `app/services/interviews/reserve_invitations.py` — `job_id`, Pydantic-схема job, `eligible`, `preview_reserve_invitations`, `schedule_reserve_invitations`, `materialize_reserve_invitations`; Pydantic `AwareDatetime` для `sendAt` (требует offset); проверка 08:00 МСК/7 дней; `pg_advisory_xact_lock(918274)`; lease 120 000 мс.
3. `app/services/interviews/reminders.py` — `due_reminders`, `materialize_reminders`, `interview_reminder_is_current`; SQLAlchemy-выборки с точными фильтрами и ключами; вызов `notify` с теми же опциями (см. открытый вопрос про `now` в уведомлениях); аккуратно с датами/локалью.
4. `app/services/interviews/export.py` — `InterviewExportSlot`, `InterviewExportDay`, `build_interview_export`; `msk_day_key`, `msk_time` из общего модуля времени 04 (или `app/utils/moscow.py` из 01/04).
5. `app/services/interviews/export_workbook.py` — `create_interview_workbook(days)` на `openpyxl`: freeze panes `A2`/`B2` (xSplit=1,ySplit=1), ширины, высоты, стили, `autoFilter`, имена листов, значения ячеек; для пустой книги лист `"Нет слотов"`.
6. `app/services/interviews/export_data.py` — `interview_export_file(season_id)` с выборкой слотов/интервьюеров/записей и возвратом `{bytes, days, slots}`.
7. `app/services/interviews/candidate_export.py` — `safe_export_cell`, `sheet`, `candidate_export_file(season_id, application_ids=None, workbook=None)`; 11 листов с точными заголовками/порядком/стилями; `openpyxl` вместо ExcelJS; сохранить `\n`/`\t`, фильтр контрольных символов, префикс `'` для формул.
8. `app/services/interviews/bot_announcement.py` — `BOT_INTERVIEW_ANNOUNCEMENT`, `audience`, `preview_bot_interview_announcement`, `send_bot_interview_announcement`; ключ `interview-bot-access:<seasonId>`; аудит `interview.bot_announcement`.
9. `app/api/routers/staff_interviews.py` (или `staff_interviews_export.py` в том же префиксе) — `GET /api/staff/interviews/invitations`, `POST /api/staff/interviews/invite`, `GET/POST /api/staff/interviews/reserve-invitations`, `GET /api/staff/interviews/export`; `StreamingResponse`/`Response` с байтами и точными заголовками (включая `Content-Disposition` с кавычками и `private, no-store`).
10. Точки подключения worker (совместно с 21): `app/workers/jobs/interview_reminders.py` (`materialize_reminders` раз в минуту) и `app/workers/jobs/interview_reserve_invites.py` (`materialize_reserve_invitations` каждый проход 5 с); реестр предикатов `interview_reminder_is_current`/`interview_invite_is_current` с текстами `SKIPPED`.
11. Тесты: `tests/unit/interviews/test_reminders.py`, `test_invitations_text.py`, `test_export.py`, `test_candidate_export.py`; `tests/integration/interviews/test_invitations.py`, `test_reserve_invitations.py`, `test_reminders.py`, `test_exports.py`; `tests/contract/test_interview_export_contract.py`, `test_candidate_export_contract.py`; `tests/races/test_interview_invitations_races.py`.
12. Документация: `docs/interviews.md` (ключи уведомлений, расписание материализаторов, lease резерва, формат XLSX, защита от формул); передать контракт в 19/21/29; отметить зависимости в `INDEX.md` через интегратора.

## 8. Схема данных и Alembic

Изменения схемы не требуются. В исходнике 52 модели, 14 enum, 38 Prisma-миграций (7 с DML), 166 API-маршрутов; baseline Alembic тикета 02 сохраняет физические имена в кавычках (`"notifications"`, `"notification_deliveries"`, `"settings"`, `"interview_slots"`, `"interview_bookings"`, `"assessment_invites"`, `"assessment_members"`, `"assessment_groups"`, `"assessment_sessions"`, `"stage_decisions"`, `"users"`, `"applications"` и все таблицы candidate-export), `TIMESTAMP(3)` naive UTC, JSONB (`settings.data`, `notifications` поля), enum-типы, индексы и FK.

Ключевые объекты, используемые тикетом:
- `notifications`: уникальность `notifications_userId_key_key` (`@@unique([userId, key])`), `key` nullable; `category`, `title`, `body`, `url`, `readAt`; индексы `(userId, readAt, createdAt)`.
- `notification_deliveries`: уникальность `(notificationId, channel)`, статус `PENDING`, `scheduledAt`; создаётся `notify()` (21).
- `settings`: `id TEXT PK`, `data JSONB`, `"updatedAt"`; строки `interview-reserve-invites:<seasonId>` (job), а также ключи панелей/черновиков бота (`bot-interview-panel:*`, `bot-candidate-interview-panel:*`, `bot-interview:*`) — не пересекаются, но сохранять JSON-схемы.
- `interview_slots`: `"archivedAt"`, `"startsAt"`, `"endsAt"`, `"location"`, `"room"`, `"capacity"`, `"seasonId"`.
- `interview_bookings`: `"cancelledAt"`, `"createdAt"`, `"slotId"`, `"applicationId"`.
- `assessment_invites`: `"attended"`, `"applicationId"`; `assessment_members` → `assessment_groups` → `assessment_sessions.reserve`.
- `stage_decisions`: `"stageKind"`, `"publishedAt"`.
- Специальных индексов под `settings` нет; JSON job хранит `applicationIds` массивом (объём — число адресатов).
- Релевантные Prisma-миграции уже в baseline: `20261001063235_soobshcheniya`/`notifications` и последующие миграции уведомлений/опросов явки (`20261008123610_assessment_center`, `20261025192754_assessment_sessions`, `20261025202536_assessment_session_capacity`, `20261025205559_assessment_reserve_queue`, `20261027164910_assessment_day_booking` — DML, `20261101143000_interview_campus_booking` — DML, `20261101230621_interview_slot_archive`, `20261126000000_arrival_poll`, `20261126120000_arrival_poll_options`); DML воспроизводится в 03. Новых ревизий Alembic в этом тикете нет; сверка схемы в 02/30.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- **`sendInvitations`.** Аудит пишется до `notify` без общей транзакции (сбой аудита прерывает действие, сбой `notify` — нет, `notify` возвращает 0). Уникальность `(userId, key)` в `notifications` и `skipDuplicates` в `notify` делают повторную отправку идемпотентной: повторный вызов создаёт 0 новых уведомлений; параллельные вызовы могут оба записать аудит, но дублей уведомлений не будет. Ключ содержит только сезон, поэтому новое приглашение в том же сезоне после смены состояния не создаётся (как в исходнике).
- **`scheduleReserveInvitations`.** Одна транзакция под `pg_advisory_xact_lock(918274)`: чтение существующего job, проверка `status !== "DONE"` (PENDING/RUNNING блокируют новое планирование), выборка адресатов, upsert `settings`, аудит. Параллельные запросы сериализуются: второй получит `"Рассылка резерву уже запланирована..."`. После `DONE` можно запланировать новую рассылку (перезапись settings новым job).
- **`materializeReserveInvitations`.** Первая транзакция под 918274: проверка `sendAt <= now`, статуса и lease; при `RUNNING` с `leaseUntil > now` — выход (другой worker уже обрабатывает); иначе запись `RUNNING` + `leaseUntil = now + 120с`. Это условный захват под замком; при падении процесса lease истекает через 120 с, следующий проход (каждые 5 с) подхватит job. После отправки — новая транзакция обновления settings и аудита (без advisory-lock в исходнике). `notify` дедуплицирует по ключу `interview-invite:<seasonId>`; `eligible` перепроверяется до и после отправки, поэтому записавшийся или получивший приглашение не получает повторно; если `remaining` пуст — `DONE`, иначе `PENDING` и обработка повторится на следующем проходе. **Риск:** во второй транзакции нет перепроверки, что settings всё ещё содержит тот же job/lease — при одновременном новом планировании после `DONE` возможна перезапись; см. открытые вопросы; при желании владельца добавить условное обновление по `leaseUntil`/`sendAt`, не меняя внешний контракт.
- **`materializeReminders`.** Не использует явных транзакций/замков; идемпотентность через уникальные ключи уведомлений (`userId, key`) и `notify` с `ON CONFLICT DO NOTHING`; параллельные проходы worker (если они возможны) не создают дублей. Ключи `booking:<booking.id>:...` уникальны для записи; после отмены записи/пересоздания с новым id старые остаются в БД, но не доставляются благодаря проверке актуальности. Повторный вызов в том же окне (16–18, 24ч, 1ч, 5 мин) не создаёт новых уведомлений. `change-deadline`: окно `[deadline-2ч, deadline)`; при переносе дедлайна/смене записи ключ меняется.
- **Проверки актуальности.** Вызываются worker 21 перед каждым каналом доставки; не пишут данные; при неактуальности доставка помечается `SKIPPED` с точным `error`. Гонка «доставка уже захвачена worker, но запись отменили между захватом и проверкой»: проверка читает свежую запись из БД; при отмене до проверки — skip; после проверки до `SENT` — сообщение может уйти (как в исходнике). Ключи других уведомлений не затрагиваются (проверка возвращает `true`).
- **Экспорт.** Чтение без транзакции; генерация XLSX в памяти; `audit` вызывается после генерации и до отправки ответа; при сбое аудита — ошибка (как в исходнике). Candidate-export — чтение; аудит делает вызывающий обработчик бота.
- **`sendBotInterviewAnnouncement`.** Без замка; `notify` создаёт уведомления с уникальным ключом `interview-bot-access:<seasonId>`; параллельные вызовы не создают дублей, аудит может появиться у обоих с `created=0`/`N`. Аудитория пересчитывается в момент вызова.
- **Повторы/идемпотентность:** POST invite повторно — `ok:true,count:0` если все уже приглашены; POST reserve повторно до DONE — `ok:false`; GET preview — без побочных эффектов; GET export — каждый вызов пишет аудит, файл генерируется заново; materializers повторяемы без дублей.

## 10. Интерфейс, PWA, Telegram

Контракт для вёрстки (тикет 29) и бота (19):
- `StaffInterviewInvitations.vue` → в 29: кнопка «Пригласить на собеседования» (`aria-expanded`), при открытии — загрузка `GET /api/staff/interviews/invitations`; состояния `pending` — «Проверяем адресатов…»; если `null` — «Не удалось загрузить приглашение или этап не создан.»; иначе: «Готовы к приглашению: **N**. Только прошедшие ЦО без записи и без предыдущего приглашения. Все факультеты.», при `state==="upcoming"` — «Запись откроется {opensAt d MMMM, HH:mm} МСК.» / «Дата открытия пока не указана.»; если `availableSlots===0` — предупреждение «Свободных будущих слотов пока нет. Участникам станет доступен выбор времени после заполнения расписания.»; текст приглашения в блоке `whitespace-pre-line`; `UiNotice` результата; кнопка «Отправить N приглашение/приглашения/приглашений» (плюрализация ru), disabled при `count===0` или `pending`; подпись «Приглашения отправляются только по нажатию этой кнопки. Действие сохраняется в журнале.».
- `StaffReserveInterviewInvitations.vue` → в 29: кнопка «Пригласить новых участников резерва в 08:00»; при открытии — `GET /api/staff/interviews/reserve-invitations`; описание «Только участники резервных подгрупп с явкой, без записи и предыдущего приглашения.»; при `scheduled` — статус «Рассылка: {sendAt d MMMM, HH:mm} МСК. Адресатов: N. Завершена, приглашений создано: S.» или «Ожидает отправки.»; «Готовы к приглашению: N.»; список людей `name · faculty`; поле даты/времени по Москве (по умолчанию сегодня 08:00 МСК); подсказка «Приглашение предложит выбрать время на оставшуюся неделю. Перед отправкой запись и допуск проверятся повторно.»; кнопка «Запланировать приглашения резерву» disabled при пустом списке или `scheduled && status !== "DONE"`; `UiNotice`; `aria-expanded`.
- Страница `/staff/interviews`: ссылка «Скачать Excel» скачивает `/api/staff/interviews/export` как `sha-interviews.xlsx` (атрибут `download`), доступна только при `interviews.manage`; при ошибке 403/404 показать сообщение/уведомление; мобильный вид 375 px, кнопки ≥ 36–44 px, состояния загрузки/ошибки/пустоты.
- Telegram/бот: сервисы предоставляют `previewBotInterviewAnnouncement`/`sendBotInterviewAnnouncement` и `interviewExportFile`/`candidateExportFile` для кнопок `!выгрузка`, `iv:export-candidates`, `iv:announce-preview`, `iv:announce-send` (обработчики и тексты — тикет 19). Telegram-уведомления с `url="/cabinet/interview"` получают кнопку `ivc:menu` («Собеседование в боте»), уведомления с `url="/staff/interviews?botSlot=<id>"` — кнопку `iv:slot:<id>` («Открыть собеседование / ответить») через `telegramButton` тикета 21; старые сообщения с этими кнопками должны продолжать работать (20). Для приглашений в боте отдельной кнопки нет — стандартная кнопка Web App/ссылка по `url` (`/cabinet/interview` обрабатывается специальным правилом `telegramButton` → `ivc:menu`).
- PWA/service worker: новых экранов/кэша нет; уведомления о напоминаниях и приглашениях приходят через общие каналы 21/22; ссылки ведут в существующие страницы кабинета.

## 11. Тесты

- Модульные:
  - `dueReminders`: запись через 23 часа → `24h`; через 40 минут → `24h` и `1h`; через 2 суток и прошедшая — нет; порядок элементов как в исходнике.
  - `interviewInvitationText`: open (без timing-блока), upcoming с датой («Запись откроется 2 ноября, 10:00 по Москве.») и без даты (closed-фраза), closed; полный текст/слова «!собес», «18:00», «02:00», «20:00»; формат дат МСК.
  - Валидация резервного времени: 08:00:00 МСК в пределах 7 дней ок; 08:00:01/07:59/прошлое/через 7 дней + 1 секунда/без offset — ошибка; `sendAt.toISOString()` сохраняется.
  - `buildInterviewExport`: группировка по московским дням, сортировка дней/времени/мастеров, формат `пн 02.11`, `times`, `masters`, ячейки `"Свободно\nКорпус"`, `"ФИО\nКорпус · 12"`, склейка нескольких значений `\n\n`.
  - `safeExportCell`: null/undefined/Date/число/boolean; удаление управляющих символов кроме `\n\t`; экранирование `=HYPERLINK("evil")`, `" =1+1"`, `+`, `-`, `@`; URL без изменений.
  - `createInterviewWorkbook`/`candidateExportFile` на openpyxl: имена листов, заголовки, значения ключевых ячеек, freeze panes, ширины, высоты, автофильтр, заливка/шрифт шапки, пустая книга `"Нет слотов"`; 11 листов и точные заголовки.
- Интеграционные на PostgreSQL 16:
  - `previewInvitations`: этап отсутствует → `null`; в выборку попадают только `SUBMITTED`+явка, без записи, без опубликованного решения, без предыдущего ключа; исключаются неактивные, владелец, роли, без явки, с активной записью, с опубликованным решением; факультет не важен; `availableSlots` учитывает только свободные будущие слоты с `canBook`, одним мастером и capacity 1; `state`/`opensAt`/`text`.
  - `sendInvitations`: актор без права → отказ; нет этапа → отказ; аудит `interview.invites_send` с `requestedCount`/`state`; `notify` создаёт уведомления с ключом `interview-invite:<seasonId>`, `SELECTION`, точным текстом, `url`, `urgent`; повтор → `count:0`, дублей нет; `interviewInviteIsCurrent` true/false после снятия явки, появления записи, публикации решения; для чужого ключа true.
  - `previewReserveInvitations`: только участники резервной подгруппы резервного сбора с явкой, без записи/приглашения/решения; сортировка ФИО; `scheduled` из `settings`.
  - `scheduleReserveInvitations`: не 08:00/прошлое/>7 дней → отказ; успешное планирование → `settings.data` с `applicationIds` и `status=PENDING`, аудит `interview.reserve_invites_schedule`; повтор до DONE → отказ; после DONE → новое планирование.
  - `materializeReserveInvitations`: до `sendAt` ничего; при закрытом/будущем этапе ничего; в `sendAt` создаёт уведомления с ключом/текстом, `status=DONE`, `sent=1`, аудит `interview.reserve_invites_send`; повторный вызов не дублирует; записавшийся между планированием и утром исключается (job `DONE`, 0 уведомлений); lease: параллельные вызовы — один claim; `RUNNING` с lease в будущем пропускается; истёкший lease подхватывается; частичная отправка оставляет `PENDING` и `remaining`.
  - `materializeReminders`: 24h/1h создаются по одному разу (ключи `booking:<id>:24h`/`1h`), прошедшие и отменённые не получают; `change-deadline` с 16:00 до 18:00 накануне (15:59:59 нет, 16:00 да, 17:00 без дубля, 18:00 нет), использовавшим перезапись/без явки не приходит; `meeting-place` только мастеру за 5 минут (09:54:59 нет, 09:55 да, повтор без дубля), отменённая запись/после начала — `interviewReminderIsCurrent` false; уведомления 24h не urgent (тихие часы), 1h/deadline/meeting-place urgent; `interviewReminderIsCurrent` для `24h`/`1h` активна до начала, для `change-deadline` окно/условия, для `meeting-place` ≤5 минут.
  - `interviewExportFile`/`GET export`: права, 404 сезона, заголовки ответа, аудит `interview.export` с `days`/`slots`, содержимое листов/ячеек, пустое расписание `"Нет слотов"`, архивные слоты исключены, отменённые записи исключены, слот без интервьюеров пропущен, несколько записей в одном слоте (capacity >1 старый формат) склеиваются.
  - `candidateExportFile`: 11 листов, порядок/заголовки, сортировка анкет, фильтр по `applicationIds`, данные из всех таблиц (ответы, ДЗ, оценки, маркеры, ЦО, комментарии ЦО, собеседования включая отменённые, комментарии собесов, решения, комментарии итогов), `safeExportCell` применяется ко всем ячейкам, `candidates` счётчик; переданный `workbook` дописывается.
  - `sendBotInterviewAnnouncement`: аудитория только с Telegram, без уведомления `interview-bot-access`, без отменённой-без-активной записи, с активной будущей записью; `preview` = число; отправка создаёт уведомления с `url`, `key`, `urgent`, `deliverAt now`, аудит `{requested, created}`; повтор `created=0`, уведомление одно.
- Контрактные со старой версией:
  - Сравнить JSON `invitations`, `reserve-invitations`, `invite`, `reserve-invitations` (успех/ошибки/403/404) и точные русские тексты/ключи.
  - Сравнить структуру XLSX: имена листов, заголовки, значения ячеек (включая переводы строк, `·`, экранирование формул), число строк/столбцов; бинарное равенство файлов не требуется (разные генераторы), стили/ширины/высоты/автофильтр проверить свойствами openpyxl.
  - Сравнить точные `title/body/url/key/category` уведомлений и `meta` аудита, `settings.data` job.
- Гонки и повторные запросы:
  - Два параллельных `sendInvitations` → уведомлений по числу адресатов, не больше; два параллельных `scheduleReserveInvitations` → один успех, второй отказ; два параллельных `materializeReserveInvitations` → ровно один claim и один набор уведомлений; повторный вызов после DONE — 0; `materializeReminders` одновременно дважды → по одному уведомлению каждого ключа; отмена/перенос записи между созданием напоминания и проверкой актуальности → `SKIPPED`; `scheduleReserveInvitations` после DONE + старый materialize (риск перезаписи, проверить документированное поведение/решение).
  - Параллельный `sendBotInterviewAnnouncement` → один набор уведомлений на ключ.
- Браузерные / визуальные:
  - `/staff/interviews` (в 29) на 375 px и desktop: предпросмотр приглашения, предупреждение об отсутствии слотов, отправка, планирование резерва (disabled/статус DONE), скачивание Excel; проверка открытия файла; ошибки 403/404 и состояния загрузки.
- Ручная проверка:
  - Прогнать приглашение на тестовой базе, проверить Telegram-доставку и кнопку `ivc:menu`, отсутствие дублей; запланировать резерв на ближайшие 08:00 МСК (или подменить время в тестовом окружении), увидеть отправку/аудит; создать запись за 25 часов/50 минут/6 минут и проверить напоминания; скачать `sha-interviews.xlsx` и открыть в Excel/Google Sheets; выгрузить кандидатов через бота и проверить экранирование формулы `=HYPERLINK`.

## 12. Измеримые критерии приёмки

- [ ] Все 5 HTTP-маршрутов (`GET invitations`, `POST invite`, `GET/POST reserve-invitations`, `GET export`) реализованы с точными путями/методами/правами/кодами/заголовками; контрактные тесты проходят.
- [ ] Аудитория приглашений и резервных приглашений совпадает с исходником по всем условиям (ЦО, запись, опубликованное решение, роль/владелец, блокировка, ключ); повтор не создаёт дублей; аудит `interview.invites_send`/`interview.reserve_invites_schedule`/`interview.reserve_invites_send` с точными `meta`.
- [ ] `interviewInvitationText` и тексты резервного/анонимного уведомлений/напоминаний совпадают дословно, включая формат московских дат и ключи `interview-invite:<seasonId>`, `booking:<id>:24h|1h|change-deadline|meeting-place`, `interview-bot-access:<seasonId>`.
- [ ] Планирование резерва принимает только будущее 08:00 МСК в пределах 7 дней, блокирует вторую задачу до `DONE`, материализация использует claim/lease 120 с, перепроверяет `eligible` до/после отправки и корректно ставит `PENDING/DONE/sent`, не отправляя уже записавшимся.
- [ ] `materializeReminders` создаёт ровно по одному уведомлению каждого типа в своих окнах (24h, 1h, 5 min мастеру, 16:00–18:00 дедлайн), не шлёт использовавшим перезапись/без явки/отменённым/прошедшим; `interviewReminderIsCurrent` и `interviewInviteIsCurrent` возвращают точные значения и интегрированы с worker 21 с точными `SKIPPED`-текстами.
- [ ] `GET /api/staff/interviews/export` отдаёт валидный XLSX с `Content-Type`, `Content-Disposition: attachment; filename="sha-interviews.xlsx"`, `Cache-Control: private, no-store`, листами-днями/строками-мастерами/столбцами-временем и пишет аудит `interview.export`; `candidateExportFile` создаёт 11 листов с точными заголовками, экранирует формулы и не содержит лишних управляющих символов.
- [ ] `previewBotInterviewAnnouncement`/`sendBotInterviewAnnouncement` работают по контракту, аудит `interview.bot_announcement` с `{requested, created}`, повтор не дублирует.
- [ ] Тесты гонок (invite/reserve/materialize/reminders/announce) и контрактные тесты XLSX/JSON проходят на PostgreSQL 16; схема БД не изменена; новых ревизий Alembic нет.
- [ ] Компоненты страницы `/staff/interviews` (29) демонстрируют все состояния раздела 10 на 375 px и desktop; бот (19) успешно вызывает сервисы выгрузок/анонса.

## 13. Артефакты и документация

- Код: `app/services/interviews/invitations.py`, `reserve_invitations.py`, `reminders.py`, `export.py`, `export_workbook.py`, `export_data.py`, `candidate_export.py`, `bot_announcement.py`; точки worker-заданий `app/workers/jobs/interview_reminders.py`, `interview_reserve_invites.py`; роутер `app/api/routers/staff_interviews.py` (маршруты приглашений/резерва/экспорта) или выделенный `staff_interviews_export.py` с тем же префиксом.
- Тесты: `tests/unit/interviews/test_reminders.py`, `test_invitations_text.py`, `test_export.py`, `test_candidate_export.py`; `tests/integration/interviews/test_invitations.py`, `test_reserve_invitations.py`, `test_reminders.py`, `test_exports.py`, `test_bot_announcement.py`; `tests/races/test_interview_invitations_races.py`; `tests/contract/test_interview_export_contract.py`, `test_candidate_export_contract.py`.
- Документация: `docs/interviews.md` (ключи и тексты уведомлений, окна напоминаний, job резерва и lease, формат XLSX, защита от формул, состав адресатов); передать контракт в 19/21/29; отметить зависимости 18 → 16,17,21 и обратное подключение 21 через реестр в `INDEX.md` через интегратора. `README.md`, `INDEX.md`, `_template.md` не изменяются.
- Новых миграций Alembic и скриптов нет; шаблоны страниц — в 29.

## 14. Риски и открытые вопросы

Риски:
- Расхождение ExcelJS и openpyxl в стилях/ширинах/высотах/имени листа (ограничения Excel: длина имени листа ≤ 31 символ, запрещённые символы `[]:*?/\\`, дубликаты имён) — проверить на реальных данных, для имён `пн 02.11` безопасно; сверить свойства ячеек и автофильтр.
- Локаль `ru-RU` и `Europe/Moscow` в Python зависят от ICU/tzdata; закрепить в образе/тестах (проект уже использует PostgreSQL ICU `ru-RU`; для Python — `tzdata`/системные локали), сверить строки месяцев/дней.
- `settings` job хранит массив `applicationIds` в JSONB; при большом числе адресатов возможен рост строки/блокировок; при необходимости ограничить батч (не менять контракт без решения).
- Уведомления/`notify` общие с 21; рассинхрон текстов `SKIPPED` или порядка проверок сломает тесты воркера — зафиксировать строки в контрактных тестах и согласовать с 21.
- Ошибка в расчёте `eligible` (резервная подгруппа через `assessment_members→groups→sessions.reserve`) может исключить/включить лишних; покрыть интеграционными тестами с реальными связями.
- В `candidateExportFile` много персональных данных; не логировать содержимое, не коммитить реальные файлы, тесты только на синтетике.

Открытые вопросы:
1. В исходнике `materializeReminders` в одних вызовах `notify` передаёт `now`, в других нет (deadline — `{urgent:true}`, meetingSoon — `{now, urgent:true}`, daily — `{}`, hourly — `{urgent:true}`). В production `now` по умолчанию совпадает с текущим временем, поэтому поведение одинаково; для тестов с внедряемым временем предлагается передавать `now` во все вызовы `notify` (иначе `scheduledAt` будет зависеть от реальных часов). Нужно ли сохранить буквально вызовы без `now` или унифицировать передачу `now`? Рекомендация: унифицировать `now` в Python-сервисе и зафиксировать в контрактных тестах; требует подтверждения интегратора 21.
2. Первая отправка резервных приглашений использует жёстко заданный текст «на этой неделе, с 3 по 8 ноября» (календарная привязка 2026 года). Оставлять текст дословно для совместимости или сделать динамическим по датам слотов/сезона? Рекомендация: в первом релизе сохранить дословно, вопрос на будущий сезон — требует решения владельца.
3. В `materializeReserveInvitations` финальное обновление `settings` и аудит выполняются вне advisory-lock и без условной проверки, что job всё ещё тот же; возможна гонка с новым планированием после `DONE`. Оставлять как в исходнике или добавить условное обновление (проверка `sendAt`/lease) без изменения внешнего контракта? Рекомендация: добавить условное обновление как защиту от потери новой задачи; требует решения владельца/интегратора.
4. `sendBotInterviewAnnouncement` не проверяет права актора внутри сервиса (это делает бот) — оставить так или продублировать проверку по `actorId` (`loadUser` + `can interviews.manage`)? Рекомендация: продублировать проверку для защиты от ошибочного вызова, вернув `ok:false`/0; контракт аудита не меняется.
5. `interviewExportFile` при слоте с несколькими интервьюерами дублирует строки кандидата для каждого мастера; при слоте без интервьюеров слот не попадает в выгрузку. Сохранять ли это поведение (старые слоты/аномалии данных) или явно выводить «Мастер не назначен»? Рекомендация: сохранить как в исходнике, зафиксировать тестом.
6. Анонс бота включает в себя `user.telegramId != null`, но кладёт уведомление в in-app колокольчик и ставит доставки по общим настройкам; push/Telegram-доставка зависит от настроек категории `SELECTION` и наличия Telegram. Сохранять ли `SELECTION` (а не `SYSTEM`), как в исходнике? Рекомендация: сохранить.
7. `candidateExportFile` не имеет HTTP-маршрута и доступен только через бота; нужно ли добавить отдельный HTTP-маршрут для администраторов (в исходнике его нет) — в первом релизе не добавлять, иначе расширение поверхности доступа; решение владельца.

## 15. Чек-лист покрытия

- Маршруты API (метод + путь):
  - `GET /api/staff/interviews/invitations`
  - `POST /api/staff/interviews/invite`
  - `GET /api/staff/interviews/reserve-invitations`
  - `POST /api/staff/interviews/reserve-invitations`
  - `GET /api/staff/interviews/export`
- Публичные маршруты: нет.
- Страницы: `/staff/interviews` (компоненты `InterviewInvitations`, `ReserveInterviewInvitations`, ссылка «Скачать Excel» — контракт/состояния; вёрстка 29).
- Таблицы / enum: `notifications`, `notification_deliveries`, `notification_preferences`, `push_subscriptions`, `settings`, `interview_slots`, `slot_interviewers`, `interview_bookings`, `applications`, `assessment_invites`, `assessment_members`, `assessment_groups`, `assessment_sessions`, `stage_decisions`, `stages`, `seasons`, `users`, `roles`, `user_roles`, `audit_logs`, а также таблицы candidate-export (`answers`, `form_questions`, `submissions`, `uploads`, `reviews`, `review_scores`, `criteria`, `review_markers`, `markers`, `assessment_task_notes`, `assessment_tasks`, `interview_notes`, `interview_questions`, `final_decision_comments`); enum `StageKind` (`INTERVIEW`), `StageMode`, `ApplicationStatus`, `DecisionOutcome`, `NotificationCategory` (`SELECTION`, `SYSTEM`), `NotificationChannel`, `DeliveryStatus`, `MessageVia`.
- Команды и callback-кнопки бота: `!выгрузка`, `iv:export-candidates`, `iv:announce-preview`, `iv:announce-send` (UI/роутинг 19/20; сервисы здесь); кнопки Telegram-уведомлений `ivc:menu`, `iv:slot:<id>` (21/20).
- Задания worker: `materializeReminders` (раз в минуту), `materializeReserveInvitations` (каждый проход 5 с), проверки `interviewReminderIsCurrent`/`interviewInviteIsCurrent` в `processDeliveries` (worker-движок — 21; функции/точки подключения — здесь).
- Скрипты: нет.
- Тесты-источники: `lib/interviews/invitations.test.ts`, `lib/interviews/breaks.test.ts`, `lib/interviews/interviews.test.ts`, `lib/interviews/export.test.ts`, `lib/interviews/candidate-export.test.ts`, `lib/interviews/bot-staff.test.ts`, `bot/interviews.test.ts`, `lib/notifications/selection-reminders.test.ts` (смежные напоминания), `lib/notifications/telegram-sender.test.ts` (кнопки `iv:slot`/`ivc:menu`).

## 16. Оценка

Ориентировочно 4–6 человеко-дней: 0,5 — текст приглашений и аудитория, 1 — резервное планирование и материализация с lease, 1,5 — напоминания и предикаты актуальности, 1 — экспорт расписания, 1,5 — candidate-export (11 листов/стили/экранирование), 0,5 — анонс бота и тесты. Основные риски по срокам: совместимость XLSX-оформления и локали, интеграция с worker 21 без циклической зависимости, точные тексты/ключи уведомлений, гонки резервного job/lease.
