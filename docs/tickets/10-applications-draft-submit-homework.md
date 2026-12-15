# 10 — Анкета: черновик, автосохранение, отправка, домашнее задание и распределение

## 1. Цель и результат

Перенести весь путь кандидата по анкете: загрузка экрана, автосохранение ответов и ФИО, проверка перед отправкой, финальная отправка с созданием сдачи ДЗ и распределением мастеров, а также серверные действия распределения, переназначения и массовой раздачи анкет. Результат: кандидат заполняет анкету на новом бэкенде, а мастер получает ту же оценку, что и раньше.

## 2. Источник в старом проекте

- Маршруты:
  - `server/api/cabinet/application.get.ts`;
  - `server/api/cabinet/application/answer.post.ts`;
  - `server/api/cabinet/application/profile.post.ts`;
  - `server/api/cabinet/application/submit.post.ts`;
  - `server/api/staff/applications/assign-all.post.ts`;
  - `server/api/staff/applications/reassign.post.ts`;
  - `server/api/staff/reviewers.get.ts`.
- `server/utils/application-guard.ts` — `editableDraft`.
- `lib/applications/candidate.ts` — `currentApplicationStage`, `applicationQuestions`, `applicationSections`, `loadCandidateApplication`; типы `CandidateQuestion`, `CandidateSection`, `CandidateApplication`.
- `lib/applications/form.ts` — `normalizeAnswer`, `isEmptyAnswer`, `formatValue`, `normalizeUrl`, `submitProblems`, `stepProblems`, `shortBy`, `plural`, `FORMAT_EXAMPLE`, `isGoogleDrive`.
- `lib/applications/homework.ts` — `homeworkText`, `homeworkLinks`.
- `lib/applications/assign.ts` — `pickReviewer`, `assignApplication`, `assignFollowUp`, `assignUnassigned`, `reassignApplication`, advisory-ключ `918_273`.
- `lib/applications/notifications.ts` — `notifySubmitted`, `notifyAssigned`.
- `lib/applications/staff.ts` — `EVALUATED_STAGES`.
- `lib/profile/onboarding.ts` — `suggestAnswers`.
- `lib/assessment/sessions.ts` — `autoInvite` (вызывается после отправки).
- `lib/stages.ts` — `stageState`.
- Страницы и компоненты: `app/pages/cabinet/application.vue`, `app/pages/cabinet/homework.vue`, `app/components/form/*` (включая `Wizard.vue`, `FormRichHelp`).
- Тесты: `lib/applications/form.test.ts`, `candidate.test.ts`, `assign.test.ts`, `server/api/staff/applications/reassign.test.ts`.

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

- `GET /api/cabinet/application` — только вход (`requireUser`), без знакомства; возвращает `{ data: CandidateApplication | null }`.
- `POST /api/cabinet/application/answer`:
  - тело: `{ questionId: string (min 1), value: string | string[] }`;
  - `requireProfile`, затем `editableDraft`: этап не найден → «Отбор ещё не начался.»; `upcoming` → «Приём анкет ещё не открыт.»; `closed` → «Приём анкет закрыт — изменения не сохранятся.»; анкета не DRAFT → «Анкета уже отправлена — менять её нельзя.»;
  - вопрос обязан принадлежать текущему сезону и `stageKind=APPLICATION`, иначе «Вопрос не найден — обновите страницу.»;
  - значение нормализуется по типу и формату; пустое значение удаляет строку, непустое — upsert по `(applicationId, questionId)`;
  - ответ: `{ ok: true, savedAt: ISO }`;
  - в аудит **не** пишется, это правка своего черновика.
- `POST /api/cabinet/application/profile`:
  - тело: необязательные строки `lastName`/`firstName`/`middleName` (до 60) и `studentId` (до 30) с русскими сообщениями;
  - та же проверка `editableDraft`;
  - пустые значения сохраняются как `null`; имя и фамилия дублируются в `users`;
  - ответ: `{ ok: true, savedAt: ISO }`.
- `POST /api/cabinet/application/submit`:
  - тело пустое (схема `{}`);
  - `requireProfile` + `editableDraft`;
  - подставляет ответы из знакомства (только отсутствующие), собирает проблемы через `submitProblems`;
  - одна проблема → её текст; несколько → «Осталось заполнить: N. <первый текст>» и массив `problems`.

### 3.2 Выход и ошибки

- Ошибки валидации действий: HTTP 200, `{ ok: false, message }`.
- Успешная отправка: `{ ok: true, message: "Анкета отправлена!" }`.
- `assign-all`: при нуле назначений `{ ok: false, message: "Распределять некого: нераспределённых анкет нет или нет ни одного мастера." }`; иначе `{ ok: true, message: "Распределено анкет: N." }`.
- `reassign`: `{ ok: true, message: "Анкета передана.", reviewId }`.

### 3.3 Права и условия доступа

- Кандидатские действия: `requireProfile` + открытый этап + черновик.
- `assign-all`/`reassign`: право `applications.assign`.
- Переназначение выбирает только активного пользователя, у роли которого есть `applications.review`, и только отправленную анкету.

### 3.4 Побочные эффекты и аудит

- Отправка в одной транзакции: создание недостающих ответов, нормализация существующих, обновление ФИО/студбилета анкеты, замена активной сдачи `Submission(HOMEWORK)` на новую, `updateMany` статуса DRAFT → SUBMITTED с `submittedAt`.
- После транзакции: аудит `application.submit` (entityType `application`), назначение мастера на `APPLICATION`, назначение на `HOMEWORK` при наличии раздела-домашки, `notifySubmitted`, `autoInvite`, уведомления мастерам.
- `assign-all`: аудит `application.assign_all` с `meta { count, stage }`, уведомления назначенным.
- `reassign`: аудит `application.reassign` с `meta { stage, reviewerId, reviewer, notify }`, уведомление при `notify`.

## 4. Входит в объём

1. Сервис `ApplicationCandidateService`: чтение экрана, нормализация ответов, сохранение черновика, подстановка профиля.
2. Сервис `ApplicationSubmissionService`: проверка полноты, транзакция отправки, сдача ДЗ, вызов распределения и уведомлений.
3. Сервис `ReviewAssignmentService`: выбор наименее загруженного мастера, назначение, follow-up на ДЗ, раздача нераспределённых, переназначение с сохранением баллов; advisory-замок `918273`.
4. FastAPI-роутеры с теми же путями и методами (7 маршрутов).
5. Точный перенос `normalizeAnswer`/`submitProblems`/`formatValue`/`normalizeUrl` как чистого доменного модуля с тестами.
6. Страницы `cabinet/application` и `cabinet/homework` в рамках своей серверной части; клиентский Vue-остров Wizard переносится в 28, здесь фиксируется контракт его данных.
7. Тесты контракта и гонок.

## 5. Не входит в объём

- Сама оценка анкеты мастером и карточки — тикет 11.
- Решения и публикация итогов — тикет 12.
- Знакомство и профиль (включая `/welcome`) — тикет 08.
- Редактор вопросов и разделов — тикет 09.
- `autoInvite` и приглашения ЦО целиком — тикет 13; здесь только вызов через протокол `auto_invite(application_id)` после отправки (в тестах 10 используется заглушка).
- `notify()` и worker — тикет 21; здесь вызовы существующих функций.

## 6. Зависимости

- Требует: 04 (контракт действий, даты), 05 (пользователь, права), 08 (`requireProfile`), 09 (вопросы, разделы, этапы), 21 (уведомления).
- Даёт: 11 (назначенные оценки), 12 (сдачи и решения), 13 (`autoInvite` через интерфейс), 28 (экран анкеты).
- `assignApplication` работает с моделями `reviews` из 02 напрямую; `auto_invite` вызывается через узкий протокол, реализуемый в 13, поэтому 10 не зависит от 11 и 13.

## 7. Пошаговый план реализации

1. Перенести чистые функции формы (`lib/applications/form.ts`) и тесты один в один.
2. Перенести чтение `CandidateApplication`: вопросы сезона, разделы в порядке, подтягивание отсутствующего раздела в конец, `editable` по `stageState`, ответы.
3. Перенести автосохранение ответа и профиля; добавить тест на пустое значение и на вопрос другого сезона.
4. Перенести отправку: сбор проблем, транзакцию, сдачу ДЗ, статус.
5. Перенести распределение: `pickReviewer` (наименьшая нагрузка, детерминированный порядок при равенстве), назначение, follow-up, массовую раздачу, переназначение.
6. Обеспечить идемпотентность отправки: внутри транзакции проверять результат `updateMany`; если 0 строк — не назначать повторно и вернуть «Анкета уже отправлена.» (явное ужесточение; тест на два параллельных submit).
7. Подключить уведомления и `autoInvite` только после успешной транзакции.
8. Реализовать аудит действий организатора.
9. Написать контрактные тесты JSON и интеграционные тесты с восстановленной копией.

## 8. Схема данных и Alembic

Изменения схемы не требуются: используются `applications`, `answers`, `form_questions`, `form_sections`, `submissions`, `reviews`, `review_scores`, `review_markers`, `users`, `notifications`, `notification_deliveries`. Все ограничения уже в baseline (02).

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- Отправка: одна транзакция на все изменения; внешние вызовы после коммита.
- Атомарный переход статуса `updateMany(where status=DRAFT)` — единственная защита от двойной отправки; результат обязан проверяться.
- Распределение: `pg_advisory_xact_lock(918273)` внутри транзакции вокруг выбора и записи, как в исходнике.
- Переназначение сохраняет существующие баллы и маркеры; уникальный ключ `(applicationId, stageKind, reviewerId)` не даёт дублей.
- Автосохранение ответа идемпотентно по `(applicationId, questionId)` через upsert.
- Повторный `reassign` с тем же мастером возвращает ту же оценку, не создавая вторую.
- Уведомления используют уникальные ключи (21), поэтому повтор не создаёт дубль в колокольчике.

## 10. Интерфейс, PWA, Telegram

- Страница анкеты и ДЗ показывает шаги по разделам (`?step=`), ошибки под полями, автосохранение, запрет редактирования после отправки.
- Кандидат **никогда** не видит баллы, маркеры и комментарии: тип `CandidateApplication` их не содержит.
- Формат значений (телефон, ВК → vk.ru, Telegram) одинаков для «Далее» и отправки.
- PWA и Telegram Mini App: контракт данных тот же; клиент переносится в 28.

## 11. Тесты

- Модульные: перенести `form.test.ts`, `candidate.test.ts`, `assign.test.ts`; добавить нормализацию URL/телефона, пустые ответы, мультивыбор.
- Интеграционные на PostgreSQL 16:
  - сохранение ответа создаёт строку, повтор обновляет её, пустое удаляет;
  - отправка создаёт сдачу ДЗ и не создаёт второй активной сдачи;
  - распределение назначает самого свободного мастера и пишет follow-up;
  - переназначение сохраняет баллы.
- Контрактные: JSON `GET application`, ответы `answer/profile/submit`, ошибки закрытого этапа.
- Гонки:
  - два параллельных submit: одна сдача, один мастер, одно уведомление;
  - два параллельных `assign-all`: нет двойного назначения одной анкеты.
- Браузерные: сценарий заполнения и отправки в 28.
- Ручная проверка: заполнить анкету на восстановленной копии, отправить, увидеть её у мастера.

## 12. Измеримые критерии приёмки

- [ ] Семь маршрутов отвечают на тех же путях и методах с тем же JSON.
- [ ] Кандидатский JSON не содержит полей баллов, маркеров, комментариев и чужих оценок (проверяется рекурсивным тестом ключей).
- [ ] Повторный submit не создаёт вторую сдачу, вторую оценку и второе уведомление.
- [ ] Закрытый/не начавшийся этап и отправленная анкета дают те же русские сообщения.
- [ ] Проблемы отправки возвращают тот же текст и массив `problems`.
- [ ] Автосохранение не пишет в аудит, отправка пишет.
- [ ] Распределение выбирает мастера по тем же правилам при равной нагрузке.
- [ ] Переназначение не теряет поставленные баллы и маркеры.
- [ ] Advisory-замок `918273` присутствует в коде распределения и проверен тестом двух соединений.
- [ ] Перенесённые тесты формы проходят; новых тестов на гонки не меньше четырёх.
- [ ] Домашка уходит как раздел анкеты, а не отдельным экраном этапа.

## 13. Артефакты и документация

`app/domain/applications/{candidate,form,homework,assignment,submission}.py`, `app/api/cabinet/application.py`, `app/api/staff/applications.py`, тесты `app/tests/applications/*`, `docs/applications.md` с описанием потока и инвариантов.

## 14. Риски и открытые вопросы

- Риск: `normalizeAnswer` зависит от типа вопроса и формата одновременно. Мера: табличные тесты по всем комбинациям.
- Риск: распределение без мастеров оставляет анкету ждать. Мера: явное сообщение и повтор через `assign-all`.
- Риск: уведомления после коммита могут упасть. Мера: `notify()` не бросает (21), ошибка логируется, анкета остаётся отправленной.
- Риск: проверка статуса в транзакции может изменить наблюдаемое поведение второго submit. Мера: явно описать как исправление двойной отправки и подтвердить тестом.
- Открытый вопрос: сохранять ли текущее поведение двух одновременных отправок (возможны две оценки разным мастерам) или фиксировать как баг. По умолчанию фиксируем как баг и делаем идемпотентно.
- Открытый вопрос: нужен ли кандидату предпросмотр ответов перед отправкой. В старом интерфейсе есть только шаги; не добавляем без решения владельца.

## 15. Чек-лист покрытия

- Маршруты API: `GET /api/cabinet/application`, `POST /api/cabinet/application/answer`, `POST /api/cabinet/application/profile`, `POST /api/cabinet/application/submit`, `POST /api/staff/applications/assign-all`, `POST /api/staff/applications/reassign`, `GET /api/staff/reviewers`.
- Публичные маршруты: нет.
- Страницы: `app/pages/cabinet/application.vue`, `app/pages/cabinet/homework.vue` (клиентская часть в 28).
- Таблицы / enum: `applications`, `answers`, `form_questions`, `form_sections`, `submissions`, `reviews`, `review_scores`, `review_markers`, `users`, `notifications`, `notification_deliveries`.
- Команды и callback-кнопки бота: уведомления о назначении и отправке ведут в кабинет; доставка в 19–21.
- Задания worker: доставка уведомлений (21); `autoInvite` относится к 13.
- Скрипты: `demo-applications.ts` создаёт отправленные анкеты (03).
- Тесты-источники: `lib/applications/form.test.ts`, `candidate.test.ts`, `assign.test.ts`, `homework.test.ts`, `server/api/staff/applications/reassign.test.ts`.

## 16. Оценка

6–8 человеко-дней. Основная стоимость — точный перенос правил формы и доказательство отсутствия двойной отправки.
