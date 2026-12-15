# 11 — Оценки анкет, карточки мастеров, история и аудит

## 1. Цель и результат

После выполнения тикета организатор видит списки анкет/ДЗ/собеседований «Мои / Все» с фильтрами, поиском, факультетом, счётчиками, маркерами и поиском неявки на ЦО; открывает карточку анкеты с ответами, работой, критериями, маркерами, чужими оценками только для чтения и историей оценок по всем этапам; берёт оценку на себя, ставит/снимает баллы, пишет комментарии к баллам (этап ЦО), маркеры и общий комментарий с автосохранением и аудитом; передаёт и возвращает оценку на биржу с сохранением или удалением. Организатор с правами может принять сохранённую анкету из админки людей и пригласить кандидата на ЦО. Все маршруты, права, сообщения об ошибках, формы JSON и записи аудита совпадают с исходной версией.

## 2. Источник в старом проекте

- Маршруты API:
  - `GET /api/staff/applications` — `server/api/staff/applications.get.ts` (`zod` query, `listApplications`, `requireCurrentSeasonId`, `requireUser`);
  - `GET /api/staff/applications/[id]` — `server/api/staff/applications/[id].get.ts` (`loadStaffApplication`, `neighbours`, `loadGuide`, `can`);
  - `GET /api/staff/applications/[id]/history` — `server/api/staff/applications/[id]/history.get.ts` (`loadReviewHistory`);
  - `GET /api/staff/colleagues` — `server/api/staff/colleagues.get.ts`;
  - `POST /api/staff/reviews/take` — `server/api/staff/reviews/take.post.ts` (`takeReview`);
  - `POST /api/staff/reviews/score` — `server/api/staff/reviews/score.post.ts` (`saveScore`);
  - `POST /api/staff/reviews/text` — `server/api/staff/reviews/text.post.ts` (`saveText`, `TEXT_MAX`);
  - `POST /api/staff/reviews/transfer` — `server/api/staff/reviews/transfer.post.ts` (`transferReview`);
  - `POST /api/staff/reviews/release` — `server/api/staff/reviews/release.post.ts` (`releaseReview`);
  - `POST /api/admin/people/accept-application` — `server/api/admin/people/accept-application.post.ts` (`acceptApplicationByStaff`, два `requirePermission`);
  - смежные маршруты, которые принадлежат тикету 10 и здесь только используются: `POST /api/staff/applications/assign-all`, `POST /api/staff/applications/reassign`, `GET /api/staff/reviewers`, `GET /api/staff/nav` (навигация — тикет 23), `GET /api/files/[id]` (файлы — тикет 24).
- Публичные HTTP-маршруты: не относится; тикет не добавляет публичных маршрутов вне `/api` и `/staff`.
- Серверные утилиты:
  - `server/utils/action.ts` — `defineAction` (Zod-валидация, `ForbiddenError` → 403 `{ok:false,message}`, внутренняя ошибка → 500 с текстом «Не получилось. Попробуйте ещё раз или обновите страницу.»);
  - `server/utils/session.ts` — `requireUser` (401), `requirePermission` (сессия, `mustChangePassword`, `can()`), `requireSignedIn`, `requireProfile`, `ForbiddenError` из `lib/auth/actor.ts`;
  - `server/utils/season.ts` — `requireCurrentSeasonId` (404 «Сезон ещё не заведён.»);
  - `server/utils/audit.ts` — `audit(event, params)` (берёт `x-forwarded-for` / IP / `user-agent` и вызывает `writeAudit`);
  - `server/utils/request-meta.ts` — `requestMeta(event)` для аудита оценок.
- Модули `lib`:
  - `lib/applications/review.ts` — `reviewSummary`, `allowedScores`, `validScore`, типы `ReviewStatus`, `ReviewSummary`;
  - `lib/applications/review-store.ts` — `TEXT_MAX = 2000`, `SCORE_COMMENT_MAX = 1000`, `TEXT_AUDIT_EVERY_MS = 5 * 60 * 1000`, `saveScore`, `saveText`, `takeReview`, `transferReview`, `releaseReview`, `ownReview`, `activeOwnReview`;
  - `lib/applications/staff.ts` — `EVALUATED_STAGES = ["APPLICATION","HOMEWORK","INTERVIEW"]`, `fullName`, `initials`, `criteriaFor`, `listApplications`, `loadStaffApplication`, `neighbours`, `StaffApplicationResponse`, `ListResult`, `ListRow`, `StaffApplication`, `StaffReview`, `StaffSubmission`, `StaffCriterion`;
  - `lib/applications/history.ts` — `loadReviewHistory`, `ReviewHistory`;
  - `lib/applications/accept-by-staff.ts` — `acceptApplicationByStaff`;
  - `lib/applications/assign.ts` (используется `assignApplication`, `assignFollowUp`; принадлежит тикету 10);
  - `lib/applications/candidate.ts` — `applicationQuestions`, `applicationSections` (тикет 10);
  - `lib/applications/form.ts` — `normalizeUrl`, `AnswerValue` (тикет 10);
  - `lib/applications/homework.ts` — `homeworkText` (тикет 10);
  - `lib/profile/onboarding.ts` — `suggestAnswers` (тикет 08);
  - `lib/profile/faculty.ts` — `parseFacultyFilter`, `facultyMatches`, `NO_FACULTY`, `FACULTY_OPTIONS`, `FacultyFilter` (тикет 08);
  - `lib/assessment/rules.ts` — `assessmentBookingIssue`, `missedAssessment`, `slotStartsAt`, `invitesFaculty`, `readPlace`, `placeOf`, `placeProblem`, `placeChanged`, `canChangeAnswer` (тикет 13);
  - `lib/assessment/sessions.ts` — `inviteSession` (тикет 13);
  - `lib/interviews/rules.ts` — `interviewPlace` (владелец 16; в 11 не импортируется);
  - `lib/interviews/guide.ts` — `loadGuide`, `GuideView` (владелец 19; подключается в карточку 19/29);
  - `lib/stages.ts` — `stageState` (тикет 09);
  - `lib/auth/actor.ts` — `displayName`, `loadUser`, `ForbiddenError`, `CurrentUser`;
  - `lib/permissions.ts` — `can`;
  - `lib/audit.ts` — `writeAudit`; `lib/audit-labels.ts` — подписи `review.score`, `review.text`, `application.accept_by_staff`, `review.take`, `review.transfer`, `review.release`, `application.reassign`, `application.assign_all`.
- Таблицы и enum:
  - таблицы: `applications`, `users`, `user_roles`, `roles`, `seasons`, `stages`, `form_questions`, `form_sections`, `criteria`, `markers`, `reviews`, `review_scores`, `review_markers`, `answers`, `submissions`, `uploads`, `assessment_sessions`, `assessment_invites`, `assessment_groups`, `assessment_members`, `assessment_experts`, `notifications`, `notification_deliveries`, `notification_preferences`, `push_subscriptions`, `audit_logs`, `final_decision_comments` (чтение в истории нет; используется в других тикетах), `bookings`/`interview_slots` через связь (только чтение в карточке собеседования);
  - enum: `StageKind` (`APPLICATION`, `HOMEWORK`, `ASSESSMENT`, `INTERVIEW`, `RESULTS`), `ApplicationStatus` (`DRAFT`, `SUBMITTED`), `StageMode`, `AssessmentAnswer` (`GOING`, `RESERVE`, `CANT`), `NotificationCategory`, `NotificationChannel`, `DeliveryStatus`.
- Страницы и компоненты:
  - `app/pages/staff/index.vue` («Мои анкеты», счётчики, список);
  - `app/pages/staff/all.vue` («Все анкеты», кнопка «Распределить нераспределённые» — вызов тикета 10);
  - `app/pages/staff/homework.vue` («Оценка ДЗ», вкладки «Мои работы / Все работы»);
  - `app/pages/staff/applications/[id].vue` (карточка: ответы, ДЗ/собеседование, история, панель оценки, биржа, переназначение, переходы «Предыдущая/Следующая», `return=decisions`);
  - `app/components/staff/ApplicationList.vue`, `ReviewPanel.vue`, `ReviewHistory.vue`, `StatusPill.vue`, `FacultyFilter.vue`, `Avatar.vue`, `Guide.vue` (тикет 19), `InterviewBookingControl.vue` (тикет 16/17);
  - `app/components/app/StageTimeline.vue` (общий);
  - `app/composables/useAction.ts`, `useAutosave.ts`, `useSession.ts`, `useFacultyFilter.ts`; `app/utils/moscow.ts`;
  - `app/pages/staff/admin/people.vue` — блок «Принять сохранённую анкету и пригласить на ЦО» (вызывает `GET /api/staff/assessment` и `POST /api/admin/people/accept-application`, `POST /api/staff/assessment/invite` при повторе; сама страница людей — тикет 23).
- Бот / worker / скрипты: бот и worker в этом тикете не меняются; уведомления о назначении/приглашении отправляются через контракт `notify` (тикет 21) из тикетов 10 и 13. `scripts/apply-portrait.ts` и `lib/applications/portrait.ts` — тикет 03 (сид/перенос портрета), не здесь.
- Существующие тесты:
  - `lib/applications/review.test.ts` — `reviewSummary`, `validScore`, `allowedScores`;
  - `lib/applications/staff.test.ts` — `listApplications` (мои/все, черновики, фильтры, счётчики, факультет, поиск, маркеры), сохранение оценки (чужая, шкала, снятие, аудит-троттлинг, `updatedBy/touched`), неявка ЦО;
  - `lib/applications/review-booking.test.ts` — биржа: взять/повтор, передача, возврат с сохранением/удалением, заморозка;
  - `lib/applications/history.test.ts` — доступ к истории, проценты, комментарии к баллам, маркеры;
  - `lib/applications/accept-by-staff.test.ts` — адресное принятие, ДЗ, приглашение, повтор, гонка, аудит, блокировки;
  - `server/api/admin/people/accept-application.test.ts` — оба права и передача контекста;
  - `lib/assessment/candidate.test.ts` и `lib/assessment/slots.test.ts` используются косвенно (приглашение после принятия, `chooseSlot`);
  - тесты назначения (`lib/applications/assign.test.ts`, `server/api/staff/applications/reassign.test.ts`) — тикет 10.

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

**GET `/api/staff/applications`**

- Query (Zod): `scope` ∈ `"mine" | "all"` (по умолчанию `"mine"`), `filter` ∈ `"all" | "todo" | "done" | "missed"` (по умолчанию `"all"`), `q` — строка до 100 символов (по умолчанию `""`), `stage` ∈ `"APPLICATION" | "HOMEWORK" | "INTERVIEW"` (по умолчанию `"APPLICATION"`), `faculty` — строка до 20 символов (по умолчанию `""`, разбирается `parseFacultyFilter`).
- `scope=mine` требует `applications.review`; `scope=all` требует `applications.view_all`. Иначе HTTP 403, `statusMessage` «Этот список вам недоступен.» (ошибка `createError`).
- Нет текущего сезона — HTTP 404 «Сезон ещё не заведён.».
- Невалидный query: старый обработчик не перехватывает `ZodError`; зафиксировать фактический ответ старого приложения контрактным тестом (см. открытые вопросы) и повторить в Python.

**GET `/api/staff/applications/{id}`**

- Query: `from` ∈ `"mine" | "all"` (по умолчанию `"mine"`), `stage` ∈ `"APPLICATION" | "HOMEWORK" | "INTERVIEW"` (по умолчанию `"APPLICATION"`).
- `id` — путь; не найден или статус не `SUBMITTED` → 404 «Анкета не найдена.».
- Для `stage=HOMEWORK` при отсутствии сдач (`submissions` после фильтра по этапу) → 404 «Домашнее задание ещё не сдано.».
- Доступ: `assignedToMe = card.reviews.some(r => r.isMine && !r.released)`; `mayReview = assignedToMe && can(user, "applications.review")`; если `!mayReview && !can(user, "applications.view_all")` → 403 «Эта анкета вам недоступна.».
- Ответ: `{card, stage, canEdit, canAssign, scope, guide, prev, next}`.

**GET `/api/staff/applications/{id}/history`**

- Только `requireUser` (401 без входа); текущий сезон (`requireCurrentSeasonId`); `actor.status !== "ACTIVE"` (в исходнике возвращает `false` → 403, но заблокированный пользователь не проходит `currentUser`).
- Нет отправленной анкеты в текущем сезоне → 404 «Анкета не найдена.»; нет прав → 403 «Предыдущие оценки этой анкеты вам недоступны.».

**POST `/api/staff/reviews/take`**

- `defineAction`-схема: `{ applicationId: string.min(1), stage: "APPLICATION" | "HOMEWORK" | "INTERVIEW" (default "APPLICATION") }`.
- Право `applications.review`.

**POST `/api/staff/reviews/score`**

- Схема: `{ reviewId: string.min(1), criterionId: string.min(1), score: int | null }` (`z.number().int().nullable()`, обязательное поле `score`).
- Право `applications.review`.

**POST `/api/staff/reviews/text`**

- Схема: `{ reviewId: string.min(1), field: string.min(1), value: string.max(2000, "Не длиннее 2000 знаков — сократите текст.") }`.
- `field`: `"comment"`, `"score:<criterionId>"` или `id` маркера.
- Право `applications.review`.

**POST `/api/staff/reviews/transfer`**

- Схема: `{ reviewId: string.min(1), toUserId: string.min(1) }`.
- Право `applications.review`.

**POST `/api/staff/reviews/release`**

- Схема: `{ reviewId: string.min(1), keep: boolean }` (обязательный boolean).
- Право `applications.review`.

**GET `/api/staff/colleagues`**

- Query не принимает; право `applications.review`; текущий сезон обязателен (404 «Сезон ещё не заведён.»).

**POST `/api/admin/people/accept-application`**

- Схема: `{ userId: string.min(1), sessionId: string.min(1) }`.
- Проверки по порядку: `requirePermission(event, "users.manage")`, затем `requirePermission(event, "applications.assign")`; для обоих действует проверка `mustChangePassword`. Ошибка любого — 403 `{ok:false,message}` через `defineAction`.

**Общие правила валидации `defineAction`**

- Тело читается как JSON; ошибка чтения → `{}`. Ошибка Zod → HTTP 200 `{ok:false, message: первое сообщение issue ?? "Проверьте поля"}`. Ничего не пишется в БД и аудит.

### 3.2 Выход и ошибки

**Списки `listApplications`**

- Возвращает `{rows: ListRow[], counts: {all,todo,done,missed}, unassigned, faculties: Record<string, number>}`.
- Выборка анкет:
  - `APPLICATION`: `status = SUBMITTED` (любые отправленные в сезоне);
  - `HOMEWORK`: `status = SUBMITTED` и есть `Submission` с `stageKind = HOMEWORK` и `replacedAt IS NULL`;
  - `INTERVIEW`: `status = SUBMITTED` и есть `Review` с `stageKind = INTERVIEW`;
  - `scope=mine`: дополнительно `Review` этого этапа, `reviewerId = viewerId`, `releasedAt IS NULL`;
  - сортировка `submittedAt ASC`.
- Для каждой строки:
  - `id`, `name = fullName(application)`, `initials`, `telegramUsername = user.telegramUsername`, `faculty = user.faculty`, `studentId` (внутреннее поле для поиска, в `rows` не отдаётся);
  - `submittedAt`: для `HOMEWORK` — `submission[0].submittedAt` (последняя несданная замена `replacedAt IS NULL`, сортировка `submittedAt DESC LIMIT 1`), иначе `application.submittedAt`;
  - `reviewers`: все `Review` этапа в порядке `assignedAt ASC` → `{id: reviewerId, name: displayName(reviewer), isMe: reviewerId === viewerId, released: releasedAt !== null}`;
  - `mine`: есть активная бронь `reviewerId = viewerId && releasedAt IS NULL`;
  - главная оценка для строки: в `scope=mine` — оценка зрителя, в `scope=all` — первая по `assignedAt` (общий код: сначала оценка зрителя, иначе первая);
  - `summary = reviewSummary(criteria, main.scores)`;
  - `missedAssessment`: `assessmentBookingIssue(invite, lastSessionAt) !== null` ИЛИ (если invite есть) `missedAssessment({attended,answer,reserveQueued,sessionStartsAt:slotStartsAt(invite.session)}, reserveStartsAt)`. `sessions` сезона сортируются `startsAt,id`; `reserveStartsAt = reserve ? slotStartsAt(reserve) : null`; `lastSessionAt` — максимум `slotStartsAt` по всем сборам сезона или `null`;
  - `markers`: маркеры главной оценки, у которых `note != ""`, сортировка по `marker.order ASC`, отдаются только `title`.
- `faculties`: количество строк по всем анкетам выборки (до фильтра по факультету): ключ `row.faculty || "none"`.
- `counts`: считаются по строкам, отфильтрованным по `faculty` (`facultyMatches`): `all` — все, `todo` — `summary.status !== "done"`, `done` — `summary.status === "done"`, `missed` — `missedAssessment`.
- `rows` дополнительно фильтруются: `filter` (`todo`: `status !== "done"`, `done`: `status === "done"`, `missed`: `missedAssessment`) и поиском `matches(row, row.studentId, q)`: `q` обрезается, приводится к нижнему регистру, снимается ведущий `@`; пусто — совпадает всё; иначе вхождение в `name`, `studentId`, `telegramUsername`.
- `unassigned`: количество всех строк выборки (до фильтра факультета/поиска), у которых `reviewers.length === 0`.
- Даты сериализуются как ISO-строки JS (`toISOString`, milliseconds) по правилу тикета 04.

**Карточка `loadStaffApplication` → `StaffApplicationResponse`**

- `card` (только `SUBMITTED`):
  - `stage`, `missedAssessment` (расчёт тот же по `assessmentInvite` и `assessmentSession` сезона; `reserve` — первый сбор с `reserve=true`),
  - `interview` (только `stage === "INTERVIEW"` и есть активная бронь `bookings.cancelledAt IS NULL`, берётся первая): `{startsAt, endsAt, location: interviewPlace(slot), interviewers: [displayName(user)...]}`; иначе `null`;
  - `task`: `Stage.description` этапа `APPLICATION` для `stage=APPLICATION`, иначе `HOMEWORK`; `null`, если запись этапа не найдена;
  - `homeworkTasks`: вопросы `stageKind=APPLICATION` (сортировка `order ASC`), чей `section` входит в `FormSection` с `stageKind=APPLICATION, homework=true`, и `help` не пустой → `{label, help}`; для `APPLICATION` набор секций пустой → `[]`;
  - `submissions`: `Submission` с `stageKind` = `"APPLICATION"` если `stage=APPLICATION`, иначе `"HOMEWORK"`, сортировка `submittedAt DESC`, все версии: `{id, submittedAt, text, via, file: {id,filename,size} | null, current: replacedAt === null}`;
  - `id`, `name`, `initials`, `telegramUsername`, `hasTelegram: telegramId !== null`, `submittedAt`;
  - `profile`: `{lastName, firstName, middleName, studentId}` (значения колонок `applications`, не из `users`);
  - `questions`: все вопросы анкеты (`stageKind=APPLICATION, order ASC`) → `{id, section, label, answer: answerValue | null}` (`help` не отдаётся), ответы берутся из `answers` по `questionId`, отсутствующие — `null`;
  - `criteria`: `criteriaFor(seasonId, stage)` сортировка `order ASC`, поля `{id,title,badge,description,indicators,examples,maxScore,levels: {score,text}[]}`;
  - `markers`: `Marker` этапа `order ASC` → `{id,title,example}`;
  - `reviews`: `Review` этапа `order assignedAt ASC` → `{id, reviewer:{id,name}, isMine, released, scores: Record<criterionId, number>, scoreComments: Record<criterionId, string> (только непустые comment), markers: Record<markerId, note>, comment: comment ?? "", summary: reviewSummary(criteria, scores), updatedAt, updatedBy: displayName(editor) | null, touched: updatedById !== null}`; `updatedBy` ищется среди пользователей `updatedById` всех оценок карточки; `displayName` из `lib/auth/actor.ts`.
- Дополнительные поля ответа: `stage`, `canEdit = mayReview`, `canAssign = can(user, "applications.assign")`, `scope = from === "mine" && assignedToMe ? "mine" : can(view_all) ? "all" : "mine"`, поле `guide` подключается тикетом 19 поверх этого контракта, `prev`/`next` из `neighbours(seasonId, viewerId, id, scope, stage)`: список `listApplications({scope, filter:"all", query:"", stage})`, соседи по индексу (для отсутствующего `id` — `null/null`).
- Ошибки GET — 401/404/403 с русскими `statusMessage`; тело ошибки соответствует правилам тикета 04 (сохранить контракт Nuxt/h3: `statusCode`, `statusMessage`, `message`).

**Действия оценок**

- Общий формат успеха: `{ok:true, ...}`; ошибки бизнес-валидации — HTTP 200 `{ok:false, message}`; отказ права/вход/временный пароль — HTTP 403 `{ok:false,message}`; внутренняя ошибка — HTTP 500 `{ok:false,message:"Не получилось. Попробуйте ещё раз или обновите страницу."}`.
- `take` → успех `{ok:true, reviewId}`. Ошибки `takeReview`: анкета не найдена/не `SUBMITTED` — «Брать на проверку можно только отправленную анкету.»; создание Review: `applicationId, stageKind, reviewerId: actorId, assignedById: actorId`; если активная своя бронь уже есть (created ранее, `releasedAt IS NULL`) — вернуть её `reviewId` без нового аудита; при гонке (ошибка уникальности `applicationId_stageKind_reviewerId`) — перечитать активную свою строку; если нет/освобождена — «Не получилось взять — обновите страницу.».
- `score` → успех `{ok:true, updatedAt: ISO}`. `saveScore`:
  - `ownReview`: нет `Review` — «Оценка не найдена — обновите страницу.»; `releasedAt != null` — «Оценка возвращена на биржу — только чтение.»; `reviewerId != actorId` — «Эта анкета назначена другому мастеру — её можно только смотреть.»;
  - критерий ищется по `id + seasonId оценки + stageKind оценки`; нет — «Критерий не найден — обновите страницу.»;
  - допустимые баллы: `allowedScores({maxScore, levels})`: берутся `levels` с непустым `text.trim()`, уникальные целые `score` в диапазоне `0..maxScore`, сортировка по возрастанию; если таких нет — все целые `0..maxScore`; недопустимый — `«По «${title}» можно поставить только ${allowedScores.join(", ")}.»` (обратить внимание на двойные кавычки-ёлочки в исходной строке: `По «...» можно поставить только ...`);
  - если сохраняемое значение совпадает с текущим (`before?.score ?? null === score`) — вернуть `updatedAt` оценки без изменения `updatedById/updatedAt` и без аудита;
  - иначе транзакция: `score === null` → `DELETE review_scores WHERE reviewId, criterionId`; иначе UPSERT `(reviewId, criterionId)` с `score`; обновить `reviews.updatedById = actorId` (и `updatedAt`); вернуть `updatedAt`;
  - аудит `review.score` (`actorId`, `entityType: "review"`, `entityId: reviewId`, `meta: {criterion: title, from: before?.score ?? null, to: score}`, `ip/userAgent` из `requestMeta`).
- `text` → успех `{ok:true, updatedAt: ISO}`. `saveText`:
  - `ownReview` те же три ошибки;
  - длина `value` > 2000 → «Не длиннее 2000 знаков — сократите текст.»; для `field` с префиксом `score:` длина > 1000 → «Комментарий к баллу — до 1000 знаков.»;
  - `comment`: обновить `reviews.comment = value`, `updatedById = actorId`;
  - `score:<criterionId>`: критерий по `id + seasonId + stageKind`; нет → `null` → «Маркер или критерий не найден — обновите страницу.»; если записи `review_scores` нет → результат `"noscore"` → «Сначала поставьте балл — комментарий пишется к нему.»; иначе обновить `review_scores.comment = (value.trim() === "" ? null : value)`; обновить `reviews.updatedById`; `label = "Комментарий к баллу: <title>"`;
  - иначе `field` — id маркера: маркер по `id + seasonId + stageKind`; нет → `null` → «Маркер или критерий не найден — обновите страницу.»; `label = marker.title`; если `value.trim() === ""` — удалить `review_markers` по `reviewId, markerId`, иначе upsert с `note: value`; обновить `reviews.updatedById`;
  - аудит `review.text`: перед записью проверить наличие записи `audit_logs` с `actorId`, `action = "review.text"`, `entityId = reviewId`, `createdAt > now - 5 мин`, `meta.field = field` (JSON-путь); если нет — записать `review.text` (`entityType: "review"`, `entityId: reviewId`, `meta: {field, label}`, `ip/userAgent`). Запись не чаще раза в 5 минут на поле на актора и оценку.
- `transfer` → успех `{ok:true, reviewId}`. `transferReview`:
  - `ownReview` проверки;
  - `toUserId === actorId` → «Оценка уже ваша — передавать некому.»;
  - `loadUser(toUserId)`: должен существовать, быть `isActive` и (`isOwner` или `can(target, "applications.review")`), иначе «Передать можно только активному мастеру отбора.»;
  - если у целевого уже есть `Review` на эту анкету/этап с `releasedAt IS NULL` → «У этого мастера уже есть оценка этой анкеты.» (если есть освобождённая строка — в исходнике она не блокирует, но обновление `reviewerId` упрётся в уникальность; см. риски);
  - обновить `reviews`: `reviewerId = toUserId`, `assignedById = actorId`, `updatedById = actorId`; баллы/маркеры/комментарий остаются;
  - аудит `review.transfer` (`entityType: "review"`, `entityId: reviewId`, `meta: {toUserId, toName: target.name}`, `ip/userAgent`).
- `release` → успех `{ok:true}` (без `updatedAt`). `releaseReview`: `ownReview`; `keep=true` → `reviews.releasedAt = now`, `updatedById = actorId` (строка заморожена: `ownReview` вернёт «Оценка возвращена на биржу — только чтение.»); `keep=false` → удалить `Review` (каскад `review_scores`, `review_markers`); аудит `review.release` (`entityType: "review"`, `entityId: reviewId`, `meta: {kept: keep}`, `ip/userAgent`).
- `colleagues` GET: выборка активных пользователей с `OR [isOwner=true, roles.permissions has applications.review]`; для каждого `load` — количество `Review` со `stageKind=APPLICATION` и анкетой текущего сезона; ответ `{colleagues: [{id, name: displayName, load}]}`, сортировка `name.localeCompare(..., "ru")`.

**История `loadReviewHistory`**

- Возвращает `{stages: [{label, reviews: [...]}]}` по порядку этапов: `APPLICATION` → «Анкета», `HOMEWORK` → «Домашнее задание», `ASSESSMENT` → «Центр оценки», `INTERVIEW` → «Собеседование».
- Для этапа критерии сезона `stageKind` сортировка `order ASC`; оценки этапа (все, включая `releasedAt != null`) сортировка `assignedAt ASC`.
- Оценка: `reviewer = displayName(reviewer)`, `reviewSummary`, `percent = status === "done" && max > 0 ? Math.round((total ?? 0) / max * 100) : null`, `comment: comment ?? ""`, `criteria: [{title, max: maxScore, score: score ?? null, comment: score.comment ?? null}]` по критериям этапа, `markers: [{title, note}]` где `note != ""`.
- Доступ: `false` если `actor.status !== "ACTIVE"`; `null` если нет `Application` с `id, seasonId, status=SUBMITTED` (404); `false` если `!(can(view_all) || (can(review) && есть активная своя оценка этой анкеты без releasedAt))` (403). Владелец проходит через `can`.

**Адресное принятие `acceptApplicationByStaff`**

- Предусловия (до транзакции):
  - ищется `Application` текущего сезона (`seasonId`, `user { status: ACTIVE, isOwner: false, roles: none }`, `status = DRAFT`, сезон `isCurrent=true`), `include` ответы, несданные (`replacedAt IS NULL`) сдачи `HOMEWORK`, профиль пользователя (`firstName,lastName,middleName,studentId,course,faculty,phone`), `assessmentInvite.id`; нет — `{ok:false,message:"Активный кандидат с черновиком текущего сезона не найден или анкета уже принята."}`;
  - если `assessmentInvite` уже есть — `{ok:false,message:"У кандидата уже есть приглашение на ЦО. Обновите страницу."}`;
  - сбор сезона `reserve = false` по `sessionId`; нет или `!invitesFaculty(session, user.faculty)` → `{ok:false,message:"Выберите сбор факультета кандидата."}`;
  - снимок `snapshot = readPlace(session.invited)`, место `place = placeOf(session)`; требуется `session.invitedAt && snapshot && !placeProblem(snapshot) && !placeChanged(snapshot, place)` иначе `{ok:false,message:"Выберите опубликованный сбор с актуальными местом и временем."}`;
  - `!canChangeAnswer(new Date(), slotStartsAt(session))` → `{ok:false,message:"До начала выбранного времени осталось меньше двух часов."}`.
- Подготовка: `applicationQuestions(seasonId)`, `applicationSections(seasonId, questions)`, множество секций с `homework=true`; `saved` — ответы анкеты; `suggested = suggestAnswers(questions, application.user)`; `filled` — предложенные ответы, которых нет в `saved`; `homeworkAnswers` — для вопросов секций ДЗ с `type === "URL"` берётся `normalizeUrl(saved[questionId])`, если не null; `homework = homeworkText(questions, homeworkSections, homeworkAnswers)`; `homeworkPresent = Boolean(homework || application.submissions.length)`.
- Транзакция:
  - `SELECT id FROM stages WHERE "seasonId" = $1 AND kind = 'APPLICATION' FOR SHARE`;
  - этап `Stage` (`mode, opensAt, closesAt`); `stageState(stage) !== "closed"` → результат `"stage"` → ошибка «Принятие организатором доступно только после закрытия приёма анкет.»;
  - условное обновление `Application`: `WHERE id, seasonId, status = 'DRAFT'` → `status = SUBMITTED`, `submittedAt = now`, `firstName/lastName/middleName/studentId = COALESCE(application.*, user.*)`; `count === 0` → результат `"changed"` → ошибка «Анкета уже принята — обновите страницу.»;
  - если `filled.length` — `INSERT answers (applicationId, questionId, value)` с `skipDuplicates` (по уникальности `applicationId+questionId`);
  - если `homework && application.submissions.length === 0` — создать `Submission` `{applicationId, stageKind: "HOMEWORK", text: homework, via: "SITE"}` (существующую сдачу не заменять);
  - запись аудита в этой же транзакции: `application.accept_by_staff`, `entityType: "application"`, `entityId: application.id`, `meta: {name: [lastName ?? user.lastName, firstName ?? user.firstName].filter(Boolean).join(" "), homeworkPresent, sessionId, session: session.title}`, `ip/userAgent`. Ошибка записи аудита откатывает всю транзакцию (тест это проверяет).
- После транзакции:
  - попытаться назначить мастера: `assignApplication(application.id, "APPLICATION", actorId)`; если `homeworkPresent` — `assignFollowUp(application.id, "HOMEWORK")`; ошибки ловятся, пишутся в лог `console.error("Не удалось назначить мастера принятой анкете", error)`, `reviewAssigned = Boolean(...)`, исключение наружу не выходит;
  - попытаться пригласить: `inviteSession(seasonId, session.id, [application.id], application.user.faculty ?? undefined)`; `invited = result.ok && result.invited === 1`; при успехе отдельно записать аудит `assessment.session.invite` (`entityType: "assessment_session"`, `entityId: session.id`, `meta: {invited: 1, faculty, manual: true, applicationId}`); ошибка отдельного аудита не отменяет приглашение, ставит `auditRecorded = false`, лог `console.error("Не удалось отдельно записать аудит приглашения на ЦО", error)`; ошибка `inviteSession` ловится, лог `console.error("Не удалось пригласить принятую анкету на ЦО", error)`;
  - ответ `{ok:true, applicationId, homeworkPresent, invited, reviewAssigned, auditRecorded, message}`; `message` = `Анкета принята. ${homeworkPresent ? "Сдача ДЗ сохранена." : "Ссылка на ДЗ отсутствует — сдача ДЗ не создана."} ${invited ? "Приглашение на ЦО создано." : "Приглашение на ЦО не создано — пригласите кандидата отдельно."}${reviewAssigned ? "" : " Мастер анкеты не назначен — распределите её вручную."}${auditRecorded ? "" : " Отдельная запись приглашения в журнале не создана; проверьте журнал."}`.

### 3.3 Права и условия доступа

- `GET /api/staff/applications`: `requireUser` (401 без входа; временный пароль не блокирует GET по исходнику); `scope=mine` → `applications.review`; `scope=all` → `applications.view_all`; владелец проходит через `can()`.
- `GET /api/staff/applications/{id}`: `requireUser`; видит назначенный мастер с `applications.review` при активной своей брони или любой с `applications.view_all`; `canEdit` только если активная своя неосвобождённая оценка и есть `applications.review`; `canAssign` — `applications.assign`.
- `GET /api/staff/applications/{id}/history`: `requireUser`; `can(view_all)` или (`can(review)` и есть активная своя оценка этой анкеты); иначе 403.
- `reviews/*`: `requirePermission("applications.review")`: нет входа → 403 «Нужно войти.» (`defineAction` превращает в 403 `{ok:false}`); `mustChangePassword` → 403 «Сначала задайте свой пароль вместо временного.»; нет права → 403 «Недостаточно прав для этого действия.» (базовый текст `ForbiddenError`).
- Изменять оценку может только её `reviewerId` (и только при `releasedAt IS NULL`); чужая и возвращённая — только чтение (сообщения выше).
- `colleagues`: `requirePermission("applications.review")`; `GET` без входа/прав — 403 через ForbiddenError.
- `accept-application`: оба права `users.manage` + `applications.assign` (плюс `mustChangePassword`); заблокированный не проходит загрузку пользователя; `isOwner` проходит `can`.
- Демо-режим на эти маршруты не влияет (кроме общей демо-сессии из тикета 05/06).

### 3.4 Побочные эффекты и аудит

- Запись/изменение:
  - `takeReview`: `INSERT reviews` (или возврат существующей); аудит `review.take` `entityType: "review"`, `entityId: review.id`, `meta: {applicationId, stageKind}`.
  - `saveScore`: `INSERT/UPDATE/DELETE review_scores`; `UPDATE reviews.updatedById, updatedAt`; аудит `review.score` `entityType: "review"`, `entityId: reviewId`, `meta: {criterion, from, to}`; при неизменном значении — ничего.
  - `saveText`: `UPDATE reviews`/`review_scores`/`INSERT/DELETE review_markers`; `updatedById`; аудит `review.text` с троттлингом 5 минут, `meta: {field, label}`.
  - `transferReview`: `UPDATE reviews.reviewerId, assignedById, updatedById`; аудит `review.transfer` `meta: {toUserId, toName}`.
  - `releaseReview`: `UPDATE reviews.releasedAt, updatedById` (keep=true) или `DELETE reviews` с каскадом (keep=false); аудит `review.release` `meta: {kept}`.
  - `acceptApplicationByStaff`: `UPDATE applications.status/submittedAt/ФИО/студбилет`; при необходимости `INSERT answers`, `INSERT submissions`; аудит `application.accept_by_staff` в той же транзакции; далее `Review` APPLICATION (и HOMEWORK), `AssessmentInvite` + `Notification`/`NotificationDelivery` через `inviteSession` (тикет 13/21), отдельный аудит `assessment.session.invite`. Уведомлений о принятии напрямую нет.
- Аудит пишется с `ip` (`x-forwarded-for` первый адрес или remote IP, иначе `null`) и `userAgent`; `meta` нормализуется через JSON-сериализацию (удаляются `undefined`, даты превращаются в строки). Для оценок используется `requestMeta(event)`; для accept — `requestMeta(event)`; у `assign-all`/`reassign` (тикет 10) — `audit(event, ...)`.
- Аудит-события `accept-application` при ошибке `inviteSession`/назначения мастера не откатывают уже принятую анкету: клиент получает `ok:true` с флагами и текстом, страница людей (тикет 23) показывает предупреждение и предлагает повторить приглашение.

## 4. Входит в объём

1. Перенос чистых правил оценки: `reviewSummary`, `allowedScores`, `validScore` и типов статусов/итогов.
2. Репозиторий/сервис списков и карточки анкет для всех оцениваемых этапов (`APPLICATION`, `HOMEWORK`, `INTERVIEW`), включая фильтры, поиск, факультет, счётчики, `unassigned`, `faculties`, маркеры, `missedAssessment`, соседей и `guide`-контракт.
3. Сервис сохранения оценки: `takeReview`, `saveScore`, `saveText` (комментарий, комментарий к баллу, маркеры), `transferReview`, `releaseReview`, биржа и аудит/троттлинг.
4. История оценок по этапам с процентами, критериями и комментариями.
5. `GET /api/staff/colleagues` со списком мастеров и нагрузкой.
6. Перенос `POST /api/admin/people/accept-application` и `acceptApplicationByStaff` со всеми проверками, транзакцией, аудитом, назначением мастера и приглашением на ЦО.
7. Серверные страницы/данные `/staff`, `/staff/all`, `/staff/homework`, `/staff/applications/{id}` и контракт компонентов списка/карточки/панели/истории (визуальная реализация и Vue-острова — тикет 29; серверные шаблоны и данные — здесь).
8. Unit/integration/contract/race-тесты по перечисленным правилам и маршрутам; проверка 375 px и аудита.

## 5. Не входит в объём

- Распределение мастеров: `lib/applications/assign.ts`, маршруты `POST /api/staff/applications/assign-all`, `POST /api/staff/applications/reassign`, `GET /api/staff/reviewers`, уведомления `notifySubmitted`/`notifyAssigned`, тесты `assign.test.ts` и `server/api/staff/applications/reassign.test.ts` — тикет 10. Тикет 11 только вызывает `assignApplication`/`assignFollowUp` в `accept-by-staff`.
- Черновик, ответы, автосохранение, отправка анкеты, секции ДЗ, `normalizeUrl`, `homeworkText`, `applicationQuestions`/`applicationSections` — тикет 10.
- Критерии, маркеры, вопросы, разделы, этапы и их редактирование — тикет 09; сид и портрет — тикет 03.
- Настройка знакомства, факультеты, `suggestAnswers`, фильтр факультета — тикет 08.
- Сборы ЦО, приглашения, ёмкость, ответы, бронирование — тикет 13; подгруппы ЦО, листы и заметки — тикет 14.
- Собеседования: слоты, бронирование, сценарий и заметки — тикеты 16–20 (`interviewPlace` и `loadGuide` подключаются по контракту).
- Уведомления, очередь доставок, worker, Telegram/push — тикеты 21–22.
- Страница людей и админ-навигация — тикет 23; выгрузки решений/CSV и сканы согласий — тикеты 12 и 15; файлы `/api/files/{id}` — тикет 24.
- Визуальная вёрстка, PWA и полностью клиентские острова — тикеты 27–29 (контракты данных и поведение экранов описаны здесь).
- Бот, worker-задания, скрипты — не относятся к тикету (скрипты портрета/сида — тикет 03).

## 6. Зависимости

- Требует:
  - 02 — SQLAlchemy-модели и baseline Alembic всех таблиц/enum (52 модели, 14 enum, 38 миграций Prisma; физические имена сохраняются);
  - 04 — конфигурация, engine/UoW, `defineAction`-эквивалент, ошибки, время Москвы, сериализация дат/JSON, request meta;
  - 05 — scrypt/сессии/cookie, `load_user`, `can`, зависимости `requireUser`/`requireSignedIn`/`requirePermission`/`requireProfile`, `ForbiddenError`, аудит `write_audit`;
  - 08 — `suggestAnswers`, `FACULTIES`, `parseFacultyFilter`, `facultyMatches`, `NO_FACULTY`, `FACULTY_OPTIONS`;
  - 09 — этапы, `stageState`, критерии/маркеры/вопросы/разделы и их порядок;
  - 10 — `applicationQuestions`, `applicationSections`, `normalizeUrl`, `homeworkText`, `assignApplication`, `assignFollowUp`, а также владение маршрутами/модулем назначения мастеров;
  - 13 — `lib/assessment/rules` (`missedAssessment`, `assessmentBookingIssue`, `slotStartsAt`, `invitesFaculty`, `readPlace`, `placeOf`, `placeProblem`, `placeChanged`, `canChangeAnswer`), `inviteSession`, общие `full_name`/`initials` (создаются в 13);
  - 16, 19 и 23 не нужны для сборки: место собеседования и сценарий подключаются в 19/29, а страница людей (23) вызывает `accept-application`, но 11 реализуется и тестируется без них.
- Даёт другим тикетам:
  - 23/29 — контракт `GET /api/staff/applications`, карточки, истории, `accept-application` и флагов `canEdit/canAssign`;
  - 26 — готовые формулы `ReviewSummary`/итогов по критериям для дашбордов (если используются);
  - 21 — события аудита и уведомления, создаваемые через 10/13; прямых заданий worker нет.

Циклов нет: 11 зависит от 13 и 10; 13 зависит от 10, но не от 11; 16, 19 и 23 зависят от 11, но не наоборот.

## 7. Пошаговый план реализации

1. **Общие хелперы (из тикета 13)**: убедиться, что в `app/domain/names.py` есть `full_name`/`initials`, в `app/domain/text_links.py` — `homework_links`; при необходимости использовать их в `app/domain/applications/staff.py`. Поведение `full_name` и `initials` скопировать дословно из `lib/applications/staff.ts` (пустые части отбрасываются, `"Без имени"`/`"?"`).
2. **Чистые правила оценки** — `app/domain/applications/review.py`: `ReviewStatus`, `ReviewSummary`, `review_summary`, `allowed_scores`, `valid_score`; сохранить сигнатуры/семантику и порядок допустимых баллов. Тесты `tests/unit/applications/test_review.py`.
3. **Репозиторий оценки** — `app/domain/applications/review_store.py`: `TEXT_MAX`, `SCORE_COMMENT_MAX`, `TEXT_AUDIT_EVERY_MS`, `own_review`, `save_score`, `save_text`, `take_review`, `transfer_review`, `release_review`, `AuditContext`. Транзакции через UoW/SQLAlchemy, аудит `write_audit` с `ip/user_agent`; троттлинг `review.text` SQL-фильтром по JSONB (`meta ->> 'field' = :field`) и `created_at > now - interval '5 minutes'`. Обработать гонку `take` через перехват `IntegrityError`/`ON CONFLICT DO NOTHING` + повторное чтение (сохранить семантику: второй одновременный запрос получает ту же строку или сообщение).
4. **Списки и карточка** — `app/domain/applications/staff.py`: `EvaluatedStage`, `EVALUATED_STAGES`, `full_name`, `initials`, `criteria_for`, `stage_filter`, `list_applications`, `load_staff_application`, `neighbours`, `ListRow`, `StaffApplication`, `StaffReview`, `StaffSubmission`, `StaffInterview`, `StaffCriterion`, `StaffApplicationResponse`. Запросы собирать пакетно (без N+1): анкеты + пользователи + отзывы + баллы + маркеры + сдачи + приглашения + сессии; расчёт `missed_assessment` через `app/domain/assessment/rules.py`. Для `HOMEWORK` использовать `submissions[replaced_at is null]` последнюю по `submitted_at DESC`; для `INTERVIEW` — активную бронь (`cancelled_at IS NULL`, первая) и `interview_place`, `load_guide` (импорт из `app/domain/interviews/{rules,guide}.py`).
5. **История** — `app/domain/applications/history.py`: `load_review_history(application_id, season_id, actor)` с точным порядком этапов и `percent`; вернуть `False`/`None`/объект.
6. **Принятие анкеты** — `app/domain/applications/accept_by_staff.py`: `accept_application_by_staff(params, context)`; исправить импорт `suggest_answers` (08), `application_questions`/`application_sections`/`normalize_url`/`homework_text` (10), `assign_application`/`assign_follow_up` (10), `invite_session` (13), `stage_state` (09), `write_audit`. Транзакция с `SELECT ... FOR SHARE` по `stages`, условным `UPDATE applications ... WHERE status='DRAFT'`, вставкой ответов `ON CONFLICT DO NOTHING`, созданием сдачи ДЗ только при отсутствии существующих `HOMEWORK`-сдач, записью аудита внутри транзакции. После транзакции — try/except вокруг назначения и приглашения с теми же логами и флагами.
7. **HTTP-роутеры**:
   - `app/api/staff/applications.py`: `GET /api/staff/applications`, `GET /api/staff/applications/{id}`, `GET /api/staff/applications/{id}/history`;
   - `app/api/staff/reviews.py`: `POST /api/staff/reviews/{take,score,text,transfer,release}` (обёртка `define_action` тикета 04; `request_meta(request)`);
   - `app/api/staff/colleagues.py`: `GET /api/staff/colleagues`;
   - `app/api/admin/people_accept.py` (или подключение в роутер людей тикета 23): `POST /api/admin/people/accept-application` с последовательными `require_permission("users.manage")`, `require_permission("applications.assign")` и передачей `actor_id`/`session_id`/`season_id`/`request_meta`.
   - Точные пути, методы, query-параметры и формат ошибок — как в разделе 3. Регистрация роутеров в общем `app/main.py` — общая зона с тикетом 04/23; отметить в PR/документации.
8. **Страницы и шаблоны**: маршруты страниц `/staff`, `/staff/all`, `/staff/homework`, `/staff/applications/{id}` в `app/web/routes/staff_applications.py` с Jinja2-шаблонами `app/templates/staff/applications/list.html`, `card.html`; серверные данные получать теми же сервисами; клиентские состояния/острова `ReviewPanel`/`ApplicationList`/`ReviewHistory` и вёрстка — по контракту с тикетом 29 (Vite + TS/Vue-остров без Nuxt). В серверной части предусмотреть: табы `scope/filter`, поиск с задержкой 250 мс, фильтр факультета, пагинации нет, пустые состояния, «Предыдущая/Следующая», ссылку `return=decisions`, отображение `missedAssessment`, маркеров, истории, замороженных оценок и кнопок биржи/переназначения (последние вызывает API тикета 10).
9. **Аудит/подписи**: проверить, что `AUDIT_LABELS` (тикет 23) содержит `review.*`, `application.accept_by_staff`, `assessment.session.invite`; новых действий не добавлять. При необходимости `auditLabel` не меняет поведение неизвестных ключей.
10. **Тесты и контракт**: перенести тесты из раздела 11; снять эталонные ответы старого приложения на тестовой базе и сравнить с новым (см. раздел 11); прогнать вручную сценарии мастера и адресного принятия.

## 8. Схема данных и Alembic

Изменения схемы не требуются. Все таблицы и enum уже входят в baseline-ревизию тикета 02 (52 модели, 14 enum, 38 каталогов Prisma-миграций; физические имена camelCase в кавычках сохраняются).

Используемые таблицы/колонки (проверить наличие в baseline):
- `applications` (`id`, `seasonId`, `userId`, `status`, `lastName`, `firstName`, `middleName`, `studentId`, `submittedAt`, `createdAt`, `updatedAt`), `answers` (`applicationId`, `questionId`, `value` JSONB, уникальность `applicationId+questionId`), `submissions` (`applicationId`, `stageKind`, `uploadId`, `text`, `via`, `submittedAt`, `replacedAt`), `uploads` (`id`, `filename`, `size`);
- `criteria` (`id`, `seasonId`, `stageKind`, `order`, `title`, `badge`, `description`, `indicators`, `examples`, `maxScore`, `levels` JSONB), `markers` (`id`, `seasonId`, `stageKind`, `order`, `title`, `example`);
- `reviews` (`id`, `applicationId`, `stageKind`, `reviewerId`, `comment`, `assignedById`, `assignedAt`, `releasedAt`, `updatedById`, `updatedAt`; уникальность `applicationId+stageKind+reviewerId`), `review_scores` (`reviewId`, `criterionId`, `score`, `comment`; уникальность `reviewId+criterionId`), `review_markers` (`reviewId`, `markerId`, `note`; уникальность `reviewId+markerId`);
- `users`, `roles`, `user_roles`, `seasons`, `stages` (`mode`, `opensAt`, `closesAt`, `description`), `form_questions` (`section`, `order`, `type`, `format`, `label`, `help`), `form_sections` (`title`, `homework`), `assessment_sessions` (`startsAt`, `invited` JSONB, `reserve`, `faculties`), `assessment_invites` (`sessionId`, `applicationId`, `answer`, `reserveQueued`), `assessment_groups`, `assessment_members`, `assessment_experts`, `notifications`, `notification_deliveries`, `notification_preferences`, `push_subscriptions`, `audit_logs` (`actorId`, `action`, `entityType`, `entityId`, `meta` JSONB, `ip`, `userAgent`, `createdAt`), `interview_slots`/`interview_bookings`/`slot_interviewers` (только чтение для блока собеседования).
- TypeScript-типы `Json` (`Answer.value`, `Criterion.levels`) соответствуют JSONB; даты — `TIMESTAMP(3)` без часового пояса в UTC (naive UTC). `updatedAt` выставляет Python-слой (тикет 02/04).

Alembic-ревизия не создаётся. `alembic stamp baseline` на восстановленной базе — по тикету 02/30.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- `saveScore`: проверка «значение не изменилось» до транзакции; изменения `review_scores` и `reviews.updatedById` — в одной транзакции. При повторном запросе с тем же баллом — успех без аудита и без сдвига `updatedAt`. Гонка двух разных значений приводит к последнему записавшему; отдельной блокировки нет (как в исходнике).
- `saveText`: изменение текста и `updatedById` — в одной транзакции; проверка `score`-комментария и обновление `review_scores.comment` — в той же транзакции. Троттлинг аудита — отдельный `SELECT` после коммита; при гонке двух текстов возможны две записи аудита (как в исходнике). Пустой `value` для маркера удаляет запись; для `comment` сохраняет пустую строку; для `score:` сохраняет `null`; не менять это поведение.
- `takeReview`: опирается на уникальное ограничение `reviews(applicationId, stageKind, reviewerId)`. Повторный вызов при активной брони возвращает ту же строку без аудита. Двойной одновременный вызов: один создаёт строку и пишет аудит, второй получает ошибку уникальности, перечитывает строку и возвращает её; если строка уже освобождена — ошибка «Не получилось взять — обновите страницу.». В PostgreSQL можно использовать `INSERT ... ON CONFLICT DO NOTHING RETURNING` и при отсутствии результата перечитать; важно сохранить один аудит `review.take` на создание.
- `transferReview`: без явной блокировки; проверка конфликта и обновление `reviewerId` не в одной транзакции (риск гонки/уникальности — см. открытые вопросы). Повторная передача той же оценки вернёт ошибку, так как `reviewerId` уже другой (для прежнего актора `ownReview` не пройдёт).
- `releaseReview`: `keep=true` — условно обновить `releasedAt, updatedById`; `keep=false` — удалить строку; аудит отдельно после операции. Повторный `release` вернёт «Оценка не найдена — обновите страницу.» или «только чтение».
- `acceptApplicationByStaff`:
  - `SELECT id FROM stages WHERE "seasonId" = :seasonId AND kind = 'APPLICATION' FOR SHARE` — блокирует изменение этапа на время принятия;
  - `UPDATE applications ... WHERE id AND seasonId AND status='DRAFT'` — условное обновление защищает от двойного принятия и гонки с самостоятельной отправкой; при `count = 0` → «Анкета уже принята — обновите страницу.»;
  - `answers` вставляются с `ON CONFLICT DO NOTHING`; `submissions` создаётся только если не было несданных `HOMEWORK`-сдач;
  - аудит `application.accept_by_staff` пишется в той же транзакции (его ошибка откатывает изменение статуса — тест `accept-by-staff.test.ts` проверяет);
  - назначение мастера и `inviteSession` выполняются после коммита в отдельных транзакциях; их ошибки не откатывают принятие, возвращаются флаги `reviewAssigned=false` / `invited=false` и текст предупреждения; повторный вызов `accept-application` вернёт `ok:false` «Активный кандидат с черновиком ... не найден или анкета уже принята.»;
  - двойное одновременное принятие: одна транзакция обновит статус, вторая получит `changed`; создаётся один аудит, одно приглашение и одно уведомление (проверено старым тестом; проверить на PostgreSQL 16 с реальной конкуренцией).
- Аудит `review.text` — троттлинг 5 минут на `(actorId, action="review.text", entityId=reviewId, meta.field)`; запрос по JSONB-пути `meta -> 'field' = :field`, окно `createdAt > now - 5 минут`.
- Действия `reviews/*` не используют `advisory`-блокировки; idempotency обеспечивается уникальными ключами и проверками владения.

## 10. Интерфейс, PWA, Telegram

- Страницы (серверные маршруты и шаблоны — здесь; клиентская реализация/стили/PWA — тикеты 27–29, но поведение и контент сохранить):
  - `/staff` — «Мои анкеты»: счётчики `counts.all/todo/done`, процент `done/all`, предупреждение если этап `APPLICATION` в состоянии `upcoming`; список `ApplicationList` (`scope=mine`); при отсутствии `can.review` редирект на `/staff/all` / `/staff/stages` / `/cabinet`.
  - `/staff/all` — «Все анкеты»: пояснение «Менять можно только свои...», кнопка «Распределить нераспределённые (N)» только при `applications.assign` и `unassigned > 0` (вызов API тикета 10), список `scope=all` с колонкой «Проверяющий», пометкой «Не распределена», чипом «вы», полосой слева у своих строк.
  - `/staff/homework` — «Оценка ДЗ»: вкладки «Мои работы / Все работы», `stage=HOMEWORK`; если нет `can.review` — только `all`.
  - `/staff/applications/{id}` — карточка: шапка (аватар, имя, `@telegram`, дата сдачи/отправки), кнопки «Написать» (только при `messages.reply`/владельце; переход через `/api/staff/messages/open` — тикет 22), «Предыдущая/Следующая», баннер `missedAssessment` («ЦО не пройден. Оценивать анкету и ДЗ можно в обычном порядке...»), `ReviewHistory` (`#previous-reviews`), блок собеседования/ДЗ/задания, `homeworkTasks` в `<details>` (раскрыт на `HOMEWORK`), текущая сдача и прежние версии, ответы анкеты, `Guide` при `INTERVIEW` (тикет 19), панель оценки (`ReviewPanel`): переключатель оценок при `reviews.length > 1` (своя первой, «(возвращена)» у замороженных), критерии с кнопками допустимых баллов (повторное нажатие снимает балл), комментарий к баллу только на `ASSESSMENT`, маркеры, общий комментарий, автосохранение 700 мс с индикатором «Сохраняем…/Оценка сохранена/error» и подписью кто/когда; чужая/возвращённая оценка — только чтение (disabled кнопки, текст вместо полей), блок «Проверка» (взять/передать/вернуть с сохранением/вернуть без сохранения с подтверждением «Точно удалить баллы?», список держателей), форма переназначения при `canAssign` (тикет 10).
  - `/staff/admin/people` — блок принятия анкеты: кнопка «Принять сохранённую анкету и пригласить на ЦО», выбор опубликованного нерезервного сбора факультета, вызов `accept-application`, при `invited === false` повторный вызов `invite`; показывает предупреждения `reviewAssigned/auditRecorded`; реализация страницы — тикет 23/29, контракт ответа — здесь.
- Состояния загрузки/ошибки/пусто: списки показывают `pending`/`aria-busy`, пустые сообщения из `ApplicationList` («Никого не нашли...», «Всё проверено 🎉», «Работ пока нет.» и т.д.), ошибки истории «Не удалось открыть предыдущие оценки.», ошибки действий — `UiNotice` с `message`; невалидные/запрещённые GET — текст статуса.
- Доступность: `role=tablist`/`aria-selected`, `role=radiogroup`/`role=radio`/`aria-checked`, `aria-label` для полей, `aria-live="polite"` для строки сохранения, кнопки min-height 44 px, читаемые подписи; мобильный вид 375 px: карточка в одну колонку, панель оценки под ответами, таблицы списков превращаются в карточки/сетку (как в `ApplicationList.vue`).
- PWA/service worker: специфичных изменений нет; офлайн/оболочка — тикеты 27–28; не ломать регистрацию SW.
- Telegram Mini App: специфичных экранов нет; ссылки из уведомлений о назначении (`/staff/applications/{id}?stage=...`) обрабатываются общим `/tg?to=...` из тикета 07; команды бота не добавляются.
- Демо-режим: списки/оценки работают на демо-данных; ограничений сверх общей авторизации нет.

## 11. Тесты

- Модульные:
  - `tests/unit/applications/test_review.py` — `reviewSummary` (новый/в работе/готов/удалённые критерии/без критериев), `allowedScores` (0/2/4, без расшифровок, фильтр нецелых/вне диапазона), `validScore`; зеркало `lib/applications/review.test.ts`.
  - `tests/unit/applications/test_staff_rules.py` — `full_name`, `initials`, `criteria_for`, `neighbours` (на фикстуре), фильтрация/поиск `matches` (нормализация `@`, регистр, пустой запрос), расчёт `counts/faculties`.
  - `tests/unit/applications/test_accept_helpers.py` — выбор `suggested`/`filled`, нормализация ссылок ДЗ, `homeworkText` (через фикстуры тикета 10), формирование `message`.
- Интеграционные на PostgreSQL 16 (фикстуры синтетические, `@demo.local`/вымышленные имена):
  - `tests/integration/applications/test_staff.py` — все сценарии `staff.test.ts`: мои/все, черновики не видны, фильтры/счётчики, факультет (включая `none`), поиск по фамилии/нику/студбилету, маркер-чип и его исчезновение при пустом тексте, чужая оценка не меняется, шкала/снятие балла, аудит `review.score`/`review.text` (ровно 4 записи в сценарии из старого теста, троттлинг 5 минут), `updatedBy/touched`, неявка ЦО в списке/карточке и снятие после `attended=true`, до окончания дней ЦО неответившие/отказ/очередь не помечаются, чужие анкеты не попадают в `mine`.
  - `tests/integration/applications/test_review_booking.py` — `review-booking.test.ts`: взять отправленную/нельзя черновик, повтор возвращает тот же id, передача только активному мастеру (себя/постороннего нельзя), возврат без сохранения удаляет строку и баллы, с сохранением — `releasedAt` не null, замороженную нельзя менять.
  - `tests/integration/applications/test_history.py` — `history.test.ts`: свой мастер, чужой мастер с правом review и без активной брони, владелец, кандидат; проценты 67% (4/6), комментарии к баллам, маркеры, этапы; 403/404.
  - `tests/integration/applications/test_accept_by_staff.py` — все сценарии `accept-by-staff.test.ts`: принятие без выдуманного ДЗ, сохранение валидной ссылки как сдачи и назначение HOMEWORK-отзыва, битая ссылка не создаёт сдачу, ошибка `inviteSession` → `ok:true, invited:false` и предупреждение, проверка факультета и опубликованного будущего сбора (включая `staged` `invitedAt`/`placeChanged`), 2-часовой порог, повтор не создаёт приглашение/уведомление, два одновременных принятия — один `ok:true`, аудит один, приглашение одно, уведомление одно, заблокированный не принимается, при открытом приёме (`stageState != closed`) отказ, существующая сдача ДЗ не заменяется, ошибка аудита откатывает статус.
  - `tests/integration/applications/test_review_api.py` — HTTP-контракт роутеров: валидация `defineAction` (200 `ok:false`), 403 при отсутствии права/`mustChangePassword`, 401 для GET без сессии, `take` возвращает `{ok:true,reviewId}`, `score/text` возвращают ISO `updatedAt`, `release` возвращает `{ok:true}`; `accept-application` вызывает `requirePermission` в порядке `users.manage`, `applications.assign` и не меняет анкету при отсутствии любого.
  - `tests/integration/applications/test_accept_route_permissions.py` — зеркало `server/api/admin/people/accept-application.test.ts`.
- Контрактные со старой версией:
  - На одной копии синтетической БД выполнить одинаковые запросы к старому Nuxt (`GET /api/staff/applications?...`, `GET /api/staff/applications/{id}?stage=...`, `GET .../history`, `GET /api/staff/colleagues`, `POST .../accept-application`) и к FastAPI; сравнить статус, JSON-ключи/значения (даты в одном формате), сообщения ошибок и записи `audit_logs`/`reviews`/`assessment_invites`/`notifications`. Зафиксировать эталон для невалидного query и `GET` ошибок (форма `statusCode/statusMessage`).
- Гонки и повторные запросы:
  - два параллельных `take` на одну анкету одним мастером/двумя мастерами — нет падения, одна строка на мастера; повторный `score` с тем же значением — без аудита; повторный `release` — корректная ошибка; два параллельных `accept-application` — один успех; откат транзакции при сбое записи аудита; проверка, что `FOR SHARE` блокирует изменение этапа (эмулировать `UPDATE stages SET mode` в параллельной транзакции).
- Браузерные / визуальные:
  - ручная/Playwright-проверка страниц `/staff`, `/staff/all`, `/staff/homework`, `/staff/applications/{id}` на 375 px и десктопе; состояния загрузки/пустоты/ошибки; доступность клавиатуры (табы, радиогруппы, фокус); сохранение автосохранением без потери текста; отображение чужих/замороженных оценок только для чтения; скрытие кнопок по правам (через реальные роли: мастер, view_all, assign, decide, владелец).
- Ручная проверка:
  - вход мастером, взять анкету, поставить баллы/маркеры/комментарий, проверить запись в журнале (тикет 23), вернуть с сохранением и убедиться, что оценка видна и не редактируется; принять сохранённую анкету из `/staff/admin/people` на будущий опубликованный сбор и проверить приглашение и уведомление.

## 12. Измеримые критерии приёмки

- [ ] Все 10 маршрутов раздела 2 (списки, карточка, история, коллеги, 5 review-действий, accept-application) отвечают по путям, методам, query/body-схемам и форматам JSON, совпадающим со старым приложением на эталонной синтетической базе.
- [ ] `GET /api/staff/applications` возвращает `counts`, `unassigned`, `faculties`, `rows` с точными правилами фильтрации/факультета/поиска; `scope=mine` без `applications.review` и `scope=all` без `applications.view_all` дают HTTP 403 с текстом «Этот список вам недоступен.».
- [ ] Карточка отдаёт 404 «Анкета не найдена.»/«Домашнее задание ещё не сдано.», 403 «Эта анкета вам недоступна.», корректные `canEdit/canAssign/scope/prev/next`, `guide` только на `INTERVIEW`, `interview` только при активной брони.
- [ ] История отдаёт 4 этапа, проценты, комментарии к баллам и маркеры; 403 для постороннего мастера и кандидата, 404 для отсутствующей/неотправленной анкеты.
- [ ] `saveScore` принимает только допустимые баллы, снимает балл при `null`, пишет `review.score` на каждое изменение и не пишет при повторе; `saveText` пишет комментарий/маркер/комментарий к баллу по правилам (включая ошибки длины и «Сначала поставьте балл...») и ограничивает `review.text` одной записью на поле за 5 минут владельца.
- [ ] `takeReview` идемпотентен для активной брони, `transferReview` работает только для активного мастера/владельца с правом review и своей активной оценки, `releaseReview` с `keep=true` замораживает строку, с `keep=false` удаляет строку и баллы; чужая и замороженная оценки не изменяются.
- [ ] `acceptApplicationByStaff` проходит все 12 сценариев старого теста, включая атомарный откат при ошибке аудита, отказ при открытом этапе, сохранение существующей сдачи ДЗ, двойное принятие и частичные ошибки приглашения/назначения с флагами и текстом.
- [ ] `pytest tests/unit/applications tests/integration/applications` (и общий прогон проекта) зелёный на PostgreSQL 16 с локалью ICU `ru-RU`; `ruff`/типизация проходят по правилам тикета 01.
- [ ] Контрактные тесты старый/новый совпадают по статусам, JSON, датам, текстам ошибок и записям аудита.
- [ ] Проверены повторные/параллельные запросы из раздела 11; нет дублей `review.take`/`application.accept_by_staff`/приглашений/уведомлений.
- [ ] Страницы `/staff`, `/staff/all`, `/staff/homework`, `/staff/applications/{id}` отображают все состояния (загрузка/пусто/ошибка/права) и корректны на 375 px; чужие оценки только для чтения; автосохранение работает без кнопки «Сохранить».
- [ ] Новых таблиц/колонок/enum/миграций Alembic нет; все используемые физические имена совпадают с baseline тикета 02.

## 13. Артефакты и документация

- Код: `app/domain/applications/{review.py,review_store.py,staff.py,history.py,accept_by_staff.py}`, `app/api/staff/{applications.py,reviews.py,colleagues.py}`, `app/api/admin/people_accept.py` (или регистрация в роутере людей), `app/web/routes/staff_applications.py`, Jinja-шаблоны `app/templates/staff/...`; при необходимости правки общего `app/main.py` (регистрация роутеров) — согласовать с 04/23.
- Тесты: `tests/unit/applications/...`, `tests/integration/applications/...`, `tests/contract/test_staff_applications_contract.py`, `tests/races/test_reviews_accept.py`.
- Документация: `docs/runbooks/staff-applications.md` (как пользоваться списками/оценкой/биржей/принятием, какие действия пишутся в аудит, какие сообщения об ошибках), запись в `docs/API_CONTRACT.md` (если ведётся, по правилам 04) о новых/перенесённых маршрутах.
- `docs/tickets/INDEX.md` (заполняет интегратор после приёмки): статус 11, зависимости 02,04,05,08,09,10,13,16,19,23; отметка о покрытии маршрутов/страниц/таблиц из раздела 15. Автор тикета INDEX не редактирует.

## 14. Риски и открытые вопросы

Риски:
- Ошибка в расчёте `missedAssessment` (сравнение по московскому дню через `mskDayKey`, приоритет `attended`, резервный сбор) — закрыть тестами из `staff.test.ts`, `rules.test.ts` и контрактной сверкой.
- `transferReview` к мастеру с существующей освобождённой строкой (`releasedAt != null`) в исходнике не обрабатывается и приведёт к нарушению уникальности `applicationId_stageKind_reviewerId`: нужно решить, сохранять ли падение/500 или показывать бизнес-ошибку (см. вопрос 1).
- Неверная сериализация дат (JS `toISOString` с миллисекундами и `Z`, naive UTC в БД) — закрыть контрактным тестом всех GET и POST-ответов с датами.
- Троттлинг `review.text` по JSONB-пути и часовому окну — проверить на PostgreSQL 16, не заменять на Python-фильтр по выборке (иначе нагрузка/неверное окно).
- Зависимость от `loadGuide` (19) и `interviewPlace` (16): без их готовности карточка `INTERVIEW` не соберётся; согласовать порядок реализации или заглушку не допускать — использовать реальные функции после их переноса.
- `accept-by-staff` использует `suggestAnswers` и `homeworkText` из 08/10 — расхождение в правилах подстановки/нормализации ссылок изменит тесты; сверять с исходниками.

Открытые вопросы (требуют решения владельца/интегратора):
1. `transferReview` при наличии освобождённой оценки того же мастера: оставить как в исходнике (ошибка уникальности → 500) или вернуть понятное `{ok:false,message}`? По умолчанию — сохранить поведение и зафиксировать тестом.
2. Невалидный query/body GET-маршрутов с `zod.parse` (не через `defineAction`): в исходнике `ZodError` не перехватывается. Подтвердить, что контрактный тест старой версии фиксирует фактический статус (вероятно 500), и повторить его, либо согласовать 400 для всех GET (потребует изменения контракта).
3. Разрешать ли `takeReview` на этапы `HOMEWORK`/`INTERVIEW` без проверки, что анкета имеет сдачу/бронирование (в исходнике проверяется только `status=SUBMITTED`)? По умолчанию сохранить.
4. Нужно ли добавить в `AUDIT_LABELS` подписи для действий, отсутствующих в исходном списке (`assessment.reserve.invite`, `participation.scan.download`), или оставить отображение ключа как есть (тикет 23)? Это влияет только на отображение журнала.
5. Точный контракт `guide` и `interview` на этапе `INTERVIEW` зависит от тикетов 19 и 16 — подтвердить, что `loadGuide`/`interviewPlace` будут доступны до приёмки 11, или зафиксировать порядок зависимостей в INDEX.

## 15. Чек-лист покрытия

- Маршруты API (метод + путь):
  - `GET /api/staff/applications`;
  - `GET /api/staff/applications/[id]`;
  - `GET /api/staff/applications/[id]/history`;
  - `GET /api/staff/colleagues`;
  - `POST /api/staff/reviews/take`;
  - `POST /api/staff/reviews/score`;
  - `POST /api/staff/reviews/text`;
  - `POST /api/staff/reviews/transfer`;
  - `POST /api/staff/reviews/release`;
  - `POST /api/admin/people/accept-application`.
  - Вне тикета (закрывает тикет 10): `POST /api/staff/applications/assign-all`, `POST /api/staff/applications/reassign`, `GET /api/staff/reviewers`.
- Публичные маршруты: нет.
- Страницы:
  - `/staff` (`app/pages/staff/index.vue`);
  - `/staff/all` (`app/pages/staff/all.vue`);
  - `/staff/homework` (`app/pages/staff/homework.vue`);
  - `/staff/applications/[id]` (`app/pages/staff/applications/[id].vue`);
  - блок принятия на `/staff/admin/people` (`app/pages/staff/admin/people.vue`, страница принадлежит тикету 23, контракт вызова — здесь).
- Таблицы / enum:
  - таблицы: `applications`, `answers`, `submissions`, `uploads`, `criteria`, `markers`, `reviews`, `review_scores`, `review_markers`, `users`, `roles`, `user_roles`, `seasons`, `stages`, `form_questions`, `form_sections`, `assessment_sessions`, `assessment_invites`, `assessment_groups`, `assessment_members`, `assessment_experts`, `notifications`, `notification_deliveries`, `notification_preferences`, `push_subscriptions`, `audit_logs`, `interview_slots`, `interview_bookings`, `slot_interviewers`;
  - enum: `StageKind`, `ApplicationStatus`, `StageMode`, `AssessmentAnswer`, `NotificationCategory`, `NotificationChannel`, `DeliveryStatus`.
- Команды и callback-кнопки бота: не относятся (уведомления о назначении/приглашении формируются тикетами 10/13 через `notify`, бот — тикеты 07/20).
- Задания worker: не относятся; доставка уведомлений — тикет 21.
- Скрипты: не относятся; `scripts/apply-portrait.ts`/`lib/applications/portrait.ts` — тикет 03.
- Тесты-источники:
  - `lib/applications/review.test.ts`;
  - `lib/applications/staff.test.ts`;
  - `lib/applications/review-booking.test.ts`;
  - `lib/applications/history.test.ts`;
  - `lib/applications/accept-by-staff.test.ts`;
  - `server/api/admin/people/accept-application.test.ts`;
  - смежные: `lib/assessment/candidate.test.ts`, `lib/assessment/slots.test.ts` (приглашение/выбор после принятия), `lib/assessment/rules.test.ts`;
  - `scripts/apply-portrait.ts` проверяется в тикете 03 (не здесь).

## 16. Оценка

Ориентировочно 3–4 человеко-дня: 1 день — `review-store`/`staff`/`history` и SQL-запросы, 1 день — `accept-by-staff` с транзакцией/аудитом и зависимостями, 0,5–1 день — HTTP-роутеры/контрактные тесты, 0,5–1 день — страницы/шаблоны и проверка UI/375 px. Основные риски по срокам: несогласованные helper-контракты с тикетами 10/13/16/19, тонкости дат/JSONB-троттлинга и контрактная сверка ошибок GET-маршрутов.
