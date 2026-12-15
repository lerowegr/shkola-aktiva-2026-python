# 16 — Слоты, расписание, аудитории, интервьюеры, импорт, пересчёт расписания

## 1. Цель и результат

После выполнения тикета в Python-версии работают все серверные операции расписания собеседований: нарезка слотов по московскому времени, создание и удаление слотов, список интервьюеров, импорт расписания из таблицы с предпросмотром, пересчёт расписания с сохранением записей и версией предпросмотра, архивирование и восстановление слотов, смена аудитории и передача слота другому мастеру. Все операции изменения расписания используют общий advisory-lock `BOOKING_LOCK = 918274`, проверяют перерыв 5 минут и отсутствие пересечений у мастера. Результат можно продемонстрировать через API `/api/staff/interviews*`, страницу `/staff/interviews` и бота мастера (`/today`, `/tomorrow`, `iv:slot`).

## 2. Источник в старом проекте

- Маршруты API:
  - `GET /api/staff/interviews` — `server/api/staff/interviews.get.ts`, сервис `schedule()` из `lib/interviews/slots.ts`.
  - `GET /api/staff/interviewers` — `server/api/staff/interviewers.get.ts`.
  - `POST /api/staff/interviews/slots` — `server/api/staff/interviews/slots.post.ts`, сервисы `cutSlots`, `createSlots`.
  - `POST /api/staff/interviews/import` — `server/api/staff/interviews/import.post.ts`, сервис `importSchedule`.
  - `POST /api/staff/interviews/reflow` — `server/api/staff/interviews/reflow.post.ts`, сервис `reflowSchedule`.
  - `POST /api/staff/interviews/delete` — `server/api/staff/interviews/delete.post.ts`, сервис `deleteSlot`.
  - `POST /api/staff/interviews/restore` — `server/api/staff/interviews/restore.post.ts`, сервис `restoreSlot`.
  - `POST /api/staff/interviews/room` — `server/api/staff/interviews/room.post.ts`, сервис `updateRoom`.
  - `POST /api/staff/interviews/slot-interviewers` — `server/api/staff/interviews/slot-interviewers.post.ts`, сервис `setSlotInterviewers`.
- Публичные HTTP-маршруты: не относящиеся — публичных маршрутов у расписания собеседований нет.
- Серверные утилиты: `server/utils/action.ts` (`defineAction`), `server/utils/session.ts` (`requireUser`, `requirePermission`), `server/utils/season.ts` (`requireCurrentSeasonId`), `server/utils/audit.ts` (`audit`), `server/utils/request-meta.ts` (`requestMeta`).
- Модули `lib`:
  - `lib/interviews/rules.ts` — `changeDeadline`, `canReschedule`, `bookingDeadline`, `canBook`, `interviewPlace`, `BOOKING_LOCK`, `INTERVIEW_BREAK_MS`.
  - `lib/interviews/scheduling.ts` — `InterviewScheduleError`, `validateInterviewer`, `checkOverlap`, тип `InterviewTx`.
  - `lib/interviews/availability.ts` — `cutSlots`, `availabilitySlots`, `matchBookings`.
  - `lib/interviews/import-table.ts` — `InterviewInterval`, `normalizedMasterName`, `validInterval`, `parseInterviewTable`.
  - `lib/interviews/slots.ts` — `createSlots`, `deleteSlot`, `schedule`, тип `ScheduleSlot`; реэкспорт `cutSlots`.
  - `lib/interviews/import-schedule.ts` — `importSchedule`.
  - `lib/interviews/reflow.ts` — `reflowSchedule`.
  - `lib/interviews/booking.ts` — `syncReviews`, `setSlotInterviewers` (общий модуль синхронизации оценок создаётся в этом тикете и переиспользуется тикетом 17).
  - `lib/interviews/manage.ts` — `restoreSlot`, `updateRoom` (`manageBooking` относится к тикету 17).
  - `lib/permissions.ts` — `can`, `canAny`; `lib/auth/actor.ts` — `loadUser`, `displayName`; `lib/applications/staff.ts` — `fullName`; `lib/applications/review.ts` — `reviewSummary`; `lib/stages.ts` — `stageState`; `lib/audit.ts` — `writeAudit`.
- Таблицы и enum: `interview_slots`, `slot_interviewers`, `interview_bookings`, `applications` (чтение `interviewReschedulesUsed`, ФИО), `users` (`status`, `isOwner`, `firstName`, `lastName`, `telegramUsername`, `email`), `roles`, `user_roles`, `seasons`, `stages`, `criteria`, `reviews`, `review_scores`, `audit_logs`, `notification*` (через `notify()` тикета 21). Enum: `StageKind` (`INTERVIEW`), `UserStatus`, `DeliveryStatus`, `NotificationCategory`, `NotificationChannel`.
- Страницы и компоненты: `app/pages/staff/interviews.vue` (форма создания слотов, фильтры, список слотов, снятые слоты, редактирование аудитории, передача слота, удаление/восстановление, ссылка на Excel); `app/components/staff/InterviewScheduleImport.vue` (вставка TSV, `parseInterviewTable`, «Пересчитать расписание и перенести существующие записи», предпросмотр/сохранение); `app/pages/staff/applications/[id].vue` (карточка этапа INTERVIEW); `app/components/staff/InterviewBookingControl.vue` (форма переноса записи, использует `GET /api/staff/interviews` — контракт относится к тикету 17, данные — к этому).
- Бот / worker / скрипты: `bot/interviews.ts` (`showList`, `card`, `begin`, `iv:day`, `iv:time`, `iv:room`, `iv:location`), `lib/interviews/bot-staff.ts` (`loadBotSlot`, `listBotSlots`, `confirmBotDraft` для `time/room/location` использует `validateInterviewer`, `checkOverlap`, `BOOKING_LOCK`, `botSlotVersion`), `lib/interviews/bot-rules.ts`. Bot UI-обработчики относятся к тикетам 19 и 20; задания worker — к тикетам 18 и 21. `prisma/seed.ts` и DML-миграция сценария собеседования — к тикету 03.
- Существующие тесты: `lib/interviews/rules.test.ts`; `lib/interviews/interviews.test.ts` (блоки `cutSlots`, `расписание собеседований: видимость слотов`, тесты `createSlots`, `setSlotInterviewers`, `updateRoom`, `manageBooking` в части вызова); `lib/interviews/breaks.test.ts` (`availabilitySlots`, `matchBookings`, `reflowSchedule`, `restoreSlot`, `checkOverlap`); `lib/interviews/import-schedule.test.ts`; `lib/interviews/bot-staff.test.ts` (косвенно слоты бота).

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

**Общие правила времени.** Все даты и время, введённые пользователем (`date`, `from`, `to`, `startsAt`), interpreted как московские: `new Date(`${date}T${from}:00+03:00`)`. Хранение — naive UTC `TIMESTAMP(3)`. В JSON даты отдаются в том же ISO-формате, что и Nuxt/JS (`YYYY-MM-DDTHH:mm:ss.sssZ`).

**GET `/api/staff/interviews`.** Query: `archived=1` — показать снятые (`archivedAt IS NOT NULL`), иначе активные (`archivedAt IS NULL`). Требует входа (`requireUser`). Сезон — текущий (`requireCurrentSeasonId`, при отсутствии 404 `"Сезон ещё не заведён."`).

**GET `/api/staff/interviewers`.** Без тела и query. Выбирает пользователей: `status = ACTIVE` и (`isOwner = true` или есть роль с правом `applications.review` или `interviews.manage`). Возвращает `id` и `name = displayName(...)`, сортировка по `name` с `localeCompare(..., "ru")`.

**POST `/api/staff/interviews/slots`.** Схема zod (`slots.post.ts`):
- `date`: строка `^\d{4}-\d{2}-\d{2}$`, сообщение `"Выберите дату."`;
- `from`, `to`: `^\d{2}:\d{2}$`, сообщение `"Время в виде 10:00."`;
- `duration`: целое `5..240`, min-сообщение `"Собеседование не короче 5 минут."`;
- `gap`: целое `5..120`, min-сообщение `"Между собеседованиями нужен перерыв не меньше 5 минут."`;
- `capacity`: строго `1` (`z.literal(1)`);
- `location`: строка trim, `min(1)` `"Укажите корпус или адрес."`, `max(300)`;
- `interviewerIds`: массив строк `min(1)`, ровно 1 элемент, сообщение `"Выберите одного мастера."`.

**POST `/api/staff/interviews/import`.** Схема:
- `preview`: boolean;
- `rows`: массив `1..500` объектов `{date: string max 10, from: string max 5, to: string max 5, location: string trim min1 max300, interviewerId: string min1 max100}`.

**POST `/api/staff/interviews/reflow`.** Схема:
- `preview`: boolean;
- `version`: optional string max 64 (версия предпросмотра);
- `rows`: массив `1..500` объектов `{date: string max 10, from: string max 5, to: string max 5, location: string min1 max300, interviewerId: string min1 max100}`. В отличие от импорта `location` не имеет `.trim()` на уровне схемы, но `availabilitySlots` обрезает пробелы.

**POST `/api/staff/interviews/delete`.** Схема `{ slotId: string min1 }`.

**POST `/api/staff/interviews/restore`.** Схема `{ slotId: string min1 }`.

**POST `/api/staff/interviews/room`.** Схема `{ slotId: string min1, room: string trim max100 | null }`. Пустая строка после trim превращается в `null`.

**POST `/api/staff/interviews/slot-interviewers`.** Схема `{ slotId: string min1, interviewerIds: string[] min1, length(1) с сообщением "Выберите ровно одного мастера.", startsAt?: ISO datetime }`.

**Алгоритм `cutSlots({date, from, to, duration, gap})`.** Если `duration <= 0` или `gap < 0` — `[]`. `start = dateTfrom:00+03:00`, `end = dateTto:00+03:00`; если даты невалидны или `end <= start` — `[]`. Шаг `step = duration * 60_000 + max(INTERVIEW_BREAK_MS, gap * 60_000)`. Слоты идут от `start`, пока `at + duration <= end`, не более 40 слотов. Возвращает `{startsAt, endsAt}` (UTC-моменты).

**Парсер таблицы `parseInterviewTable(text, people)`.** BOM в начале удаляется; строки делятся по `\r?\n`; пустые пропускаются; ячейки делятся по `\t` и trim. Первая строка со значением `дата` (без учёта регистра ru) пропускается. Ожидается ровно 5 столбцов: `дата`, `с`, `до`, `корпус`, `имя мастера`. Сравнение имени мастера: `normalizedMasterName` = trim, схлопывание пробелов, `toLocaleLowerCase("ru")`, замена `ё` на `е`; должно найтись ровно одно совпадение. Ошибки: `"Строка N: мастер «...» не найден однозначно"` или `"Строка N: проверьте дату, время, корпус и пять столбцов"`; интервал короче 45 минут — `"Строка N: интервал короче 45 минут."`; более 500 строк — `"За один раз можно добавить не больше 500 интервалов."`.
`validInterval`: дата `YYYY-MM-DD` должна быть реальной календарной датой (round-trip через UTC noon), `from`/`to` `HH:MM` `00..23:00..59`, `to > from`.

**`availabilitySlots(rows)`.** Каждая строка проверяется `validInterval`, непустой `location` (trim) длиной ≤ 300 и наличием `interviewerId`; иначе исключение `"Проверьте дату, время, корпус и мастера в каждой строке."`. Строки сортируются по `interviewerId`, затем `startsAt`. Окна одного мастера: пересечение (`prev.endsAt > row.startsAt`) — исключение ``Пересекаются интервалы мастера (${date}).``. Соседние окна того же мастера, дня и корпуса с промежутком `<= 10 минут` объединяются в одно окно (обед/занятость не заполняются). Каждое окно режется `cutSlots({duration: 45, gap: 5})`. После нарезки проверяется, что между встречами одного мастера ≥ 5 минут, иначе ``Между встречами мастера должно быть хотя бы 5 минут (${date}).``.

**`validateInterviewer(tx, userId)`.** Пользователь существует, `status = ACTIVE` и (`isOwner = true` или роль содержит `applications.review` либо `interviews.manage`). Иначе `InterviewScheduleError("Выберите действующего мастера отбора или ведущего собеседований.")`.

**`checkOverlap(tx, userId, startsAt, endsAt, exceptId?)`.** Ищет `slot_interviewers` для пользователя, где слот не архивирован (`archivedAt IS NULL`), `id != exceptId` (если задан), `startsAt < endsAt + 5 минут` и `endsAt > startsAt - 5 минут`. При наличии — `InterviewScheduleError("У этого мастера уже есть собеседование в выбранное время или нет перерыва 5 минут. Выберите другое время или другого мастера.")`.

**`createSlots`.** Проверки до транзакции: `interviewerIds.length === 1 && capacity === 1`, иначе `"На собеседовании должны быть ровно один мастер и один кандидат."`; `location.trim()` не пуст, длина ≤ 300, `slots.length` от 1 до 40, иначе `"Укажите корпус и корректный диапазон времени."`. В транзакции под `pg_advisory_xact_lock(918274)` (см. точное значение в разделе 9): `validateInterviewer`, сортировка слотов по `startsAt`, проверка конечности дат, `endsAt > startsAt` и `previous.endsAt + 5 мин <= next.startsAt`, иначе `"Время некорректно или слоты пересекаются."`; для каждого слота `checkOverlap`. Создаются `interview_slots` с `location` trim, `capacity=1`, `createdById`, `createdAt` по умолчанию и одна строка `slot_interviewers`. Возвращает список `{id}`.

**`importSchedule`.** Проверки: актор активен и есть `interviews.manage`, иначе `"Нет права изменять расписание собеседований."`; `rows.length` 1..500, иначе `"Вставьте от 1 до 500 интервалов."`; `wanted = availabilitySlots(rows)`; если `wanted` пуст или любой `startsAt <= now` — `"Проверьте будущие интервалы: слотов нет или время уже прошло."`; более 2000 слотов — `"В расписании больше 2000 слотов. Разделите его на несколько частей."`; проверка пересечений одного мастера в `wanted` (`prev.endsAt > next.startsAt`) — ``В таблице пересекаются интервалы одного мастера (${next.date}). Исправьте строки.``.
В транзакции под advisory-lock: `validateInterviewer` для каждого мастера; `existing` — активные слоты сезона с любым из мастеров (`interviewers some userId in masters`), сортировка `startsAt asc`; `scope` = набор `${interviewerId}:${date}` из входных строк; `managed` = `existing`, у которых есть интервьюер с `userId:dayKey(startsAt)` в `scope` (день по Москве: UTC + 3 часа, ISO дата). Если в `managed` есть слот с `interviewers.length !== 1` или `capacity !== 1` — `"В выбранные дни есть слоты старого формата. Уточните их состав перед импортом."`.
Сопоставление: сначала точные совпадения (мастер, `startsAt`, `endsAt`) — включая занятые слоты; затем для оставшихся — переиспользование свободного слота (нет активных записей) того же мастера и того же московского дня (новое время/корпус). Если какой-то `managed` слот не использован — `"В эти дни уже есть дополнительные или занятые слоты, которых нет в таблице. Они не удалены. Согласуйте расписание перед повтором."`.
Для каждого `wanted`: `changed`, если отличается время или корпус. Если `changed` и есть активная запись — ``На ${slot.date} уже есть запись участника. Занятые слоты можно менять только через индивидуальный перенос.``; если `changed` и старый `startsAt <= now` — `"Прошедшие слоты не изменяются при импорте."`; проверка пересечения с любыми другими активными слотами (включая другие сезоны), не входящими в `managed`, в пределах ±5 минут — ``У мастера уже есть пересекающееся собеседование (${slot.date}).``.
Новые слоты получают `id = randomUUID()` (UUID v4, не CUID — сохранить как в исходнике), `capacity=1`, `createdById=actorId`, `seasonId`. Итог: `created`, `updated` (только свободные), `unchanged`, `total = wanted.length`, `masters = число уникальных мастеров`.
`preview: true` — ничего не пишет и не аудирует; `preview: false` — обновляет слоты, создаёт новые слоты и `slot_interviewers`, пишет аудит в той же транзакции. Таймаут транзакции 60 000 мс, ожидание блокировки 10 000 мс.

**`reflowSchedule`.** Проверки: актор активен и `interviews.manage`, иначе `"Нет права изменять расписание."`; `rows` 1..500 — `"Вставьте от 1 до 500 интервалов."`; `wanted = availabilitySlots(rows)`; если пусто, `> 2000` или любой `startsAt <= now` — `"Проверьте будущие интервалы: слотов нет, их слишком много или время уже прошло."`.
В транзакции под advisory-lock: `validateInterviewer` для мастеров; `scope` = `${interviewerId}:${date}` по входным строкам; `existing` — активные слоты текущего сезона мастеров с `startsAt > now`, у которых хотя бы один интервьюер попадает в `scope`, сортировка `startsAt asc, id asc`, включая интервьюеров и активные записи (`cancelledAt IS NULL`) с application (id, userId, ФИО), записи сортируются `id asc`. Если в `existing` слот с `capacity !== 1`, `interviewers.length !== 1` или `bookings.length > 1` — `"В выбранные дни есть слоты старого формата. Исправьте их отдельно."`. `version = sha256(JSON.stringify({ wanted, existing }))` (hex, 64 символа). Если `!preview && version !== params.version` — `"После предпросмотра появились записи или изменилось расписание. Проверьте таблицу ещё раз."`.
`target`: для каждого `wanted` ищется неиспользованный `old` из `existing` с тем же мастером, корпусом, `startsAt`, `endsAt`; если найден — сохраняются `id` и `room`, иначе новый `id = randomUUID()`, `room = null`, `create = true`.
Проверка пересечений с внешними активными слотами мастеров (не из `existing`) в диапазоне от `min(wanted.startsAt) - 5 мин` до `max(wanted.endsAt) + 5 мин`: если пересечение или нет перерыва 5 минут — `"Пересчёт пересекается с другим собеседованием мастера или нарушает перерыв 5 минут."`.
Группировка записей: ключ `JSON.stringify([masterUserId, dayKey(startsAt), location])`; для каждой группы `old` (слоты с записями) и `options` (слоты `target` с тем же ключом) выполняется `matchBookings(oldStarts, newStarts)` — DP, минимизирующий суммарный сдвиг, с сохранением порядка; если `null` (меньше новых слотов, чем записей) — ``В корпусе «${location}» на ${dayKey} недостаточно новых слотов для уже записанных. Ничего не изменено.``. Для каждой записи, у которой слот меняет `id` (или время), формируется move `{bookingId, applicationId, userId, name, fromId, from, to}`; если слот тот же (совпал по точному времени и месту, id сохранён), переноса нет.
`removed = existing не из used`; `created = target с create`; `counts = {total: target.length, created: created.length, archived: removed.length, moved: moves.length, maxShiftMinutes: max(0, abs(from - to.startsAt)/60000)}`.
`preview: true` — без записи, аудита и уведомлений. `preview: false`: старые записи переносов отменяются (`cancelledAt = now`), `removed` архивируются (`archivedAt = now`), новые слоты создаются с `id` UUID, `capacity=1`, `createdById=actorId`, `slot_interviewers`; новые записи создаются с тем же `applicationId`, `slotId = to.id`, `createdAt = now`. `applications.interviewReschedulesUsed` не меняется. Аудит в той же транзакции: `action = "interview.schedule_reflow"`, `entityType = "season"`, `entityId = seasonId`, `meta = {...counts, version, archivedSlotIds, moves: [{bookingId, applicationId, fromSlotId, toSlotId, from, to}], rows}`. Уведомления после коммита (см. 3.4). Таймаут транзакции 60 000 мс, ожидание 10 000 мс.

**`deleteSlot`.** В транзакции под advisory-lock считает активные записи слота (`cancelledAt IS NULL`); если > 0 — `{ok:false, message:"На слот уже записан кандидат — сначала договоритесь с ним о переносе."}`; иначе удаляет слот (`deleteMany where id`, каскадом удаляются `slot_interviewers` и все `interview_bookings`, включая отменённые).

**`restoreSlot(actorId, seasonId, slotId, now)`.** Актор активен и `interviews.manage`, иначе `"Нет права восстанавливать слоты."`; в транзакции под advisory-lock ищет слот `id + seasonId + archivedAt IS NOT NULL` с интервьюерами и активными записями; условия: слот существует, `startsAt > now`, `interviewers.length === 1`, `capacity === 1`, активных записей нет; иначе `"Можно восстановить только будущий свободный слот с одним мастером."`; `validateInterviewer`; `checkOverlap(..., exceptId=slotId)`; `archivedAt = null`; аудит `"interview.slot_restore"`, `entityType "slot"`, `entityId slotId` в той же транзакции.

**`updateRoom(actorId, seasonId, slotId, room, meta)`.** Актор активен и имеет `interviews.manage` или `applications.review`, иначе `"Недостаточно прав для изменения аудитории."`; `value = room?.trim() || null`; если длина > 100 — `"Аудитория — не длиннее 100 символов."`; в транзакции под advisory-lock слот `id + seasonId + archivedAt IS NULL` с `room`, `location`, `startsAt`, интервьюерами и активными записями (userId). Нет слота — `"Слот не найден."`; если нет `interviews.manage` и актор не в интервьюерах слота — `"Можно указать аудиторию только своего собеседования."`; если `slot.room === value` — `{ok:true, changed:false}` без аудита; иначе обновляет `room`, пишет аудит `"interview.room_update"`, `entityType "slot"`, `meta {before, after}` + `ip`/`userAgent` из `meta` в той же транзакции.

**`setSlotInterviewers(slotId, interviewerIds, startsAt?)`.** `wanted = уникальные interviewerIds`; если длина !== 1 — `"На собеседовании должен быть ровно один мастер."`; если `startsAt` передан и невалиден — `"Укажите корректные дату и время по Москве."`; в транзакции под advisory-lock: слот с `archivedAt`, интервьюерами, активными записями (id, applicationId, application userId/ФИО); нет слота или архив — `"Слот не найден или снят с записи — обновите страницу."`; более одной активной записи — `"В старом слоте несколько кандидатов. Сначала перенесите их по отдельным собеседованиям."`; `nextStartsAt = startsAt ?? slot.startsAt`, `nextEndsAt = nextStartsAt + (slot.endsAt - slot.startsAt)` (длительность сохраняется); если `startsAt` передан и `nextStartsAt <= new Date()` — `"Новое время должно быть в будущем."`; `validateInterviewer`; `checkOverlap` исключая `slotId`; `update` слота (`capacity=1`, новые `startsAt/endsAt`); пересчёт `added/removed`; удаление снятых `slot_interviewers`, вставка добавленных (`skipDuplicates`); при изменении состава для каждой активной записи вызывается `syncReviews(tx, applicationId, wanted)`; при изменении времени и наличии записей старые записи отменяются (`cancelledAt = new Date()`), создаются новые записи на тот же слот с `createdAt = new Date()` (история сохраняется, лимит перезаписи не меняется). Возвращает `{ok:true, added, removed, timeChanged, oldStartsAt, startsAt, endsAt, location, room, bookings:[{applicationId,userId,name}]}`.

**`syncReviews(tx, applicationId, interviewerIds)`** (общий модуль, используется также тикетом 17): выбирает все `reviews` с `applicationId` и `stageKind = INTERVIEW` с подсчётом score/marker и комментарием; «нетронутые» — нет ни одного score, ни одного marker, комментарий пуст/`null`. Удаляет записи, чей `reviewerId` не входит в `interviewerIds` и которые нетронуты; создаёт отсутствующие записи `{applicationId, stageKind: INTERVIEW, reviewerId}` для каждого `interviewerId`.

### 3.2 Выход и ошибки

Все POST-маршруты обёрнуты в `defineAction`:
- ошибка валидации — HTTP 200, `{"ok": false, "message": "<первое сообщение zod>"}`;
- отказ в праве (`ForbiddenError`) — HTTP 403, `{"ok": false, "message": "..."}`;
- внутренняя ошибка — HTTP 500, `{"ok": false, "message": "Не получилось. Попробуйте ещё раз или обновите страницу."}`;
- успешный/логический ответ — HTTP 200 с `ok` и полями контракта.

Точные ответы:
- `GET /api/staff/interviews`: 200 `{"slots": ScheduleSlot[]}`. `ScheduleSlot = {id, archivedAt: string|null, startsAt, endsAt, location, room: string|null, capacity, interviewers:[{id, name}], mine: boolean, bookings:[{applicationId, name, telegramUsername: string|null, faculty: string|null, hasTelegram: boolean, reschedulesUsed: number, scoreSummary:[{label, percent: number|null}]}]}`. `scoreSummary` считается только если смотреть разрешено: `applications.view_all` или (`applications.review` и слот среди слотов смотрящего); иначе `[]`. Этапы: `Анкета`, `ДЗ`, `ЦО`; `percent` — среднее процентов завершённых (`status === "done"`) невыпущенных оценок этапа, округлённое, `null`, если полных оценок нет или `max = 0`. Если у смотрящего нет `applications.view_all`, возвращаются только слоты, где он интервьюер. 401 — не вошёл; 403 `"Расписание вам недоступно."` (нет ни одного из прав `applications.review`, `applications.view_all`, `interviews.manage`); 403 `"Снятые слоты доступны управляющему."` при `archived=1` без `interviews.manage`; 404 при отсутствии сезона.
- `GET /api/staff/interviewers`: 200 `{"people":[{id, name}]}`; 403 при отсутствии `interviews.manage`.
- `POST /api/staff/interviews/slots`: если `cutSlots` вернул пусто — `{"ok":false,"message":"Слотов не получилось — проверьте время начала, конца и длительность."}`; если первый слот уже прошёл (`startsAt < Date.now()`) — `{"ok":false,"message":"Это время уже прошло — выберите будущий день или более позднее начало."}`; ошибки `createSlots` возвращаются как `{ok:false,message}`; успех — аудит затем `{"ok":true,"message":"Создано слотов: N."}`.
- `POST /api/staff/interviews/import`: успех `{"ok":true,"created":N,"updated":N,"unchanged":N,"total":N,"masters":N,"preview":boolean,"message":"..."}`. Текст: preview — `"Проверено слотов: N. Новых: C, обновятся свободные: U, без изменений: K."`; save — `"Расписание сохранено. Новых слотов: C, обновлено: U, без изменений: K."`. Любая `InterviewScheduleError` — `{"ok":false,"message":"..."}`. Ошибки валидации схемы — 200 `{ok:false,message}`.
- `POST /api/staff/interviews/reflow`: успех `{"ok":true,"version":"<64 hex>","total":N,"created":N,"archived":N,"moved":N,"maxShiftMinutes":N,"message":"..."}`. Текст: preview — `"Проверено слотов: N. Новых: C, снято: A, переносов: M. Максимальный сдвиг: X мин. При сохранении участники и мастера получат уведомления."`; save — `"Сохранено слотов: N. Новых: C, снято: A, переносов: M. Максимальный сдвиг: X мин. Изменённые записи уведомлены; самостоятельная перезапись не израсходована."`. Ошибки — `{"ok":false,"message":"..."}`.
- `POST /api/staff/interviews/delete`: успех `{"ok":true}` (без `message`); занятый слот — `{"ok":false,"message":"На слот уже записан кандидат — сначала договоритесь с ним о переносе."}`.
- `POST /api/staff/interviews/restore`: успех `{"ok":true,"message":"Слот восстановлен."}`; ошибки — `{"ok":false,"message":"..."}`.
- `POST /api/staff/interviews/room`: успех `{"ok":true,"message":"Аудитория сохранена. Участники уведомлены."}` или `{"ok":true,"message":"Аудитория не изменилась."}`; ошибки сервиса — `{ok:false,message}`. Маршрут объявляет 401 при отсутствии входа и 403 `"Нет доступа к изменению аудитории."` без `interviews.manage`/`applications.review`.
- `POST /api/staff/interviews/slot-interviewers`: без изменений — `{"ok":true,"message":"Мастер и время не изменились."}`; при изменении времени — `{"ok":true,"message":"Время обновлено. Участник и мастера при наличии записи уведомлены."}`; только смена мастера — `{"ok":true,"message":"Слот передан. Мастера уведомлены."}`; ошибки сервиса — `{ok:false,message}`.
- `requireCurrentSeasonId` на всех сезонных маршрутах при отсутствии текущего сезона даёт 404 `"Сезон ещё не заведён."`.

### 3.3 Права и условия доступа

- `GET /api/staff/interviews`: любой вошедший с любым из прав `applications.review`, `applications.view_all`, `interviews.manage`; владелец проходит через `can()`; смотрящий без `applications.view_all` видит только слоты, где он указан интервьюером (включая снятые). `archived=1` — только `interviews.manage`.
- `GET /api/staff/interviewers`: `requirePermission("interviews.manage")`; `requirePermission` также отклоняет `mustChangePassword` сообщением `"Сначала задайте свой пароль вместо временного."`.
- `createSlots`, `importSchedule`, `reflowSchedule`, `deleteSlot`, `restoreSlot`, `setSlotInterviewers`: `requirePermission("interviews.manage")` на маршруте; дополнительно сервисы проверяют `actor.status === ACTIVE` и `can(actor, "interviews.manage")` (кроме `deleteSlot` и `setSlotInterviewers`, где проверка только на маршруте).
- `room`: на маршруте `requireUser`, затем проверка `interviews.manage || applications.review`; в сервисе — только своё собеседование для мастера без `interviews.manage`; владелец обходит ограничения через `can()`.
- Мастер без права управления не может создавать/импортировать/пересчитывать/удалять/восстанавливать слоты, передавать мастеров; он может смотреть свои слоты и указывать аудиторию своего слота.
- `hasAssessmentAttendance` и запись кандидатов в этом тикете не вызываются; `manageBooking` (тикет 17) отдельно проверяет `interviews.manage`.

### 3.4 Побочные эффекты и аудит

Аудит (`audit_logs`):
- `interview.slots_create`: `actorId`, `action`, `meta {date, count}`, `entityType/entityId` не заданы; пишется после транзакции создания, с `ip`/`userAgent` из запроса (`audit(event, ...)`).
- `interview.schedule_import`: `actorId`, `entityType "season"`, `entityId seasonId`, `meta {...counts, before: updates.map(old), rows}`; внутри транзакции — сбой аудита откатывает слоты.
- `interview.schedule_reflow`: `actorId`, `entityType "season"`, `entityId seasonId`, `meta {...counts, version, archivedSlotIds, moves, rows}`; внутри транзакции.
- `interview.slot_delete`: `actorId`, `entityType "slot"`, `entityId slotId`; после успешной транзакции удаления (с `ip`/`userAgent`).
- `interview.slot_restore`: `actorId`, `entityType "slot"`, `entityId slotId`; внутри транзакции.
- `interview.room_update`: `actorId`, `entityType "slot"`, `entityId slotId`, `meta {before, after}` + `ip`/`userAgent`; внутри транзакции, только при реальном изменении.
- `interview.slot_interviewers`: `actorId`, `entityType "slot"`, `entityId slotId`, `meta {added, removed, before: oldStartsAt, after: startsAt, applicationIds}`; после успешной транзакции `setSlotInterviewers` (не в той же транзакции).

Уведомления (через `notify()` тикета 21; ошибка уведомления никогда не отменяет действие):
- `updateRoom` при изменении: кандидатам активных записей слота — `SELECTION`, title `"Уточнена аудитория собеседования"`, body `${when(startsAt)}. ${interviewPlace(slot)}.` (формат `ru-RU`, `Europe/Moscow`, `d MMMM, HH:mm`), url `"/cabinet/interview"`, `{urgent: true}`; без ключа, поэтому повторное изменение аудитории создаёт новое уведомление, а повтор того же значения — нет.
- `slot-interviewers`: при добавлении/смене времени — мастерам `SYSTEM` title `"Вам передано собеседование"` (если добавлен) или `"Изменилось время собеседования"`, body `${candidate или "Свободный слот"}. ${when(startsAt)}, ${place}.`, url `"/staff/interviews"`; снятым мастерам `SYSTEM` title `"Собеседование передано другому мастеру"`, body `${candidate}. Было: ${when(oldStartsAt)}, ${place}.`, url `"/staff/interviews"`; при изменении времени — кандидатам `SELECTION` title `"Изменилось время собеседования"`, body `"Новое время: ${when(startsAt)}, ${place}. Время московское. Право на самостоятельную перезапись не израсходовано."`, url `"/cabinet/interview"`; всё `{urgent: true}`.
- `reflowSchedule` save: для каждого move — кандидату `SELECTION` title `"Изменилось время собеседования"`, body `"Добавили перерывы между встречами. Ваша запись перенесена с ${when(from)} на ${when(to.startsAt)} (МСК). ${interviewPlace(to)}. Лимит самостоятельной перезаписи не изменился."`, url `"/cabinet/interview"`, key `interview-reflow:${bookingId}`; мастеру `SYSTEM` тот же title, body `${name}: было ${when(from)}, теперь ${when(to.startsAt)} (МСК). ${interviewPlace(to)}.`, url `/staff/applications/${applicationId}?stage=INTERVIEW`, тот же key; `{urgent:true, now}`; вызов после коммита.
- `deleteSlot` при удалении каскадно удаляет слот, его `slot_interviewers` и все `interview_bookings` (включая историю отменённых). `restoreSlot` восстанавливает только свободный будущий слот; слоты с записями только архивируются (`reflow`) и не восстанавливаются с записями.

## 4. Входит в объём

1. Перенос чистых функций: `rules.ts` (дедлайны и `interviewPlace` доступны другим тикетам), `scheduling.ts`, `availability.ts`, `import-table.ts`, включая точные тексты ошибок `InterviewScheduleError`.
2. Перенос `schedule()` и `GET /api/staff/interviews`, включая фильтрацию по видимости, `mine`, `scoreSummary`, архивные слоты.
3. Перенос `GET /api/staff/interviewers`.
4. Перенос `POST /api/staff/interviews/slots` с `cutSlots`/`createSlots`, лимитом 40 слотов, проверкой будущего времени и перерыва 5 минут.
5. Перенос `POST /api/staff/interviews/import` (предпросмотр/сохранение, повторное использование свободных слотов, отказ от изменения занятых, отказ при лишних слотах, аудит, атомарность).
6. Перенос `POST /api/staff/interviews/reflow` (предпросмотр, SHA-256 версия, сохранение только с совпавшей версией, сопоставление `matchBookings`, перенос записей с сохранением истории и лимита, уведомления, аудит, сохранение начавшихся встреч).
7. Перенос `POST /api/staff/interviews/delete` и `POST /api/staff/interviews/restore`.
8. Перенос `POST /api/staff/interviews/room` и `POST /api/staff/interviews/slot-interviewers`, включая `syncReviews` и уведомления.
9. Экспорт общих функций/констант для тикетов 17, 18, 19, 20, 28, 29.
10. Тесты и контрактные проверки, перечисленные в разделе 11.

## 5. Не входит в объём

- Запись кандидата, перенос, отмена, лимит перезаписей, дедлайны 18:00/20:00/02:00, `loadInterview`, `book`, `cancel`, `manageBooking` — тикет 17 (этот тикет даёт ему `rules`, `scheduling`, `syncReviews`, слоты и замок).
- Приглашения, резервные приглашения, напоминания, актуальность доставки, Excel-выгрузки — тикет 18.
- Сценарий собеседования, заметки, админка сценария, бот мастера и истории оценок — тикет 19.
- Бот кандидата, callback-роутинг `iv:`/`ivc:`/`arrive:`, `/cancel`, старые сообщения и двойные действия — тикет 20.
- Реализация `notify()`, очереди доставок, worker, тихих часов и Telegram-сендера — тикет 21; здесь только вызовы контракта `notify()` и постановка уведомлений.
- Вёрстка страниц `/staff/interviews`, `/staff/applications/[id]` и Vue-островов — тикет 29; здесь фиксируется серверный контракт и обязательные состояния UI.
- Baseline-схема и Alembic — тикет 02; сид/DML из миграций — тикет 03; перенос `DEFAULT_INTERVIEW_QUESTIONS` — тикет 19/03.

## 6. Зависимости

- Требует:
  - 01 — структура репозитория, Python-каркас, тесты, CI.
  - 02 — SQLAlchemy-модели всех 52 таблиц и 14 enum, baseline Alembic, CUID/UUID, naive UTC; таблицы `interview_slots`, `slot_interviewers`, `interview_bookings`, `audit_logs`, `settings` и др.
  - 03 — seed и DML из 38 Prisma-миграций (включая 7 с DML; для расписания важны `20261010005932_interview_guide_seed` и `20261101143000_interview_campus_booking`, данные для демо/тестов), совместимость последовательностей/физических имён.
  - 04 — конфигурация, Unit of Work/транзакции, `defineAction` и его коды/сообщения, JSON-сериализация дат, московское время, логирование.
  - 05 — сессии, `loadUser`, `can`/`canAny`, `requireUser`/`requirePermission`, `requireCurrentSeasonId`, `audit`/`writeAudit`, request meta, обработка `ForbiddenError`.
  - 02 (уже выше) даёт модели `reviews`/`review_scores`/`criteria`: `scoreSummary` и `syncReviews` читают и создают пустые оценки INTERVIEW напрямую, не импортируя тикет 11.
  - 21 — контракт `notify(inputs, options)` и постановка доставок для уведомлений об изменении аудитории/слотов/пересчёте.
- Даёт другим тикетам:
  - 17 — `rules` (дедлайны, `interviewPlace`, `BOOKING_LOCK`, `INTERVIEW_BREAK_MS`), `scheduling` (`validateInterviewer`, `checkOverlap`), `syncReviews`, слоты и общий замок расписания/записи.
  - 18 — структуру слотов/записей для приглашений, экспорта и reminder-материализаторов; поля `room`, `location`, `startsAt`, `archivedAt`.
  - 19 — данные слотов для бота мастера (`listBotSlots`/`loadBotSlot` читают те же таблицы), функции проверки пересечений и замок при подтверждении изменений из бота.
  - 20 — слоты/записи для бота кандидата (через тикет 17).
  - 28 и 29 — API-контракты страниц кабинета кандидата (через 17) и кабинета организатора (`/staff/interviews`, форма импорта/пересчёта, аудитория, передача слота).
  - 26 — при необходимости данные расписания для дашбордов (через таблицы, без прямого API).

## 7. Пошаговый план реализации

Предлагаемые будущие пути (согласовать с фактической структурой тикета 01, не менять публичные URL и имена JSON):

1. `app/services/interviews/rules.py` — перенести `change_deadline`, `can_reschedule`, `booking_deadline`, `can_book`, `interview_place`, константы `BOOKING_LOCK = 918274`, `INTERVIEW_BREAK_MS = 300_000`. Сохранить сигнатуры с `now` и московские вычисления через UTC+3 без зависимости от системной TZ.
2. `app/services/interviews/scheduling.py` — `InterviewScheduleError`, `validate_interviewer(tx, user_id)`, `check_overlap(tx, user_id, starts_at, ends_at, except_id=None)`; SQLAlchemy-запросы к `slot_interviewers`/`interview_slots` с `FOR SHARE` не требуются, достаточно SELECT под advisory-lock.
3. `app/services/interviews/availability.py` — `cut_slots`, `availability_slots`, `match_bookings` (тот же DP, включая `Infinity` и выбор `match <= skip`).
4. `app/services/interviews/import_table.py` — `InterviewInterval`, `normalized_master_name`, `valid_interval`, `parse_interview_table`; те же сообщения с номерами строк.
5. `app/services/interviews/reviews.py` — `sync_reviews(tx, application_id, interviewer_ids)` (порт из `booking.ts`); используется здесь и в тикете 17.
6. `app/services/interviews/slots.py` — `create_slots`, `delete_slot`, `schedule`, `set_slot_interviewers`; вынести `ScheduleSlot` DTO в Pydantic/схему сериализации с точными именами полей. `delete_slot`/`set_slot_interviewers` требуют `from sqlalchemy import text` для `SELECT pg_advisory_xact_lock(918274)`.
7. `app/services/interviews/import_schedule.py` — `import_schedule` с `preview`/`save`, `randomUUID`-идентификаторами новых слотов (`uuid.uuid4()`), сопоставлением точных/переиспользуемых слотов, проверками занятости, внешних пересечений, аудитом в транзакции, `statement_timeout`/таймаутом транзакции 60 с.
8. `app/services/interviews/reflow.py` — `reflow_schedule`; детерминированная сериализация `{wanted, existing}` для `version = sha256(...).hexdigest()`; `match_bookings`; перенос/архивирование/создание слотов и записей; аудит в транзакции; уведомления после коммита.
9. `app/services/interviews/manage.py` — `restore_slot`, `update_room`; `request_meta` передаётся в аудит.
10. `app/api/routers/staff_interviews.py` (или роутеры, сгруппированные по префиксу `/api/staff/interviews`, плюс `GET /api/staff/interviewers`) — Pydantic-схемы с теми же ограничениями и сообщениями; подключение `defineAction`-обёртки тикета 04; `GET`-обработчики возвращают 401/403/404 как в исходнике. Не менять пути и HTTP-методы.
11. `app/schemas/interviews.py` — канонический `ScheduleSlot`, `InterviewExport...` (для 18), общие enum/валидаторы; проверка ISO-сериализации дат.
12. `app/services/audit.py` — использовать `write_audit` тикета 05; убедиться, что `audit` с `ip`/`user_agent` вызывается на маршрутах так же, как в исходнике (одни аудиты внутри транзакции, другие после).
13. `app/templates/staff/interviews.html` + клиентские острова — только контрактные требования для тикета 29 (раздел 10); при необходимости тестовые фикстуры страницы.
14. `tests/unit/interviews/test_rules.py`, `test_availability.py`, `test_import_table.py`, `test_scheduling.py`; `tests/integration/interviews/test_slots.py`, `test_import.py`, `test_reflow.py`, `test_manage.py`, `test_archive.py`; `tests/contract/test_interviews_schedule_contract.py`.
15. Документация: `docs/interviews.md` (или раздел в `docs/runbooks/interviews.md`) с описанием замка `918274`, дедлайнов, формата TSV, ошибок и отличий UUID; отметить в `INDEX` через интегратора.

## 8. Схема данных и Alembic

Изменения схемы не требуются: первый релиз Python сохраняет прикладную схему Prisma без изменений. Фактически в исходнике 52 модели, 14 enum, 38 каталогов миграций Prisma, 7 из которых содержат DML, и 166 API-маршрутов; baseline Alembic создаётся тикетом 02 и должен воспроизвести физические имена в кавычках (`"interview_slots"`, `"slot_interviewers"`, `"interview_bookings"`, колонки `"seasonId"`, `"startsAt"`, `"endsAt"`, `"createdById"`, `"archivedAt"`, `"slotId"`, `"userId"`, `"applicationId"`, `"cancelledAt"`), типы `TIMESTAMP(3)` без часового пояса, `TEXT`, `INTEGER`, `BOOLEAN`, индексы и FK `ON DELETE CASCADE ON UPDATE CASCADE`.

Релевантные Prisma-миграции (не переписываются; baseline 02 покрывает их все):
- `20261001070006_sobesedovaniya` — создание `interview_slots`, `slot_interviewers`, `interview_bookings`, индексов `interview_slots_seasonId_startsAt_idx`, `slot_interviewers_userId_idx`, `slot_interviewers_slotId_userId_key`, `interview_bookings_slotId_cancelledAt_idx`, `interview_bookings_applicationId_cancelledAt_idx` и FK.
- `20261101143000_interview_campus_booking` — DML-миграция: добавляет `applications."interviewReschedulesUsed" INTEGER NOT NULL DEFAULT 0`, `interview_slots.room TEXT` и выполняет `UPDATE applications ...` по истории `interview_bookings` (перенос данных выполняется сидом/CLI тикета 03; на восстановленной базе сохраняется; `alembic stamp baseline`).
- `20261101230621_interview_slot_archive` — добавляет `interview_slots."archivedAt" TIMESTAMP(3)`.

Тикет 03 отвечает за воспроизведение DML из 7 миграций и проверку эквивалентности; этот тикет только использует таблицы. Индексы и уникальные ключи, на которые опирается реализация: `slot_interviewers(slotId, userId)` уникален; `interview_bookings` не имеет уникального ограничения «одна активная запись» — инвариант обеспечивается замком и кодом (см. раздел 9); `interview_slots` не имеет CHECK на `endsAt > startsAt` — проверка в коде. Новых ревизий Alembic в этом тикете нет; после реализации `alembic check`/сравнение с эталонной Prisma-схемой в 02/30 должны показать отсутствие расхождений.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- **Общий замок.** `BOOKING_LOCK = 918_274` (в исходнике `918_274`). Все изменяющие операции расписания и записи берут `SELECT pg_advisory_xact_lock(918274)` первым оператором транзакции: `createSlots`, `deleteSlot`, `importSchedule`, `reflowSchedule` (включая preview — проверки под замком), `restoreSlot`, `updateRoom`, `setSlotInterviewers`; также `book`/`manageBooking` (17), подтверждение черновиков бота (19), планирование/материализация резервных приглашений (18). Замок транзакционный (освобождается при commit/rollback), несессионный.
- **Транзакции.** `createSlots` — одна транзакция: проверки + вставка слотов и интервьюеров; аудит `interview.slots_create` пишется **после** транзакции в маршруте, поэтому сбой аудита не откатывает созданные слоты (важное отличие от импорта/пересчёта). `deleteSlot` — транзакция проверки и удаления; аудит после. `restoreSlot`, `importSchedule`, `reflowSchedule`, `updateRoom` — аудит внутри транзакции, сбой аудита откатывает изменения (проверено тестами `updateRoom` и `importSchedule`). `setSlotInterviewers` — изменения в транзакции, аудит в маршруте после неё, уведомления ещё позже.
- **Таймауты.** Для `importSchedule` и `reflowSchedule` в исходнике `$transaction(..., { timeout: 60_000, maxWait: 10_000 })`; в Python задать таймаут транзакции/блокировки эквивалентно (например, `SET LOCAL statement_timeout`/`lock_timeout` или настройка сессии), чтобы долгие импорты не удерживали соединение бесконечно.
- **Гонки.** Два одновременных `createSlots` с пересекающимися слотами одного мастера: первый проходит, второй ждёт замок и получает `InterviewScheduleError` о пересечении; в БД только один набор. `deleteSlot` и `book`: замок сериализует; либо запись создаётся до удаления (удаление отклоняется), либо слот удаляется до записи (запись получает «Такого времени нет»). `reflow` preview/save: между предпросмотром и сохранением новая запись меняет `existing` и `version`, сохранение отклоняется сообщением про появление записей. `restoreSlot` и `createSlots`: замок + `checkOverlap` не дают восстановить пересекающийся слот.
- **Идемпотентность.** `importSchedule` с теми же строками: `created = 0`, `unchanged = N`, слоты не дублируются (но каждый save пишет аудит). `createSlots` не идемпотентен: повтор создаёт ошибку пересечения. `reflowSchedule` повторный save с той же версией после первого save получит новую `version` (изменились id/записи) и будет отклонён сообщением о расхождении; повторный preview безопасен и ничего не пишет. `deleteSlot` для несуществующего слота возвращает `{ok:true}` (deleteMany 0) и пишет аудит; `restoreSlot` для неархивного/прошедшего возвращает `{ok:false}`. `updateRoom` повтор с тем же значением не пишет аудит и не шлёт уведомление. `slot-interviewers` повтор с теми же мастером и временем возвращает `{ok:true,message:"Мастер и время не изменились."}` без аудита/уведомлений.
- **Уведомления.** `notify()` никогда не бросает исключение наружу; при сбое внешней доставки/очереди действие уже зафиксировано. Уведомления `reflow` создаются с ключами `interview-reflow:<bookingId>` (уникальность `notifications(userId, key)`), кандидат и мастер получают по одному; при повторном пересчёте с новой записью ключ меняется по `bookingId`. `updateRoom`/`slot-interviewers` не используют ключи — дедупликация только за счёт проверки «значение не изменилось».
- **Синхронизация с оценками.** `syncReviews` вызывается в транзакции `setSlotInterviewers` и в `book`/`manageBooking` (17); удаляются только пустые оценки (`scores=0`, `markers=0`, пустой `comment`), начатые сохраняются. При изменении времени существующей записи в `setSlotInterviewers` старые записи отменяются и создаются новые с тем же слотом и `applicationId`, чтобы старые ключи напоминаний (`booking:<oldId>:...`) стали неактуальны (18).

## 10. Интерфейс, PWA, Telegram

Серверные контракты и обязательные состояния (шаблоны Jinja2 + Vite-острова реализуются в тикете 29; здесь они фиксируются как приёмочные требования):
- Страница `/staff/interviews` (`app/pages/staff/interviews.vue`):
  - заголовок «Собеседования», подпись «2–8 ноября. Слотов N, записались M. В каждом слоте один мастер и один кандидат. Перезапись кандидата — один раз, до 18:00 предыдущей дня по Москве.», ссылка «Скачать Excel» (`href /api/staff/interviews/export`, `download="sha-interviews.xlsx"`) только при праве `interviews.manage`;
  - блоки приглашений и резервных приглашений (18), импорт/пересчёт (18/16) только при `canManage`;
  - фильтры: чекбокс «Только мои собеседования», фильтр факультета, селект «Мастер отбора» (все/конкретный, сортировка ru), селект «Корпус» (все/конкретные), чекбокс «Снятые слоты» только управляющему; дни: 7 дней `2026-11-02..2026-11-08` плюс дни слотов, кнопки с `aria-pressed`, подписи `EEE, d MMM`; выбранный день по умолчанию `2026-11-02`; счётчики слотов и записей;
  - список слотов: время `HH:mm–HH:mm` МСК, корпус, «Аудитория X»/«Аудитория уточняется», мастера, предупреждение «Старый формат слота — уточните состав и разнесите записи.» если `interviewers.length !== 1 || capacity !== 1`; для каждого брони: ФИО ссылкой на `/staff/applications/{id}?stage=INTERVIEW&from=all` + факультет, `scoreSummary` (если есть), кнопки «Написать в Telegram»/«Написать» при `messages.reply`, «Оценки и комментарии», статус перезаписи, «Изменить запись» (форма переноса/отмены/восстановления лимита — 17), форма аудитории (до 100 символов, подсказка об уведомлении), форма «Передать слот» (селект мастера из `/api/staff/interviewers`, `UiDateTime` по Москве, подсказка о занятости выбранного мастера в этот день и о сохранении начатых оценок), удаление только для свободного активного слота с `aria-label="Удалить слот"`, восстановление для архивного слота;
  - пустые состояния: «По выбранным фильтрам собеседований нет.» / «На этот день слотов пока нет. Добавьте корпус, время и мастера.»; состояния загрузки (`pending`) на кнопках, `UiNotice` с ошибками/успехом, без горизонтального скролла на 375 px, минимальная высота интерактивных элементов 36–44 px.
  - форма «Добавить расписание мастера»: день, корпус (300), мастер (ровно один), «С», «До», «Минут на одного» (5..240, по умолчанию 45), «Перерыв, мин» (5..120, по умолчанию 5); подсказка «Время московское. Аудиторию мастер сможет указать позже. Для другого мастера или корпуса добавьте отдельный интервал.»
- Компонент `StaffInterviewScheduleImport`: вставка пяти столбцов TSV, проверка через `parseInterviewTable` (показ первых 10 ошибок и общего числа), чекбокс «Пересчитать расписание и перенести существующие записи с уведомлением», кнопки «Проверить расписание» → «Сохранить расписание» только после предпросмотра для той же версии текста, сброс `version` при изменении текста/режима; текст подсказок и результата — из раздела 3.2; при сохранении `reflow` отправляется `version` из предпросмотра.
- `GET /api/staff/interviews` используется также компонентом `StaffInterviewBookingControl` на `/staff/applications/[id]` для выбора целевого слота (контракт переноса — 17).
- Telegram: бот мастера показывает список слотов по дням, карточку, кнопки `iv:time`, `iv:room`, `iv:location`; обработчики и тексты — тикеты 19/20; этот тикет обеспечивает сервисные проверки (5 минут, пересечение, замок, `version` карточки). Кнопка уведомления `url = /staff/interviews?botSlot=<slotId>` ставится тикетом 21 и обрабатывается тикетом 20/19.
- PWA/service worker в этом тикете не меняются: новых офлайн-маршрутов и push-событий нет; страница входит в общий staff-контур тикета 27/29.

## 11. Тесты

- Модульные:
  - `cutSlots`: 10:00–12:00, duration 20, gap 10 → 4 слота с шагом 30 минут; `from > to`, `duration <= 0`, `gap < 0` → `[]`; лимит 40 слотов; время интерпретируется как +03:00.
  - `rules`: `changeDeadline` (18:00 предыдущего московского дня), `bookingDeadline` (02.11 — 02:00, остальные — 20:00 накануне), `canBook`/`canReschedule` на границах и переходах месяца/года, `interviewPlace` с комнатой и без.
  - `availabilitySlots`: объединение окон с промежутком ≤ 10 минут, сохранение обеда/разрыва > 10 минут, 5 встреч из 08:30–13:20, ошибка пересечения, ошибка < 5 минут, нарезка 45 минут с gap 5; `matchBookings([0,99],[0,50,100]) == [0,2]`, `matchBookings([0,1],[0]) == null`.
  - `parseInterviewTable`: заголовок «Дата\tС\tДо...», `ё/е`, лишние/недостающие столбцы, неоднозначное имя, нереальная дата 2026-02-30, интервал < 45 минут, > 500 строк.
  - `validateInterviewer`/`checkOverlap`: неактивный/без права, перерыв 5 минут (09:19 конфликт, 09:20 ок), исключение `exceptId`, архивные слоты не мешают.
- Интеграционные на PostgreSQL 16:
  - `schedule`: мастер без `applications.view_all` видит только свои слоты и снятые только свои; пользователь с `view_all` видит все; `mine`; `scoreSummary` для `view_all`/`interviews.manage` и пустой для мастера без полной оценки; 403/404/401.
  - `createSlots`: создание, проверка ровно одного мастера и `capacity=1`, отказ при прошлом времени/пересечении, аудит `interview.slots_create`, `createdById`, `slot_interviewers`; `deleteSlot` отклоняет занятый, удаляет свободный и каскадно чистит историю; `restoreSlot` восстанавливает только будущий свободный неархивный-нет; проверка пересечений при восстановлении; аудит.
  - `importSchedule`: preview не создаёт слоты/аудит; save создаёт; повтор → `created=0/unchanged=N`; переиспользование свободных слотов по дням; отказ при лишних/занятых слотах; отказ при изменении занятого слота; отказ при пересечении/постороннем мастере; атомарность при ошибке строки; откат при сбое `writeAudit`; sleep/таймаут-конфиг не влияет на контракт.
  - `reflowSchedule`: preview без записей; save с версией переносит запись на 5 минут, отменяет старую и создаёт новую, сохраняет историю и `interviewReschedulesUsed`, старый ключ напоминания неактуален; начавшаяся встреча сохраняется, будущая архивируется; новая запись после предпросмотра отменяет сохранение; недостаток новых слотов → `ok:false`, ничего не изменено, уведомлений 0; пересечение с внешним слотом; сохранение id/room точных совпадений; аудит с `moves`/`archivedSlotIds`/`version`/`rows`; уведомления кандидату и мастеру с ключом `interview-reflow:<bookingId>`.
  - `updateRoom`: свой мастер может, чужой/кандидат нет, управляющий может; длина 100; повтор не дублирует аудит/уведомление; аудит с `before/after` и meta; откат при сбое аудита; `loadInterview` видит `room` (17).
  - `setSlotInterviewers`: смена мастера добавляет новую пустую оценку INTERVIEW и сохраняет начатую у снятого; пустые у снятого удаляются (через `syncReviews`); запрет чужого мастера; сдвиг времени сохраняет длительность, проверяет 5 минут/занятость, отменяет старую запись/создаёт новую, не расходует перезапись; уведомления мастерам/кандидату; аудит `interview.slot_interviewers`.
- Контрактные со старой версией:
  - Снять эталонные ответы старого приложения на общей копии БД для каждого маршрута (успех, валидация, 403, 404) и сравнить: HTTP-статусы, `Content-Type`, имена и типы полей JSON, точные русские сообщения, ISO-даты, `null`/отсутствие полей, `archived=1`.
  - Сравнить `cutSlots`, `availabilitySlots`, `matchBookings`, `parseInterviewTable` на наборе входов (включая границы 5 минут, объединение окон, ошибки) — результаты и сообщения идентичны.
  - Проверить, что старый и новый `reflow` выдают одинаковые `version` для одного и того же канонического `{wanted, existing}` (или зафиксировать в открытых вопросах, если новый сервер генерирует собственную непрозрачную версию; фронтенд не разбирает значение).
- Гонки и повторные запросы:
  - Два параллельных `createSlots` на одинаковое время одного мастера → создаётся 1 слот; параллельные на разных мастеров — оба успешны.
  - `deleteSlot` и `book` одного слота одновременно (через сервис 17) → не возникает запись на удалённый слот.
  - `reflow preview` → новая запись → `reflow save` с прежней версией → отказ без изменений.
  - `importSchedule` два параллельных одинаковых запроса → ровно один набор слотов.
  - `restoreSlot` параллельно с `createSlots`/`restoreSlot` → нет пересечений, один succeeds.
  - `updateRoom` два параллельных одинаковых запроса → 1 аудит, 1 уведомление; `slot-interviewers` и `book` — сериализация замком.
- Браузерные / визуальные:
  - `/staff/interviews` на 375 px и desktop: фильтры, переключение «Снятые слоты», формы создания/аудитории/передачи, импорт/пересчёт (предпросмотр → сохранение), пустые состояния, ошибки, `aria-label`/`aria-pressed`, отсутствие горизонтального скролла (реализация страницы проверяется в 29, приёмочный сценарий фиксируется здесь и повторяется в 30).
- Ручная проверка:
  - На тестовом стенде создать слоты 02.11, проверить пересечение и 5-минутный перерыв, импортировать таблицу с заголовком «Дата/С/До/Корпус/Мастер», изменить окно и выполнить пересчёт с предпросмотром; убедиться, что запись перенеслась, лимит перезаписи не изменился, пришло уведомление; проверить восстановление снятого свободного слота и отказ для занятого; проверить Excel-выгрузку (18) и смену аудитории с уведомлением.

## 12. Измеримые критерии приёмки

- [ ] Все 9 маршрутов из раздела 2 отвечают теми же HTTP-методами, путями, статусами и JSON-полями, что и исходник на общей копии БД; контрактные тесты проходят.
- [ ] `BOOKING_LOCK` равен `918274` и присутствует в каждой изменяющей транзакции расписания; `INTERVIEW_BREAK_MS` равен `300000`; `slots.post.ts`, импорт, пересчёт, восстановление, аудитория, передача слота используют его.
- [ ] `cutSlots`/`availabilitySlots`/`matchBookings`/`parseInterviewTable` проходят все модульные тесты, включая 5-минутный перерыв, объединение окон ≤10 минут, 45-минутные встречи, календарные даты и точные сообщения.
- [ ] `import` в режиме `preview` не создаёт/не меняет строки и не пишет аудит; `save` идемпотентен (повтор — `created:0, unchanged:N`), не перезаписывает занятые слоты и откатывает все изменения при любой ошибке/сбое аудита.
- [ ] `reflow` preview возвращает 64-символьную `version` и не пишет в БД/аудит/уведомления; save с устаревшей версией отклоняется без изменений; save переносит записи, не меняя `interviewReschedulesUsed`, сохраняет историю (`cancelledAt` старых записей) и отправляет уведомления с ключом `interview-reflow:<bookingId>`.
- [ ] `delete` отклоняет слот с активной записью; `restore` восстанавливает только будущий свободный слот с одним мастером и `capacity=1`; `room` и `slot-interviewers` соблюдают права, аудит и уведомления из раздела 3.4; повтор одинакового значения не создаёт побочных эффектов.
- [ ] `syncReviews` создаёт пустые оценки INTERVIEW новым мастерам и удаляет только полностью пустые оценки снятых; начатые сохраняются.
- [ ] Права и ошибки: 401/403/404 и сообщения из раздела 3.2/3.3 подтверждены тестами, включая `archived=1` только для `interviews.manage`, скрытие чужих слотов от мастера и отказ без `interviews.manage` на всех управляющих маршрутах.
- [ ] Тесты гонок (create/delete/reflow/import/restore/room) проходят на PostgreSQL 16; контрактные тесты на копии БД проходят; схема БД не изменена (`alembic check` без новых ревизий), физические имена сохранены.
- [ ] Страница `/staff/interviews` (в 29) демонстрирует все состояния и сценарии раздела 10 на 375 px и desktop без горизонтального скролла.

## 13. Артефакты и документация

- Код сервисов: `app/services/interviews/rules.py`, `scheduling.py`, `availability.py`, `import_table.py`, `reviews.py`, `slots.py`, `import_schedule.py`, `reflow.py`, `manage.py`; схемы `app/schemas/interviews.py`; роутер `app/api/routers/staff_interviews.py` (в составе общего роутера, подключённого в тикете 04/01).
- Тесты: `tests/unit/interviews/test_rules.py`, `test_availability.py`, `test_import_table.py`, `test_scheduling.py`; `tests/integration/interviews/test_slots.py`, `test_import.py`, `test_reflow.py`, `test_manage.py`, `test_archive.py`; контрактные тесты и фикстуры.
- Документация: `docs/interviews.md` (замок, дедлайны, TSV-формат, коды ошибок, UUID в импорте/пересчёте, правила архивирования) и запись в `docs/INDEX.md` через интегратора: зависимости 16 → 17,18,19,20,28,29; покрываемые маршруты/таблицы. Файлы `README.md`, `INDEX.md`, `_template.md` автором тикета не изменяются.
- Страницы/шаблоны: спецификация передаётся в тикет 29; отдельного кода шаблонов в этом тикете нет.
- Новых миграций Alembic и скриптов нет.

## 14. Риски и открытые вопросы

Риски:
- Разное поведение сериализации дат/JSON между Node и Python (`toISOString` vs Pydantic) может сломать контрактные тесты — закрывается отдельной проверкой дат и формата `ScheduleSlot`, включая `null` и вложенных пользователей.
- Сбой порядка блокировок (advisory-lock и `FOR UPDATE` `assessment_invites` в 17) может дать deadlock — зафиксировать единый порядок: сначала `pg_advisory_xact_lock(918274)`, затем `FOR UPDATE`; покрыть тестом.
- Таймауты больших импортов/пересчётов: 2000 слотов и 60 с, при необходимости ограничить размер батча и добавить метрики длительности; не менять лимиты без решения владельца.
- Позиционные `randomUUID()` вместо CUID в импорте/пересчёте — сохранить как есть, иначе сломаются контрактные сравнения и внешние ссылки на слоты.
- Ошибка в `availabilitySlots` при объединении окон может незаметно сдвинуть расписание — покрыть тестами на обед/занятость/разрыв 10 минут.

Открытые вопросы (требуют решения владельца/интегратора):
1. `room.post.ts` вызывает `requireUser(event)` и `throw createError({statusCode:403})` внутри `defineAction`, а `defineAction` перехватывает любое исключение, кроме `ForbiddenError`, и превращает его в 500. Нужно ли сохранить фактическое поведение 500 или привести к заявленным 401/403 (и сделать это единообразно в тикете 04/05)? Рекомендация: 401/403 согласно разделу 3.3 плана, зафиксировать решение в тикете 04.
2. В `reflow` версия — `sha256(JSON.stringify({ wanted, existing }))`; точный порядок ключей/сериализация дат в Node задаёт Prisma/JS. Нужно ли обеспечивать побайтовую совместимость версии между старым и новым сервером (например, при переключении между preview и save во время релиза) или достаточно стабильной версии внутри нового сервера? Рекомендация: внутри новой версии — детерминированная каноническая сериализация, задокументировать несовместимость старых preview-токенов.
3. В схеме нет уникального индекса «одна активная запись на анкету» и CHECK на длительность/`endsAt > startsAt`; оставляем защиту только advisory-lock/кодом (как в исходнике) или добавлять ограничения в будущей ревизии Alembic (не в первом релизе)?
4. В `reflow` `maxShiftMinutes` может быть дробным при нестандартных длительностях; в исходнике не округляется. Оставлять число как есть?
5. Значение `location` в `reflow.post.ts` не проходит `.trim()` в zod, но обрезается в `availabilitySlots`; для `import.post.ts` — trim в схеме. Сохранять ли это различие валидации (ответы на пустой/пробельный `location`)? По коду: import отклонит `location` из одних пробелов на валидации, reflow — в сервисе; сохранить как есть.
6. В `slots.post.ts` `cutSlots` принимает `gap` уже ограниченным zod `5..120`, но `availabilitySlots` дополнительно гарантирует `max(5 минут, gap)`; при импорте/пересчёте `gap` не задаётся. Нужно ли сохранять жёсткий лимит 40 слотов на окно и 2000 слотов на импорт/пересчёт для будущих сезонов без изменения кода? Рекомендация: сохранить как есть до отдельного решения владельца.

## 15. Чек-лист покрытия

- Маршруты API (метод + путь):
  - `GET /api/staff/interviews`
  - `GET /api/staff/interviewers`
  - `POST /api/staff/interviews/slots`
  - `POST /api/staff/interviews/import`
  - `POST /api/staff/interviews/reflow`
  - `POST /api/staff/interviews/delete`
  - `POST /api/staff/interviews/restore`
  - `POST /api/staff/interviews/room`
  - `POST /api/staff/interviews/slot-interviewers`
- Публичные маршруты: нет.
- Страницы: `/staff/interviews` (контракт и состояния; вёрстка в 29), `/staff/applications/[id]` (блок этапа INTERVIEW и `StaffInterviewBookingControl` — контракт данных; вёрстка в 29); компоненты `StaffInterviewScheduleImport`, `StaffInterviewBookingControl` (часть 17), `StaffGuide` (19).
- Таблицы / enum: `interview_slots`, `slot_interviewers`, `interview_bookings`, `applications`, `users`, `roles`, `user_roles`, `seasons`, `stages`, `criteria`, `reviews`, `review_scores`, `audit_logs`; enum `StageKind` (`INTERVIEW`), `UserStatus`, `NotificationCategory` (`SELECTION`, `SYSTEM`), `NotificationChannel`, `DeliveryStatus` (через доставки 21).
- Команды и callback-кнопки бота: сервисная часть для `iv:list`, `iv:slot`, `iv:time`, `iv:room`, `iv:location`, `iv:day` (обработчики UI — в 19, роутинг — в 20); `!выгрузка` использует `interviewExportFile` (18).
- Задания worker: нет собственных заданий; `reflow`/`room`/`slot-interviewers` ставят уведомления в очередь тикета 21.
- Скрипты: нет; seed сценария и DML — в 03.
- Тесты-источники: `lib/interviews/rules.test.ts`, `lib/interviews/interviews.test.ts`, `lib/interviews/breaks.test.ts`, `lib/interviews/import-schedule.test.ts`, `lib/interviews/bot-staff.test.ts` (связка с ботом), `lib/admin/interview-guide.test.ts` (не относится, 19).

## 16. Оценка

Ориентировочно 4–6 человеко-дней: 0,5 — правила/нарезка/парсер, 1 — создание/удаление/восстановление/аудитория/передача слота, 1,5 — импорт, 2 — пересчёт с версией и уведомлениями, 1 — тесты и контрактная сверка. Основные риски по срокам: побайтовая совместимость `version` и JSON-дат, гонки и таймауты на больших расписаниях, увязка аудитов «в транзакции / после транзакции» с тикетом 04/05, ожидание контракта `notify()` из 21.
