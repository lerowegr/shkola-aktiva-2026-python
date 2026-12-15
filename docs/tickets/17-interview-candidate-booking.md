# 17 — Допуск после ЦО, запись, перенос, отмена, лимит переносов и дедлайны

## 1. Цель и результат

После выполнения тикета кандидат видит состояние собеседования в кабинете (`GET /api/cabinet/interview`), может первично записаться и один раз перенести запись (`POST /api/cabinet/interview/book`), а `POST /api/cabinet/interview/cancel` всегда отказывает с направлением к организаторам. Организатор с правом `interviews.manage` может вручную перенести/отменить запись и восстановить лимит перезаписи (`POST /api/staff/interviews/booking`). Допуск требует отправленной анкеты и отметки явки на ЦО (`assessment_invites.attended`), все изменения атомарны под `BOOKING_LOCK = 918274`, проверка явки использует `SELECT ... FOR UPDATE`, дедлайны считаются по Москве (первичная запись — 20:00 накануне, 02.11.2026 — до 02:00; перенос — один раз до 18:00 накануне). При записи создаются/удаляются пустые оценки INTERVIEW и ставятся уведомления кандидату и мастерам.

## 2. Источник в старом проекте

- Маршруты API:
  - `GET /api/cabinet/interview` — `server/api/cabinet/interview.get.ts` → `loadInterview`.
  - `POST /api/cabinet/interview/book` — `server/api/cabinet/interview/book.post.ts` → `book`.
  - `POST /api/cabinet/interview/cancel` — `server/api/cabinet/interview/cancel.post.ts` → `cancel`.
  - `POST /api/staff/interviews/booking` — `server/api/staff/interviews/booking.post.ts` → `manageBooking`.
  - Смежные маршруты-потребители (не реализуются здесь, но используют контракт): `GET /api/staff/applications/[id]` (карточка этапа INTERVIEW), `GET /api/staff/interviews` (целевые слоты для формы переноса), `GET /api/staff/assessment/*` (отметка явки — тикет 14), `POST /api/cabinet/interview` бота — тикеты 19/20.
- Публичные HTTP-маршруты: нет.
- Серверные утилиты: `server/utils/action.ts` (`defineAction`), `server/utils/session.ts` (`requireUser`, `requireSignedIn`, `requireProfile`, `requirePermission`), `server/utils/season.ts` (`requireCurrentSeasonId`; `loadInterview` сам ищет текущий сезон), `server/utils/audit.ts`, `server/utils/request-meta.ts` (`requestMeta`).
- Модули `lib`:
  - `lib/interviews/booking.ts` — `BookingResult`, `CandidateInterview`, `context`, `loadInterview`, `syncReviews`, `book`, `cancel`; `setSlotInterviewers` относится к тикету 16.
  - `lib/interviews/eligibility.ts` — `ASSESSMENT_REQUIRED`, `hasAssessmentAttendance` (сырой SQL `SELECT attended FROM assessment_invites WHERE "applicationId" = $1 FOR UPDATE`).
  - `lib/interviews/rules.ts` — `changeDeadline`, `canReschedule`, `bookingDeadline`, `canBook`, `interviewPlace`, `BOOKING_LOCK`, `INTERVIEW_BREAK_MS` (реализуются в 16).
  - `lib/interviews/scheduling.ts` — `InterviewScheduleError`, `validateInterviewer`, `checkOverlap`.
  - `lib/interviews/manage.ts` — `manageBooking` (вместе с `restoreSlot`/`updateRoom`, которые относятся к 16).
  - `lib/stages.ts` — `stageState`, `StageState`.
  - `lib/applications/decisions.ts` — `candidateDecision(userId, seasonId, "INTERVIEW")`.
  - `lib/applications/staff.ts` — `fullName`.
  - `lib/notifications/notify.ts` — `notify()` (контракт тикета 21).
  - `lib/auth/actor.ts` — `loadUser`, `can`/`canAny`; `lib/permissions.ts`.
- Таблицы и enum: `seasons`, `stages` (`StageKind.INTERVIEW`, `StageMode`, `opensAt`, `closesAt`), `applications` (`status`, `interviewReschedulesUsed`, ФИО), `assessment_sessions`, `assessment_invites` (`attended`, блокировка `FOR UPDATE`), `interview_slots` (`archivedAt`, `capacity`, `startsAt`, `endsAt`, `location`, `room`), `slot_interviewers`, `interview_bookings` (`cancelledAt`, `createdAt`), `reviews` (`stageKind=INTERVIEW`, `releasedAt`, `comment`, `reviewerId`), `review_scores`, `review_markers`, `users`, `roles`, `user_roles`, `stage_decisions`, `notifications`, `notification_deliveries`, `audit_logs`. Enum: `StageKind`, `StageMode`, `ApplicationStatus`, `DecisionOutcome` (для `candidateDecision`), `NotificationCategory`, `NotificationChannel`, `DeliveryStatus`.
- Страницы и компоненты: `app/pages/cabinet/interview.vue` (состояния, выбор корпуса → дня → времени, карточка записи, перезапись), `app/components/app/InterviewCard.vue` и `app/pages/cabinet/index.vue` (блок собеседования на главной кабинета), `app/pages/staff/interviews.vue` (форма «Изменить запись»), `app/components/staff/InterviewBookingControl.vue` (форма на `/staff/applications/[id]`), `app/pages/staff/applications/[id].vue` (плашка записи и мастеров).
- Бот / worker / скрипты: `bot/candidate-interviews.ts` (`menu`, `choosePlace`, `chooseDay`, `chooseTime`, `confirm`, `bookSlot` — вызывают `loadInterview`/`book`; полный UI в тикете 20), `lib/interviews/bot-staff.ts` (`confirmBotDraft` для переноса времени слота — тикет 19), `bot/interviews.ts` (мастер), `lib/interviews/reminders.ts` (напоминания и проверка актуальности — тикет 18), `server/plugins/notification-worker.ts` (тикет 21). Скриптов для записи нет.
- Существующие тесты: `lib/interviews/interviews.test.ts` (основной блок «запись на собеседование»: 25+ сценариев), `lib/interviews/rules.test.ts`, `lib/interviews/breaks.test.ts` (сохранение лимита при пересчёте/передаче, скрытие данных мастера), `bot/interviews.test.ts` (сценарий `!собес` и `ivc:book`), `lib/interviews/bot-staff.test.ts` (перенос слота через бота), `lib/auth/actor.test.ts`/`lib/permissions.test.ts` (косвенно).

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

**`GET /api/cabinet/interview`.** Без тела/query. Только вошедший пользователь (`requireUser`, иначе 401 `"Нужно войти."`). Сервис `loadInterview(userId, now)`:
1. `context(userId)`: находит текущий сезон (`isCurrent=true`) с этапом `kind=INTERVIEW` (select `mode, opensAt, closesAt`) и анкету по уникальной паре `(seasonId, userId)` с полями `id, lastName, firstName, middleName, status, interviewReschedulesUsed`, `assessmentInvite.attended`, `_count.bookings`. Если сезона нет — `null`; если у сезона нет этапа INTERVIEW — `null`.
2. `submitted = application?.status === "SUBMITTED"`; `allowed = submitted && application?.assessmentInvite?.attended === true`. Кандидат без анкеты/не отправивший/без явки получает `allowed=false` и слоты не видит.
3. `final = candidateDecision(userId, season.id, "INTERVIEW")`: ищет `stage_decisions` по `stageKind=INTERVIEW`, `outcome != RESERVE`, `publishedAt IS NOT NULL`, анкета сезона/пользователя; возвращает `PASSED`/`REJECTED`/`null`.
4. `state = stageState(stage, now)`: `mode OPEN` → `open`; `CLOSED` → `closed`; `AUTO`: нет `opensAt` или `now < opensAt` → `upcoming`, `closesAt && now >= closesAt` → `closed`, иначе `open`.
5. Активная запись: `interview_bookings` по `applicationId` с `cancelledAt IS NULL` (первая) с `slot {id, startsAt, endsAt, location, room}`. `booking = {slotId: slot.id, startsAt, endsAt, location, room, canChange: allowed && state === "open" && canReschedule(slot.startsAt, used, now), changeDeadline: changeDeadline(slot.startsAt)}`.
6. `bookingCancelled = !booking && Boolean(application?._count.bookings)` — были когда-либо записи (включая отменённые) и активной нет.
7. Свободные слоты (`slots`): только если `allowed && state === "open" && ((!booking && application._count.bookings === 0) || (booking && canReschedule(booking.slot.startsAt, used, now)))`. Запрос: все слоты сезона с `archivedAt IS NULL`, `capacity=1`, `startsAt > now`, сортировка `startsAt asc`, с интервьюерами (`userId`), `capacity` и `_count` активных записей. Фильтр: `interviewers.length === 1`, активных записей `< capacity`, `id !== booking.slot.id`; если запись есть — `now <= changeDeadline(slot.startsAt)`, иначе `canBook(slot.startsAt, now)`. В ответе только `{id, startsAt, endsAt, location, room}` — **без имён и id мастеров**.
8. Ответ: `eligibilityMessage = allowed ? null : submitted ? ASSESSMENT_REQUIRED : "Сначала отправьте анкету — после этого откроется запись на собеседование."`; `reschedulesUsed = application?.interviewReschedulesUsed ?? 0`; `slots` по правилам выше.

**`POST /api/cabinet/interview/book`.** `requireProfile` (требует входа; при `mustChangePassword` 403 `"Сначала задайте свой пароль вместо временного."`; при `needsProfile` 403 `"Сначала расскажите о себе: в кабинете откроется экран «Давай познакомимся»."`). Схема `{slotId: string min1}`. Сервис `book(userId, slotId, now)`:
1. Вне транзакции `context(userId)`: нет этапа или анкеты → `{ok:false,message:"Анкета не найдена."}`; `application.status !== "SUBMITTED"` → `"Сначала отправьте анкету — после этого откроется запись на собеседование."`; `!assessmentInvite?.attended` → `ASSESSMENT_REQUIRED` = `"Запись на собеседование доступна после прохождения центра оценки. Если вы были на ЦО, обратитесь к организаторам, чтобы они проверили отметку явки."`; `stageState(stage, now) !== "open"` → `"Запись на собеседования сейчас закрыта."`.
2. В транзакции: `SELECT pg_advisory_xact_lock(918274)`; `hasAssessmentAttendance(tx, application.id)` — `SELECT attended FROM assessment_invites WHERE "applicationId" = $1 FOR UPDATE`; нет строки или `attended !== true` → `ASSESSMENT_REQUIRED`.
3. Слот `id = slotId`, `seasonId = season.id`, `archivedAt IS NULL`; нет слота → `"Такого времени нет — обновите страницу."`; `capacity !== 1 || interviewers.length !== 1` → `"Этот слот уточняется организаторами. Выберите другое время."`; `validateInterviewer(tx, interviewerId)`; ошибка → сообщение `InterviewScheduleError` (`"Выберите действующего мастера отбора или ведущего собеседований."`).
4. Текущая активная запись кандидата (`applicationId`, `cancelledAt IS NULL`) с `slot.startsAt` и `slot.interviewers`. Если `current?.slotId === slot.id` → `{ok:true, changed:false}` (сообщение `"Вы уже записаны на это время."`, без уведомлений и инкремента).
5. Если активной записи нет и `!canBook(slot.startsAt, now)` → ``Запись на этот день закончилась ${when(bookingDeadline(slot.startsAt))} по Москве. Выберите другой день или обратитесь к организаторам.`` (`when` — `ru-RU`, `Europe/Moscow`, `d MMMM, HH:mm`).
6. Свежее чтение `application.interviewReschedulesUsed` в транзакции. Если есть активная запись и `!canReschedule(current.slot.startsAt, used, now)`: при `used >= 1` → `"Вы уже использовали единственную перезапись. Для дополнительного переноса обратитесь к организаторам."`; иначе (истёк дедлайн переноса старой записи) → `"Срок переноса закончился в 18:00 предыдущего дня. Обратитесь к организаторам."`.
7. Если есть активная запись и `now > changeDeadline(slot.startsAt)` (новое время уже нельзя переносить) → `"Для нового времени срок перезаписи уже закончился. Выберите другой день."`.
8. Если активной записи нет, но `count(interview_bookings where applicationId)` > 0 (была отменённая запись) → `"Предыдущая запись отменена. Для новой записи обратитесь к организаторам."` (самостоятельная перезапись после отмены запрещена).
9. Если активных записей слота `>= capacity` → `"Это время только что заняли. Выберите другое."`.
10. Если есть активная запись: `update interview_bookings set cancelledAt = now`; `applications.interviewReschedulesUsed += 1`. Создать `interview_bookings {slotId, applicationId, createdAt: now}`. Вызвать `syncReviews(tx, application.id, slot.interviewers.map(userId))` (удаляет пустые оценки снятых, создаёт отсутствующие пустые оценки `stageKind=INTERVIEW` назначенным мастерам; начатые оценки с баллами/маркерами/комментарием сохраняются). Вернуть `{ok:true, slot, moved: Boolean(current), changed: true, previousMasters}`.

**`POST /api/cabinet/interview/cancel`.** `requireSignedIn`. Схема `{}`. Сервис `cancel(userId, now)` всегда возвращает `{ok:false, message:"Для отмены записи обратитесь к организаторам. В кабинете можно один раз выбрать другое время до 18:00 предыдущего дня."}`. Никаких изменений в БД.

**`POST /api/staff/interviews/booking`.** `requirePermission("interviews.manage")`; схема `{applicationId: string min1, slotId: string min1 | null, restoreChange: boolean по умолчанию false}`. Сервис `manageBooking({actorId, seasonId, applicationId, slotId, restoreChange}, meta, now)`:
1. Актор `loadUser`: активен и `can(interviews.manage)`, иначе `"Недостаточно прав для переноса записи."`; если `!slotId && restoreChange` → `"Для восстановления перезаписи выберите новое время."`.
2. В транзакции advisory-lock 918274: анкета `id + seasonId + status=SUBMITTED` (select `userId, interviewReschedulesUsed`); нет → `"Отправленная анкета не найдена."`.
3. Если `slotId` задан и `!hasAssessmentAttendance(tx, applicationId)` → `ASSESSMENT_REQUIRED`.
4. Текущая активная запись (`id, slotId`). Если `slotId`: слот `id + seasonId + archivedAt IS NULL` с `startsAt, location, room, capacity, interviewers.userId` и `_count` активных записей. Проверка: слот существует, `startsAt > now`, `capacity === 1`, `interviewers.length === 1`, иначе `"Выберите будущий слот с одним мастером и одним местом."`; `validateInterviewer` (ошибка `InterviewScheduleError` → `{ok:false,message}`).
5. `same = Boolean(slot && current?.slotId === slot.id)`. Если слот задан, `!same` и у слота уже есть активная запись (`_count >= 1`) → `"Это время занято — выберите другое."`. Если активной записи нет и слот не задан → `"Активной записи нет. Для восстановления права выберите новое время."`.
6. Если `!same`: отменить текущую запись (`cancelledAt=now`), если есть; создать новую запись, если передан слот (`createdAt=now`); вызвать `syncReviews(tx, applicationId, slot?.interviewers.map(userId) ?? [])` (при отмене без нового слота — удалить пустые оценки).
7. `changed = !same || (restoreChange && application.interviewReschedulesUsed !== 0)`. Если `restoreChange && changed` → `applications.interviewReschedulesUsed = 0`. Если `changed` — аудит `"interview.booking_manage"`, `entityType "application"`, `entityId applicationId`, `meta { fromSlotId: current?.slotId ?? null, toSlotId: slot?.id ?? null, restoreChange, changesBefore: application.interviewReschedulesUsed }` + `ip`/`userAgent` из `meta`, в той же транзакции. Вернуть `{ok:true, userId, slot, changed}`.
8. `manageBooking` **не проверяет** `stageState` и дедлайны (организатор может менять вне окна/дедлайна); проверяет только явку, будущность целевого слота, занятость и права. Отмена (`slotId=null`) не требует явки.

**Дедлайны (`rules.ts`) — точные формулы:**
- `changeDeadline(startsAt)`: `day` = московская дата `startsAt` (`new Date(startsAt + 3ч).toISOString().slice(0,10)`); результат = `${day}T18:00:00+03:00` минус 24 часа, то есть 18:00 московского предыдущего календарного дня (для любого времени встречи следующего дня).
- `canReschedule(startsAt, used, now) = used < 1 && now <= changeDeadline(startsAt)` (включительно; в 18:00:00 ещё можно, в 18:00:01 нельзя).
- `bookingDeadline(startsAt)`: `day` — московская дата встречи; если `day === "2026-11-02"` → `2026-11-02T02:00:00+03:00` (независимо от времени встречи); иначе `${day}T20:00:00+03:00` минус 24 часа = 20:00 московского предыдущего дня.
- `canBook(startsAt, now) = startsAt > now && now <= bookingDeadline(startsAt)` (включительно).
- `interviewPlace(slot)`: если `room` непустой → `${location}, аудитория ${room}`; иначе `${location} — аудиторию сообщим дополнительно`.

**HTTP-ответы `book`/`manageBooking`/`cancel`:** `defineAction` → ошибки схемы 200 `{ok:false,message}`; `ForbiddenError` 403 `{ok:false,message}`; внутренняя 500 `{ok:false,message:"Не получилось. Попробуйте ещё раз или обновите страницу."}`; логические ошибки сервиса — 200 `{ok:false,message}`. `book` при успехе возвращает `{ok:true,message:"Вы записаны: ${at}, ${interviewPlace(slot)}."}` (где `at = when(startsAt)`), при повторной записи на тот же слот — `{ok:true,message:"Вы уже записаны на это время."}`. `cancel` — 200 `{ok:false,message:...}`. `manageBooking` при успехе (в том числе без изменений) — `{ok:true,message:"Запись обновлена. Изменение сохранено в журнале."}`; ошибки — `{ok:false,message}`.

**GET `/api/cabinet/interview` ответ** — `{ "interview": CandidateInterview | null }`, где `CandidateInterview = {state: "upcoming"|"open"|"closed", allowed: boolean, eligibilityMessage: string|null, final: "PASSED"|"REJECTED"|null, booking: {slotId, startsAt, endsAt, location, room, canChange, changeDeadline}|null, reschedulesUsed: number, bookingCancelled: boolean, slots: [{id, startsAt, endsAt, location, room}]}`. Даты — ISO-строки. Поля мастеров/интервьюеров в DTO отсутствуют (тест `breaks.test.ts` проверяет, что JSON не содержит имени/id мастера).

### 3.2 Выход и ошибки

Полный перечень сообщений — в 3.1. Дополнительно:
- `GET /api/cabinet/interview`: 401 `"Нужно войти."` без сессии; при отсутствии сезона/этапа/анкеты — 200 `{"interview": null}` (кроме отсутствия этапа: `loadInterview` возвращает `null`, если `!ctx?.stage`; если сезон есть, этапа нет — `null`; если этап есть, анкеты нет — объект с `allowed=false`, `reschedulesUsed=0`, `booking=null`, `slots=[]`, `eligibilityMessage="Сначала отправьте анкету — после этого откроется запись на собеседование."`).
- `POST /api/cabinet/interview/book`: ответы 200 с `{ok,message}`; при `requireProfile` отказ — 403 `{ok:false,message}` через `defineAction` (`ForbiddenError`).
- `POST /api/cabinet/interview/cancel`: всегда 200 `{ok:false,message}` для любого вошедшего; без входа 403 `{ok:false,message:"Нужно войти."}` (через `requireSignedIn`/`ForbiddenError`).
- `POST /api/staff/interviews/booking`: 403 `"Недостаточно прав..."` / `"Нужно войти."` / `"Сначала задайте свой пароль вместо временного."`; 404 при отсутствии сезона (маршрут вызывает `requireCurrentSeasonId`); 200 для логических ошибок.
- Уведомления об ошибках не создаются; при успешном переносе без изменений (`changed=false`) сообщений и аудита нет.

### 3.3 Права и условия доступа

- `GET /api/cabinet/interview`: только вошедший (`requireUser`); данные строятся по `user.id` из сессии, чужие данные недоступны; `needsProfile`/`mustChangePassword` не блокируют просмотр (кабинет/страница сами обрабатывают переходы, но API отдаёт данные по `requireUser`).
- `POST /api/cabinet/interview/book`: `requireProfile` — вход, обязательная смена временного пароля и пройденное знакомство; кандидат может записывать только себя (userId из сессии), не может записаться без отправленной анкеты и явки на ЦО, без открытого этапа, без будущего слота в рамках дедлайна, на занятый/неполный/снятый слот, повторно после отмены, второй раз перенести.
- `POST /api/cabinet/interview/cancel`: `requireSignedIn`; всегда отказ (отмена только через организатора).
- `POST /api/staff/interviews/booking`: `requirePermission("interviews.manage")`; владелец проходит; `mustChangePassword` отклоняется; `applications.review`/`applications.view_all` без `interviews.manage` — 403. Анкета должна быть `SUBMITTED` в текущем сезоне. Для назначения слота требуется `attended=true` в `assessment_invites` (проверка под `FOR UPDATE` в транзакции); отмена (`slotId=null`) доступна и без явки. Восстановление лимита доступно только вместе с выбором нового слота (`slotId != null`).
- Видимость `slots` в `loadInterview`: только при `allowed && state === "open"` и наличии права на первичную запись (нет ни одной записи) или на перенос (`canReschedule`); при истёкшем сроке/использованной перезаписи/отменённой записи список пуст.
- Мастера не видны кандидату ни в `loadInterview`, ни в ответах `book` (только текст места); имена мастеров получают только организаторы (`/api/staff/interviews`, тикет 16).

### 3.4 Побочные эффекты и аудит

- `book`:
  - создаёт новую `interview_bookings`; при переносе — отменяет старую (`cancelledAt=now`), создаёт новую и увеличивает `applications.interviewReschedulesUsed` ровно на 1;
  - синхронизирует оценки `INTERVIEW`: создаёт пустые `reviews` новым интервьюерам, удаляет полностью пустые оценки снятых (баллы/маркеры/комментарий сохраняют оценку);
  - после коммита (если `changed`) вызывает `notify([...], {urgent:true, now, deliverAt: now})`:
    - кандидату: `SELECTION`, title `"Собеседование перенесено"` (если `moved`) или `"Вы записаны на собеседование"`, body `${at}, ${interviewPlace(slot)}`, url `"/cabinet/interview"` (без ключа);
    - каждому интервьюеру слота: `SYSTEM`, title `"Новая запись на собеседование"`, body `${fullName(application)} — ${at}–${endTime} (МСК). ${interviewPlace(slot)}.${moved ? " Участник перезаписался на это время." : ""}` (`endTime` — `ru-RU` `Europe/Moscow` `HH:mm`), url `/staff/applications/${applicationId}?stage=INTERVIEW`;
    - прежним мастерам (из `previousMasters`, которых нет в новом слоте): `SYSTEM`, title `"Запись на собеседование перенесена"`, body `${fullName(application)} выбрал другое собеседование. Его прежнее время у вас освободилось.`, url `"/staff/interviews"`;
  - аудит кандидатской записи **не пишется** (в исходнике `book` не вызывает `writeAudit`); уведомления не отменяют действие при сбое (`notify` ловит ошибки).
- `cancel`: никаких изменений и уведомлений.
- `manageBooking`:
  - при `!same`: отмена текущей записи, создание новой (если слот задан), `syncReviews` (включая удаление пустых оценок при отмене без нового слота);
  - при `restoreChange && changed`: `interviewReschedulesUsed = 0` (восстановление права на одну самостоятельную перезапись);
  - аудит `"interview.booking_manage"` (`entityType "application"`, `entityId applicationId`, meta из 3.1, `ip`/`userAgent` из `requestMeta`) в той же транзакции — сбой аудита откатывает перенос;
  - после коммита, если `changed`, `notify(..., {urgent:true})`:
    - кандидату `SELECTION`: title `slot ? "Организатор изменил запись на собеседование" : "Запись на собеседование отменена организатором"`; body при слоте `${when(startsAt)}, ${interviewPlace(slot)}.${restoreChange ? " Право на одну самостоятельную перезапись восстановлено." : ""}`; без слота `"Для выбора нового времени свяжитесь с организаторами."`; url `"/cabinet/interview"`;
    - каждому интервьюеру нового слота `SYSTEM`: title `"Организатор изменил запись на собеседование"`, body `${when(startsAt)}, ${interviewPlace(slot)}`, url `/staff/applications/${applicationId}?stage=INTERVIEW`;
  - если `changed=false` — ни аудита, ни уведомлений, но ответ `{ok:true,message:"Запись обновлена. Изменение сохранено в журнале."}`.
- Общие эффекты пересчёта/передачи слота (тикет 16) не увеличивают `interviewReschedulesUsed` и отменяют/пересоздают записи; ключи напоминаний старой записи становятся неактуальными (тикет 18).

## 4. Входит в объём

1. Перенос `eligibility.ts`: `ASSESSMENT_REQUIRED`, `hasAssessmentAttendance` с `SELECT ... FOR UPDATE`.
2. Перенос `loadInterview` и `GET /api/cabinet/interview` с полным DTO и правилами видимости слотов.
3. Перенос `book` и `POST /api/cabinet/interview/book`: допуск, дедлайны, лимит, идемпотентность повторной записи на тот же слот, запрет после отмены, `syncReviews`, уведомления.
4. Перенос `cancel` и `POST /api/cabinet/interview/cancel` (всегда отказ).
5. Перенос `manageBooking` и `POST /api/staff/interviews/booking`: ручной перенос/отмена, восстановление лимита, аудит, уведомления, проверки явки/слота/мастера/занятости.
6. Перенос формул дедлайнов и `interviewPlace` (совместно с 16) и их использование во всех сообщениях.
7. Контракт DTO `CandidateInterview` для страниц кабинета (28) и бота кандидата (20), форм организатора (29).
8. Тесты и контрактная/гоночная проверка (раздел 11).

## 5. Не входит в объём

- Создание/удаление/архивирование/восстановление слотов, импорт/пересчёт расписания, аудитория, передача слота, список интервьюеров и `syncReviews` как отдельная функция — тикет 16 (здесь `syncReviews` используется).
- Приглашения, резервные приглашения, напоминания, актуальность доставки, экспорт — тикет 18.
- Сценарий собеседования, заметки, админка сценария, мастер-бот — тикет 19.
- Бот кандидата (`!собес`, `ivc:`), `/cancel`, callbacks `iv:`/`arrive:`, старые кнопки — тикет 20.
- `notify()`, очередь, worker, тихие часы, Telegram-сендер — тикет 21.
- Отметка явки на ЦО (`setAttended`) и приглашения на ЦО — тикеты 13/14; здесь только чтение `assessment_invites.attended` под `FOR UPDATE`.
- Вёрстка `/cabinet/interview`, `/cabinet` и `/staff/applications/[id]` — тикеты 28/29; здесь контракт и тесты API.
- Baseline/Alеmbic — 02; DML `interview_campus_booking` (`interviewReschedulesUsed`) — 03.

## 6. Зависимости

- Требует:
  - 01 — каркас репозитория и тестовая инфраструктура.
  - 02 — модели всех 52 таблиц и 14 enum, baseline Alembic (включая `applications.interviewReschedulesUsed`, `interview_slots.room`, `interview_slots.archivedAt`, `interview_bookings`, `reviews`).
  - 03 — seed/DML из 38 Prisma-миграций (7 с DML), включая `20261101143000_interview_campus_booking` (пересчёт `interviewReschedulesUsed` по истории), эквивалентность данных.
  - 04 — `defineAction`, единый формат дат JSON, московское время, транзакции/UoW, обработка ошибок.
  - 05 — сессии, `can`, `requireUser`/`requireSignedIn`/`requireProfile`/`requirePermission`, `ForbiddenError`, аудит, `requestMeta`, `requireCurrentSeasonId`.
  - 09 — этапы и вычисление `stageState` (`stages.kind/mode/opensAt/closesAt`), используемое в `loadInterview`/`book`.
  - 10 — контракт отправленной анкеты (`applications.status=SUBMITTED`).
  - 11 — контракт `reviews`/`review_scores`/`review_markers` и поведения пустых оценок INTERVIEW (создание/удаление через `syncReviews`, чтение истории/оценок в карточке).
  - 12 — контракт итоговых решений и публикации (`stage_decisions`, `candidateDecision` для `final`).
  - 13 — модель/семантика `assessment_invites` и `attended` (приглашения на ЦО; поле заполняется в 14).
  - 14 — отметка явки `assessment_invites.attended` (сервис `setAttended`, аудит `assessment.attend`); важно, чтобы обновление шло транзакционно, а блокировка `FOR UPDATE` в `book` сериализовала чтение с изменением явки.
  - 16 — `rules` (`changeDeadline`, `canReschedule`, `bookingDeadline`, `canBook`, `interviewPlace`, `BOOKING_LOCK`, `INTERVIEW_BREAK_MS`), `scheduling` (`validateInterviewer`, `checkOverlap`, `InterviewScheduleError`), `syncReviews`, слоты/таблицы расписания.
  - 21 — контракт `notify()`/очереди/доставок (уведомления книги).
- Даёт другим тикетам:
  - 18 — `loadInterview`/`book`/`manageBooking` как источники событий для напоминаний; семантика `cancelledAt`, новых `booking.id`, лимита перезаписей.
  - 19 — `booking`/`slot` данные для карточки мастера в боте и `confirmBotDraft` (время слота пересоздаёт booking id, лимит не расходуется); `loadInterview` для проверок.
  - 20 — `loadInterview` и `book` для бота кандидата (`!собес`, `ivc:`), защита от двойного нажатия за счёт advisory-lock и повторной проверки состояния.
  - 28 — DTO `CandidateInterview`, состояния `/cabinet/interview` и `InterviewCard`.
  - 29 — форма `InterviewBookingControl` и блок записи на `/staff/interviews`; вызов `POST /api/staff/interviews/booking`.
  - 26 — данные записей для дашбордов (через таблицы).

## 7. Пошаговый план реализации

Предлагаемые пути:
1. `app/services/interviews/eligibility.py` — `ASSESSMENT_REQUIRED` (точная строка), `has_assessment_attendance(tx, application_id)`: `SELECT attended FROM "assessment_invites" WHERE "applicationId" = :application_id FOR UPDATE` через SQLAlchemy `text`/Core; учитывать отсутствие строки как `False`.
2. `app/services/interviews/deadlines.py` или `rules.py` (из 16) — проверить/переиспользовать `change_deadline`, `booking_deadline`, `can_book`, `can_reschedule`, `interview_place`; реализовать точное сравнение `<=` с миллисекундами и московской датой через UTC+3 без `zoneinfo`-зависимости от TZ сервера (можно `ZoneInfo("Europe/Moscow")`).
3. `app/services/interviews/booking.py` — `CandidateInterview` DTO, `load_interview(user_id, now)`, `book(user_id, slot_id, now)`, `cancel(user_id, now)`, `sync_reviews` импортировать из 16 (`app/services/interviews/reviews.py`). Все запросы — в одной сессии/UoW; `pg_advisory_xact_lock(918274)` первым оператором транзакции `book`.
4. В `book` повторить порядок проверок 3.1, включая `FOR UPDATE` на `assessment_invites` после advisory-lock, свежее чтение `interviewReschedulesUsed`, проверку `slot._count` активных записей, `sync_reviews`, возврат `changed/moved/previousMasters`; уведомления — после commit через `notify()`.
5. `app/services/interviews/manage.py` — `manage_booking(...)` (общий с 16 модуль или отдельный `booking_manage.py`); все проверки/изменения/аудит в одной транзакции под 918274; `sync_reviews`; уведомления после commit; `request_meta` в аудит.
6. `app/api/routers/cabinet_interview.py` — `GET /api/cabinet/interview` с `require_user` (401), `POST /api/cabinet/interview/book` с `require_profile`, `POST /api/cabinet/interview/cancel` с `require_signed_in`; Pydantic-схема `slotId min1`.
7. `app/api/routers/staff_interviews.py` — добавить `POST /api/staff/interviews/booking` (или отдельный роутер с тем же префиксом; не менять путь) с `require_permission("interviews.manage")` и `require_current_season_id` (404).
8. `app/schemas/interviews.py` — `CandidateInterview`, `CandidateBooking`, `CandidateSlot`, `ManageBookingBody`; сериализация дат в ISO как в 04; убедиться, что поля `interviewers`/`master` отсутствуют в DTO.
9. Уведомления — использовать контракт 21; проверить точные title/body/url/категории; `urgent`, `deliverAt`, `now`; ключи отсутствуют, как в исходнике.
10. Тесты: `tests/unit/interviews/test_rules.py` (если не в 16, добавить сюда дублирующие проверки границ? лучше в 16), `tests/integration/interviews/test_booking.py`, `test_manage_booking.py`, `test_eligibility.py`; контрактные `tests/contract/test_interview_booking_contract.py`; гоночные `tests/races/test_interview_booking_races.py`.
11. Документация: раздел в `docs/interviews.md` (дедлайны, формулы, сообщения, порядок блокировок, почему `cancel` всегда отказ); передать контракт в 28/29/20.

## 8. Схема данных и Alembic

Изменения схемы не требуются. В исходнике 52 модели, 14 enum, 38 Prisma-миграций (7 с DML), 166 API-маршрутов; baseline Alembic тикета 02 сохраняет физические имена таблиц/колонок в кавычках (`"applications"`, `"interviewSlots"`? нет — таблица `"interview_slots"`, колонка `"interviewReschedulesUsed"`, `"assessment_invites"`, `"interview_bookings"`, `"reviews"`), типы `TIMESTAMP(3)` naive UTC, `INTEGER`, `TEXT`, индексы и FK `ON DELETE CASCADE`.

Используемые колонки/ограничения:
- `applications."interviewReschedulesUsed" INTEGER NOT NULL DEFAULT 0` (миграция `20261101143000_interview_campus_booking`, DML пересчёта — в 03).
- `interview_slots`: `"startsAt"`, `"endsAt"`, `"location"`, `"room"`, `"capacity"`, `"archivedAt"`, `"seasonId"`; индекс `interview_slots_seasonId_startsAt_idx`.
- `slot_interviewers`: `"slotId"`, `"userId"`; уникальный `slot_interviewers_slotId_userId_key`, индекс `slot_interviewers_userId_idx`.
- `interview_bookings`: `"slotId"`, `"applicationId"`, `"createdAt"`, `"cancelledAt"`; индексы `interview_bookings_slotId_cancelledAt_idx`, `interview_bookings_applicationId_cancelledAt_idx`; FK каскадные.
- `assessment_invites`: `"applicationId"` уникален (`applicationId_key`), `"attended" BOOLEAN NOT NULL DEFAULT false`; блокировка строки `FOR UPDATE`.
- `reviews`: уникальность `(applicationId, stageKind, reviewerId)`, поля `stageKind`, `reviewerId`, `comment`, `releasedAt`; `review_scores`, `review_markers` уникальны по паре и каскадно удаляются.
- `stage_decisions`: уникальность `(applicationId, stageKind)`, `outcome`, `publishedAt` (чтение финала).
- `stage`: `kind`, `mode`, `opensAt`, `closesAt` (`stages_seasonId_kind_key`).
- Новых ревизий Alembic в тикете нет; инварианты «одна активная запись на анкету», «активные записи ≤ capacity», лимит `interviewReschedulesUsed` обеспечиваются кодом под advisory-lock (в схеме нет уникального частичного индекса и CHECK). `alembic check`/сверка с Prisma-эталоном в 02/30 не должны находить расхождений.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- **Замок.** `BOOKING_LOCK = 918274` (`SELECT pg_advisory_xact_lock(918274)`) — первый шаг всех изменяющих транзакций `book`, `manageBooking`; тот же замок используют операции слотов (16), подтверждения бота (19) и резервные приглашения (18), что сериализует запись, вместимость слота, смену мастера/времени слота, пересчёт и удаление.
- **Границы транзакции `book`.** Одна транзакция: advisory-lock → `SELECT attended FROM assessment_invites ... FOR UPDATE` → чтение слота → чтение активной записи → чтение `interviewReschedulesUsed` → проверки → отмена старой записи (если есть) + инкремент лимита → вставка новой записи → `syncReviews`. Уведомления — после commit; ошибка уведомлений не откатывает запись.
- **`FOR UPDATE` и порядок блокировок.** Сначала advisory-lock 918274, затем `FOR UPDATE` на строке `assessment_invites` для анкеты; в тикете 14 `setAttended` блокировку строки не берёт явно, но `UPDATE assessment_invites` берёт row lock — при конкурентном изменении явки `book` либо дождётся `UPDATE`, либо `setAttended` дождётся commit `book` и увидит актуальное состояние; важно не брать advisory-lock 918274 внутри `setAttended` после `UPDATE`, чтобы не было цикла блокировок (зафиксировать в 14/17).
- **`manageBooking`.** Одна транзакция под 918274: проверка актора до транзакции; анкета; проверка явки под `FOR UPDATE`; слот; текущая запись; изменения; `syncReviews`; аудит в той же транзакции (сбой аудита откатывает изменения). Уведомления после commit.
- **Гонки и повторные запросы:**
  - Двое разных кандидатов одновременно бронируют один слот (capacity 1): первый создаёт запись, второй после замка видит `_count >= capacity` и получает `"Это время только что заняли. Выберите другое."`; в БД 1 активная запись.
  - Один кандидат одновременно пытается перенести на два разных слота: первый проходит (старая отменена, `used=1`, новая запись), второй после замка видит текущую запись и `used=1`, получает отказ по лимиту; `interviewReschedulesUsed=1`, одна активная запись.
  - Повторный/двойной запрос на тот же слот: если активная запись уже на этот слот — `book` возвращает `{ok:true, changed:false}` сообщением `"Вы уже записаны на это время."`, не увеличивая лимит, не меняя оценки и не создавая уведомлений. Повторный перенос на тот же целевой слот после успеха также идемпотентен (current.slotId == slot.id).
  - Занятый целевой слот или истёкший дедлайн нового времени не расходуют попытку: проверки идут до отмены старой записи/инкремента.
  - Двойное нажатие в боте (20): `ivc:book` дважды — второй вызов либо не проходит по `loadInterview` (слот исчез из `slots`), либо `book` идемпотентно возвращает `changed:false`; лимит не увеличивается дважды.
  - `manageBooking` и `book` одновременно: общий замок 918274 сериализует; состояние перечитывается внутри транзакции.
  - `manageBooking` с `restoreChange=true` при `used=0` и том же слоте: `changed=false` (лимит не меняется, аудита/уведомлений нет). При смене слота с `restoreChange` лимит сбрасывается в 0 (в том числе если был 1); при `restoreChange=false` лимит сохраняется.
  - Отмена кандидатом невозможна (эндпоинт всегда `{ok:false}`), чтобы нельзя было обойти лимит через отмену и повторную запись; после отмены организатором (`manageBooking slotId=null`) или снятия слота (`cancelledAt != null`) `book` для новой записи возвращает `"Предыдущая запись отменена. Для новой записи обратитесь к организаторам."`.
  - После изменения времени слота через 16/19 старые `interview_bookings` отменяются, создаются новые с тем же слотом/анкетой; `interviewReschedulesUsed` не меняется; ключи старых напоминаний (`booking:<oldId>:...`) перестают быть актуальными (18).
- **Идемпотентность `cancel`:** всегда один и тот же отказ, без записи в БД. **Аудит:** только `manageBooking` (`interview.booking_manage`), в транзакции; `book` не аудирует.

## 10. Интерфейс, PWA, Telegram

Контракт для реализации страниц (шаблоны/Vue-острова — тикеты 28/29; здесь приёмочные требования):
- `/cabinet/interview` (`app/pages/cabinet/interview.vue`):
  - если `iv === null` — текст «Этап собеседований ещё не заведён.»;
  - если `iv.final === "PASSED"` — плашка «Вы в Школе Актива! 🎉» и текст «Поздравляем — вы прошли отбор. Подробности о старте пришлём в ближайшие дни.»;
  - если `iv.final === "REJECTED"` — «Итоги отбора» и текст благодарности из исходника (без блока записи);
  - если `!iv.allowed && !iv.booking` — карточка с `iv.eligibilityMessage`;
  - если запись есть: тёмная карточка с датой/временем (`mskDay`, `mskTime`), корпусом, комнатой или «Аудиторию и подробности мастер напишет в личные сообщения за 5 минут до встречи.»; если встреча прошла (`endsAt < now`) — «Время собеседования прошло. Информацию об итогах опубликуем в кабинете.»; иначе — «Перезаписаться можно 1 раз. Осталось перезаписей: max(0, 1 - reschedulesUsed) из 1.», «Срок перезаписи — до {changeDeadline d MMMM, HH:mm} по Москве.», подсказка о состоянии (`reschedulesUsed >= 1` → «Единственная перезапись уже использована...»; иначе `canChangeNow` → «В 16:00 накануне напомним о сроке перезаписи.»; иначе «Самостоятельный перенос недоступен...»), кнопка «Перезаписаться (1 раз)»/«Оставить как есть», доступная только при `canChange && now <= changeDeadline`; кнопка должна пересчитываться по таймеру (в исходнике `useNow` каждую секунду);
  - `iv.bookingCancelled` — «Ваша запись отменена. Для новой записи свяжитесь с организаторами.»;
  - `iv.state === "upcoming"` — «Запись на собеседования откроется скоро — пришлём уведомление.»; `closed` без записи — «Запись закрыта. Если не успели записаться, обратитесь к организаторам.»;
  - выбор слотов (`showSlots = allowed && !final && !bookingCancelled && !past && state === "open" && (!booking || (choosing && canChangeNow))`): заголовок «Запись на собеседование»/«Перезапись на собеседование», инструкция «Выберите удобный корпус, затем день и время. Время московское. Записаться можно один раз и один раз самостоятельно перенести запись до 18:00 предыдущего дня.», напоминание про 02.11 02:00 и 20:00 накануне; селект «1. Корпус» (уникальные `location` из `slots`), «2. День» (уникальные московские дни для корпуса), сетка кнопок времени `HH:mm–HH:mm` и «Аудитория X»/«Аудитория уточняется»; при выборе слота вызывается `POST /api/cabinet/interview/book`, после ответа — `refresh()` и показ `UiNotice` с сообщением; занятые/устаревшие слоты показывают ошибку из `book`; пустой список — «Свободного времени сейчас нет...» / «Время уже заняли...»;
  - доступность: кнопки ≥ 36–44 px, `aria-label` на селектах, состояния загрузки/ошибки, мобильный вид 375 px без горизонтального скролла.
- `/cabinet` и `InterviewCard.vue`: блок ведёт на `/cabinet/interview`; заголовки: `final PASSED` — «Вы в Школе Актива! 🎉», `final REJECTED` — «Итоги отбора», `booking` после окончания — «Вы уже были на собеседовании» / «Спасибо! Ждите итогов — они придут сюда и в Telegram.», активная запись — «Вы записаны на собеседование» + дата/время/корпус, без записи при `open` — «Собеседование: выберите время» / «Выберите удобное время — слоты разбирают быстро.», иначе — «Запись откроется скоро.».
- `/staff/interviews` и `/staff/applications/[id]` (`InterviewBookingControl.vue`): форма «Управление записью на собеседование»; текущая запись или «Активной записи нет. Выберите время для кандидата.»; селект времени: «Отменить запись» (если запись есть) и свободные будущие слоты (`capacity=1`, один мастер; в списке также текущий слот), для страницы `/staff/interviews` — форма «Изменить запись» с опциями «Отменить запись»/новое время; чекбокс «Восстановить право на одну самостоятельную перезапись» (недоступен без выбора слота/при отмене); подсказка «Организатор может изменить запись вне дедлайна. Кандидат получит уведомление, действие сохранится в журнале.»; кнопка «Сохранить запись»; `UiNotice` с результатом. После сохранения — обновление списка.
- Telegram и PWA: уведомления с `url="/cabinet/interview"` открывают Mini App `/tg?to=%2Fcabinet%2Finterview` (21/28); кнопка в Telegram для кандидата — `ivc:menu` (20); отдельного Mini App-экрана в этом тикете нет; PWA офлайн-кэширование API не добавляется.

## 11. Тесты

- Модульные:
  - `rules.test.ts`: для 02.11.2026 в любое время встречи `bookingDeadline` = `2026-11-01T23:00:00.000Z`; `canBook` на 01:59:59/02:00:00/02:00:01; остальные дни — 20:00 накануне (включая переход месяца 02.11 → 03.11 и года 01.01.2027 → 31.12.2026 20:00); в 19:00 накануне первичная запись разрешена, перезапись запрещена; `changeDeadline` = 18:00 предыдущего дня, включительно; `interviewPlace` с/без комнаты.
  - `CandidateInterview` DTO: отсутствие полей мастеров/интервьюеров; `booking=null`/`bookingCancelled`/`final`/`allowed`/`eligibilityMessage`.
- Интеграционные на PostgreSQL 16:
  - `loadInterview`: нет сезона/этапа → `null`; нет анкеты/черновик → `allowed=false`, сообщение «Сначала отправьте анкету...»; отправлена без явки → `ASSESSMENT_REQUIRED`; с явкой → `allowed=true`, слоты только при открытом этапе и допустимом дедлайне; после использования перезаписи `slots=[]`, `booking.canChange=false`, `reschedulesUsed=1`; после отмены записи организатором/слотом `bookingCancelled=true`, `slots=[]`; скрытие слотов при `state upcoming/closed`; граница 20:00 накануне (19:59:59 виден, 20:00:01 нет) и 02:00 02.11 (01:59:59 виден, 02:00:01 нет); 02:00:00 включительно; `changeDeadline` 18:00:00 включительно, 18:00:01 — отказ.
  - `book`: без отправленной анкеты; без явки (и при отсутствии строки `assessment_invites`); с явкой создаёт запись и ровно одну пустую оценку единственному мастеру; перенос отменяет старую запись, увеличивает `interviewReschedulesUsed` на 1, создаёт новую, удаляет пустые оценки прежнего мастера и добавляет новому (начатые сохраняются); запись в день встречи закрыта даже если до начала > 2 часов; 18:00 нового времени; занятый слот не расходует попытку; после отмены записи новая запись запрещена; `book` без изменений (тот же слот) возвращает `ok:true`, не инкрементит и не шлёт уведомления; уведомления кандидату и мастерам (и прежнему мастеру при переносе) с точными текстами/категориями/ссылками и `urgent/deliverAt now`.
  - `cancel`: всегда `{ok:false,message}` для вошедшего, ничего не меняет; без входа 403.
  - `manageBooking`: мастер без `interviews.manage` — отказ; владелец/управляющий переносит вне дедлайна, создаёт запись без явки нельзя (ASSESSMENT_REQUIRED), отменяет без явки можно; `restoreChange` только со слотом; при смене слота с `restoreChange=true` лимит сбрасывается в 0; при `restoreChange=false` сохраняется; при отмене `slotId=null` пустые оценки удаляются, начатые остаются; аудит `interview.booking_manage` с meta и ip/UA; при `changed=false` нет аудита/уведомлений; ответ-сообщение одинаковое; откат при сбое аудита; `restoreChange` с тем же слотом и `used=0` — без изменений; слот старого формата/архив/прошедший — отказ; слот с одной записью другого кандидата — «Это время занято...».
  - Проверка, что `manageBooking` не проверяет `stageState`: при закрытом/будущем этапе организатор всё равно может назначить слот (зафиксировать тестом, чтобы не «починить» случайно).
- Контрактные со старой версией:
  - Снять ответы старого приложения для `GET /api/cabinet/interview` (сценарии: null, draft, submitted без ЦО, allowed без записи, с записью, после перезаписи, отменённая, final PASSED/REJECTED, upcoming/closed/open) и сравнить JSON-поля, типы, ISO-даты, сообщения; проверить 401.
  - Для `POST /api/cabinet/interview/book` — все сообщения из 3.1, включая точный текст `ASSESSMENT_REQUIRED` и дедлайн-сообщения с московской датой; для `cancel` — точный текст; для `POST /api/staff/interviews/booking` — успех/ошибки/пермишены, `Content-Type: application/json`.
  - Проверить, что `book` не пишет аудит (`audit_logs` не меняется), а `manageBooking` пишет ровно одну запись при изменении.
- Гонки и повторные запросы:
  - Два кандидата одновременно на слот capacity=1 → одна запись, один успех, второй `"Это время только что заняли..."`.
  - Один кандидат одновременно переносится на слоты B и C → одна успешная перезапись, `interviewReschedulesUsed=1`, одна активная запись, ровно один набор уведомлений.
  - Двойной `book` на один слот → один слот, без двойного инкремента/уведомлений; двойной `book` после переноса на тот же слот — идемпотентность.
  - Конкурентные `manageBooking`/`book` и `setSlotInterviewers`/`reflow` — сериализация замком, согласованность записей и оценок; отсутствие deadlock при порядке «advisory → FOR UPDATE».
  - Конкурентное изменение `attended` (14) и `book`: если явка снята до/во время проверки — запись отклоняется; если явка стояла на момент проверки — запись создана, но `loadInterview` затем покажет `allowed=false` без удаления записи (как в тесте «снятая явка блокирует перенос, но не отменяет текущую запись»).
- Браузерные / визуальные:
  - `/cabinet/interview` на 375 px и desktop: все состояния (null/final/not allowed/booking/past/bookingCancelled/upcoming/closed/выбор корпуса-дня-времени/перезапись), ошибка занятого слота, обновление после `book`, доступность селектов/кнопок (реализация проверяется в 28, сценарии — в 30).
  - `/staff/interviews` и `/staff/applications/[id]` (форма переноса/отмены/восстановления) на 375 px и desktop (29/30).
- Ручная проверка:
  - Создать тестового кандидата с отправленной анкетой и явкой; записать на слот; проверить, что появилась пустая оценка у мастера; перенести один раз; проверить остаток 0 и отказ второго переноса; проверить границы дедлайнов в 18:00 и 20:00 по Москве и 02:00 для 02.11; организатором отменить/перенести вне дедлайна и восстановить право; убедиться в уведомлениях и журнале аудита.

## 12. Измеримые критерии приёмки

- [ ] Все 4 маршрута (`GET /api/cabinet/interview`, `POST /api/cabinet/interview/book`, `POST /api/cabinet/interview/cancel`, `POST /api/staff/interviews/booking`) реализованы с путями, методами, правами, кодами и JSON-контрактами из раздела 3; контрактные тесты на копии БД проходят.
- [ ] `loadInterview` не раскрывает кандидату мастеров/интервьюеров (проверка JSON), возвращает `null` без этапа, правильные `eligibilityMessage`, `final`, `booking`, `bookingCancelled`, `reschedulesUsed`, `slots` и границы видимости слотов.
- [ ] `book`: отказ без отправленной анкеты/явки/открытого этапа; `FOR UPDATE` на `assessment_invites` и advisory-lock `918274` присутствуют в одной транзакции; создаётся/отменяется запись и синхронизируются пустые оценки; уведомления отправляются с точными текстами; повтор на тот же слот не меняет состояние.
- [ ] Лимит `interviewReschedulesUsed` не превышает 1 при самостоятельных действиях, не расходуется на занятый слот/истёкший дедлайн нового времени/неуспешную попытку; сбрасывается только `manageBooking` при `restoreChange=true` и фактическом изменении; после отмены записи самостоятельная новая запись запрещена.
- [ ] Дедлайны по Москве: 02.11.2026 — до 02:00 в день встречи; остальные — до 20:00 накануне; перенос — один раз до 18:00 накануне; все границы включительно/исключительно проверены тестами `rules.test.ts` и интеграционными тестами.
- [ ] `cancel` всегда возвращает точный отказ и не меняет БД; `manageBooking` пишет аудит `interview.booking_manage` в транзакции и уведомляет стороны при изменении; при `changed=false` побочных эффектов нет.
- [ ] Тесты гонок: два кандидата на один слот → 1 запись; два переноса одного кандидата → 1 успех и `used=1`; двойное нажатие/повтор → без двойного эффекта; нет deadlock.
- [ ] Права: 401/403/403 mustChangePassword/needsProfile/404 сезон проверены для всех маршрутов; `applications.review`/`view_all` без `interviews.manage` не могут вызывать `/api/staff/interviews/booking`.
- [ ] Схема БД не изменена; новые ревизии Alembic отсутствуют; физические имена сохранены; DML `interview_campus_booking` воспроизводится сидом 03 и проверен.
- [ ] Страницы `/cabinet/interview`, `InterviewCard`, форма `InterviewBookingControl` (28/29) демонстрируют все состояния из раздела 10 на 375 px и desktop.

## 13. Артефакты и документация

- Код: `app/services/interviews/eligibility.py`, `app/services/interviews/booking.py` (или `booking_store.py`), `app/services/interviews/booking_manage.py`/`manage.py`, `app/schemas/interviews.py` (DTO `CandidateInterview` и др.), роутеры `app/api/routers/cabinet_interview.py`, `app/api/routers/staff_interviews.py` (маршрут `booking`).
- Тесты: `tests/unit/interviews/test_rules.py` (если не в 16 — перенести сюда без дублирования), `tests/integration/interviews/test_booking.py`, `test_manage_booking.py`, `test_eligibility.py`; `tests/races/test_interview_booking_races.py`; `tests/contract/test_interview_booking_contract.py`.
- Документация: `docs/interviews.md` (раздел «Запись кандидата», формулы дедлайнов, сообщения, порядок блокировок, почему отмена только организатором); зафиксировать в `INDEX.md` через интегратора зависимости 17 → 16,18,19,20,28,29 и покрытие маршрутов/таблиц. `README.md`, `INDEX.md`, `_template.md` автором не изменяются.
- Шаблоны/клиентские острова не создаются в этом тикете — контракт передаётся в 28/29.
- Новых миграций Alembic и скриптов нет.

## 14. Риски и открытые вопросы

Риски:
- Порядок блокировок с тикетом 14 (`setAttended`) и тикетом 16/19: все изменяющие операции собеседований берут 918274; если `setAttended` начнёт брать другой/обратный порядок — deadlock. Зафиксировать единый порядок и покрыть тестом.
- Конкурентный перенос и пересчёт могут создать несколько активных записей, если где-то пропустить advisory-lock; покрыть race-тестами и проверить, что все точки записи (16 `setSlotInterviewers`/`reflow`, 19 `confirmBotDraft`, 17 `book`/`manageBooking`) берут 918274.
- Тексты уведомлений и сообщений длинные и зависят от `Intl.DateTimeFormat("ru-RU")`; в Python нужен ICU/tzdata; сверить строки в контрактных тестах (особенно неразрывные пробелы/падежи месяцев).
- `manageBooking` намеренно обходит `stageState` и дедлайны; не «улучшать» без решения владельца.
- `book` не пишет аудит; если владелец захочет аудит кандидатских записей — это изменение контракта (отдельный вопрос).

Открытые вопросы:
1. В исходнике `manageBooking` не проверяет `stageState` (может назначить слот на закрытом/будущем этапе) и не проверяет, что кандидат не владелец/организатор; сохранять ли это поведение дословно? Рекомендация: сохранить (организатор — доверенная роль), зафиксировать тестом.
2. `interviewReschedulesUsed` — `INTEGER` без CHECK `0..1`; при ручных правках/будущих сценариях возможно значение >1. Добавлять ограничение в будущей ревизии Alembic (не в первом релизе) или полагаться на код? Рекомендация: оставить код в первом релизе, вопрос на следующий сезон.
3. Спецдедлайн `2026-11-02` захардкожен в `bookingDeadline`; нужно ли вынести его в настройки сезона/БД для будущих сезонов? В первом релизе сохранить точную формулу; решение на будущее — требует решения владельца.
4. `book` не использует ключи уведомлений: при повторном изменении записи организатором/смене времени слота кандидат может получить несколько уведомлений. Оставлять без ключей (как в исходнике) или добавить ключи? Рекомендация: сохранить исходный контракт (без ключей) в первом релизе.
5. В `loadInterview` при наличии сезона и этапа, но отсутствии анкеты возвращается объект с `allowed=false`; при отсутствии этапа — `null`. Подтвердить, что фронтенды/бот различают эти случаи (20/28 проверяют `null`).
6. `cancel` возвращает `ok:false` при любом вошедшем; в UI кнопка отмены не показывается. Нужно ли когда-либо разрешить самостоятельную отмену (с сохранением лимита)? В исходнике запрещено намеренно; в первом релизе не менять.
7. Снятая явка на ЦО не отменяет уже созданную запись (тест фиксирует), а только блокирует перенос. Сохранять ли это правило? Рекомендация: сохранить; решение владельца о массовой отмене записей при снятии явки — вне тикета.

## 15. Чек-лист покрытия

- Маршруты API (метод + путь):
  - `GET /api/cabinet/interview`
  - `POST /api/cabinet/interview/book`
  - `POST /api/cabinet/interview/cancel`
  - `POST /api/staff/interviews/booking`
- Публичные маршруты: нет.
- Страницы: `/cabinet/interview` (контракт/состояния; вёрстка 28), `/cabinet` и `InterviewCard.vue` (блок; 28), `/staff/interviews` и `/staff/applications/[id]` (`InterviewBookingControl`; контракт/состояния; вёрстка 29).
- Таблицы / enum: `seasons`, `stages`, `applications`, `assessment_sessions`, `assessment_invites`, `interview_slots`, `slot_interviewers`, `interview_bookings`, `reviews`, `review_scores`, `review_markers`, `users`, `roles`, `user_roles`, `stage_decisions`, `notifications`, `notification_deliveries`, `audit_logs`; enum `StageKind` (`INTERVIEW`), `StageMode`, `ApplicationStatus`, `DecisionOutcome`, `NotificationCategory` (`SELECTION`, `SYSTEM`), `NotificationChannel`, `DeliveryStatus`.
- Команды и callback-кнопки бота: `!собес`, `ivc:menu`, `ivc:places`, `ivc:place:`, `ivc:day:`, `ivc:time:`, `ivc:slot:`, `ivc:book:` (обработка UI/роутинг в 20; сервисы `loadInterview`/`book` здесь).
- Задания worker: нет собственных; уведомления книги ставятся в очередь тикета 21; напоминания/их актуальность — 18.
- Скрипты: нет; DML `20261101143000_interview_campus_booking` — в 03.
- Тесты-источники: `lib/interviews/interviews.test.ts`, `lib/interviews/rules.test.ts`, `lib/interviews/breaks.test.ts` (смежные проверки лимита/сокрытия мастеров), `lib/interviews/bot-staff.test.ts` (перенос слота в боте), `bot/interviews.test.ts` (кандидатский сценарий), `lib/notifications/notify.test.ts` (уведомления).

## 16. Оценка

Ориентировочно 3–5 человеко-дней: 1 — `loadInterview`/DTO и дедлайны, 1,5 — `book` с блокировками, оценками и уведомлениями, 1 — `manageBooking`, 1 — тесты (интеграционные, гонки, контрактные). Основные риски по срокам: согласование порядка блокировок с 14/16/19, точность русских текстов/дат, контрактные тесты со старым JSON, зависимость от контракта `notify()` тикета 21 и от готовности `stageState`/`candidateDecision` из 04/09/12/11.
