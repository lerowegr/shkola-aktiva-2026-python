# 13 — Центр оценки: сборы, вместимость, приглашения и запись

## 1. Цель и результат

Перенести серверную часть центра оценки вокруг сборов и записи: создание и удаление сборов, обзор, страницу сбора, приглашения на день, резервную очередь, напоминания, уведомления об изменениях, ответы кандидата (GOING/RESERVE/CANT) и выбор времени. Результат: кандидат видит только свой сбор, выбирает время при наличии мест, организатор управляет приглашениями, а вместимость не превышается даже при одновременных запросах.

## 2. Источник в старом проекте

- Маршруты `server/api/staff/assessment/`: `index.get.ts`, `session.post.ts`, `session-delete.post.ts`, `session/[id].get.ts`, `invite.post.ts`, `reserve-invite.post.ts`, `remind.post.ts`, `notify-change.post.ts`.
- Маршруты `server/api/cabinet/assessment/`: `index.get.ts`, `answer.post.ts`.
- `lib/assessment/sessions.ts` (1346 строк): `reserveOf`, `saveSession`, `deleteSession`, `autoInvite`, `inviteSession`, `inviteReserveQueue`, `remindSession`, `notifyChange`, `moveCandidate`, `messageSession`, `setAttended`, `loadOverview`, `loadSessionPage`.
- `lib/assessment/capacity.ts`: `lockAssessmentCapacity`, `usedAssessmentPlaces`; `pg_advisory_xact_lock(hashtext('assessment-capacity:<seasonId>'))`.
- `lib/assessment/rules.ts`: `canChangeAnswer`, `ASSESSMENT_CHANGE_MS = 2 ч`, `mskDayKey`, `slotPlace`, `slotStartsAt`, `dayOf`, `attendanceDay`, `invitesFaculty`, `assessmentBookingIssue`, `ANSWER_LABEL`, `readPlace`, `placeOf`, `placeProblem`, `DEFAULT_ASSESSMENT_TASKS`.
- `lib/assessment/candidate.ts`: `loadCandidateAssessment`, `chooseSlot`, `answerInvite`.
- Схема: `AssessmentSession`, `AssessmentInvite`, `AssessmentGroup`, `AssessmentMember`, `AssessmentExpert`, enum `AssessmentAnswer`.
- Страницы: `app/pages/staff/assessment/index.vue`, `app/pages/staff/assessment/session/[id].vue`, `app/pages/cabinet/assessment.vue`.
- Тесты: `lib/assessment/{sessions,slots,day-booking,reserve-queue,capacity,rules,candidate}.test.ts`.

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

- `GET /api/staff/assessment` — обзор: дни, факультеты, времена, счётчики, резерв; требует права просмотра/управления ЦО по правилам исходника.
- `POST /api/staff/assessment/session` — создание/изменение сбора: название, корпус, аудитория, время, заметка, факультеты, резервность, вместимость (обычно 50).
- `POST /api/staff/assessment/session-delete` — удаление с проверками.
- `GET /api/staff/assessment/session/[id]` — страница сбора: приглашённые, ответы, записанные, группы.
- `POST /api/staff/assessment/invite` — приглашение на день без назначения времени.
- `POST /api/staff/assessment/reserve-invite` — приглашение из очереди резерва.
- `POST /api/staff/assessment/remind` и `notify-change` — напоминание/сообщение об изменении места.
- `GET /api/cabinet/assessment` и `POST /api/cabinet/assessment/answer`:
  - ответ `GOING | RESERVE | CANT`; `answer = null` означает, что время ещё не выбрано;
  - выбор времени (`sessionId`) возможен только при GOING/выбранной резервной опции и наличии места.

### 3.2 Выход и ошибки

- Действия возвращают `{ ok, message }` по общему контракту; русские тексты переносятся дословно из `sessions.ts`/`candidate.ts`.
- GET-маршруты кабинета отдают данные страницы или 401/404 по общим правилам.
- Переполнение вместимости, закрытое изменение (позже 2 часов до начала), неверный ответ, не выбранный сбор, очередь резерва и отказ дают конкретные русские сообщения исходника.

### 3.3 Права и условия доступа

- Организаторские маршруты проверяют права ЦО (`interviews.manage` и/или `applications.review` по исходнику; каждое место сверить точно).
- Кандидат видит только свой сбор, свою подгруппу не видит; подгруппы, баллы и заметки кандидату не выдаются.
- Изменение ответа разрешено не позже чем за 2 часа до начала (ровно 2 часа допустимы); текущее и новое время проверяются по снимку `invited`.
- Перенос/отказ освобождают место и снимают подгруппу; начатые оценки сохраняются.

### 3.4 Побочные эффекты и аудит

- Каждое изменение организатора пишет аудит (`assessment.*`).
- Приглашения и изменения места создают уведомления через `notify()`; срочные уходят немедленно, напоминания несрочные.
- `autoInvite` вызывается после отправки анкеты (10) и приглашает на день без времени.
- Снимок `invited` фиксирует место и время на момент рассылки: правка без рассылки не видна кандидату.

## 4. Входит в объём

1. Сервис сборов: создание, изменение, удаление, обзор, страница сбора.
2. Сервис приглашений: `inviteSession`, `autoInvite`, `inviteReserveQueue`, очередь `reserveQueued/reserveOffered`, снимок `invited`.
3. Сервис вместимости с advisory-замком сезона и подсчётом подтверждённых записей.
4. Кандидатская запись: ответ, выбор времени, перенос, отказ, проверки по 2-часовому окну.
5. Напоминания и уведомления об изменении.
6. Ten FastAPI-маршрутов с теми же путями.
7. Страницы сбора/обзора/кабинета в части данных (клиент в 28–29).
8. Тесты на вместимость, очередь, 2 часа и гонки.

## 5. Не входит в объём

- Подгруппы, эксперты, задания, заметки, явка и листы ЦО — тикет 14.
- Приём анкеты участия и скан согласия — тикет 15.
- Собеседования и бронирование слотов — тикеты 16–18.
- Worker уведомлений — тикет 21.
- Интерфейсные компоненты ЦО — 28–29.

## 6. Зависимости

- Требует: 04, 05, 09 (этапы), 10 (`autoInvite` после отправки), 21 (`notify`). Страница сбора читает оценки по моделям из 02 и не зависит от 11.
- Даёт: 12 (итоги), 14 (группы внутри сборов), 15 (участие), 28–29 (экраны).

## 7. Пошаговый план реализации

1. Перенести чистые правила `rules.ts` и их тесты (`canChangeAnswer`, `dayOf`, `attendanceDay`, `invitesFaculty`, `assessmentBookingIssue`).
2. Перенести `capacity.ts` с точным ключом advisory-замка.
3. Перенести `saveSession`/`deleteSession` с проверками пересечений и резерва.
4. Перенести `loadOverview`/`loadSessionPage`, сохранив поля ответа.
5. Перенести `inviteSession` и `autoInvite`; проверить, что приглашения не занимают места.
6. Перенести резервную очередь и `inviteReserveQueue`.
7. Перенести `loadCandidateAssessment`, `answerInvite`, `chooseSlot` с транзакцией и замком.
8. Перенести `remindSession`, `notifyChange` с категориями и срочностью.
9. Подключить роутеры.
10. Прогнать тесты и сценарий на восстановленной копии.

## 8. Схема данных и Alembic

Изменения схемы не требуются: `assessment_sessions`, `assessment_invites`, `assessment_groups`, `assessment_members`, `assessment_experts`, enum `AssessmentAnswer`. Уникальность приглашения по `applicationId`, индексы по сессии и времени уже в baseline (02). Новых полей не добавляем.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- Любое изменение записи/переноса: одна транзакция, `pg_advisory_xact_lock(hashtext('assessment-capacity:<seasonId>'))`, затем пересчёт мест и проверка снимка.
- Проверка вместимости и запись одного кандидата должны быть в одном соединении.
- Ответ кандидата идемпотентен по значению: повтор того же ответа не меняет место; смена времени освобождает старое и занимает новое атомарно.
- Два параллельных выбора последнего места: один проходит, второй получает отказ о переполнении.
- Очередь резерва не занимает место; `reserveOffered` не бронирует.
- Административный перенос (`moveCandidate`, тикет 14) может превысить лимит с предупреждением; кандидат не может.
- Приглашение и уведомление не отменяют запись при сбое доставки.

## 10. Интерфейс, PWA, Telegram

- Кабинет кандидата показывает сбор, время, место и ответ; подгруппу не показывает.
- Организатор видит иерархию день → факультет → время → подгруппы, пустые дни не заполняются вымышленными временами.
- Ссылки уведомлений ведут в кабинет или Mini App; кнопки бота `arrive:`/`ivc:` относятся к 19–20.
- Мобильный вид 375 px проверяется в 28–29.

## 11. Тесты

- Модульные: перенести `rules.test.ts`, `capacity.test.ts`; проверка 2 часов на границе, «ровно 2 часа допустимы», резерв, очередь.
- Интеграционные на PostgreSQL 16:
  - приглашение не занимает место;
  - GOING с выбором занимает одно место;
  - отказ и перенос освобождают место;
  - подгруппа снимается при переносе, оценки сохраняются;
  - снимок `invited` не меняется при правке без рассылки.
- Контрактные: JSON обзора, страницы сбора, кабинета; тексты ошибок.
- Гонки: два кандидата на одно последнее место; два переноса одного кандидата; повторная рассылка резерва.
- Браузерные: сценарий выбора времени в 28.
- Ручная проверка: запись на восстановленной копии с реальным лимитом.

## 12. Измеримые критерии приёмки

- [ ] Все 10 маршрутов отвечают на тех же путях и методах.
- [ ] Вместимость никогда не превышается при параллельных запросах (тест двух соединений).
- [ ] Advisory-ключ совпадает с исходным (`hashtext('assessment-capacity:<seasonId>')`).
- [ ] Правило 2 часов подтверждено тестами на 1:59, 2:00 и 2:01 до начала.
- [ ] Кандидат не получает подгруппу, баллы и заметки в JSON (рекурсивная проверка ключей).
- [ ] Приглашение и очередь не занимают место; отказ и перенос освобождают.
- [ ] Снимок `invited` управляет тем, что видит кандидат.
- [ ] Все изменения организатора пишут аудит.
- [ ] Повторный ответ не создаёт вторую запись.
- [ ] Перенесённые тесты ЦО проходят.

## 13. Артефакты и документация

`app/domain/assessment/{rules,capacity,sessions,invites,candidate}.py`, `app/api/staff/assessment.py`, `app/api/cabinet/assessment.py`, тесты `app/tests/assessment/*`, `docs/assessment.md` с инвариантами вместимости и очереди.

## 14. Риски и открытые вопросы

- Риск: advisory-ключ, вычисленный по-другому, не даст взаимной блокировки со старым приложением во время переключения. Мера: тот же текст ключа и тест с двумя соединениями.
- Риск: разница часовых поясов при проверке 2 часов. Мера: все сравнения в UTC, тесты Москвы.
- Риск: слишком крупный `sessions.ts` при переносе. Мера: делить по смыслу, но сохранять функции и контракты.
- Открытый вопрос: какую именно роль считать «управляющей ЦО» для каждого маршрута. Решается сверкой `requirePermission` в 20 файлах; вынести в отчёт, если права различаются.
- Открытый вопрос: нужен ли пересчёт очереди при удалении сбора. По умолчанию сохраняется поведение исходника.

## 15. Чек-лист покрытия

- Маршруты API (10): `GET /api/staff/assessment`, `POST /api/staff/assessment/session`, `POST /api/staff/assessment/session-delete`, `GET /api/staff/assessment/session/[id]`, `POST /api/staff/assessment/invite`, `POST /api/staff/assessment/reserve-invite`, `POST /api/staff/assessment/remind`, `POST /api/staff/assessment/notify-change`, `GET /api/cabinet/assessment`, `POST /api/cabinet/assessment/answer`.
- Публичные маршруты: нет.
- Страницы: `app/pages/staff/assessment/index.vue`, `app/pages/staff/assessment/session/[id].vue`, `app/pages/cabinet/assessment.vue`.
- Таблицы / enum: `assessment_sessions`, `assessment_invites`, `assessment_groups`, `assessment_members`, `assessment_experts`, `stages`, `applications`, `users`, enum `AssessmentAnswer`.
- Команды и callback-кнопки бота: уведомления о времени ведут в кабинет/Mini App; `ivc:` относится к собеседованиям (20).
- Задания worker: `materializeAssessmentReminders` (21).
- Скрипты: демо-сценарий ЦО (03).
- Тесты-источники: `lib/assessment/sessions.test.ts`, `slots.test.ts`, `day-booking.test.ts`, `reserve-queue.test.ts`, `capacity.test.ts`, `rules.test.ts`, `candidate.test.ts`.

## 16. Оценка

8–10 человеко-дней. Самое рискованное место — вместимость и транзакционные гонки.
