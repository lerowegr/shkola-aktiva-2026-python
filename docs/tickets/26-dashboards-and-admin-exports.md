# 26 — Дашборды и выгрузки администратора

## 1. Цель и результат

После выполнения тикета в новом Python-приложении работают все аналитические отчёты дашбордов и все административные выгрузки исходной платформы: `/api/staff/dashboards` и CSV дашбордов, XLSX итоговых списков, CSV выборок «прошедшие оба очных этапа» и «анкеты участников», выдача скана согласия из BYTEA, итоги и CSV «Теста про ША». Числа, округления, московские дни, сортировки, заголовки, имена файлов, экранирование CSV/XLSX и тексты ошибок совпадают с исходником на одной и той же копии данных. Результат демонстрируется сравнением JSON, CSV и книг XLSX старой и новой версий на восстановленной базе и тестом `23:30 UTC → следующий московский день`.

## 2. Источник в старом проекте

- Маршруты API (зона ответственности этого тикета):
  - `GET /api/staff/dashboards` — `server/api/staff/dashboards.get.ts`;
  - `GET /api/staff/dashboards/export` — `server/api/staff/dashboards/export.get.ts`;
  - `GET /api/staff/decisions/export` — `server/api/staff/decisions/export.get.ts`;
  - `GET /api/staff/decisions/selection.csv` — `server/api/staff/decisions/selection.csv.get.ts`;
  - `GET /api/staff/decisions/participation-scan` — `server/api/staff/decisions/participation-scan.get.ts`;
  - `GET /api/admin/quiz/results` — `server/api/admin/quiz/results.get.ts`;
  - `GET /api/admin/quiz/results.csv` — `server/api/admin/quiz/results.csv.get.ts`.
- Смежные маршруты решений (не входят в 26, тикет 12): `GET /api/staff/decisions`, `POST /api/staff/decisions/set`, `/bulk`, `/publish`, `/promote`, `/comment`, `GET /api/staff/decisions/comments`.
- Публичные HTTP-маршруты: не относятся к тикету; `robots.txt`, `sitemap.xml`, `llms.txt`, `/media/site/[id]/[file]` закрывает тикет 24.
- Серверные утилиты: `requireCurrentSeasonId()` (`server/utils/season.ts`), `requirePermission(event, "dashboards.view" | "applications.decide" | "applications.view_all" | "forms.manage")`, `audit(event, …)`, `defineAction` (для GET не используется), `can(user, "applications.view_all")`.
- Модули `lib`:
  - `lib/dashboards.ts`: `funnel`, `daily`, `assessmentReport`, `interviewsReport`, `stageStats`, `breakdowns`, `channels`, `mskDayRange`, `todayBoard`, `messageBacklog`, `freeSeats`, `reviewerAgreement`, `speed`, `scoreGaps`, `finalScores`, `facultyOutcomes`, `notBooked`, `deliveries`, `engagement`, `milestonesByDay`, `masterInterviewsByDay`, `staffMasters`, `median`, `loadThreads`, `finalRows`, типы `DashboardPayload`, `FunnelStep`, `DailyPoint`, `AssessmentReport`, `InterviewReport`, `StageStats`, `Breakdown`, `ChannelStats`, `TodayBoard`, `BacklogReport`, `FreeSeatsReport`, `AgreementReport`, `SpeedReport`, `FinalScoresReport`, `FacultyOutcomeRow`, `NotBookedReport`, `DeliveriesReport`, `EngagementReport`, `MilestonesReport`, `MasterInterviewDay`.
  - `lib/dashboards-export.ts`: `DASHBOARD_REPORTS` (14 ключей), `dashboardCsv`, `csv`, `DASHBOARD_CSV_BUILDERS`, `DashboardExportFilters`.
  - `lib/applications/final-export.ts`: `finalDecisionExportFile`, `HEADINGS`, `WIDTHS`, `telegramPage`, `answerText`, `stageScore`.
  - `lib/interviews/candidate-export.ts`: `candidateExportFile`, `safeExportCell` (общий для XLSX; тикет 18 использует те же правила для выгрузки собеседований).
  - `lib/participation/export.ts`: `selectionCsv`, `participationAnswerKeys`, `csvValue`, `selections.completed`, `selections.participation`.
  - `lib/games/sha-test-store.ts`: `testRows`, `testOverview`; `lib/games/sha-test.ts`: `testStats`, `grade`, `readAnswers`, `csvCell`, `TestStats`, `AnswerSnapshot`.
  - Доменные зависимости: `lib/applications/decisions.ts` (`rankFinal`, `FINAL_PARTS`, `RankRow`), `lib/applications/review.ts` (`reviewSummary`), `lib/assessment/rules.ts` (`attendanceDay`, `missedAssessment`, `mskDayKey`, `slotStartsAt`), `lib/profile/faculty.ts` (`NO_FACULTY`, `parseFacultyFilter`, `facultyMatches`, `FacultyFilter`), `lib/games/results.ts` (`gamesActivity`), `lib/auth/actor.ts` (`displayName`), `lib/interviews/bot-rules.ts` (`botWhen`), `lib/uploads.ts` (файлы к `Upload`), `lib/site/images.ts` (только для проверок ссылок, не для самих отчётов).
- Таблицы и enum (только чтение): `users`, `roles`, `user_roles`, `seasons`, `stages`, `applications`, `applications.id`, `answers`, `form_questions`, `criteria`, `markers`, `reviews`, `review_scores`, `review_markers`, `stage_decisions`, `final_decision_comments`, `assessment_sessions`, `assessment_invites`, `assessment_members`/`assessment_groups` (через приглашения/сессии в отчётах ЦО не участвуют, кроме связи `applications.assessmentInvite`), `interview_slots`, `slot_interviewers`, `interview_bookings`, `interview_notes` (только в `selectionCsv`), `message_threads`, `messages`, `notifications`, `notification_deliveries`, `push_subscriptions`, `game_results`, `quiz_questions`, `quiz_attempts`, `daily_solutions`, `site_images`, `uploads`, `submissions`, `participation`, `audit_logs` (запись аудита выгрузок). Enum: `StageKind`, `ApplicationStatus`, `QuestionType`, `AssessmentAnswer`, `DecisionOutcome`, `NotificationCategory`, `NotificationChannel`, `DeliveryStatus`, `GameKind`, `MessageAuthor`.
- Страницы и компоненты (контракт данных; сам интерфейс — тикет 29):
  - `app/pages/staff/dashboards.vue` — какие поля `DashboardPayload` читает страница, фильтры URL `faculty`, `course`, `source`, `day`, `building`, `master`, `from`, `to`; локальные `assessmentDay`, `interviewDay`; автообновление раз в 30 с при видимой вкладке; ссылки CSV с параметрами `report`, `faculty`, `course`, `day`.
  - `app/components/dash/*` — `Stat.vue`, `Card.vue`, `BarList.vue`, `Table.vue` (WIP untracked), `Columns.vue`, `GroupedColumns.vue`, `DivergingBars.vue` (WIP untracked), `Histogram.vue`, `LineChart.vue`, `Reviewers.vue`; `app/utils/chart.ts` (`niceScale`, `formatCount`, `formatScore`, `formatDelta`, `percentOf`, `columnPath`, `plural`, `shortDay`); `app/utils/moscow.ts` (`mskTime`, `mskDay`, `mskDate`, `mskDayKey`, `mskFormat`, `mskIsToday`, `mskInputValue`, `mskFromInput`).
  - `app/pages/staff/decisions.vue`, `app/pages/staff/admin/quiz.vue` — отображение результатов и ссылки на выгрузки.
- Бот / worker / скрипты: не относятся; worker уведомлений пишет строки `notification_deliveries`/`notifications`, которые читают отчёты; скриптов изменений нет.
- Существующие тесты:
  - `lib/dashboards.test.ts` — 6 тестов: воронка; московские дни (23:30 UTC); статистика мастеров; ЦО (пришли/прогул/впереди/конверсия); собеседования по дням и факультету; разрезы по вопросам.
  - `lib/dashboards-more.test.ts` — 10 тестов: «Сейчас», свободные места, не записавшиеся, согласованность, скорость, разрывы, итоговые баллы/факультеты, воронка со срезами, доставки/вовлечённость, этапы по дням/корпусам/мастера.
  - `lib/applications/final-export.test.ts` — 1 тест листов «Берём»/«Резерв» и экранирования формул.
  - `lib/interviews/candidate-export.test.ts` — 2 теста (книга кандидатов, `safeExportCell`).
  - `lib/participation/participation.test.ts` — тесты `selectionCsv("participation")` и `selectionCsv("completed")` (включая «Не сможет приехать» и прошедших оба очных этапа независимо от решения).
  - `lib/games/sha-test-store.test.ts` — 2 теста (`testRows`, `testOverview`, привязка результата из бота по Telegram).
  - `lib/games/sha-test.test.ts` — `grade`, `readAnswers`, `testStats`, `csvCell` (в том числе формулы `=`, `+cmd`, телефон `+7…`).
  - `lib/interviews/export.test.ts` — эталон раскладки XLSX собеседований (тикет 18, но использует общий `safeExportCell`/стиль книги).

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

#### `GET /api/staff/dashboards`

Query-параметры разбираются Zod-схемой (неизвестные поля игнорируются, отсутствующие получают значения по умолчанию):

- `faculty`: строка ≤ 20, по умолчанию `""`; преобразуется `parseFacultyFilter`: только значения из `FACULTIES` (`МЭО`, `СНиМК`, `ВШУ`, `НАБ`, `ИТиАБД`, `ФЭБ`, `ЮФ`, `ФФ`) или `"none"`; всё остальное превращается в `""` (все факультеты).
- `course`: строка ≤ 8, по умолчанию `""`.
- `source`: строка ≤ 80, по умолчанию `""`.
- `assessmentDay`, `interviewDay`, `day`, `from`, `to`: `YYYY-MM-DD` или пустая строка (`z.string().regex(/^\d{4}-\d{2}-\d{2}$/).or(z.literal(""))`), иначе ошибка разбора.
- `building`: строка ≤ 100, по умолчанию `""`.
- `master`: CUID или пустая строка, по умолчанию `""`.

Ошибка разбора query — стандартная ошибка Nitro/Zod (HTTP 400); для совместимости контрактных тестов важно сохранить отказ при неверном формате даты и `master` не-CUID. `seasonId` берётся из текущего сезона (`requireCurrentSeasonId`); если текущего сезона нет — поведение зависит от общей реализации `requireCurrentSeasonId` (тикет 04/09) и должно совпадать со старой ошибкой; в тестах проверяется наличие текущего сезона.

#### `GET /api/staff/dashboards/export`

Query:

- `report`: обязательное значение из ключей `DASHBOARD_REPORTS`: `funnel`, `seats`, `not_booked`, `backlog`, `agreement`, `speed`, `gaps`, `final`, `faculty`, `deliveries`, `engagement`, `today`, `flow`, `faculties`; иначе HTTP 400 `statusMessage: "Неизвестный отчёт"`.
- `faculty`: строка ≤ 20, по умолчанию `""`, тот же `parseFacultyFilter`.
- `course`: строка ≤ 8, по умолчанию `""`.
- `day`: `YYYY-MM-DD` или `""`, по умолчанию `""`.
- Фильтры `source`, `assessmentDay`, `interviewDay`, `building`, `master`, `from`, `to` в CSV-экспорт дашбордов не передаются: CSV строится только по `faculty`, `course`, `day`. Это видимое отличие от экрана и должно сохраняться (в тикете 26 контрактные тесты проверяют, что `flow`/`faculties` в CSV используют период по умолчанию 30 дней и не получают `from`/`to` из страницы).

#### Остальные GET-выгрузки

- `GET /api/staff/decisions/export`: query не принимается.
- `GET /api/staff/decisions/selection.csv`: `kind` обязательно `"completed"` или `"participation"`, иначе HTTP 400 `"Выберите тип выгрузки."`.
- `GET /api/staff/decisions/participation-scan`: `applicationId` — непустая строка; отсутствие или не строка → HTTP 400 `"Укажите анкету."`.
- `GET /api/admin/quiz/results`: query не принимается.
- `GET /api/admin/quiz/results.csv`: query не принимается; ширина ответов вычисляется как максимум длины `answers` среди строк.

### 3.2 Выход и ошибки

#### Big JSON `/api/staff/dashboards`

Ответ 200 — объект `DashboardPayload` со всеми полями одновременно (страница открывается одним запросом, без частичной загрузки):

```
{
  funnel, daily, stages: { APPLICATION, HOMEWORK, INTERVIEW },
  breakdowns, channels, games, assessment, interviews, today, seats,
  backlog, agreement, speed, gaps, final, faculties, waiting,
  deliveries, activity, sourceOptions, milestones, masters, masterDays
}
```

Точные правила расчёта, которые обязаны совпасть с исходником:

- `funnel(seasonId, {faculty, course, source})`:
  - `registered`: пользователи `isOwner=false`, без ролей (`roles: none`), с фильтром факультета/курса; `faculty="none"` → `faculty IS NULL`.
  - `started`: все `applications` сезона в срезе пользователя (включая `DRAFT`); если задан `source`, остаются только заявки, у которых в ответе первого вопроса `APPLICATION` с `label ILIKE '%узнал%'` (insensitive `contains`) есть выбранный вариант; учитываются только ответы заявок со статусом `SUBMITTED`. Если вопроса «узнал» нет, множество `sourceIds` пустое и все шаги, кроме `registered`, дают 0 (как в исходнике).
  - `submitted`: статус `SUBMITTED`; `homework`: есть `Submission` с `stageKind=HOMEWORK`, `replacedAt IS NULL`; `assessment`: есть `AssessmentInvite` с `answer IN ('GOING','RESERVE')` и `reserveQueued=false`; `booked`: есть активная запись (`cancelledAt IS NULL`); `accepted`: есть `StageDecision` `stageKind=INTERVIEW`, `outcome=PASSED`, `publishedAt IS NOT NULL`.
  - Подписи шагов дословно: `Вошли на сайт`, `Начали анкету`, `Отправили анкету`, `Сдали ДЗ`, `Придут на ЦО`, `Записались на собеседование`, `Прошли отбор`.
- `daily(seasonId, days=30, now)`: два сырых SQL-запроса с `to_char(("createdAt" AT TIME ZONE 'UTC') AT TIME ZONE 'Europe/Moscow', 'YYYY-MM-DD')`; пользователи `createdAt >= from`, `isOwner=false`, без ролей; заявки `seasonId`, `status='SUBMITTED'`, `submittedAt >= from`; `from = now - days*24h`; точки строятся за `days` суток от `now` с ключом дня по Москве (`Intl.DateTimeFormat("en-CA", { timeZone:"Europe/Moscow" })`), отсутствующие дни — 0. `count(*)` из PostgreSQL `bigint` приводится к числу.
- `assessmentReport(seasonId, {faculty, assessmentDay, interviewDay}, now)`:
  - `options` — все уникальные московские дни сборов (`startsAt` через `slotStartsAt`, учитывая снимок места в `invited` JSON) с флагом `reserve` (ИЛИ всех сборов дня), сортировка по дню.
  - `days` — по дням из `options` (если `assessmentDay` задан — только этот день); у каждого `{day, reserve, attended, missed, pending}`.
  - Учитываются только `applications` сезона `SUBMITTED` с `assessmentInvite` и совпадением факультета; день кандидата — `attendanceDay({sessionStartsAt, answer, reserveQueued, attended}, reserveStartsAt)`, где резерв — самый ранний сбор `reserve=true` (`startsAt`, затем `id`).
  - `attended` — `invite.attended=true`; `missed` — `missedAssessment(...)` (подтверждённый день в прошлом по Москве без явки; `CANT`, неответившие и ожидающие резерв не прогуливают); остальные в дне с известным днём — `pending`. Кандидаты без вычисленного дня (например `CANT`) в счётчики дней не попадают.
  - `conversion`: `attended` — число пришедших в выбранном дне/факультете (или во всех днях); далее от этой когорты: `booked` — есть активная запись и (если задан `interviewDay`) слот в этот московский день; `scored` — есть отзыв `INTERVIEW` с `reviewSummary(...).status === "done"` по критериям собеседования сезона; `accepted` — `StageDecision` `INTERVIEW/PASSED` с `publishedAt`.
  - Подписи: `Пришли на ЦО`, `Записались на собеседование`, `Получили оценки собеседования`, `Приняты в Школу`.
- `interviewsReport(seasonId, {faculty, interviewDay})`: слоты сезона `archivedAt IS NULL` (порядок `startsAt`), `options` — уникальные московские дни слотов; `days` по выбранным дням: `slots` (число слотов дня), `booked` (активные записи с фильтром факультета), `scored` (у записи есть отзыв `INTERVIEW` со статусом `done` по критериям собеседования). Фильтр `assessmentDay` на этот отчёт не влияет.
- `stageStats(seasonId, stage)`: критерии этапа сезона; отзывы этапа по заявкам сезона `SUBMITTED`; `max` — сумма `maxScore`; `histogram` длины `max+1` (индекс — итоговый балл полностью проверенной работы); по каждому `reviewerId`: `id`, `name` (`displayName`), `avatar` (`/api/avatars/{avatarKey}` или `null`), `assigned` (все отзывы, включая незаполненные), `done` (только `reviewSummary.status==="done"` и `total !== null`), `average` (среднее `total` проверенных, округление до 1 знака; `null` если нет). `overall` — среднее всех проверенных работ, 1 знак; `reviewers` сортируется по имени `localeCompare("ru")`.
- `breakdowns(seasonId)`: вопросы `APPLICATION` типов `SINGLE_CHOICE`/`MULTI_CHOICE`, порядок `order`; ответы только заявок `SUBMITTED`; счётчики по вариантам из `question.options` (все варианты присутствуют, нули тоже); значения-массивы учитываются поэлементно; строки в порядке вариантов.
- `channels()`: кандидаты (`isOwner=false`, без ролей); `telegram` — из них с `telegramId IS NOT NULL`; `push` — число уникальных пользователей-кандидатов с подпиской (`groupBy userId`); `deliveries` — группировка всех `notification_deliveries` по `channel` и `status`, по каналам `TELEGRAM`, `PUSH` и статусам `SENT`, `SKIPPED`, `FAILED`, `PENDING` (нули обязательны).
- `gamesActivity()`: кандидаты с `game_results` и общее число партий кандидатов; возвращается как `games: { players, plays }`.
- `todayBoard(seasonId, {faculty, day}, now)`:
  - `day` = query `day` или `mskDayKey(now)`; границы `mskDayRange(day)`: `new Date(`${day}T00:00:00+03:00`)` и `+24h`.
  - слоты сезона `archivedAt IS NULL`, `startsAt >= from && < to`; по корпусам `location` считаются `slots` и `booked` (активные записи с фильтром факультета), сортировка `slots` по убыванию; `upcoming` — записи по времени `HH:mm` по Москве, `started = startsAt <= now`, сортировка по строке времени, первые 12.
  - `reschedules` — число записей с `cancelledAt` в границах дня, слот сезона, заявка с фильтром факультета.
  - `waiting` — число переписок из `loadThreads(seasonId, faculty, now)` с `waitingHours >= 6`.
  - `assessment` — `assessmentReport(seasonId, {faculty, assessmentDay: day}, now).days[0]` или нули.
- `loadThreads` / `messageBacklog(seasonId, {faculty}, now)`: диалоги сезона кандидата (`isOwner=false`, без ролей, фильтр факультета); берутся последние 30 сообщений по `createdAt desc`; учитывается только диалог, где последнее сообщение `author=CANDIDATE`; `waitingHours = round((now - lastMessageAt)/HOUR*10)/10`; `lastByStaff` — автор первого по свежести сообщения `STAFF` с `authorRef` (имя `personName`), иначе `null`. Сортировка по `waitingHours` убыв. `backlog.open` — число таких диалогов; корзины `Ждут меньше 6 часов`, `От 6 до 24 часов`, `Дольше суток`; `rows` — первые 100.
- `freeSeats(seasonId, {faculty})`: слоты `archivedAt IS NULL`; строки по ключу `день|корпус` (московский день слота), `slots` и `booked` с фильтром факультета; сортировка по дню и корпусу (`localeCompare("ru")`). `notBooked` — отправленные заявки без активной записи (фильтр факультета); `eligibleNotBooked` — из них с `assessmentInvite.attended=true`.
- `reviewerAgreement(seasonId)`: по критериям `APPLICATION/HOMEWORK/INTERVIEW` в порядке `order`, по каждому критерию средние по мастерам (ключ группировки — `stageKind:criterionId:personName`; `personName = [lastName, firstName].filter(Boolean).join(" ") || "Без имени"`), среднее `overall`, число оценок `n`; средние округляются до 1 знака; `reviewers` сортируются по имени ru; критерии без оценок имеют `overall: null`, `reviewers: []`.
- `speed(seasonId)`: по этапам `APPLICATION/HOMEWORK/INTERVIEW` для отзывов по заявкам сезона `SUBMITTED` с непустым `submittedAt` берётся минимум минут `(updatedAt - submittedAt)/60000` (не менее 0) на заявку; медиана значений (при чётном числе — среднее двух, 1 знак) и `samples`; отдельно `bookingLeadHours` — медиана часов `slot.startsAt - booking.createdAt` по активным записям слотов сезона `archivedAt IS NULL`, только `>= 0`, и `bookingSamples`.
- `scoreGaps(seasonId, {faculty, course})`: по `finalRows`; `pct = round(average/max*100)` (целое; `null` если `average=null` или `max=0`); строка включается только если оба процента `Анкета` и `Собеседование` не `null`; `gap = interviewPct - applicationPct`; сортировка по `abs(gap)` убыв.; первые 15.
- `finalRows` (общая выборка итогов): критерии сезона по `FINAL_PARTS = APPLICATION, HOMEWORK, ASSESSMENT, INTERVIEW`; заявки сезона `SUBMITTED` с фильтром `faculty`/`course`; по каждому этапу с `max>0` — среднее из `reviewSummary(...).total` всех отзывов этапа (не проведённых не учитывать), округление 1 знак; `average` заявки = сумма средних по этапам с непустым средним, округление 1 знак (без веса по максимумам); `accepted`/`rejected` — `StageDecision` `INTERVIEW` с `publishedAt` и соответствующим исходом; имя — `personName(application)`.
- `finalScores(seasonId, {faculty, course})`: `maxTotal` — сумма максимальных `max` по этапам, взятых как максимум по строкам (этап присутствует, если `max>0`); `histogram` длины `maxTotal+1`, индекс `min(floor(average), maxTotal)`; `stageMeans` по этапам с `max>0`: среднее по строкам с непустым средним этапа (1 знак), `max`; `count` — число строк с `average != null`; `mean` — среднее их итогов (1 знак); `accepted`/`rejected` — число строк с опубликованным решением.
- `facultyOutcomes(seasonId, {course})`: `finalRows` с фильтром только по курсу (факультет не фильтруется); группировка по `user.faculty` (`NO_FACULTY` для `null`); `submitted`, `accepted`, `rejected`, `pending`, `meanFinal` (1 знак); сортировка `submitted desc`, затем фамилия факультета ru.
- `notBooked(seasonId, {faculty}, now)`: `assessment` — заявки `SUBMITTED`, пользователь `ACTIVE` с фильтром факультета, у приглашения нет ответа (`assessmentInvite IS NULL` или `answer IS NULL`), порядок `submittedAt asc`; `rows` — первые 50 (`id`, `name`, `faculty`); `interview` — заявки `SUBMITTED`, пользователь `ACTIVE`, нет активных записей, `assessmentInvite.attended=true`, порядок `submittedAt asc`; `rows` первые 50 с `daysLeft = max(0, round((дата последнего неархивного слота 00:00+03 - сегодня_МСК 00:00+03) / 24ч))` или `null`; `byFaculty` — объединённый счётчик assessment/interview по факультетам, сортировка по сумме убыв.
- `deliveries(seasonId, days=14, now)`: `seasonId` в исходнике не используется (`void seasonId`) — сохранить поведение (отчёт глобальный по всем уведомлениям за период). Два сырых SQL: по `notification_deliveries.createdAt >= now - days*24h` с московским днём и статусом; по `notifications.createdAt >= from` с `LEFT JOIN notification_deliveries` и `count(DISTINCT n.id)` по `created`, `SENT`, `FAILED` в разрезе `category`. Массив `days` — ровно `days` точек по московским дням от `now-days+1` до сегодня; статусы `SENT`/`FAILED`/`SKIPPED` суммируются, `PENDING` в дни не выводится. `categories` не сортируется дополнительно (порядок `GROUP BY` PostgreSQL; для стабильности допускается сортировка по категории, но контрактный тест должен фиксировать совпадение со старой выдачей на одном датасете).
- `engagement(seasonId, now)`: `games` — `players` (кандидаты с `gameResults`), `plays`, `players7`, `plays7` (за 7 суток `now-7d`); `quiz` — попытки сезона `quiz_attempts`: `takers` и `meanPercent = round(avg(score/total)*100)` или `null` (если `total=0`, доля 0); `daily` — `solvers` (все уникальные пользователи `daily_solutions`) и `solvers7` (сырой SQL: `count(DISTINCT "userId")` где `date >= московская дата(now - 6 суток)`); `byStage` — три строки `submitted`/`booked`/`accepted` с `total` (число отправленных заявок / заявок с активной записью / заявок с опубликованным `PASSED`) и `players` (сколько из их `userId` есть в множестве игравших). Подписи: `Отправили анкету`, `Записались на собес`, `Прошли отбор`.
- `milestonesByDay(seasonId, {faculty, course, building}, from, to)`: слоты/сборы/заявки; резерв — минимальный `reserve=true` сбор; `from`/`to` по умолчанию `now-30d`/`now`; для заявок сезона `SUBMITTED` с фильтром факультета/курса:
  - `submitted` по дню `submittedAt`, если `submittedAt` есть; счётчики `totals.submitted` и `row.submitted` увеличиваются независимо от попадания дня в диапазон `from..to` (как в исходнике); в `days` попадают только дни внутри диапазона.
  - `assessment` при `invite.attended`: день — `attendanceDay(...)`; корпус — `invite.session.building` (`slotPlace`/`slotStartsAt` учитывает снимок `invited`); учитывается при совпадении `building`; корпус `Без корпуса`, если пусто; totals/row тоже без ограничения диапазона.
  - `interviews` по активным записям, слот не архивирован и корпус (`slot.location`) совпадает с фильтром; `totals.interviews`/row без ограничения диапазона; в корпуса `slot.location || "Без корпуса"`.
  - `accepted` по опубликованным `PASSED` решениям `INTERVIEW`; `publishedAt`; totals/row без ограничения диапазона.
  - `days` сортируются по дню; `buildings` — сортировка по сумме assessment+interviews убыв.; `faculties` — по `submitted` убыв., затем фамилия ru.
- `masterInterviewsByDay(seasonId, masterId, from, to)`: слоты сезона `archivedAt IS NULL`, `startsAt` в `[from, to]`, есть `SlotInterviewer` с `userId=masterId`; по московским дням `{day, slots, booked}` (активные записи); сортировка по дню. Если `master` не передан — `masterDays: []`.
- `staffMasters(seasonId)`: объединение авторов `Review` по заявкам сезона и `SlotInterviewer` по слотам сезона; `id` + `displayName`; сортировка по имени ru.
- `sourceOptions`: `options` первого вопроса `APPLICATION` с `label ILIKE '%узнал%'` (insensitive `contains`) или `[]`.
- `deliveries`, `daily`, `engagement.daily.solvers7` — единственные сырые SQL дашбордов; запросы параметризованы, псевдонимы `day`, `n`, `status`, `category`, `created`, `sent`, `failed`; `bigint` из psycopg преобразуется в Python `int`.

#### CSV дашбордов `/api/staff/dashboards/export`

- Формат CSV: `\uFEFF` в начале, разделитель `;`, конец строки `\r\n`, завершающий `\r\n`; поле заключается в `"…"` если содержит `"`, `;` или `\n`; внутренние `"` удваиваются; `null`/`undefined` → пустая строка; числа — через `String` с точкой (никаких локализованных запятых).
- Имя файла: `sha-${report}-${day}.csv`, где `day` — московская дата `YYYY-MM-DD` на момент вызова.
- Заголовки и содержимое 14 отчётов (`DASHBOARD_REPORTS`):
  - `funnel` («Воронка»): `Шаг;Человек`, строки `label;count`.
  - `seats` («Свободные места на собеседования»): `День;Корпус;Слотов;Записано;Свободно` (свободно `max(0, slots-booked)`), пустая строка, `Отправили анкету, но не записались;N`, `Из них могут записаться (были на ЦО);N`.
  - `not_booked` («Не записавшиеся»): блок `Не ответили на приглашение на ЦО`, заголовки `Кандидат;Факультет`, строки; пустая строка; блок `Были на ЦО, но не записались на собеседование`, заголовки `Кандидат;Факультет;Дней до последнего дня собеседований`; пустой факультет → `Не указан`.
  - `backlog` («Долги по переписке»): `Кандидат;Факультет;Ждёт ответа, часов;Последний ответ организаторов`; `lastByStaff ?? "ответа не было"`.
  - `agreement` («Согласованность мастеров»): `Этап;Критерий;Максимум;Средний по всем;Мастер;Средний мастера;Оценок`; этапы `Анкета`/`Домашнее задание`/`Собеседование`; для критерия без мастеров строка с `—` и пустым средним/0 оценок.
  - `speed` («Скорость обработки»): `Этап;Медиана минут до первой оценки;Кандидатов с оценкой`; пустая строка; `От записи до собеседования, часов (медиана);…;…`.
  - `gaps` («Разрывы баллов»): `Кандидат;Факультет;Анкета, %;ДЗ, %;ЦО, %;Собеседование, %;Разрыв, пункты`.
  - `final` («Итоговые баллы»): `Итог;Кандидатов` только ненулевые столбцы гистограммы; пустая строка; `Средний балл по этапам`; `Этап;Средний;Максимум` с подписями `Анкета/ДЗ/ЦО/Собеседование`; пустая строка; `Итог посчитан у;count;средний;mean`; `Прошли (опубликовано);accepted`; `Не прошли (опубликовано);rejected`.
  - `faculty` («Итоги по факультетам»): `Факультет;Отправили анкету;Прошли;Не прошли;Ждут итогов;Средний итог`.
  - `deliveries` («Уведомления по дням»): `День;Ушло;Не дошло;Пропущено`; пустая строка; `Тема;Создано;Ушло;Не дошло` с подписями категорий `SELECTION→Отбор`, `MESSAGES→Сообщения`, `REVIEW→Оценка`, `SYSTEM→Важное` (неизвестные — как есть).
  - `engagement` («Вовлечённость»): строки `Играли в мини-игры;players;партий;plays`, `Играли за 7 дней;players7;партий за 7 дней;plays7`, `Прошли «Тест про ША»;takers;средний результат, %;meanPercent`, `Решали задание дня;solvers;за последние 7 дней;solvers7`; пустая строка; `Этап;Человек;Из них играли`; строки этапов.
  - `today` («Сейчас»): `День;day`; пустая строка; `Корпус;Слотов;Записано`; пустая строка; `ЦО этого дня: пришли;attended;не явились;missed;день ещё не прошёл;pending`; `Отмен записей за день;reschedules`; `Переписок ждут ответа дольше 6 часов;waiting`; пустая строка; `Встречи дня`; `Время;Кандидат;Место;Аудитория;Началась`; `да`/`нет` для `started`.
  - `flow` («Кто когда проходил»): `День;Отправили анкету;Пришли на ЦО;Собеседования;Приняты`; строки дней; пустая строка; `Итого;…`; вызывает `milestonesByDay(seasonId, filters, now)` (то есть период по умолчанию 30 дней от `now`).
  - `faculties` («Факультеты по этапам»): `Факультет;Отправили анкету;Пришли на ЦО;Собеседования;Приняты`; пустой факультет `Не указан`; пустая строка; `По корпусам`; `Корпус;Явка на ЦО;Собеседования`; `milestonesByDay(seasonId, filters)`.
- Заголовки ответа: `Content-Type: text/csv; charset=utf-8`, `Content-Disposition: attachment; filename="sha-{report}-{day}.csv"`, `Cache-Control: no-store`; тело — строка CSV (UTF-8).
- Неизвестный `report` → 400 `"Неизвестный отчёт"`; `dashboardCsv` теоретически может вернуть `null` → 404 `"Отчёт не найден"` (сохранить обработку, хотя все 14 builder'ов непустые).
- Важно: CSV дашбордов не экранирует формулы Excel (в отличие от `csvCell`/`safeExportCell`); это поведение исходника. Вопрос о смягчении — в разделе 14, без изменения контракта по умолчанию.

#### XLSX итоговых списков `/api/staff/decisions/export`

- Заголовки: `content-type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`, `content-disposition: attachment; filename="sha-final-lists.xlsx"`, `cache-control: private, no-store`.
- `finalDecisionExportFile(seasonId)`:
  - Берёт `rankFinal(seasonId)` (тикет 12) и оставляет только `decision === "PASSED"` или `"RESERVE"`; `REJECTED` и без решения не включаются; черновики включаются и помечаются.
  - Создаёт книгу ExcelJS (в Python — openpyxl с теми же значениями/стилями): два первых листа `Берём` и `Резерв`; закрепление `ySplit=1, xSplit=2`; первая строка — 24 заголовка (`HEADINGS`: `№`, `ФИО`, `Факультет`, `Курс`, `Учебная группа`, `Размер футболки`, `Номер телефона`, `Страница ВК`, `Страница Telegram`, `Telegram в боте`, `Почта`, `Студенческий билет`, `Анкета`, `ДЗ`, `ЦО`, `Собеседование`, `Итоговый балл`, `Явка на ЦО`, `Дата собеседования`, `Корпус собеседования`, `Ссылка на ДЗ`, `Последний комментарий`, `Статус итога`, `ID анкеты`), высота 30, жирный белый шрифт, тёмная заливка `FF242424`, wrap, ширины `WIDTHS = [7,38,18,12,22,18,23,35,35,25,30,20,12,12,12,18,17,16,24,25,44,50,18,28]`, автофильтр по `row 1..max(1, count+1)`, колонкам 1..24; строки данных с `safeExportCell`, wrap, вертикально вверх, чётные строки заливаются `FFF6F7FA`.
  - Значения колонок: номер по порядку в листе; ФИО `row.name`; факультет; курс из `user.course`; группа из вопроса с `format="GROUP"` или `label` `/номер учебной группы/i`; футболка из вопроса `/размер.*футбол/i`; телефон из ответа вопроса `format="PHONE"`, иначе `user.phone`; ВК из ответа `format="VK"`; Telegram из ответа `format="TELEGRAM"`, иначе `@telegramUsername`; `telegramPage(...)` превращает `t.me/...`, `telegram.me/...`, `@ник` в `https://t.me/ник` при валидном нике `[A-Za-z][A-Za-z0-9_]{4,31}`, иначе оставляет исходное; почта `user.email`; студбилет `application.studentId || user.studentId`; баллы этапов — `average` из `row.parts` или пусто; итог `row.average`; явка `Да`/`Нет`; дата собеседования `botWhen(slot.startsAt)` (`ru-RU`, Europe/Moscow, `dd.MM.yyyy, HH:mm`), корпус `slot.location` (первая активная запись `cancelledAt null`, `take:1`); ссылка на ДЗ из вопроса раздела `/домашн/i` и label `/ссылка|папк/i`; последний комментарий `row.latestComment`; статус `Опубликовано`/`Черновик`; ID анкеты.
  - `answerText`: строка как есть, массив — `", "`, иное — JSON; отсутствие — пустая строка.
  - Затем `candidateExportFile(seasonId, { applicationIds: ids, workbook: book })` добавляет листы (в порядке): `Кандидаты`, `Ответы анкеты`, `Домашние задания`, `Оценки`, `Маркеры`, `ЦО`, `Комментарии ЦО`, `Собеседования`, `Комментарии собесов`, `Решения`, `Комментарии итогов`. Подробные листы содержат только людей из `ids` (принятые и резерв), отсортированных по `lastName`, `firstName`, `id`; данные по всем ответам, сдачам (включая историю `replacedAt`), оценкам/баллам/комментариям, маркерам, приглашению/сбору/подгруппе, заметкам ЦО, записям (включая отменённые), заметкам собеседований, решениям, комментариям итогов. Заголовки и порядок колонок — из `candidateExportFile` (`sheet(...)`), ширины 27/42, стили заголовка, зебра, автофильтр, закрепление 1/2.
  - `safeExportCell`: `null/undefined` → `""`; `Date` → `botWhen`; не-строка — как есть; строка очищается от символов с кодом <32 кроме `\n` и `\t`; если после ведущих пробелов начинается с `=`, `+`, `-` или `@` — добавляется апостроф `'`.
  - Возвращает `{ bytes, passed, reserve }`.

#### CSV выборок `/api/staff/decisions/selection.csv`

- Заголовки: `Content-Type: text/csv; charset=utf-8`, `Content-Disposition: attachment; filename="sha-${kind}.csv"`, `Cache-Control: private, no-store`.
- Формат: BOM `\uFEFF`, `;`, `\r\n`, завершающий `\r\n`; каждая ячейка проходит `csvValue`, затем `csvCell`:
  - `csvValue`: `null`/`undefined` → `""`; число как число; boolean → `Да`/`Нет`; строка → если `/^\s*[=+@-]/` (включая ведущие пробелы) добавляется `'`; массив → `", "`; объект → JSON.
  - `csvCell`: формула если `/^[=@\t\r]/` или `/^[+-][^\d]/` → `'`; кавычки если `[";\n\r]`.
- Выборка:
  - `completed`: `status=SUBMITTED`, `assessmentInvite.attended=true` и есть либо `Review` `INTERVIEW` с хотя бы одним `ReviewScore`, либо `InterviewNote` с непустым `note`.
  - `participation`: `status=SUBMITTED` и `participation IS NOT NULL`.
- Колонки: `ID анкеты`, `ФИО`, `Факультет`, `Курс`, `Телефон в профиле`, `Почта`, `Telegram в боте` (`https://t.me/{username}`), `Студенческий билет`, `Анкета отправлена` (`botWhen`), затем для каждого этапа `Анкета/ДЗ/ЦО/Собеседование` — `… — балл`, `… — максимум`, затем `Итоговый балл`, `Итоговое решение` (`Берём`/`Резерв`/`Не берём`/пусто), `Явка на ЦО` (boolean из `assessmentPassed`), затем все вопросы анкеты сезона `APPLICATION` (порядок `order asc, id asc`) как `${section} — ${label}` со значением ответа (JSON-массив/объект проходит `csvValue`), затем `Домашнее задание` — активные `Submission HOMEWORK` (`replacedAt null`, порядок `submittedAt asc`), каждая строка `text — filename` через `\n`. Для `participation` добавляются: `Анкета участника — статус` (`Ожидает ответа`/`Участие подтверждено`/`Не сможет приехать`), `Приглашение отправлено`, `Анкета участника отправлена`, затем колонки по `participationAnswerKeys` (все ключи `QUESTIONS` кроме `scan`: `consent`, `attending`, `passportName`, `passportNumber`, `passportDate`, `passportIssuer`, `citizenship`, `studentId`, `diet`, `conditions`, `medication`, `healthNotes`, `minor`) с подписями из `participationColumn` (`Согласие на обработку данных`, `Будет все три дня`, `ФИО по паспорту`, `Серия и номер паспорта`, `Дата выдачи паспорта`, `Кем выдан паспорт`, `Гражданство`, `Номер студенческого билета`, `Особенности питания`, `Хронические заболевания`, `Лекарства`, `Дополнительно о здоровье`, `Несовершеннолетний`) и `Скан заявления получен` (boolean `scanMime !== null`).
- Строки строятся по `rankFinal(seasonId)` (сортировка рейтинга) и только по заявкам сезона; возвращает `{ count: строки-заголовок, text }` (`count = rows.length - 1`).

#### Скан согласия `/api/staff/decisions/participation-scan`

- Проверка: `Participation` по `applicationId`, заявка сезона текущего, `submittedAt IS NOT NULL`; выбираются `consentScan`, `scanMime`; если скана нет или пустой MIME → 404 `"Заявление не найдено."`.
- Заголовки: `Content-Type` = `scanMime`, `Content-Disposition: attachment; filename="parent-consent.{pdf|jpg|png|bin}"` (`application/pdf→pdf`, `image/jpeg→jpg`, `image/png→png`, иное→`bin`), `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`; тело — сырые байты BYTEA без перекодирования.
- Аудит: `participation.scan.download`, `entityType: "application"`, `entityId: applicationId`, без содержимого.

#### Итоги теста `/api/admin/quiz/results` и `/results.csv`

- `results` (200): `{ stats: TestStats, canExport: boolean }`, где `stats` — результат `testOverview(seasonId)`/`testStats`: `participants`, `average` (1 знак, `null` если 0), `distribution` (массив `{score, count}` от 0 до `max(10, max(total))`), `questions` (по текущему порядку вопросов, вопросы не из текущего теста — в конце): `{ question, answered, correctShare, averageMs }`; `bySource: { site, bot }`; `canExport = can(user, "applications.view_all")`. Личных данных в JSON нет.
- `results.csv`: право `applications.view_all`; строки `testRows(seasonId)` в порядке `completedAt asc`; колонки: `ФИО`, `Telegram`, `Курс`, `Факультет`, `Студбилет`, `Телефон`, `Балл`, `Из`, `Время, с`, `Где прошёл`, `Когда (МСК)`, затем `в1…вN`, затем `в1, с…вN, с`, где `N = max(ans.length)`.
  - ФИО: сначала из знакомства (`users.lastName + firstName + middleName`), иначе из анкеты сезона, иначе `displayName(user)`, иначе из `profile` бота (`lastName/firstName/middleName`), иначе `"Без имени"`.
  - Telegram: `@username` из `users.telegramUsername` или `profile.username`; курс/факультет/студбилет/телефон: профиль сайта, затем анкета (студбилет), затем `profile` бота.
  - `score`, `total`, `durationMs/1000` с точностью до 0,1 (`Math.round(durationMs/100)/10`); `source === "BOT" ? "бот" : "сайт"`; дата `completedAt` в `ru-RU dateStyle short timeStyle short` по Europe/Moscow; ответы: `1/0/""`; время ответа `ms/1000` с точностью 0,1.
  - Экранирование ячеек — `csvCell` (см. выше); формат BOM + `;` + `\r\n`; заголовки `content-type: text/csv; charset=utf-8`, `content-disposition: attachment; filename="sha-test.csv"`, `cache-control: no-store`.
  - Аудит: `quiz.export`, `meta: { rows }`.

### 3.3 Права и условия доступа

- Дашборды и CSV дашбордов: `requirePermission(event, "dashboards.view")`; владелец проходит через `can()`; без входа/без права — 403 `{ ok?:… }` / стандартная ошибка requirePermission по контракту тикета 05 (в старом коде `requirePermission` бросает `ForbiddenError`, для GET-обработчика это HTTP 403; для JSON-ошибки формат зависит от общего обработчика — сохранить контракт тикета 05). Заблокированный пользователь не проходит (`currentUser` → `null`).
- `decisions/export`, `selection.csv`, `participation-scan`: `applications.decide`.
- `quiz/results`: `forms.manage`; `quiz/results.csv`: `applications.view_all`; поле `canExport` считается через `can(user, "applications.view_all")`, владелец может экспортировать.
- `GET /api/admin/quiz/results` не содержит ФИО/телефонов; CSV содержит персональные данные и требует отдельного права.
- Все выгрузки доступны только сотрудникам; проверка прав только на сервере, ссылки в UI — не защита.

### 3.4 Побочные эффекты и аудит

- `GET /api/staff/dashboards`, `/api/staff/dashboards/export`: только чтение, аудит не пишется.
- `GET /api/staff/decisions/export`: аудит `decision.export`, `entityType: "season"`, `entityId: seasonId`, `meta: { passed, reserve }`; запись создаётся до отдачи файла (в той же транзакции/сессии, что и обычный аудит тикета 05); `requestMeta` (IP/UA) — по контракту аудита.
- `GET /api/staff/decisions/selection.csv`: аудит `decision.export`, `entityType: "season"`, `entityId: seasonId`, `meta: { kind, count }` (count — число строк данных).
- `GET /api/staff/decisions/participation-scan`: аудит `participation.scan.download`, `entityType: "application"`, `entityId: applicationId`; без meta.
- `GET /api/admin/quiz/results`: без аудита и без записи.
- `GET /api/admin/quiz/results.csv`: аудит `quiz.export`, `meta: { rows }`.
- Уведомления и доставки не создаются. Файлы на диске не меняются.

## 4. Входит в объём

1. Сервис отчётности на Python (SQLAlchemy 2 / сырой SQL через `text()`/psycopg) с полным переносом всех функций `lib/dashboards.ts` и тех же имён/полей JSON.
2. Маршрут `GET /api/staff/dashboards` с разбором query, правами и единым `DashboardPayload` (включая `sourceOptions`, `masters`, `masterDays`).
3. Маршрут `GET /api/staff/dashboards/export` и все 14 CSV-отчётов с точным форматом, BOM, `;`, CRLF, именем файла и заголовками.
4. Маршрут и сервис XLSX `GET /api/staff/decisions/export`: `finalDecisionExportFile` + `candidateExportFile` (11 листов, стили, ширины, автофильтр, `safeExportCell`, `telegramPage`, `botWhen`).
5. Маршрут и сервис CSV `GET /api/staff/decisions/selection.csv` (`completed`/`participation`) с `csvValue`/`csvCell` и всеми колонками.
6. Маршрут `GET /api/staff/decisions/participation-scan` с BYTEA без перекодирования, MIME/именем файла, `nosniff`, аудитом.
7. Маршруты `GET /api/admin/quiz/results` и `/results.csv` с `testStats`/`testRows`, правами `forms.manage`/`applications.view_all`, экранированием, часовым поясом и аудитом.
8. Общие Python-утилиты отчётности: московский день/время, округление до 1 знака, средние/медианы, CSV-эскейпинг, XLSX-стили и `safe_export_cell`; их используют также тикеты 12 (где нужно), 15, 18, 25.
9. Тесты, перечисленные в разделе 11, и отчёт о сверке старых/новых выдач на одной копии данных (без персональных данных в отчёте).

## 5. Не входит в объём

- Мутации решений и итоговый рейтинг (`setDecision`, `publishDecisions`, `promoteReserve`, комментарии, `rankFinal` как доменная функция) — тикет 12; в 26 используется `rankFinal` из его сервиса.
- Экраны дашбордов, SVG-графики, компоненты `app/components/dash/*`, страница `/staff/dashboards` и ссылки CSV в интерфейсе — тикет 29 (в 26 фиксируется только контракт данных и формат, параметры URL).
- Админка теста (вопросы, сохранение, удаление, перемещение) и логика прохождения теста/рейтинга — тикет 25; в 26 только чтение итогов и CSV.
- Выгрузка расписания собеседований `GET /api/staff/interviews/export` — тикет 18; 26 предоставляет ей общий `safe_export_cell`/XLSX-хелпер, но маршрут и раскладка «день→мастер×время» остаются в 18.
- Формирование/выдача файлов загрузок, аватаров, фото сайта — тикет 24; 26 проверяет только ссылки на файлы в отчётах и отдаёт `participation-scan` как BYTEA из БД.
- Уведомления, очередь доставок, worker и Telegram-отправка — тикет 21/22; 26 только читает `notifications`/`notification_deliveries` для дашборда.
- Изменения схемы и индексов — не входят (раздел 8).
- Улучшение защиты CSV дашбордов от формул и любое изменение старых контрактов — не входит без отдельного решения владельца (см. раздел 14).

## 6. Зависимости

- Требует:
  - 01 (каркас, Python-зависимости, `uv`, стиль, тесты);
  - 02 (модели/таблицы/типы, включая `participation.consentScan BYTEA`, JSONB, массивы, CUID);
  - 03 (DML/сид, чтобы тестовые данные и продовые данные имели одинаковую семантику; для проверок миграции);
  - 04 (конфиг, БД, московское время, сериализация дат, `UnitOfWork`, `defineAction`/ошибки);
  - 05 (сессии, `requirePermission`, `requireUser`, `audit`, `currentUser`, `can`);
  - 09 (текущий сезон и его этапы/вопросы, `requireCurrentSeasonId` — используется во всех маршрутах 26);
  - 10/11 (структура `applications`, `answers`, `form_sections`, `reviews`, `review_scores`, `review_markers`, `submissions`, `uploads`, правила `reviewSummary`/`form` для отчётов);
  - 12 (доменный `rankFinal`, `FINAL_PARTS`, `RankRow`, формы `stage_decisions`/комментариев; без него нельзя собрать итоги и XLSX/CSV решений);
  - 13/14 (таблицы и снимок `assessment_sessions`/`assessment_invites`, `slotStartsAt`/`attendanceDay`/`missedAssessment`, `assessment_invites`, данные ЦО для отчётов);
  - 15 (`participation`, `questions`/`QUESTIONS`, `scanMime`, `consentScan`, `selectionCsv`-данные);
  - 16/17/18 (слоты, записи, `slot_interviewers`, расписание; `botWhen`; для отчётов собеседований и `masterDays`);
  - 21/22 (`notifications`, `notification_deliveries`, `push_subscriptions` для каналов/доставок; worker пишет статусы);
  - 25 (`quiz_questions`, `quiz_attempts`, `testRows`, `testStats`, `csvCell`, `game_results` для `gamesActivity`);
  - 24 (`site_images`/`uploads` только для проверки ссылок в отчётах и файловых тестов; не блокирует JSON дашбордов).
- Даёт другим тикетам:
  - 29 — контракт `DashboardPayload` и CSV-параметры, формат `TestStats`, `canExport`, правила отображения чисел/дней;
  - 12 — единый XLSX/CSV-формат и `safe_export_cell`, `telegram_page`, `bot_when`;
  - 15 — формат `selection.csv` и скана согласия;
  - 18 — общий XLSX-хелпер и `safe_export_cell` (сам маршрут интервью — в 18);
  - 25 — формат `results`/`results.csv` для админки теста;
  - 30 — эталонные агрегаты/выгрузки для сверки данных и приёмки (раздел 11/12).
- Циклов нет: 26 не требует 27–30; 29 зависит от 26.

## 7. Пошаговый план реализации

1. **Модуль времени и чисел** — `app/services/reporting/timefmt.py` (или `app/utils/timefmt.py` по структуре 04): `msk_day_key`, `msk_day_range`, `msk_time`, `msk_clock`, `msk_from_date`, `msk_to_date`, `round1`, `median`, `mean1`, `pct_round`; тесты на переходы суток и округление `round-half` как JS `Math.round` (в JS `Math.round(x)` — вверх при .5 для положительных; для отрицательных проверить отдельно; в отчётах отрицательных средних нет, кроме `gap`/`dev`, где округление не делается или делается явно — зафиксировать тестами).
2. **Репозитории/выборки** — `app/repositories/reports.py` или сервисные функции в `app/services/dashboards.py`: `funnel`, `daily`, `assessment_report`, `interviews_report`, `stage_stats`, `breakdowns`, `channels`, `today_board`, `message_backlog`, `free_seats`, `reviewer_agreement`, `speed`, `score_gaps`, `final_scores`, `faculty_outcomes`, `not_booked`, `deliveries`, `engagement`, `milestones_by_day`, `master_interviews_by_day`, `staff_masters`; SQL-запросы `daily`, `deliveries`, `engagement_daily7` — через `sqlalchemy.text()` с bind-параметрами и явными `AT TIME ZONE 'UTC' AT TIME ZONE 'Europe/Moscow'`; все `bigint` конвертировать в `int`; фильтры — SQL/код как в исходнике.
3. **Pydantic-схемы** — `app/schemas/dashboards.py`: точные имена полей и типы (`list[dict]`/вложенные модели), `None` → `null`, даты в JSON — как в тикете 04 (ISO-строки). Для `DashboardPayload` — сборка из результатов сервисов в порядке ключей исходника (порядок ключей JSON не критичен для семантики, но контрактный тест сравнивает канонический JSON; сохранить состав).
4. **Маршрут дашборда** — `app/api/staff/dashboards.py` (`GET /api/staff/dashboards`): query-валидация, `require_permission("dashboards.view")`, `require_current_season_id()`, параллельные/последовательные вызовы (в синхронном SQLAlchemy допустимо последовательно; важно единое состояние `now` для всех отчётов в одном запросе — в исходнике `const now = new Date()` один на запрос), `source_options` запрос, `master_days` только при `master`.
5. **CSV дашбордов** — `app/services/dashboards_export.py`: словарь `DASHBOARD_REPORTS` с русскими названиями (метаданные для UI/URL), 14 builder'ов, `csv_escape` (точный regex `[";\n]`, без `\r` в проверке, как в исходнике), `dashboard_csv(season_id, report, filters, now)`; маршрут `GET /api/staff/dashboards/export`: `report` enum, 400/404, заголовки, `Cache-Control: no-store`.
6. **CSV/XLSX-утилиты** — `app/services/exports/common.py`: `csv_cell` (как `lib/games/sha-test.ts`), `csv_value` (как `lib/participation/export.ts`), `safe_export_cell` (как `lib/interviews/candidate-export.ts`: удаление управляющих <32 кроме `\n\t`, `'` перед `/^\s*[=+\-@]/`), `bot_when` (`dd.MM.yyyy, HH:mm`, Europe/Moscow), `telegram_page`, `excel_styles` (заливки/шрифты/высоты/ширины/закрепление/автофильтр через openpyxl).
7. **Итоговые XLSX** — `app/services/exports/final_lists.py`: `final_decision_export_file(season_id)` (2 листа `Берём`/`Резерв` + вызов `candidate_export_file(..., application_ids=ids, workbook=book)`); `app/services/exports/candidate_export.py` — все 11 подробных листов и точные заголовки/порядок колонок; маршрут `GET /api/staff/decisions/export` с `applications.decide`, аудитом `decision.export` и заголовками `xlsx`/`sha-final-lists.xlsx`/`private, no-store`.
8. **Выборки CSV и скан** — `app/services/exports/selection.py`: `selection_csv(season_id, kind)` (DOM-выборки `completed`/`participation`, `rankFinal`, вопросы, ответы, сдачи, участие), маршрут `GET /api/staff/decisions/selection.csv`; `app/api/staff/decisions_scan.py` — `GET /api/staff/decisions/participation-scan` (BYTEA из `participation.consentScan` как `bytes`/`memoryview` без декодирования, MIME, расширение, `nosniff`, аудит).
9. **Итоги теста** — `app/services/exports/quiz.py`: `test_rows` (порядок, приоритет источников ФИО/контактов, `read_answers`, `test_stats`), `quiz_results_csv`; маршруты `GET /api/admin/quiz/results` (`forms.manage`, `can_export`) и `GET /api/admin/quiz/results.csv` (`applications.view_all`, аудит `quiz.export`).
10. **Регистрация и совместимость** — подключить роутеры в `app/api/router.py`/`app/main.py` (зона тикета 04/05, изменения минимальные и согласованные); проверить, что `Content-Disposition`, `Content-Type`, `Cache-Control`, `X-Content-Type-Options` отдаются без искажений (в т.ч. streaming/Response для байтов).
11. **Тесты и эталонная сверка** — перенести все перечисленные тесты в `tests/services/test_dashboards.py`, `tests/services/test_dashboards_more.py`, `tests/services/test_exports_xlsx.py`, `tests/services/test_selection_csv.py`, `tests/services/test_quiz_exports.py`, `tests/api/test_dashboards_api.py`, `tests/api/test_exports_api.py`; добавить контрактный прогон старой и новой версии на одной копии БД (раздел 11) и зафиксировать расхождения в закрытом отчёте.
12. **Документация** — `docs/reference/dashboards-and-exports.md`: формулы, округления, часовой пояс, формат CSV/XLSX, права, аудит, список таблиц; ссылка из `INDEX.md` (делает интегратор) и из `docs/reference/api.md` (если ведётся).

## 8. Схема данных и Alembic

Изменения схемы не требуются: все отчёты читают существующие таблицы и колонки, физические имена и типы сохраняются по тикету 02. Alembic-ревизия в тикете 26 не создаётся; baseline и `_prisma_migrations` — зона тикетов 02/03/30. Для производительности на больших объёмах допускаются только индексы, добавленные отдельной ревизией с ручным ревью (например, по `notification_deliveries.createdAt`/`notifications.createdAt`, `applications(seasonId,status)`, `answers(questionId)`, `game_results(createdAt)`), но **не** в первом релизе без отдельного решения; запросы должны быть написаны так, чтобы работать на существующих индексах. BIT/BYTEA `participation.consentScan` читается как bytes без изменения.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- Все маршруты 26 — `GET`/только чтение (кроме вставки строки аудита в выгрузках с аудитом). Блокировки строк (`FOR UPDATE`/`FOR SHARE`, advisory) не используются; транзакция чтения не должна удерживаться дольше одного запроса; при использовании единой сессии на запрос — commit/rollback после выгрузки.
- Повторный `GET` идемпотентен по данным; повторная выгрузка создаёт новую запись аудита (как в исходнике — аудит каждой выгрузки), файл формируется заново. Никаких изменений состояния предметных таблиц нет.
- Согласованность данных внутри одного ответа `/api/staff/dashboards`: в исходнике все выборки идут в `Promise.all` без общей транзакции; в новом синхронном приложении допускается один read-only/обычный сеанс или отдельные сеансы, но `now` фиксируется один раз на запрос, а ошибки любого отчёта приводят к общему 500 без частичного JSON. Для контрактных тестов на статичной БД результат детерминирован.
- XLSX/CSV формируются в памяти; при больших объёмах допускается потоковая отдача (`StreamingResponse`/итератор), но заголовки и байты BOM/CRLF должны совпадать; ошибка формирования до отправки заголовков → 500, после — соединение закрывается (стандартное поведение).
- Аудит выгрузок должен быть в той же транзакции, что и подготовка файла, либо до отдачи тела; при ошибке формирования файла запись аудита не должна ложно подтверждать успешную выгрузку (в исходнике аудит пишется после подготовки `file`, до `setHeader` и `return`; сохранить порядок «сначала сформировать, затем аудит, затем ответ»).
- Гонки между выгрузкой и записью данных не блокируются (как в исходнике); допустимо чтение в рамках READ COMMITTED.

## 10. Интерфейс, PWA, Telegram

Не относится к серверной части тикета 26: страницы, SVG-графики, компоненты дашбордов и адаптивность реализуются в тикете 29, а PWA/Telegram — в 27/28/29/07. В 26 фиксируется только контракт данных, который использует тикет 29:

- `DashboardPayload` должен содержать все поля, которые читает `app/pages/staff/dashboards.vue` (см. раздел 3.2), включая `assessment.options[].reserve`, `interviews.options`, `today.upcoming[].started`, `deliveries.days[].day`, `masters[].id/name`, `masterDays[].day/slots/booked`, `activity.byStage[].label/total/players`.
- Даты в JSON — в формате тикета 04 (ISO-строки, совместимые с JS `new Date(...)`); строковые дни — `YYYY-MM-DD` по Москве; числа — JSON numbers (не строки).
- Ссылки CSV из UI формируются с `report`, `faculty`, `course`, `day`; сервер не должен требовать другие фильтры.
- `PWA/service worker` и Telegram в 26 не затрагиваются; выгрузки отдаются как обычные HTTP-ответы и не должны кешироваться service worker (в 27 API не кешируется).
- Экраны `/staff/decisions` и `/staff/admin/quiz` должны иметь ссылки на выгрузки с теми же URL/именами файлов (проверяется в 29).

## 11. Тесты

- Модульные:
  - `tests/services/test_dashboards.py`: перенос всех 16 тестов из `lib/dashboards.test.ts` и `lib/dashboards-more.test.ts` (воронка, 23:30 UTC → следующий московский день, мастера/гистограмма, ЦО/конверсия, собеседования/факультет, разрезы, «Сейчас», свободные места, не записавшиеся, согласованность, скорость, разрывы, итоги/факультеты, воронка со срезами, доставки/вовлечённость, этапы/корпуса/мастера).
  - `tests/services/test_reporting_utils.py`: `msk_day_range` (`2026-10-26` → 2025-10-25T21:00Z при летнем/зимнем времени — Москва фиксирована +03:00, проверить границы), `round1`/`median`/`pct_round`, `csv_escape` (кавычки, `;`, `\n`), `safe_export_cell` (управляющие символы, `=HYPERLINK`, ` +1`, `-1`, `@`, `https://…`), `csv_cell` (телефон `+7…` не экранируется, `+cmd` экранируется), `telegram_page` (t.me, @ник, невалидный ник), `bot_when` (МСК).
  - `tests/services/test_exports_xlsx.py`: перенос `final-export.test.ts` и `candidate-export.test.ts`; проверка имён/порядка листов, заголовков, строк, стилей/ширин/закрепления/автофильтра, экранирования формул, двух листов «Берём»/«Резерв», отсутствия `REJECTED`, отметки «Черновик», деталей только по выбранным `applicationIds`, всех 11 подробных листов.
  - `tests/services/test_selection_csv.py`: перенос проверок `selectionCsv` из `participation.test.ts` (участник, отказ, скан, `completed` независимо от итогового решения), плюс полный набор колонок/порядок, `csvValue` для массивов/boolean/формул, BOM/CRLF/`;`.
  - `tests/services/test_quiz_exports.py`: перенос `sha-test.test.ts`/`sha-test-store.test.ts` для `testStats`/`readAnswers`/`csvCell`/`testRows`; проверить приоритет ФИО/контактов, `source` BOT/SITE, колонки `вN`/`вN, с`, часовой пояс, `durationMs` и `ms` с точностью 0.1, аудит.
- Интеграционные на PostgreSQL 16:
  - `tests/integration/test_dashboards_db.py` на реальной БД с `TRUNCATE` только `*_test` (аналог `lib/test/db.ts`, см. тикет 03/04): те же фикстуры; проверить сырые SQL на границе суток (`23:30 UTC` → `2026-10-09`), `bigint→int`, пустые сезоны, отсутствие вопроса «узнал» (source → 0), `deliveries` без фильтра сезона, `engagement` за 7 дней, `milestones` с выходом событий за `from/to` (totals вне диапазона), `notBooked.daysLeft`, `todayBoard` (границы дня, отмены, переписка >6 ч), `channels` (уникальные push-пользователи, статусы доставок).
  - `tests/integration/test_exports_db.py`: выгрузки решений/выборок/скана/теста на фикстуре сезона; проверить заголовки HTTP, MIME, `Content-Disposition`, `Cache-Control`, `nosniff`, отсутствие 404/400 при неверных параметрах и сообщения; проверить, что байты скана совпадают с записанными в BYTEA (включая нулевые байты/длину > 64 КБ); проверить записи `audit_logs` с точными `action/entityType/entityId/meta`.
  - `tests/api/test_dashboards_api.py`: 200 для пользователя с `dashboards.view`, 403 без права/анонимно/заблокированному; валидация query (даты, `master` CUID, длины строк); проверить, что один запрос возвращает все 25 ключей `DashboardPayload` и `GET` не пишет аудит; `export`: все 14 `report`, 400/404, `day` в имени файла по МСК, `Cache-Control: no-store`.
- Контрактные со старой версией:
  - На одной восстановленной копии БД (или на синтетическом наборе, одинаково загруженном в старую и новую) снять JSON `/api/staff/dashboards` для набора фильтров (пусто, факультет, `none`, курс, источник, день ЦО, день собеса, корпус, мастер, период) и сравнить канонизированный JSON (порядок ключей/сортировка массивов — по правилам отчётов); допускается расхождение только в порядке ключей объекта.
  - Сравнить CSV всех 14 отчётов побайтно (включая BOM/CRLF) для тех же фильтров; сравнить XLSX по значениям ячеек, именам/порядку листов, заголовкам, стилям/ширинам/автофильтру (без побайтного сравнения zip); сравнить CSV `selection.csv` (`completed`/`participation`) побайтно; `results.csv` побайтно; JSON `quiz/results`.
  - Проверить точность: средние/медианы/проценты/гистограммы на дробных значениях (например, 2.666… → 2.7, 100/3 → 33), `gap` целое, `finalScores.mean` 1 знак, `finalScores.histogram` floor; округление `Math.round` vs Python (не использовать банковское `round()` без явного правила — реализовать `floor(x*10+0.5)/10` для положительных, как JS, и покрыть тестами).
  - Проверить, что время в CSV/XLSX (`botWhen`, дата в имени файла, дни `daily`/`deliveries`/`milestones`/`today`) — московское независимо от TZ сервера (тест с `TZ=UTC` и `TZ=America/New_York`).
- Гонки и повторные запросы:
  - Параллельные 20 запросов `/api/staff/dashboards` и выгрузок на неизменной БД дают одинаковый результат; повторная выгрузка с аудитом создаёт ровно новую запись аудита на каждый вызов; тест, что ошибка формирования отчёта не оставляет ложной записи аудита (если применимо по реализации).
  - Проверка отсутствия общего изменяемого состояния/кэша между запросами (два разных сезона/фильтра не смешиваются); test client с разными query одновременно.
- Браузерные / визуальные: не входят в 26 (UI и графики — тикет 29); в 26 достаточно проверить, что JSON совместим с полями, перечисленными в разделе 10, и что ссылки на CSV имеют корректные имена/параметры.
- Ручная проверка: открыть полученные CSV в русском Excel/LibreOffice (кириллица, `;`, числа с точкой, многострочные ячейки), открыть XLSX «Берём/Резерв» и подробные листы (закрепление, автофильтр, ширины, отсутствие формул), скачать скан согласия и открыть в PDF/просмотрщике изображений; сверить 3–5 контрольных цифр дашборда со старым сайтом на одной копии БД; проверить, что в логах/отчётах сверки нет содержимого анкет, телефонов, почт, хешей и токенов.

## 12. Измеримые критерии приёмки

- [ ] `GET /api/staff/dashboards` возвращает 200 и все 25 ключей `DashboardPayload`, включая `sourceOptions`, `masters`, `masterDays`; при `master=""` — `masterDays=[]`; при неизвестном факультете фильтр сбрасывается на «все», `faculty=none` фильтрует `NULL`.
- [ ] Воронка на фикстуре из `dashboards.test.ts` даёт `registered=3, started=2, submitted=1, homework=0, assessment=0, booked=0, accepted=1`; срезы по факультету/источнику дают ожидаемые числа.
- [ ] Тест «23:30 UTC — это следующий московский день» проходит; `daily` возвращает ровно `days` точек; `deliveries` возвращает ровно `days` точек; все дни в отчётах — `YYYY-MM-DD` по `Europe/Moscow` при любом TZ процесса.
- [ ] Все 14 CSV дашбордов проходят побайтное сравнение со старой версией на одной копии данных; Content-Type/Content-Disposition/`no-store` совпадают; неизвестный `report` → 400 «Неизвестный отчёт».
- [ ] XLSX `/api/staff/decisions/export` содержит листы в порядке `Берём`, `Резерв`, `Кандидаты`, `Ответы анкеты`, `Домашние задания`, `Оценки`, `Маркеры`, `ЦО`, `Комментарии ЦО`, `Собеседования`, `Комментарии собесов`, `Решения`, `Комментарии итогов`; `REJECTED` отсутствует; черновик помечен `Черновик`; формулы вида `=HYPERLINK` начинаются с `'`; значения ячеек совпадают с эталоном `final-export.test.ts`/`candidate-export.test.ts`.
- [ ] `GET /api/staff/decisions/selection.csv?kind=completed|participation` проходит побайтное сравнение; неверный `kind` → 400 «Выберите тип выгрузки.»; аудит `decision.export` содержит `kind` и `count`.
- [ ] `GET /api/staff/decisions/participation-scan` отдаёт байты, совпадающие с `participation.consentScan` (длина и SHA-256), MIME и имя файла `parent-consent.pdf|jpg|png|bin`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`; без скана → 404 «Заявление не найдено.»; без `applicationId` → 400 «Укажите анкету.»; аудит `participation.scan.download` пишется.
- [ ] `GET /api/admin/quiz/results` возвращает `stats` и `canExport` без ФИО/телефонов; `GET /api/admin/quiz/results.csv` требует `applications.view_all`, имеет колонки `в1…вN`/`в1, с…`, BOM/`;`/CRLF, `sha-test.csv`, аудит `quiz.export` с числом строк; `csvCell` не портит телефон `+79991234567` и экранирует `=HYPERLINK()` и `+cmd`.
- [ ] Права: без права/аноним/заблокированный получают 403 на дашбордах/выгрузках решений; `forms.manage` без `applications.view_all` не может скачать `results.csv`; владелец может всё; `canExport` соответствует `can(user,"applications.view_all")`.
- [ ] Тесты из раздела 11 проходят на PostgreSQL 16 с ICU `ru-RU`; `pytest` зелёный; `ruff`/типы зелёные; нет изменений в схеме БД (baseline не меняется, новых Alembic-ревизий нет).
- [ ] Контрактный отчёт сверки на одной копии данных не содержит персональных данных и фиксирует 0 расхождений по JSON/CSV/XLSX (кроме объяснённых различий ZIP-метаданных XLSX).
- [ ] Скан/файлы не перекодируются: SHA-256 байт до/после выдачи совпадает; отсутствие временных файлов на диске после выгрузок.

## 13. Артефакты и документация

- Код: `app/services/reporting/` (время/числа), `app/services/dashboards.py`, `app/services/dashboards_export.py`, `app/services/exports/` (`common.py`, `final_lists.py`, `candidate_export.py`, `selection.py`, `quiz.py`), `app/api/staff/dashboards.py`, `app/api/staff/decisions_exports.py` (или отдельные модули по структуре 04), `app/schemas/dashboards.py`.
- Тесты: `tests/services/test_dashboards*.py`, `tests/services/test_reporting_utils.py`, `tests/services/test_exports_xlsx.py`, `tests/services/test_selection_csv.py`, `tests/services/test_quiz_exports.py`, `tests/api/test_dashboards_api.py`, `tests/api/test_exports_api.py`, `tests/integration/test_dashboards_db.py`, `tests/integration/test_exports_db.py`; контрактный скрипт/фикстура в `tests/contract/`.
- Документация: `docs/reference/dashboards-and-exports.md` (формулы, округления, формат CSV/XLSX, права, аудит, таблицы, примеры заголовков); запись о тикете в `INDEX.md` (создаёт интегратор).
- Отчёт сверки (не в git): закрытый артефакт в `artifacts/`/`reports/` с только агрегатами (числа строк, хеши, статусы, дата, версии, ревизия Alembic), без ПДн.
- Обновлений README/INDEX/шаблона/чужих тикетов автор не делает.

## 14. Риски и открытые вопросы

- Риски:
  - Расхождение округления Python `round` (банковское) с JS `Math.round` (вверх при .5) — риск несовпадения средних/медиан/процентов; мера: единая функция `round_js` и тесты на .05/.5/отрицательные значения (в `gap` отрицательные целые, округление процентов `Math.round` для положительных).
  - `AT TIME ZONE` и naive `TIMESTAMP(3)`: ошибка двойного преобразования даст сдвиг дней; мера: тесты с `TZ=UTC`/`America/New_York`, сверка с эталоном, явно `AT TIME ZONE 'UTC'` перед `Europe/Moscow` для naive-колонок.
  - XLSX-библиотека может иначе писать формулы/даты/числа/ширины; мера: `safeExportCell` обязателен для всех строк, сравнение значений ячеек и стилей, а не zip-байт.
  - CSV дашбордов не экранирует формулы Excel: риск CSV-инъекции из пользовательских данных (имена/факультеты/ответы) в файлах, открываемых организаторами; мера: не менять контракт без решения владельца, но зафиксировать риск и предложить отдельный тикет/решение; в новых выгрузках уже применять `csvCell`/`safeExportCell`.
  - Большие выборки (дашборд делает много запросов, кандидатский XLSX загружает все ответы/оценки) могут быть тяжёлыми; мера: замер на снимке, индексы только отдельной ревизией после ревью, ограничение размера/стриминг XLSX при необходимости без изменения состава.
  - `deliveries` не фильтрует по `seasonId` — это осознанное поведение исходника; мера: зафиксировать контрактным тестом и не «исправлять» молча.
- Открытые вопросы:
  - WIP-компоненты `app/components/dash/Table.vue` и `DivergingBars.vue` не входят в коммит `654630f` (untracked в рабочем дереве), но `app/pages/staff/dashboards.vue` в HEAD уже ссылается на `DashTable`/`DashDivergingBars`. Нужно решение владельца: включать ли их поведение в базовое UI (тикет 29) или считать страницу дашбордов неполной в коммите-источнике; на серверный контракт 26 это не влияет.
  - Нужно ли смягчить CSV-инъекцию в CSV дашбордов (добавить апостроф как в `csvCell`) — это изменит байты файлов и контракт; по умолчанию тикет сохраняет старое поведение, вопрос требует решения владельца.
  - Порядок `deliveries.categories` в PostgreSQL без `ORDER BY` может отличаться между планами/версиями; нужно ли зафиксировать сортировку по категории или оставить как есть — требует решения владельца; по умолчанию сохраняем поведение и сравниваем на одном снимке.
  - Нужны ли дополнительные индексы под дашборды на боевом объёме — решить по результатам замера на репетиции (тикет 30), отдельной ревизией Alembic.

## 15. Чек-лист покрытия

- Маршруты API (метод + путь):
  - `GET /api/staff/dashboards`
  - `GET /api/staff/dashboards/export`
  - `GET /api/staff/decisions/export`
  - `GET /api/staff/decisions/selection.csv`
  - `GET /api/staff/decisions/participation-scan`
  - `GET /api/admin/quiz/results`
  - `GET /api/admin/quiz/results.csv`
- Публичные маршруты: нет (не относятся; `robots.txt`/`sitemap.xml`/`llms.txt`/`/media/site` — тикет 24).
- Страницы:
  - Контракт данных для `/staff/dashboards` (`app/pages/staff/dashboards.vue`) — визуальная реализация в 29;
  - Контракт данных/ссылок для `/staff/decisions` (`decisions.vue`) и `/staff/admin/quiz` (`admin/quiz.vue`) — визуальная реализация в 29.
- Таблицы / enum:
  - `users`, `roles`, `user_roles`, `seasons`, `stages`, `applications`, `answers`, `form_questions`, `criteria`, `markers`, `reviews`, `review_scores`, `review_markers`, `stage_decisions`, `final_decision_comments`, `assessment_sessions`, `assessment_invites`, `interview_slots`, `slot_interviewers`, `interview_bookings`, `interview_notes`, `message_threads`, `messages`, `notifications`, `notification_deliveries`, `push_subscriptions`, `game_results`, `quiz_questions`, `quiz_attempts`, `daily_solutions`, `site_images`, `uploads`, `submissions`, `participation`, `audit_logs`;
  - enum: `StageKind`, `ApplicationStatus`, `QuestionType`, `AssessmentAnswer`, `DecisionOutcome`, `NotificationChannel`, `NotificationCategory`, `DeliveryStatus`, `GameKind`, `MessageAuthor`.
- Команды и callback-кнопки бота: не относятся (тикеты 19/20; 26 только читает данные, созданные ботом/worker).
- Задания worker: не относятся; 26 читает результаты `notification_deliveries`, записываемые worker (тикет 21).
- Скрипты: не относятся; 26 не создаёт CLI-скриптов, кроме тестовых фикстур/контрактных прогонов; DML/сид — тикеты 03/30.
- Тесты-источники:
  - `lib/dashboards.test.ts` (6)
  - `lib/dashboards-more.test.ts` (10)
  - `lib/applications/final-export.test.ts` (1)
  - `lib/interviews/candidate-export.test.ts` (2)
  - `lib/participation/participation.test.ts` (проверки `selectionCsv` — 2 теста/участия)
  - `lib/games/sha-test-store.test.ts` (2)
  - `lib/games/sha-test.test.ts` (`grade`, `readAnswers`, `testStats`, `csvCell`)
  - `lib/interviews/export.test.ts` — общий эталон `safeExportCell`/XLSX-стиля (маршрут — тикет 18)

## 16. Оценка

Ориентир: 5–7 человеко-дней. Основные риски по срокам: скрупулёзное совпадение округлений/часового пояса и форматов CSV/XLSX (особенно 11 листов `candidateExportFile` и двух листов итогов), перенос сырых SQL и проверка на реальном PostgreSQL 16; зависимость от готовности `rankFinal` (12), `testRows/testStats` (25) и `participation` (15). Без них можно параллельно писать сервисы и тесты на фикстурах, но контрактная приёмка закрывается после интеграции зависимостей.
