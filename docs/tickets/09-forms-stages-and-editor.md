# 09 — Этапы и вычисление их состояния, редактор анкеты, разделов, вопросов, критериев и маркеров

## 1. Цель и результат

В Python-версии работают: вычисление состояния этапов (`upcoming`/`open`/`closed`) по ручному режиму и датам, чтение текущего сезона с этапами (`GET /api/season`), управление этапами (`GET /api/staff/stages`, `POST /api/staff/stages/update`) с аудитом, а также редактор анкеты и оценки: загрузка данных редактора, разделы-шаги (включая флаг «домашнее задание»), вопросы с типами/форматами/длинами/вариантами, критерии со шкалой и расшифровками/индикаторами/примерами, маркеры, перестановка и удаление с защитой уже собранных ответов/баллов/заметок. Права `stages.manage` и `forms.manage`, тексты ошибок и аудит совпадают с исходником.

## 2. Источник в старом проекте

- Маршруты API:
  - `GET /api/season` — `server/api/season.get.ts`;
  - `GET /api/staff/stages` — `server/api/staff/stages.get.ts`;
  - `POST /api/staff/stages/update` — `server/api/staff/stages/update.post.ts`;
  - `GET /api/admin/forms` — `server/api/admin/forms.get.ts`;
  - `POST /api/admin/forms/section` — `server/api/admin/forms/section.post.ts`;
  - `POST /api/admin/forms/question` — `server/api/admin/forms/question.post.ts`;
  - `POST /api/admin/forms/criterion` — `server/api/admin/forms/criterion.post.ts`;
  - `POST /api/admin/forms/marker` — `server/api/admin/forms/marker.post.ts`;
  - `POST /api/admin/forms/move` — `server/api/admin/forms/move.post.ts`;
  - `POST /api/admin/forms/delete` — `server/api/admin/forms/delete.post.ts`.
  - Потребители домена (не входят в тикет): `GET /api/site` (`server/api/site.get.ts` — лендинг/контент, 24), `GET /api/staff/nav` (`server/api/staff/nav.get.ts` — навигация и `can.forms`/`can.stages`/состояния, 23/29), `POST /api/staff/stages/update` вызывает аудит `stage.update`; `materializeStageOpen` и напоминания — 21; `currentApplicationStage`/`stageState` в анкете — 10; `stageState` в оценках/собеседованиях/ЦО — 11–20; `/api/season` и лендинг — 27.
- Публичные HTTP-маршруты: не относятся (4 публичных маршрута вне `/api` — тикет 24; `GET /api/season` — API без авторизации).
- Серверные утилиты:
  - `server/utils/session.ts`: `requirePermission`, `requireUser`, `can` (05);
  - `server/utils/action.ts`: `defineAction` (04/05);
  - `server/utils/audit.ts`: `audit`;
  - `server/utils/season.ts`: `requireCurrentSeasonId` (404 `"Сезон ещё не заведён."`, используется формами);
  - `server/middleware/origin.ts` (05).
- Модули `lib`:
  - `lib/stages.ts`: `StageState`, `StageTiming`, `SeasonStage`, `CurrentSeason`, `stageState(stage, now)`, `currentSeason(now)`;
  - `lib/admin/forms.ts`: `loadEditor`, `renumberQuestions`, `saveSection`, `deleteSection`, `saveQuestion`, `deleteQuestion`, `itemTitle`, `move`, `saveCriterion`, `deleteCriterion`, `saveMarker`, `deleteMarker`, внутренние `usedOptions`, `ensureSection`, типы `QuestionInput`, `CriterionInput`, `Evaluated`;
  - `lib/admin/roles.ts` (тип `AdminResult = {ok:true} | {ok:false,message}` — используется как результат редактора; владелец 23, для 09 достаточно контракта);
  - `lib/applications/form.ts` — не используется редактором, но форматы `QuestionFormat` (`DIGITS`, `GROUP`, `PHONE`, `VK`, `TELEGRAM`) определены в enum и проверяются при сохранении вопроса (владелец 10);
  - `lib/permissions.ts`: ключи `forms.manage`, `stages.manage` (05).
- Таблицы и enum:
  - `seasons` (`id`, `slug`, `title`, `year`, `isCurrent`);
  - `stages` (`id`, `seasonId`, `kind`, `title`, `order`, `opensAt`, `closesAt`, `mode`, `description`, `createdAt`, `updatedAt`; уникальность `[seasonId, kind]`, индекс `[seasonId, order]`);
  - `form_sections` (`id`, `seasonId`, `stageKind`, `order`, `title`, `description`, `homework`, даты; уникальность `[seasonId, stageKind, title]`, индекс `[seasonId, stageKind, order]`);
  - `form_questions` (`id`, `seasonId`, `stageKind`, `order`, `section`, `type`, `label`, `help`, `required`, `options[]`, `maxLength`, `minLength`, `format`, даты; индекс `[seasonId, stageKind, order]`);
  - `criteria` (`id`, `seasonId`, `stageKind`, `order`, `title`, `badge`, `description`, `indicators`, `examples`, `maxScore`, `levels jsonb`; индекс `[seasonId, stageKind, order]`);
  - `markers` (`id`, `seasonId`, `stageKind`, `order`, `title`, `example`; индекс `[seasonId, stageKind, order]`);
  - `answers`, `review_scores`, `review_markers` (чтение для проверок удаления/вариантов/максимума);
  - `audit_logs`;
  - enum `StageKind` (`APPLICATION`, `HOMEWORK`, `ASSESSMENT`, `INTERVIEW`, `RESULTS`), `StageMode` (`AUTO`, `OPEN`, `CLOSED`), `QuestionType` (`SHORT_TEXT`, `LONG_TEXT`, `SINGLE_CHOICE`, `MULTI_CHOICE`, `URL`), `QuestionFormat` (`DIGITS`, `GROUP`, `PHONE`, `VK`, `TELEGRAM`).
- Страницы и компоненты (контракт; вёрстка — тикет 29, общие UI — 27):
  - `app/pages/staff/stages.vue`;
  - `app/pages/staff/admin/forms.vue`;
  - `app/pages/staff/admin/forms-preview.vue` (использует `FormWizard`/`FormQuestion`/`RichHelp` и `submitProblems` из тикета 10);
  - `app/components/admin/SectionForm.vue`, `QuestionForm.vue`, `CriterionForm.vue`, `Items.vue`;
  - `app/components/staff/AdminNav.vue`, `app/components/app/StageTimeline.vue`, `app/pages/cabinet/index.vue`, `app/pages/staff/all.vue` (потребители состояний/редактора);
  - `app/utils/moscow.ts`: `mskInputValue`, `mskFromInput` (преобразование дат для формы этапов).
- Бот / worker / скрипты:
  - бот: не относится (редактор и этапы меняются только через сайт);
  - worker: не реализует задания в 09; `materializeStageOpen()` (`lib/notifications/stage-open.ts`) и напоминания используют `stageState`/`currentSeason` и принадлежат тикету 21;
  - скрипты: DML-миграции (создание разделов из вопросов, маркеры из Excel, этап `ASSESSMENT`, seed сценария собеседования) воспроизводятся тикетом 03; `scripts/apply-portrait.ts` (критерии/маркеры/вопросы из таблиц) — тикет 03; собственных скриптов в 09 нет.
- Существующие тесты:
  - `lib/stages.test.ts`;
  - `lib/admin/forms.test.ts`;
  - косвенно `lib/applications/candidate.test.ts` (разделы-шаги используют `applicationSections`, владелец 10), `lib/applications/form.test.ts` (форматы ответов, владелец 10), `lib/admin/interview-guide.test.ts`/`quiz.test.ts`/`assessment-tasks` (другие редакторы, тикеты 19/25/14; используют те же права `forms.manage`, но не входят в 09).

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

**`stageState(stage, now = now())`** (чистая функция, используется всеми тикетами):
- `mode === "OPEN"` → `"open"` (ручной режим побеждает даты);
- `mode === "CLOSED"` → `"closed"`;
- `mode === "AUTO"`: если `opensAt == null` или `now < opensAt` → `"upcoming"`; иначе если `closesAt != null` и `now >= closesAt` → `"closed"`; иначе `"open"`.
- Границы: ровно в `opensAt` — `open`; ровно в `closesAt` — `closed`; без `closesAt` открытый этап не закрывается сам; без `opensAt` при AUTO — `upcoming`.
- Время — UTC naive в БД, сравнение с `now` в UTC; в UI ввод/вывод по Москве (`mskInputValue`/`mskFromInput`; см. 3.2).

**`currentSeason(now = now())`**:
- Найти сезон `isCurrent = true`; если нет — вернуть `null`.
- Вернуть `{ id, slug, title, year, stages: SeasonStage[] }`, где этапы отсортированы `order asc`, у каждого: `id`, `kind`, `title`, `order`, `opensAt`, `closesAt` (ISO/null), `state` (`stageState` на `now`). Поле `mode` в результате `currentSeason` отсутствует (оно читается только в `/api/staff/stages`).

**`GET /api/season`**
- Без авторизации; возвращает HTTP 200 `{ season: CurrentSeason | null }` (включая `stages` с вычисленными `state`; сериализация дат — ISO UTC как в Nuxt, тикет 04).

**`GET /api/staff/stages`**
- `requirePermission(event, "stages.manage")` (403 при отсутствии права/входа; для GET — ошибка h3, зафиксировать формат контрактным тестом). `mustChangePassword` проверяется в `requirePermission` («Сначала задайте свой пароль вместо временного.»).
- `currentSeason()`; если `null` → HTTP 200 `{ season: null }`.
- Дополнительно выбрать `stages` текущего сезона (`id`, `mode`, `description`) и смёржить по `id`.
- Ответ HTTP 200:
  ```
  { season: { title: string, stages: [
      { id, kind, title, order, opensAt, closesAt, state, mode, description }
  ] } }
  ```
  `mode` — из БД (или `"AUTO"` если не найдено), `description` — строка/null. Порядок — `order asc`.

**`POST /api/staff/stages/update`**
- `defineAction`; тело:
  - `stageId: string.min(1)`;
  - `opensAt`: строка ISO с offset (`z.string().datetime({offset:true, message:"Дата указана неверно."})`) или `null`;
  - `closesAt`: то же;
  - `mode: "AUTO" | "OPEN" | "CLOSED"`;
  - `description?: string.max(5000, "Текст не длиннее 5000 знаков.")` — необязательное (если не передано, поле не меняется; Prisma `undefined` игнорирует поле).
  Ошибка валидации — HTTP 200 `{ok:false,message}`; даты без offset (например `2026-11-01T09:00`) отклоняются сообщением «Дата указана неверно.»; `null` допустим для обеих дат.
- `requirePermission(event, "stages.manage")`.
- Преобразовать даты в `Date` (`new Date(opensAt)`), `null` если null. Проверка: если обе даты заданы и `closesAt <= opensAt` → HTTP 200 `{ok:false, message:"Этап должен закрываться позже, чем открывается."}` (без изменений/аудита).
- Найти `stages` по `id` (`title`, `opensAt`, `closesAt`, `mode`, `description`); нет → `{ok:false, message:"Этап не найден — обновите страницу."}`. Маршрут не проверяет, что этап принадлежит текущему сезону (обновит любой по id — сохранить поведение).
- `description`: если `body.description === undefined` — не менять (`undefined`); иначе `trim() || null` (пустая строка/пробелы → null).
- Обновить `stages` (`opensAt`, `closesAt`, `mode`, `description` при определённом значении).
- Аудит: `action:"stage.update"`, `actorId=actor.id`, `entityType:"stage"`, `entityId=stageId`, `meta={ title: before.title, before: { title, opensAt, closesAt, mode, description }, after: { opensAt, closesAt, mode, description } }` (`before` содержит ISO-строки/null; `after` — новые значения, `description` — новое значение/null/undefined? в исходнике `after.description` равен вычисленному `description`, т.е. `null` при очистке или `undefined` если не передано — в JSON `undefined` выпадает; в Python писать `after.description = null` при отсутствии/очистке или опускать ключ как в JSON.stringify; зафиксировать контрактным тестом), `ip`, `userAgent`.
- Ответ HTTP 200 `{ok:true, message:"«{before.title}» сохранён."}`. Аудит пишется после успешного update.

**`GET /api/admin/forms`**
- `requirePermission(event, "forms.manage")`; `requireCurrentSeasonId()` (если нет текущего сезона — ошибка 404 `"Сезон ещё не заведён."` в формате h3; зафиксировать тестом).
- `loadEditor(seasonId)` — 4 запроса:
  - `sections`: `form_sections` где `seasonId` и `stageKind = "APPLICATION"`, `order asc`, поля `id`, `title`, `description`, `homework` (порядок не включает `order`!);
  - `questions`: `form_questions` где `seasonId` и `stageKind = "APPLICATION"`, `order asc`, поля `id`, `section`, `type`, `label`, `help`, `required`, `options`, `maxLength`, `minLength`, `format`, `_count.answers` → переименовать в `answers: number`;
  - `criteria`: `criteria` где `seasonId`, `orderBy: [{stageKind: "asc"}, {order: "asc"}]`, поля `id`, `stageKind`, `title`, `badge`, `description`, `indicators`, `examples`, `maxScore`, `levels` (jsonb, приводится к `{score:number,text:string}[]`), `_count.scores` → `scores: number`;
  - `markers`: `markers` где `seasonId`, `orderBy` по `stageKind asc, order asc`, поля `id`, `stageKind`, `title`, `example`, `_count.notes` → `notes: number`.
  Сортировка `stageKind asc` использует порядок значений enum PostgreSQL (`APPLICATION`, `HOMEWORK`, `ASSESSMENT`, `INTERVIEW`, `RESULTS` в порядке определения), а не алфавит; в SQLAlchemy сортировать по позиции enum или явным `CASE`, чтобы совпадать с Prisma/PostgreSQL.
- Ответ HTTP 200 — объект `{ sections, questions, criteria, markers }` без обёртки. Аудит не пишется.

**`POST /api/admin/forms/section`**
- `defineAction`; тело:
  - `id?: string.min(1)`;
  - `title: string.max(60, "Название раздела — не длиннее 60 знаков.")`;
  - `description: string.max(1000, "Описание — не длиннее 1000 знаков.").nullable()`;
  - `homework: boolean.default(false)` (в zod `default(false)`; если поле не передано — false; при обновлении переданное/непереданное значение тоже становится false, т.к. default применяется до обработчика).
- `requirePermission("forms.manage")`; `requireCurrentSeasonId()`.
- `saveSection(seasonId, input)`:
  - `title = trim`; пусто → `{ok:false, message:"Назовите раздел."}`; `homework = input.homework ?? false`; `description = trim || null`;
  - найти раздел-двойник по уникальному `(seasonId, "APPLICATION", title)`; если найден и `id` не совпадает (или создаётся новый) → `{ok:false, message:"Раздел «{title}» уже есть — выберите другое название."}`;
  - если `id`:
    - найти `form_sections` где `id` и `seasonId`; нет → `{ok:false, message:"Раздел не найден — обновите страницу."}`;
    - в одной транзакции: `UPDATE form_questions SET section = :title WHERE seasonId = :s AND stageKind = 'APPLICATION' AND section = :currentTitle` (переименование переносит все вопросы), затем `UPDATE form_sections SET title = :title, description = :description, homework = :homework WHERE id = :id` (порядок `order` не меняется);
    - `{ok:true}`;
  - если новый: `max(order)` по `form_sections` где `seasonId, stageKind APPLICATION` (`null` → 1), вставить с `stageKind = "APPLICATION"`, `order = max + 1`, `title`, `description`, `homework`; `{ok:true}`.
- Маршрут: при `!result.ok` вернуть `result`; иначе аудит `action:"form.section"`, `actorId`, `entityType:"section"`, `entityId: body.id` (для нового `undefined` → в БД `null`; сохранить `entityId=null`), `meta:{ title: body.title, homework: body.homework }`, `ip`, `userAgent`; ответ `{ok:true, message:"Раздел сохранён."}`.
- Примечание: `homework` можно поставить/снять у любого раздела APPLICATION; при сохранении вопроса в несуществующий раздел `ensureSection` создаёт раздел с `homework=false` и `order = max+1`, без описания.

**`POST /api/admin/forms/question`**
- `defineAction`; тело:
  - `id?: string.min(1)`;
  - `section: string.max(60)` (может быть пустым/пробельным — тогда `"Вопросы"`);
  - `type: "SHORT_TEXT" | "LONG_TEXT" | "SINGLE_CHOICE" | "MULTI_CHOICE" | "URL"`;
  - `label: string.max(300)`;
  - `help: string.max(5000, "Подсказка — не длиннее 5000 знаков.").nullable()`; (обязательное поле в схеме — `null` допустим, отсутствие — ошибка zod, зафиксировать);
  - `required: boolean`;
  - `options: array(string.max(100)).max(20)` (обязательное массив; для не-choice игнорируется);
  - `maxLength: integer.min(10).max(10000).nullable()` (обязательное; для choice игнорируется);
  - `minLength?: integer.min(1).max(10000).nullable()` (необязательное);
  - `format?: "DIGITS" | "GROUP" | "PHONE" | "VK" | "TELEGRAM" | null` (необязательное).
- `requirePermission("forms.manage")`; `requireCurrentSeasonId()`.
- `saveQuestion(seasonId, input)`:
  1. `label = trim`; пусто → `{ok:false, message:"Напишите сам вопрос."}`.
  2. `format = input.format ?? null`; если `format` задан и `type !== "SHORT_TEXT"` → `{ok:false, message:"Формат бывает только у вопроса «строка»."}`.
  3. `minLength = CHOICE.includes(type) ? null : (input.minLength ?? null)`; если `minLength !== null` и (`!integer` или `<1`) → `{ok:false, message:"Минимум — целое число знаков больше нуля, или пусто."}`; если `minLength !== null && maxLength !== null && minLength > maxLength` → `{ok:false, message:"Минимум {minLength} больше максимума {maxLength} — так ответить не получится."}`.
  4. `options = [...new Set(input.options.map(trim).filter(Boolean))]`; если `CHOICE.includes(type)` и `options.length < 2` → `{ok:false, message:"Для выбора нужно хотя бы два варианта."}`.
  5. `data = { section: input.section.trim() || "Вопросы", type, label, help: input.help?.trim() || null, required, options: CHOICE.includes(type) ? options : [], maxLength: CHOICE.includes(type) ? null : input.maxLength, minLength, format }`.
  6. `ensureSection(seasonId, data.section)`: найти `form_sections` по `(seasonId, "APPLICATION", title)`; если нет — создать в конце (`order = max+1`, `description=null`, `homework=false`). Заголовок раздела НЕ обрезается в `data.section` (trim уже сделан; регистр сохраняется).
  7. Если `id`:
     - найти `form_questions` где `id` и `seasonId` с `_count.answers`, `type`, `format`, `section`; нет → `{ok:false, message:"Вопрос не найден — обновите страницу."}`;
     - если `answers > 0`:
       - `current.type !== input.type` → `{ok:false, message:"На вопрос уже отвечали — тип ответа менять нельзя. Создайте новый вопрос."}`;
       - `(current.format ?? null) !== format` → `{ok:false, message:"На вопрос уже отвечали — формат менять нельзя: старые ответы ему не подойдут."}`;
       - если `CHOICE.includes(input.type)`: собрать использованные варианты из `answers` (`value` JSON: массив строк или строка; привести каждый элемент к строке, Set); `removed = used.filter(option => option && !options.includes(option))`; если непусто → `{ok:false, message:"Вариант «{removed[0]}» уже выбирали — убрать его нельзя."}`;
     - `UPDATE form_questions SET ...data WHERE id = :id`;
     - если `current.section !== data.section` — `renumberQuestions(seasonId)` (пересчёт сквозного порядка с учётом нового раздела);
     - `{ok:true}` (остальные поля, включая `label`, `help`, `required`, `options` без удаления использованных, менять можно; `minLength`/`maxLength` можно менять).
  8. Если новый: `max(order)` по `form_questions` где seasonId/stageKind APPLICATION (null → 1); вставить с `stageKind = "APPLICATION"`, `order = max+1`, затем `renumberQuestions(seasonId)`; `{ok:true}`.
- `renumberQuestions(seasonId)`:
  - выбрать `form_sections` (`title`, `order`) и `form_questions` (`id`, `section`, `order`) для seasonId/APPLICATION;
  - `rank = { section.title: section.order }`;
  - отсортировать вопросы по `(rank.get(section) ?? Infinity)`, затем по текущему `order` (стабильно; при равенстве сохранять исходный порядок выборки — в Prisma порядок выборки без orderBy не гарантирован; для детерминизма сортировать по `(rank, order, id)`? В исходнике `findMany` без orderBy, потом `.sort` по `rank || a.order - b.order`; при равенстве порядок не определён. В Python выбрать с `ORDER BY "order" ASC` и применять стабильную сортировку по ключу — это даст воспроизводимый результат, совпадающий с типичным поведением; зафиксировать тестом);
  - вопросы без раздела в таблице (`rank` отсутствует) получают `Infinity` и идут в конце;
  - в одной транзакции обновить `order = index + 1` для каждого вопроса.
- Маршрут: при `!result.ok` вернуть `result`; иначе аудит `action:"form.question"`, `entityType:"question"`, `entityId: body.id ?? null`, `meta:{ label: body.label, format: body.format ?? null, minLength: body.minLength ?? null }`, `ip`, `userAgent`; ответ `{ok:true, message:"Вопрос сохранён."}`.

**`POST /api/admin/forms/move`**
- Тело: `{ kind: "question" | "criterion" | "marker" | "section", id: string.min(1), direction: -1 | 1 }` (zod union литералов -1/1; иные значения — ошибка валидации 200).
- `requirePermission("forms.manage")` (requireCurrentSeasonId не вызывается; `move` работает по `id` любой записи).
- `move(kind, id, direction)`:
  - выбрать таблицу по `kind` (`form_questions`, `criteria`, `markers`, `form_sections`);
  - найти запись по `id`: `id`, `seasonId`, `stageKind`, `order`, а для `question` — ещё `section`; нет → `{ok:false, message:"Не найдено — обновите страницу."}`;
  - выбрать соседей (siblings): `WHERE seasonId = item.seasonId AND stageKind = item.stageKind` (+ для question `AND section = item.section`), `ORDER BY order ASC`, поля `id`, `order`;
  - найти индекс `id`; `other = siblings[index + direction]`; если соседа нет (крайний/единственный) → `{ok:true}` без изменений (в исходнике `direction` всегда ±1; `index` всегда найден);
  - переставить `reordered = [...siblings]`, поменять местами `index` и `index + direction`;
  - `slots = siblings.map(order).sort((a,b)=>a-b)` (учитывает возможные дыры/повторы);
  - в одной транзакции обновить каждую запись: для `question` — `order = slots[position]` (сохраняет номера слотов, затем `renumberQuestions` выровняет); для `section`, `criterion`, `marker` — `order = position + 1`;
  - если `kind === "section"` или `"question"` — `renumberQuestions(item.seasonId)` (для section порядок вопросов пересобирается по новому порядку разделов; для question — по разделам и новым слотам);
  - `{ok:true}`.
  - Следствия: вопрос двигается только внутри своего раздела (соседи фильтруются по `section`; на границе раздела — no-op); критерии/маркеры меняются местами только среди своего `stageKind`; разделы — среди APPLICATION.
- Маршрут: при `!result.ok` вернуть; иначе аудит `action:"form.move"`, `entityType: kind`, `entityId: id`, `meta:{ title: await itemTitle(kind, id), direction }` (`itemTitle` уже после перемещения; для question — `label`, criterion/marker/section — `title`; если запись исчезла — `null`), `ip`, `userAgent`; ответ `{ok:true}`.

**`POST /api/admin/forms/delete`**
- Тело: `{ kind: "question" | "criterion" | "marker" | "section", id: string.min(1) }`.
- `requirePermission("forms.manage")`; маршрут читает `title = await itemTitle(kind, id)` ДО удаления (для несуществующей записи — `null`).
- Удаление:
  - `section` → `deleteSection(requireCurrentSeasonId(), id)`:
    - найти `form_sections` где `id` и `seasonId`; нет → `{ok:false, message:"Раздел не найден."}`;
    - `count(form_questions where seasonId, stageKind APPLICATION, section = section.title)`; если `>0` → `{ok:false, message:"В разделе вопросов: {N}. Перенесите их в другой раздел или удалите — потом удалите раздел."}`;
    - удалить раздел; `{ok:true}`.
  - `question` → `deleteQuestion(requireCurrentSeasonId(), id)`:
    - найти `form_questions` где `id` и `seasonId` с `_count.answers`; нет → `{ok:false, message:"Вопрос не найден."}`;
    - если `answers > 0` → `{ok:false, message:"На вопрос уже отвечали — удалить его нельзя, иначе пропадут ответы. Его можно сделать необязательным."}` (текст «На вопрос…»; в исходнике именно `"На вопрос уже отвечали — удалить его нельзя, иначе пропадут ответы. Его можно сделать необязательным."`);
    - удалить; `{ok:true}`.
  - `criterion` → `deleteCriterion(id)`:
    - `count(review_scores where criterionId = id)`; `>0` → `{ok:false, message:"По критерию уже ставили баллы — удалить его нельзя."}`;
    - удалить (`delete`); если записи нет/ошибка Prisma — исходник ловит `.catch(() => null)` и возвращает `{ok:true}` (т.е. удаление несуществующего критерия даёт `ok:true`); сохранить это поведение или зафиксировать тестом.
  - `marker` → `deleteMarker(id)`: `count(review_markers where markerId = id)`; `>0` → `{ok:false, message:"По маркеру уже писали заметки — удалить его нельзя."}`; иначе удалить (ошибку/отсутствие игнорировать) → `{ok:true}`.
- Маршрут: при `!result.ok` вернуть; иначе аудит `action: "form.{kind}_delete"` (`form.section_delete`, `form.question_delete`, `form.criterion_delete`, `form.marker_delete`), `entityType: body.kind`, `entityId: body.id`, `meta:{ title }` (title из до-удаления), `ip`, `userAgent`; ответ `{ok:true}`.

**`POST /api/admin/forms/criterion`**
- Тело:
  - `id?: string.min(1)`;
  - `stage: "APPLICATION" | "HOMEWORK" | "ASSESSMENT" | "INTERVIEW"` (без RESULTS; `z.enum(["APPLICATION","HOMEWORK","ASSESSMENT","INTERVIEW"])`);
  - `title: string.max(100)`;
  - `badge: string.max(40).nullable()`;
  - `description: string.max(1000).nullable().default(null)`;
  - `indicators: string.max(3000).nullable().default(null)`;
  - `examples: string.max(5000).nullable().default(null)`;
  - `maxScore: integer` (в схеме без min/max; проверка в сервисе);
  - `levels: array({score: integer, text: string.max(1500)}).max(11)`.
- `requirePermission("forms.manage")`; `requireCurrentSeasonId()`.
- `saveCriterion(seasonId, input)`:
  1. `title = trim`; пусто → `"Назовите критерий."`;
  2. `!Number.isInteger(maxScore) || maxScore < 1 || maxScore > 10` → `"Шкала — от 0 до числа от 1 до 10."`;
  3. `levels = input.levels.map(trim text).filter(text непустой && integer score 0..maxScore).sort(score asc)` (дубли баллов не удаляются — как в исходнике; вне шкалы/пустые отбрасываются);
  4. `description = trim || null`; если длина `>1000` → `"Описание — до 1000 знаков."`; `indicators = trim || null`, `>3000` → `"Индикаторы — до 3000 знаков."`; `examples = trim || null`, `>5000` → `"Примеры — до 5000 знаков."` (схема уже ограничивает max, но сервис тоже проверяет; для Unicode-длины JS `.length` — UTF-16 code units; в Python `len()` по код-поинтам может отличаться для эмодзи — зафиксировать/учесть в контрактных тестах, см. риски);
  5. `data = { title, badge: trim || null, description, indicators, examples, maxScore, levels }`;
  6. если `id`:
     - `top = MAX(review_scores.score) WHERE criterionId = id` (null → 0); если `top > maxScore` → `{ok:false, message:"Уже стоит балл {top} — шкалу нельзя сделать меньше."}`;
     - обновить `criteria` по `id` полями `data` (поле `stageKind` не меняется! `stage` при обновлении игнорируется; `seasonId` не проверяется — сохранить);
     - `{ok:true}`;
  7. если новый: `max(order)` по `criteria` где seasonId/stageKind=stage; вставить с `seasonId`, `stageKind: stage`, `order = max+1`, `data`; `{ok:true}`.
- Маршрут: при `!result.ok` вернуть; иначе аудит `action:"form.criterion"`, `entityType:"criterion"`, `entityId: body.id ?? null`, `meta:{ stage: body.stage, title: body.title, maxScore: body.maxScore }`, `ip`, `userAgent`; ответ `{ok:true, message:"Критерий сохранён."}`.

**`POST /api/admin/forms/marker`**
- Тело: `{ id?: string.min(1), stage: enum(4 этапа), title: string.max(100), example: string.max(500).nullable() }`.
- `requirePermission("forms.manage")`; `requireCurrentSeasonId()`.
- `saveMarker(seasonId, input)`: `title = trim`; пусто → `"Назовите маркер."`; `data = { title, example: trim || null }`; если `id` — обновить `markers` по `id` (`data`; без проверки season/stage); иначе `max(order)` по `(seasonId, stageKind=stage)` + 1, вставить с `seasonId`, `stageKind: stage`, `order`; `{ok:true}`. Аудит `action:"form.marker"`, `entityType:"marker"`, `entityId: body.id ?? null`, `meta:{ stage: body.stage, title: body.title }`; ответ `{ok:true, message:"Маркер сохранён."}`.

**Общее для редактора**: все маршруты `POST /api/admin/forms/*` и `POST /api/staff/stages/update` — через `defineAction`; чужой Origin → 403 (05); невалидный JSON-тело читается как `{}` → ошибка zod; неизвестные ключи zod отбрасывает.

### 3.2 Выход и ошибки

- `defineAction`-маршруты: ошибка валидации — HTTP 200 `{ok:false, message}` (первый issue zod; для кастомных сообщений — русские тексты выше); `ForbiddenError` — HTTP 403 `{ok:false, message}`; непредвиденная ошибка — HTTP 500 `{ok:false, message:"Не получилось. Попробуйте ещё раз или обновите страницу."}` + лог.
- Бизнес-отказы редактора/этапов — HTTP 200 `{ok:false, message}` с точными текстами из 3.1; GET-маршруты при отсутствии права/текущего сезона — ошибка h3 (403/404) с `statusMessage`, формат зафиксировать контрактным тестом (04/05).
- Даты в JSON: `GET /api/season`, `GET /api/staff/stages` отдают ISO-строки UTC (как Nuxt); `POST /api/staff/stages/update` принимает ISO с offset (`2026-11-01T09:00:00.000Z` или `+03:00`); `null` для пустых дат. В форме `/staff/stages` даты вводятся/показываются по Москве через `mskInputValue`/`mskFromInput`: `2026-10-15T23:59` → `new Date(new TZDate(2026,9,15,23,59,"Europe/Moscow").getTime()).toISOString()` (в Python — `zoneinfo.ZoneInfo("Europe/Moscow")`, затем UTC naive/ISO); обратное преобразование — формат `yyyy-MM-dd'T'HH:mm` по Москве.
- `GET /api/admin/forms` возвращает голый объект редактора (без `{data}`/`{ok}`); `GET /api/season` — `{season}`; `GET /api/staff/stages` — `{season:{title,stages}}`.
- `POST /api/staff/stages/update` успех — `{ok:true, message:"«{title}» сохранён."}`; форма ответа редактора — `{ok:true, message}` или `{ok:true}` (delete/move — без message).

### 3.3 Права и условия доступа

- `GET /api/season` — без авторизации (публичный API; лендинг и кабинеты).
- `GET /api/staff/stages`, `POST /api/staff/stages/update` — `requirePermission("stages.manage")`; владелец обходит (05); заблокированный не имеет сессии; `mustChangePassword` → 403 «Сначала задайте свой пароль вместо временного.».
- `GET /api/admin/forms`, все `POST /api/admin/forms/*` — `requirePermission("forms.manage")`; то же про владельца/блокировку/`mustChangePassword`.
- `requireCurrentSeasonId()` для форм (кроме `move`, где не вызывается): нет текущего сезона → 404 `"Сезон ещё не заведён."`; для `delete`/`saveQuestion`/`saveSection` вызывается внутри после проверки права; `POST /api/admin/forms/move` и `marker`/`criterion` обновление по `id` не проверяют сезон (кроме создания criterion/marker, где нужен seasonId) — сохранить.
- `homework`-флаг раздела доступен только с `forms.manage`; изменение этапов — только `stages.manage`; права не смешиваются (`forms.manage` не даёт менять этапы и наоборот).
- Все изменения этапов и редактора пишутся в аудит (см. 3.4); GET — без аудита.

### 3.4 Побочные эффекты и аудит

- `stage.update`: обновление `stages`; аудит `action:"stage.update"`, `actorId`, `entityType:"stage"`, `entityId`, `meta:{title, before:{title,opensAt,closesAt,mode,description}, after:{opensAt,closesAt,mode,description}}`, `ip`, `userAgent`.
- `form.section`: вставка/обновление `form_sections`; при переименовании — массовое обновление `form_questions.section` в той же транзакции; аудит `action:"form.section"`, `entityType:"section"`, `entityId` (id или null для нового), `meta:{title,homework}`.
- `form.question`: вставка/обновление `form_questions`, при необходимости создание раздела (`ensureSection`), пересчёт `order` всех вопросов сезона при новом вопросе/смене раздела; аудит `action:"form.question"`, `entityType:"question"`, `entityId`, `meta:{label,format,minLength}`.
- `form.move`: обновление `order` siblings + `renumberQuestions` для section/question; аудит `action:"form.move"`, `entityType:kind`, `entityId`, `meta:{title,direction}`.
- `form.delete`: удаление раздела/вопроса/критерия/маркера; аудит `action:"form.{kind}_delete"`, `entityType:kind`, `entityId`, `meta:{title}`.
- `form.criterion`: вставка/обновление `criteria`; аудит `action:"form.criterion"`, `entityType:"criterion"`, `entityId`, `meta:{stage,title,maxScore}`.
- `form.marker`: вставка/обновление `markers`; аудит `action:"form.marker"`, `entityType:"marker"`, `entityId`, `meta:{stage,title}`.
- Все `audit` пишут `actorId` из `requirePermission`, `ip` (первый `x-forwarded-for` или IP запроса) и `userAgent` (заголовок) через `server/utils/audit.ts`.
- Уведомления/очередь доставок в 09 не создаются; worker-задачи не запускаются (изменение этапов становится видно `materializeStageOpen`/напоминаниям тикета 21 при следующем проходе по БД).

## 4. Входит в объём

1. Чистый домен этапов: `stage_state`, `current_season`, `current_season_id` (404), расчёт границ и ручных режимов.
2. `GET /api/season` и маршруты `GET /api/staff/stages`, `POST /api/staff/stages/update` с валидацией дат, суммированием `mode/description`, аудитом `stage.update`.
3. Полный перенос `lib/admin/forms.ts`: загрузка редактора, разделы (включая переименование с переносом вопросов и `homework`), вопросы (типы/форматы/длины/варианты/защита ответов), критерии (шкала/уровни/индикаторы/примеры/защита баллов), маркеры (защита заметок), перестановка с пересчётом порядка, удаление, `itemTitle`.
4. Маршруты `GET /api/admin/forms`, `POST section|question|criterion|marker|move|delete` с правами `forms.manage` и аудитом.
5. Поддержка дат по Москве в контракте (форма/API совместимость с `mskInputValue`/`mskFromInput`).
6. Тесты модульные (перенос `stages.test.ts`, `forms.test.ts` и новые), интеграционные, контрактные, гонки/порядок.

## 5. Не входит в объём

- Анкета кандидата (ответы, черновик, отправка, подстановка из знакомства, ДЗ как сдача) — тикет 10; 09 только хранит вопросы/разделы и их порядок.
- Оценка, баллы, маркеры, заметки, история оценок — тикет 11; 09 только читает `review_scores`/`review_markers` для запретов.
- Решения, публикация, итоги, резерв, выгрузки — тикет 12.
- Другие редакторы с правом `forms.manage`: сценарий собеседования (`/api/admin/interview-guide` — 19), задания ЦО (`/api/admin/assessment-tasks` — 14), тест про ША (`/api/admin/quiz` — 25); их маршруты/таблицы не входят в 09.
- Настройка/генерация уведомлений об открытии этапов и напоминаний — тикет 21 (`materializeStageOpen`, `materializeApplicationDeadline`).
- Вёрстка страниц `/staff/stages`, `/staff/admin/forms`, `/staff/admin/forms-preview`, компонентов `admin/*`, `FormWizard`/`FormQuestion`/`RichHelp`, лендинг/лента этапов — тикеты 27/28/29 (в 09 — контракты и требования).
- Сезон/лендинг/контент (`GET /api/site`, `SiteContent`, `SiteImage`) — тикет 24; `/api/staff/nav` — тикет 23/29 (использует `currentSeason` из 09).
- DML Prisma-миграций (разделы, маркеры, этап ASSESSMENT, seed guide) — тикет 03; baseline-схема — тикет 02.
- Скрипты `apply-portrait`, `co-reopen-cant`, `demo-reset` — тикеты 03/14.

## 6. Зависимости

- Требует:
  - **01** — каркас репозитория, Python-пакет, тесты;
  - **02** — модели/таблицы `seasons`, `stages`, `form_sections`, `form_questions`, `criteria`, `markers`, `answers`, `review_scores`, `review_markers`, `audit_logs`, enum `StageKind`, `StageMode`, `QuestionType`, `QuestionFormat`;
  - **03** — DML миграций `20261008114021_form_sections` (создание разделов из вопросов, `minLength=200` для обязательных LONG_TEXT), `20261008123644_assessment_stage` (этап ASSESSMENT, сдвиг order), `20261008170044_excel_markers` (маркеры ДЗ/собеса/удаление «Использование ГПТ»), `20261010005932_interview_guide_seed` (19, не 09, но в общем сиде), а также сид критериев/маркеров/вопросов; без них редактор на восстановленной базе покажет пустые/неверные данные;
  - **04** — Unit of Work/транзакции, `defineAction`, ошибки, сериализация дат, request meta, форматирование ISO;
  - **05** — `requirePermission`, `can`, аудит (`writeAudit`/`audit`), Origin для POST, формат GET-ошибок.
- Даёт другим тикетам:
  - **10** — `stage_state`, `current_season`, `current_season_id`, `current_application_stage` использует `stage_state`; вопросы/разделы/критерии/маркеры — источник для анкеты и подстановки; `applicationSections` (10) читает `form_sections`;
  - **11** — этапы оценки, критерии/маркеры/уровни для оценок; 11 читает `criteria`/`markers`, созданные 09;
  - **12–20** — `stage_state`/`current_season` для решений, ЦО, собеседований, приглашений; `required`/`minLength` и т. д. из вопросов (10);
  - **21** — `current_season`/`stage_state` для `materializeStageOpen`/напоминаний о дедлайнах (21 читает модели и использует 09);
  - **23/29** — `GET /api/staff/nav` и редактор/страницы используют `current_season` и API 09;
  - **24** — `GET /api/site` использует `current_season` (24 зависит от 09);
  - **27** — лендинг/StageTimeline/types `StageState` (27/28);
  - **30** — контрактные тесты этапов/редактора и сверка DML.
- Циклов нет: 09 зависит только от 01–05; все перечисленные потребители идут после 09. `21` не должен импортировать редактор обратно (только `current_season`/модели).

## 7. Пошаговый план реализации

Пути — предлагаемая раскладка `app/` (см. 01/04).

1. `app/domain/stages.py` — `StageState`, `StageTiming`, `SeasonStage`, `CurrentSeason`, `stage_state(stage, now=None)`, `current_season(now=None)`, `require_current_season_id()` (404 `"Сезон ещё не заведён."`), при необходимости `current_application_stage` вынести в 10 (в 10 использует `stage_state`).
   - Для `current_season`: SQLAlchemy выбрать сезон `isCurrent = true` с этапами, отсортированными `order ASC`; преобразовать даты в naive UTC/ISO по правилам 04; `mode` исключить из объекта `SeasonStage`; при отсутствии сезона вернуть `None`.
2. `app/api/schemas/stages.py` — Pydantic-модели:
   - `StageUpdateIn`: `stageId: str` (`min_length=1`), `opensAt: datetime | None` с проверкой offset (принимать только строку с offset; в Pydantic использовать кастомный валидатор/`AwareDatetime`, но принимать и `null`; сообщение `"Дата указана неверно."`), `closesAt`, `mode: Literal["AUTO","OPEN","CLOSED"]`, `description: str | None` max 5000 с сообщением `"Текст не длиннее 5000 знаков."` и различением «поле отсутствует» / «null»/«строка» (использовать `model_fields_set`, чтобы не затирать description при отсутствии).
   - Учесть, что zod `.optional()` принимает отсутствие, но не `null`; `.nullable()` принимает `null`. `description` в исходнике `.optional()` без `.nullable()` — `null` недопустим (ошибка валидации); в Pydantic сделать `str | None` только если `None` не приходит, иначе добавить проверку `None` → ошибка (зафиксировать контрактным тестом).
3. `app/api/routers/stages.py`:
   - `GET /api/season` (без авторизации) → `{"season": serialize_current_season(...)}`;
   - `GET /api/staff/stages`: `require_permission("stages.manage")`; `current_season()`; если `None` → `{"season": None}`; иначе догрузить `mode`, `description` этапов текущего сезона и вернуть объект по 3.1;
   - `POST /api/staff/stages/update`: `define_action`, `require_permission("stages.manage")`, проверки `closesAt > opensAt`, поиск этапа, `description`, обновление, аудит `stage.update` (метаданные с ISO-строками), ответ.
4. `app/domain/forms/editor.py` — перенос `lib/admin/forms.ts`:
   - константы `CHOICE = ("SINGLE_CHOICE","MULTI_CHOICE")`, `EVALUATED_STAGES = ("APPLICATION","HOMEWORK","ASSESSMENT","INTERVIEW")`;
   - `load_editor(season_id)`: 4 запроса; для criteria `levels` jsonb парсить/сериализовать как список; сортировка criteria/markers по позиции enum `stage_kind` (SQL `CASE stage_kind WHEN 'APPLICATION' THEN 1 ...` или SQLAlchemy enum order), затем `order`; `_count.answers/scores/notes` через `COUNT`/подзапросы или отдельные count-запросы;
   - `used_options(question_id)` — собрать значения `answers.value` (JSON): если список — элементы, иначе одно значение; привести к строкам; Set;
   - `ensure_section(season_id, title)` — найти по `(seasonId, "APPLICATION", title)`; если нет — `order = max(order)+1`, `description=None`, `homework=False`; вернуть;
   - `renumber_questions(season_id)` — выбрать разделы/вопросы APPLICATION; `rank`; стабильная сортировка по `(rank.get(section, inf), order, id?)` — для совпадения с исходником использовать `(rank, order)` и исходный порядок выборки `ORDER BY order ASC, id ASC`; обновить `order = index+1` в одной транзакции; если вопросов нет — ничего не делать (в исходнике `$transaction([])` безопасен);
   - `save_section`, `delete_section`, `save_question`, `delete_question`, `item_title`, `move`, `save_criterion`, `delete_criterion`, `save_marker`, `delete_marker` с точными проверками/сообщениями 3.1 и возвратом `{ok:true}`/`{ok:false,message}` (или dataclass-результатом). Для `move` динамически выбрать модель по `kind`; для section/question после перестановки вызвать `renumber_questions`; для criterion/marker — `order=position+1`;
   - длины строк: использовать `len()` по код-поинтам (в Python) — при расхождении с JS UTF-16 для эмодзи в `help`/`label`/`description`/`examples`/`indicators`/`levels.text`/`options` проверить контрактным тестом; при необходимости реализовать `js_len(s) = len(s.encode("utf-16-le")) // 2` и обрезать/валидировать по нему, чтобы совпадать с zod; зафиксировать решение в открытых вопросах/тестах.
5. `app/api/schemas/forms.py` — Pydantic-схемы:
   - `SectionIn`, `QuestionIn`, `CriterionIn`, `MarkerIn`, `MoveIn`, `DeleteIn` с ограничениями/сообщениями zod (title max 60/100/300/40, description max 1000, help max 5000, options array max 20/string max 100, maxLength 10..10000 nullable, minLength 1..10000 nullable optional, levels max 11/text max 1500, example max 500, indicator/examples);
   - для `QuestionIn.help`/`options`/`maxLength`/`required` обязательность как в zod (отсутствие → ошибка; `null` допустим только там, где `.nullable()`); `section`/`label` могут быть пустыми строками (бизнес-проверка позже); `CriterionIn.badge` `.nullable()` обязателен? В zod `badge: z.string().max(40).nullable()` — поле обязательное, `null` допустим; `description/indicators/examples` имеют `.nullable().default(null)` — отсутствие = null; `section.description` `.nullable()` обязательное; `homework` default false.
6. `app/api/routers/admin_forms.py`:
   - `GET /api/admin/forms` — `require_permission("forms.manage")`, `require_current_season_id`, `load_editor`;
   - `POST section`/`question`/`criterion`/`marker`/`move`/`delete` — `define_action`, `require_permission`, для section/question/criterion/marker/delete — `require_current_season_id()` (порядок как в исходнике: сначала permission, затем season; для move — без season; для delete — `title=item_title` до удаления), вызов сервиса, аудит с точными action/meta, ответ.
7. Подключить роутеры в `app/main.py`; убедиться, что `/api/season` доступен без сессии, а все POST проходят Origin (05).
8. UI-слой (контракт для 29):
   - страница `/staff/stages` вызывает `GET /api/staff/stages`, формы с датами `UiDateTime` (значения по Москве), режим `AUTO/OPEN/CLOSED` радио, `description` (textarea maxlength 5000; подсказки для HOMEWORK/ASSESSMENT), `POST /api/staff/stages/update` с ISO из `mskFromInput`, после успеха обновляет `GET /api/staff/stages` и `staff-nav`; состояния `savingId`, `UiNotice` с ответом;
   - страница `/staff/admin/forms` вкладки «Анкета», «Оценка анкеты», «Оценка ДЗ», «Оценка ЦО», «Оценка собеседования»; группы вопросов по разделам со сквозной нумерацией; `AdminSectionForm`/`AdminQuestionForm`/`AdminCriterionForm`/`Items`; кнопки вверх/вниз/редактировать/удалить с `aria-label` и disabled при крайних/запрещённых (ответы/баллы/заметки); ссылка «Посмотреть как кандидат» → `/staff/admin/forms-preview`; предпросмотр использует `FormWizard`/`FormQuestion`/`submitProblems` (10) и ничего не сохраняет;
   - реализация вёрстки — тикет 29 (общие компоненты/токены — 27), данные — из API 09.
9. Тесты по разделу 11; контрактные сценарии старый Nuxt ↔ новый FastAPI (включая `GET /api/season`, `stages`, формы).

## 8. Схема данных и Alembic

Изменения схемы не требуются. Все объекты входят в baseline тикета 02:
- таблицы `"seasons"`, `"stages"` (enum `"StageKind"`, `"StageMode"`, уникальность `"stages_seasonId_kind_key"`, индекс `"stages_seasonId_order_idx"`), `"form_sections"` (уникальность `"form_sections_seasonId_stageKind_title_key"`, индекс `"form_sections_seasonId_stageKind_order_idx"`), `"form_questions"` (индекс `"form_questions_seasonId_stageKind_order_idx"`), `"criteria"` (индекс `"criteria_seasonId_stageKind_order_idx"`), `"markers"` (индекс `"markers_seasonId_stageKind_order_idx"`), `"answers"`, `"review_scores"`, `"review_markers"`, `"audit_logs"`;
- enum `"StageKind"` (5 значений), `"StageMode"`, `"QuestionType"`, `"QuestionFormat"`;
- поля из миграций `20261008114021_form_sections` (`format`, `minLength`, таблица разделов), `20261016115648_section_homework` (`homework`), `20261016162456_criterion_indicators` (`indicators`), `20261016211032_criterion_examples` (`examples`), `20261008123644_assessment_stage` (DML, не схема) — все присутствуют в итоговой Prisma-схеме и baseline 02.
DML 7 миграций (в части 09: `form_sections`, `assessment_stage`, `excel_markers`, а также `interview_guide_seed` — тикет 19) воспроизводится тикетом 03 и проверяется сверкой строк; в этом тикете ревизий Alembic нет. `updatedAt` при обновлениях выставляет Python-слой (правило 02/04), даты — `TIMESTAMP(3)` naive UTC.

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- `POST /api/staff/stages/update`: одно обновление `stages` + отдельная запись аудита (в исходнике не в транзакции; в Python рекомендуется объединить в одну транзакцию — аудит не запишется при откате; наблюдаемый результат тот же). Блокировок нет; последняя запись побеждает. Повторный идентичный запрос идемпотентен по данным, но каждый раз пишет новую запись аудита (сохранить).
- `saveSection`:
  - переименование: `UPDATE form_questions` + `UPDATE form_sections` в одной транзакции (`db.$transaction([...])` в исходнике) — обязательно сохранить атомарность, иначе вопросы останутся со старым названием раздела и потеряют связь с разделом в UI;
  - создание: проверка дубликата `SELECT`, затем `INSERT`; гонка двух одновременных creates с одинаковым `title` — один успех, второй получит `IntegrityError` на `form_sections_seasonId_stageKind_title_key` (в исходнике не обрабатывается → 500 через `defineAction`); рекомендуется перехватить и вернуть `{ok:false, message:"Раздел «{title}» уже есть — выберите другое название."}` (не меняет последовательный контракт); проверить в тесте гонки.
- `saveQuestion`:
  - обновление существующего вопроса + возможный `renumberQuestions` — в исходнике два последовательных шага (update, затем отдельная транзакция перенумерации); рекомендуется объединить в одну транзакцию, чтобы порядок не остался частичным при сбое; создания нового вопроса: `ensureSection` (может создать раздел) + `INSERT` + `renumberQuestions` — в исходнике не одна транзакция; в Python обернуть в одну транзакцию (создание раздела + вопроса + перенумерация) с обработкой гонки `ensureSection` (два одновременных вопроса в новый раздел: один создаёт раздел, второй ловит unique violation и перечитывает существующий раздел — в исходнике `ensureSection` может упасть на P2002; восстановить перечитыванием);
  - проверки «уже отвечали» и последующее обновление не защищены блокировкой: параллельный ответ кандидата (`POST /api/cabinet/application/answer`, 10) и смена типа/удаление вопроса могут разойтись (в исходнике гонка возможна: проверка `answers_count=0`, затем удаление, одновременно вставляется ответ; FK `answers.questionId` → `form_questions` с `ON DELETE CASCADE` удалит ответ). Сохранить порядок проверок; при необходимости сериализовать изменения вопроса/ответа блокировкой строки вопроса `FOR UPDATE` (ответственный — 10; см. открытые вопросы). В 09 тесты гонок на уровне сервиса документируют поведение.
- `move`: в одной транзакции обновляются все siblings; для section/question после этого отдельно вызывается `renumberQuestions` (в исходнике ещё одна транзакция). Рекомендуется объединить обновление siblings и `renumberQuestions` в одну транзакцию (иначе при сбое порядок вопросов может быть частичным). Два одновременных `move` одного списка не блокируются: возможны дубли/потеря порядка (оба читают одинаковые siblings и пишут); в Python допустимо сериализовать advisory-блокировкой по ключу `(seasonId, stageKind, kind)` или `FOR UPDATE` строк списка; в исходнике блокировок нет — решение зафиксировать в открытых вопросах, но тест на последовательные перемещения и «сплошной порядок» обязателен. `move` крайнего элемента — no-op `{ok:true}`, аудит всё равно пишется (маршрут пишет аудит после успешного `move`, даже если соседа не было; сохранить).
- `saveCriterion`/`saveMarker`: обновление по `id` без проверки принадлежности сезону; проверка `MAX(review_scores.score) <= maxScore` перед обновлением не защищена от одновременной вставки балла (гонка может сузить шкалу ниже нового балла). В исходнике блокировки нет; рекомендуется в транзакции повторить проверку/использовать `FOR SHARE`/`FOR UPDATE` строки критерия совместно с сохранением балла (тикет 11) или принять как есть; тест: последовательное сужение ниже существующего балла отклоняется. `deleteCriterion`/`deleteMarker`: проверка count → delete без блокировки; одновременное появление балла/заметки может привести к удалению критерия/маркера (каскадно удалив балл/заметку) — в исходнике возможно; в Python при желании блокировать критерий/маркер или проверять count в транзакции; зафиксировать.
- `deleteSection`: проверка количества вопросов и удаление без блокировки; одновременное создание вопроса в разделе (по названию) может оставить вопрос с несуществующим разделом (связи по строке нет, FK нет); в исходнике возможно; сохранить/документировать.
- Идемпотентность: `GET`-маршруты идемпотентны; `POST`-сохранения не идемпотентны по созданию (повторный вызов без `id` создаёт дубль раздела/вопроса/критерия/маркера, кроме дубля названия раздела — отказ), с `id` — идемпотентны по данным, но каждый вызов пишет аудит; `move`/`delete` идемпотентны по данным (`delete` несуществующего criterion/marker возвращает `{ok:true}` и пишет аудит с `title:null`; повторный `delete` вопроса/раздела вернёт `{ok:false, message:"..."}`).
- Advisory-блокировки и `FOR UPDATE`/`FOR SHARE` в исходнике тикета не используются; все транзакции — обычные (read committed). `requireCurrentSeasonId` читает сезон без блокировки (если `isCurrent` поменяют одновременно — возможна работа со старым/новым id; в исходнике так же).

## 10. Интерфейс, PWA, Telegram

- Страницы и компоненты реализуются в тикете 29 (общие токены/макеты/компоненты `Ui*` — 27); 09 фиксирует данные и поведение:
  - **`/staff/stages`** (`app/pages/staff/stages.vue`): заголовок «Этапы», пояснение «По датам этапы открываются и закрываются сами. «Открыт» и «Закрыт» — ручное решение поверх дат. Время — по часам вашего компьютера.»; для каждого этапа карточка с названием, бейджем состояния (`upcoming` — «Скоро», `open` — «Открыт», `closed` — «Закрыт»), полями дат (`UiDateTime`, подписи «Открывается, по Москве»/«Закрывается, по Москве»), радиогруппой режима («По датам»/«Открыт»/«Закрыт», `role="radio"`/`aria-checked`), textarea `description` (maxlength 5000; для HOMEWORK — подпись «Пояснение к ДЗ для мастеров — необязательно» и пояснение, что задания ДЗ — вопросы раздела «Домашнее задание» в «Анкета и оценка» и даты этапа на кандидатов не влияют; для ASSESSMENT — «Пояснение для кандидатов» и что корпус/аудитория/время задаются в «Центре оценки»; для остальных — «Пояснение для кандидатов», placeholder «Необязательно»), кнопка «Сохранить», `UiNotice` с `{ok,message}`, обновление после успеха `GET /api/staff/stages` и `staff-nav`. Время вводится/показывается по Москве через `mskInputValue`/`mskFromInput`; если поле пустое — `null`; при ошибке сервера текст показывается без перезагрузки; мобильный вид 375 px, кнопки/поля ≥44 px, подписи `label`, `aria-live` для уведомлений;
  - **`/staff/admin/forms`** (`app/pages/staff/admin/forms.vue`): заголовок «Анкета и оценка», пояснение о запрете удаления вопросов с ответами/критериев с баллами, вкладки (`role="tablist"`, `role="tab"`, `aria-selected`) «Анкета», «Оценка анкеты», «Оценка ДЗ», «Оценка ЦО», «Оценка собеседования»; вкладка «Анкета»: группы по разделам (`Шаг N`, название, бейдж «домашнее задание» при `homework`, описание или «Без описания»), кнопки раздела (выше/ниже/редактировать/удалить с `aria-label`, disabled для крайних и при наличии вопросов), список вопросов со сквозным номером, типом/форматом/минимумом/необязательностью и числом ответов, кнопки вопроса (выше/ниже/редактировать/удалить, disabled при крайнем/при ответах >0), `AdminSectionForm` (название, описание maxlength 1000, `UiCheckbox` «Это домашнее задание — ответы раздела (ссылки на работы) уходят мастеру на проверку ДЗ», пояснение про переименование, кнопки «Отмена»/«Сохранить»), `AdminQuestionForm` (label, help maxlength 5000 с подсказкой про `[чат]` и `#`, select раздела, select типа (disabled при ответах), варианты построчно для choice, формат для SHORT_TEXT (disabled при ответах) с подсказкой про нормализацию, поля минимума/максимума, чекбокс «Обязательный вопрос», кнопки), добавление вопроса в конкретный раздел и раздела; вкладки оценки: список критериев (название, badge, «Баллы 0–N · расшифровок: M · поставлено баллов: K», кнопки выше/ниже/редактировать/удалить с disabled при крайних/баллах), `AdminCriterionForm` (критерий, пометка, maxScore 1..10, описание maxlength 1000, индикаторы maxlength 3000, примеры maxlength 5000, расшифровки для каждого балла 0..maxScore maxlength 1500 с пояснением про кнопки только расписанных баллов), список маркеров (название, пример или «без примера», заметок: N, кнопки), inline-форма маркера (название, пример, сохранить/отмена); `UiNotice` для ошибок; мобильная вёрстка 375 px (горизонтальная прокрутка вкладок, кнопки-иконки ≥32–44 px, `aria-label`);
  - **`/staff/admin/forms-preview`** (`app/pages/staff/admin/forms-preview.vue`): загружает `GET /api/admin/forms`, показывает предупреждение «Так анкету видит кандидат. Ответы здесь не сохраняются — можно пробовать что угодно.», рендерит `FormWizard` (10/28) с `sections`/`questions`, локальными `answers`/`profile`; «отправка» вызывает `submitProblems` (10) и всегда возвращает `{ok:false, message: problems[0].message}` или «Всё заполнено верно. Это предпросмотр — анкета никуда не отправляется.»; ссылка «← Анкета и оценка»; вёрстка 375 px; UI в 29 (совместно с 10).
- `GET /api/season` используется лендингом и лентой этапов кабинета (27/28): `StageTimeline` скрывает `HOMEWORK`, показывает `state` и персональные подписи (10/28); в 09 менять UI не нужно.
- PWA/service worker: страницы `/staff/**` имеют `X-Robots-Tag: noindex` (27); API редактора/этапов не кешировать в service worker (27); офлайн-редактирование не поддерживается.
- Telegram Mini App: редактор и этапы доступны только в веб-кабинете организатора (не в боте); в Mini App открываются страницы организатора по `miniAppTarget` (07/29). Бот-команды/кнопки в 09 не меняются.
- Доступность: подписи полей, `aria-label` у иконочных кнопок, фокус-стили, `aria-live` у уведомлений, контраст, отсутствие горизонтального скролла на 375 px; клавиатурная навигация по формам и вкладкам (реализация 29, приёмка 30).

## 11. Тесты

- Модульные (`tests/unit/stages/`, `tests/unit/forms/`):
  - `test_stages.py`: полный перенос `lib/stages.test.ts` (ручной OPEN/CLOSED побеждает даты; AUTO без opensAt → upcoming; до/ровно opensAt; ровно closesAt и после; без closesAt не закрывается) + краевые случаи с `now` в UTC naive и датами из БД; `currentSeason` возвращает этапы по `order asc` и state, `null` без текущего сезона; `require_current_season_id` 404.
  - `test_forms.py`: перенос `lib/admin/forms.test.ts` (выбор без 2 вариантов не сохраняется; вопрос с ответами нельзя удалить/сменить тип/убрать выбранный вариант, но можно переименовать и убрать невыбранный; порядок меняется и остаётся сплошным; шкалу не сузить ниже выставленного балла, вне-шкальные/пустые расшифровки отбрасываются, критерий с баллами не удалить; пустой маркер удаляется; вопросы в новый раздел создают раздел в конце; новый вопрос в первый раздел встаёт в конец своего раздела; переименование раздела переносит вопросы и сохраняет описание; дубль раздела — отказ; перестановка раздела перестраивает вопросы; вопрос двигается только внутри раздела; раздел с вопросами не удалить, пустой — можно; формат только у SHORT_TEXT и не меняется при ответах; минимум не больше максимума) + новые: `itemTitle`, `deleteQuestion` несуществующего, `move` крайних/несуществующего, `renumberQuestions` с «сиротским» разделом в конце, `saveCriterion` обновление без смены stage, `saveMarker` обновление, `deleteCriterion`/`deleteMarker` с баллами/заметками, `saveCriterion` с дублями баллов и score вне шкалы, `saveSection` очистка description, `homework` флаг, проверки длин/сообщений.
- Интеграционные на PostgreSQL 16 (`tests/integration/stages_forms/`):
  - `GET /api/season`: форма ответа, порядок этапов, state для AUTO/OPEN/CLOSED, даты ISO, `season:null` при отсутствии текущего сезона; `GET /api/staff/stages`: 403 без `stages.manage`, 403 при `mustChangePassword`, `season:null`, поля `mode`/`description`, state; `POST /api/staff/stages/update`: валидация дат/offset, `closesAt <= opensAt`, неизвестный этап, частичное обновление description (отсутствует → не меняется; пустая строка → null), успешное обновление меняет `state` в `/api/season` и пишет аудит `stage.update` с `before`/`after` (проверить JSON-ключи/значения, `ip`, `userAgent`); два вызова — две записи аудита; право `forms.manage` не даёт доступ к этапам;
  - `GET /api/admin/forms`: 403 без `forms.manage`, 404 без текущего сезона (`requireCurrentSeasonId`), форма ответа `{sections,questions,criteria,markers}` с `_count`-полями (`answers`,`scores`,`notes`), сортировка критериев/маркеров по stageKind/order, `levels` как массив, `homework`/`minLength`/`format`/`indicators`/`examples` присутствуют;
  - `POST section`: создание/обновление/дубль/переименование с переносом вопросов (проверить `answers` не потеряны), `homework` true/false, пустое название, отсутствие сезона, аудит `form.section` (entityId null для нового), `title`/`homework`;
  - `POST question`: все типы и форматы, `ensureSection` создаёт раздел, `renumberQuestions` после нового/смены раздела, обновление с ответами (запрет типа/формата/удаления выбранного варианта; разрешение переименования/help/required/удаления невыбранного), `minLength` для choice принудительно null, `maxLength`/`minLength` границы и zod-ошибки, `options` дедуп/trim/пустые, `label` пустой, `format` не SHORT_TEXT, `help` отсутствие vs null, аудит `form.question` с meta;
  - `POST move`: section/question/criterion/marker вверх/вниз, крайние no-op, вопрос не выходит за раздел, порядок сплошной (1..N), criterion/marker только внутри stageKind, после move section вопросы пересортированы, аудит `form.move` с title/direction;
  - `POST delete`: section с вопросами/пустой/несуществующий/чужой сезон; question с ответами/без/несуществующий; criterion с баллами/без; marker с заметками/без; аудит `form.{kind}_delete` с title до удаления (включая null для несуществующего criterion/marker и `ok:true` как в исходнике); права/мультитенантность (сезон);
  - `POST criterion`: шкала 1..10, границы 0/1/10/11, фильтрация levels, сортировка, дубли, max < existing score, обновление не меняет stageKind, создание добавляет в конец stageKind, пустое название, длины полей, аудит `form.criterion`; `POST marker`: создание/обновление/пустое/длины/аудит; `GET /api/admin/forms` после всех операций показывает согласованные данные;
  - `GET`-ошибки (403/404) в формате h3 (контрактный тест).
- Контрактные со старой версией (`tests/contract/stages_forms_*.pytest`):
  - сравнить на одинаковой БД/фикстурах ответы `GET /api/season`, `GET /api/staff/stages`, `POST /api/staff/stages/update` (успех/ошибки/аудит), `GET /api/admin/forms`, все `POST /api/admin/forms/*` (успех/бизнес-отказы/ошибки валидации, включая тексты zod и поведение `description`/`help`/`badge`/`nullable`/`default`), коды и JSON;
  - сравнить `state` на граничных датах и при ручных режимах с `now` (в исходнике время берётся из системных часов; в контрактном тесте использовать фикстуру времени или фиксированные даты в будущем/прошлом);
  - сравнить порядок/значения `levels`, `options`, `minLength`, `homework` после серии операций; сравнить записи `audit_logs` (action, entityType, entityId, meta) для каждого действия;
  - проверить даты по Москве: значения из `mskInputValue` → `mskFromInput` → API → отображение (совместно с 29).
- Гонки и повторные запросы (`tests/integration/stages_forms/test_forms_races.py`):
  - два одновременных `saveSection` с одинаковым названием → один успех, второй бизнес-отказ (или 500 как в исходнике — зафиксировать и решить, см. открытые вопросы);
  - два одновременных `saveQuestion` в новый раздел → один раздел, оба вопроса сохранены, порядок сплошной (если реализовано перечитывание при unique);
  - одновременные `move` одного списка → проверить отсутствие 500 и задокументировать итоговый порядок (при отсутствии блокировки возможна неопределённость; при реализации advisory-блокировки — детерминированный порядок);
  - параллельное `deleteQuestion`/`saveQuestion` и ответ кандидата (совместно с 10) — проверить, что не возникает 500/потери несвязанных ответов; зафиксировать поведение;
  - параллельное `saveCriterion` (сужение шкалы) и вставка `review_score` (11) — проверить/задокументировать; повторный `delete` criterion/marker идемпотентен (`ok:true`, аудит с null).
- Браузерные / визуальные: в 09 не реализуются; сценарии `/staff/stages` (даты по Москве, режимы, сохранение/ошибки, 375 px), `/staff/admin/forms` (вкладки, разделы/вопросы/критерии/маркеры, перестановка, запреты удаления, формы, 375 px), `/staff/admin/forms-preview` (предпросмотр без сохранения) — в 29 и E2E 30. В 09 — ручная проверка API и формы через существующий стенд после 29.
- Ручная проверка:
  1. `uv run pytest tests/unit/stages tests/unit/forms tests/integration/stages_forms tests/contract/stages_forms_*` — зелёные;
  2. На локальной базе: изменить даты/режим этапа, увидеть смену `state` в `GET /api/season`; проверить ручной OPEN/CLOSED поверх дат, ошибку `closesAt <= opensAt`, текст `«...» сохранён.`;
  3. В редакторе создать раздел, вопрос, критерий, маркер; переставить; переименовать раздел; проверить перенос вопросов; ответить на вопрос (10) и убедиться, что тип/формат/удаление/выбранный вариант заблокированы; поставить балл (11) и убедиться, что критерий не удалить и шкалу не сузить; написать заметку маркера (11) и убедиться, что маркер не удалить;
  4. Проверить аудит по каждому действию (`stage.update`, `form.*`) с `ip`/`userAgent`; проверить 403 без права и 404 без текущего сезона;
  5. Проверить, что не-`forms.manage`/не-`stages.manage` (например, мастер с `applications.review`) получает 403 на все маршруты 09.

## 12. Измеримые критерии приёмки

- [ ] `stageState` реализован как чистая функция и проходит все случаи `lib/stages.test.ts` (+ границы `opensAt`/`closesAt`/null); используется в `currentSeason` и доступна другим тикетам без дублирования.
- [ ] `GET /api/season` без авторизации возвращает `{season: CurrentSeason|null}`, этапы отсортированы по `order`, state вычислен на текущий момент, даты ISO UTC; `GET /api/staff/stages` требует `stages.manage`, возвращает 403 без права/при `mustChangePassword`, `{season:null}` без сезона и этапы с `mode`/`description`/`state`.
- [ ] `POST /api/staff/stages/update` проходит `defineAction`, принимает ISO-даты с offset и `null`, отклоняет даты без offset («Дата указана неверно.»), `closesAt <= opensAt` («Этап должен закрываться позже, чем открывается.»), неизвестный этап («Этап не найден — обновите страницу.»), не затирает `description` при отсутствии поля и очищает его пустой строкой; успех возвращает `{ok:true,message:"«...» сохранён."}` и пишет аудит `stage.update` с `title/before/after/ip/userAgent`.
- [ ] `GET /api/admin/forms` требует `forms.manage`, при отсутствии текущего сезона даёт 404 «Сезон ещё не заведён.», возвращает `{sections,questions,criteria,markers}` с полями `answers/scores/notes`, `levels` как массив, `homework`, `minLength`, `format`, `indicators`, `examples`; сортировка criteria/markers по stageKind (порядок enum) и order; аудит не пишется.
- [ ] `POST /api/admin/forms/section`: создание/обновление, дубль названия (trim, точное сообщение), переименование в одной транзакции переносит `form_questions.section` и сохраняет ответы, `homework` сохраняется/сбрасывается, пустое название отклоняется; аудит `form.section` с `entityId` (null для нового) и `meta:{title,homework}`.
- [ ] `POST /api/admin/forms/question`: сохраняет все типы/поля/форматы; для выбора требует ≥2 уникальных непустых вариантов; для не-choice очищает `options`/`maxLength`/`minLength`; формат только у `SHORT_TEXT`; `minLength <= maxLength`; создаёт отсутствующий раздел; при новом/смене раздела пересчитывает сквозной `order` (1..N, сиротские разделы в конце); при наличии ответов запрещает смену типа, смену формата и удаление выбранного варианта с точными текстами (проверяются `value`-массивы и строки); аудит `form.question` с `meta:{label,format,minLength}`.
- [ ] `POST /api/admin/forms/move`: переставляет раздел/вопрос/критерий/маркер на ±1; на границе/в одиночку — `{ok:true}` без изменения порядка; вопрос не выходит за свой раздел; criterion/marker — внутри stageKind; порядок после перемещения сплошной (1..N), вопросы после перемещения разделов/вопросов пересортированы; аудит `form.move` с `title` и `direction`.
- [ ] `POST /api/admin/forms/delete`: раздел с вопросами/вопрос с ответами/критерий с баллами/маркер с заметками не удаляются с точными текстами; пустые/без связей удаляются; несуществующий criterion/marker даёт `{ok:true}` как в исходнике; `title` для аудита читается до удаления; аудит `form.{kind}_delete` с `entityType/entityId/meta:{title}`; для section/question — `requireCurrentSeasonId` (404 без сезона).
- [ ] `POST /api/admin/forms/criterion`: шкала 1..10 (иначе «Шкала — от 0 до числа от 1 до 10.»), расшифровки фильтруются/сортируются (вне 0..maxScore и пустые отбрасываются), длина description/indicators/examples проверяется, при обновлении нельзя сузить шкалу ниже `MAX(review_score)` («Уже стоит балл N — шкалу нельзя сделать меньше.»), stageKind при обновлении не меняется, новый критерий добавляется в конец своего этапа, `levels` сортируются; аудит `form.criterion` с `meta:{stage,title,maxScore}`.
- [ ] `POST /api/admin/forms/marker`: создание/обновление, пустое название → «Назовите маркер.», `example` trim/null, новый в конец этапа, аудит `form.marker` с `meta:{stage,title}`.
- [ ] Все действия редактора/этапов требуют соответствующее право (`forms.manage`/`stages.manage`), владелец обходит, `mustChangePassword` → 403, заблокированный не имеет сессии; ошибки валидации — 200 `{ok:false,message}`, непредвиденные — 500 с общим текстом; каждый POST проходит Origin-проверку 05.
- [ ] Все изменения этапов/редактора пишут аудит с `actorId`, `action`, `entityType`, `entityId`, `meta` (точные ключи из 3.4), `ip`, `userAgent`; GET-маршруты аудит не пишут; уведомления не создаются.
- [ ] Даты этапов в API сериализуются/принимаются с сохранением UTC и корректно преобразуются в московское время формы (`mskInputValue`/`mskFromInput`) — проверено контрактным/интеграционным тестом (совместно с 29).
- [ ] Перенесены и проходят модульные тесты `lib/stages.test.ts` и `lib/admin/forms.test.ts` (включая все новые проверки из раздела 11); новые интеграционные, контрактные, race-тесты на PostgreSQL 16; `uv run ruff check`, `uv run mypy`, `uv run pytest` — без ошибок.
- [ ] DML миграций (`form_sections`, `assessment_stage`, `excel_markers`) воспроизведён в 03 и сверен; на восстановленной базе `GET /api/admin/forms` показывает разделы/вопросы/критерии/маркеры, совпадающие со старым приложением; новых ревизий Alembic нет.
- [ ] В `docs/INDEX.md` (интегратор) отражены зависимости 09→01,02,03,04,05 и 09→10,11,12–20,21,23,24,27,28,29,30; циклов нет.

## 13. Артефакты и документация

- Код: `app/domain/stages.py`; `app/domain/forms/{editor.py,__init__.py}` (или `app/domain/forms.py`); `app/api/schemas/{stages.py,forms.py}`; `app/api/routers/{stages.py,admin_forms.py}`; подключение в `app/main.py`.
- Тесты: `tests/unit/stages/test_stages.py`, `tests/unit/forms/test_forms.py`, `tests/integration/stages_forms/*`, `tests/contract/stages_forms_*`.
- Документация: описание контракта этапов/редактора и правил порядка/запретов в `docs/` (папка по 01); перечень DML-миграций для сверки — в отчёте 03; запись в `docs/INDEX.md` — интегратор.
- Миграции Alembic не создаются.

## 14. Риски и открытые вопросы

- Риски:
  - Сортировка enum `stageKind asc` в Prisma/Postgres не совпадает с алфавитной; при реализации через SQLAlchemy легко получить другой порядок критериев/маркеров — закрыть тестом с этапами во всех 4 значениях.
  - `renumberQuestions` и `move` зависят от стабильности сортировки и отсутствия дублей; при переписывании на SQL легко получить не сплошной порядок или перепутать слоты вопросов (для question сохраняются слоты, для criterion/marker — позиции 1..N); нужны точные тесты.
  - Длины строк в zod считаются в UTF-16 code units, в Python `len()` — по код-поинтам; на эмодзи/суррогатах возможны расхождения maxLength/ошибок; рекомендуется функция `js_len` и тесты с эмодзи для всех текстовых полей редактора.
  - `levels`/`options` — jsonb/массивы; порядок и фильтрация должны совпадать; при обновлении критерия `stageKind` не меняется — легко случайно перезаписать.
  - Аудит после изменения вне транзакции может потеряться при сбое; объединение в транзакцию — рекомендация (см. 9).
  - Гонки с ответами (10) и баллами (11): редактор может удалить/сузить данные под конкурентной записью; нужны хотя бы тесты и явное решение (блокировки/проверки в транзакции).
  - UI редактора сложный; 09 фиксирует контракт, но приёмка вёрстки/доступности — в 29/30; расхождение имён полей сломает формы.
- Открытые вопросы (требуют решения владельца/интегратора):
  1. **Гонки `move`/`renumberQuestions`**: в исходнике нет блокировок, два одновременных перемещения могут дать неопределённый/дублирующийся порядок. Внедрять advisory-блокировку по `(seasonId, stageKind, kind)` (или `FOR UPDATE` списка) или сохранить как есть? Рекомендуется блокировка, она не меняет последовательный контракт; требует подтверждения.
  2. **Гонки `saveSection`/`ensureSection`/`saveQuestion`**: в исходнике P2002 на уникальности раздела не перехватывается и превращается в 500. В Python перехватывать unique violation и возвращать бизнес-сообщение (для `saveSection` — «Раздел … уже есть…», для `ensureSection` — перечитать существующий раздел) или воспроизвести 500? Рекомендуется понятный отказ; зафиксировать в контрактном тесте, что в нормальной гонке старый 500 считается дефектом, а не контрактом.
  3. **Гонки с ответами/баллами/заметками**: удаление вопроса/раздела/критерия/маркера или сужение шкалы критерия одновременно с ответом/оценкой. Согласовать с 10/11: блокировать строку вопроса/критерия/маркера в транзакции (`FOR UPDATE`) или оставить поведение исходника? Это влияет на производительность и сложность; по умолчанию — повторить проверки в транзакции и зафиксировать тестами.
  4. **Поведение `deleteCriterion`/`deleteMarker` для несуществующего id**: исходник возвращает `{ok:true}` (ошибка Prisma проглатывается), а аудит пишет запись с `title:null`. Оставить ли это (контрактное тестирование) или возвращать `{ok:false, message:"Не найдено"}`? По умолчанию — сохранить исходное поведение; решение владельца о приемлемости «пустого» аудита.
  5. **`POST /api/admin/forms/move` без `requireCurrentSeasonId` и обновления по `id` без проверки сезона**: можно переместить/изменить раздел/критерий/маркер другого (не текущего) сезона. Оставить как в исходнике или ограничить текущим сезоном? В исходнике ограничение только filters seasonId в findFirst для section/question save/delete (но не move; move ищет по id и переносит в его seasonId; criterion/marker update по id без сезона). По умолчанию сохранить, зафиксировать тестом; рекомендация — проверка сезона (может изменить контракт).
  6. **`description` в `POST /api/staff/stages/update`**: zod `.optional()` не принимает `null`, а UI/форма при пустом поле отправляет `null` (`iso` возвращает `null`)! В исходнике при пустом `description` форма отправляет `description: ""` (строка) и это допустимо; но если клиент отправит `null`, будет ошибка валидации. Подтвердить, что контракт — строка/отсутствие, `null` не принимается; проверить поведение старого приложения контрактным тестом (описание поля `description` в форме — `forms[stage.id].description` всегда строка; `null` не отправляется).
  7. **Длины строк UTF-16 vs Python**: для сообщений zod и ограничений `maxLength`/длин текстов (`help`, `description`, `indicators`, `examples`, `levels.text`, `options`) выбрать: считать по UTF-16 как JS или по код-поинтам Python? Рекомендуется `js_len` для совпадения с контрактом; если владелец считает несущественным для эмодзи — зафиксировать отличие в тестах. По умолчанию — `js_len`.
  8. **Кто владелец `currentApplicationStage`**: в исходнике он в `lib/applications/candidate.ts` (10). В 09 предоставляется только `stage_state`/`current_season`; 10 реализует `current_application_stage` сам. Если интегратор решит перенести в 09 — циклов не возникнет, но 09 начнёт знать про `FormQuestion`/сезонную анкету; по умолчанию — в 10.
  9. **`GET /api/admin/forms` при отсутствии текущего сезона**: `requireCurrentSeasonId` бросает 404 с `statusMessage:"Сезон ещё не заведён."`; точный JSON ошибки h3 фиксируется контрактным тестом (общий вопрос 04/05).

## 15. Чек-лист покрытия

- Маршруты API (метод + путь):
  - `GET /api/season` — закрыт;
  - `GET /api/staff/stages` — закрыт;
  - `POST /api/staff/stages/update` — закрыт;
  - `GET /api/admin/forms` — закрыт;
  - `POST /api/admin/forms/section` — закрыт;
  - `POST /api/admin/forms/question` — закрыт;
  - `POST /api/admin/forms/criterion` — закрыт;
  - `POST /api/admin/forms/marker` — закрыт;
  - `POST /api/admin/forms/move` — закрыт;
  - `POST /api/admin/forms/delete` — закрыт.
  - Вне тикета: `GET /api/site` (24), `GET /api/staff/nav` (23/29), `/api/admin/interview-guide/*` (19), `/api/admin/assessment-tasks/*` (14), `/api/admin/quiz/*` (25), `/api/cabinet/application*` (10), `/api/staff/reviews/*` (11), `/api/staff/decisions/*` (12).
- Публичные маршруты: не относятся (4 публичных маршрута вне `/api` — 24; `GET /api/season` — API без авторизации, покрыт выше).
- Страницы:
  - `/staff/stages` (`app/pages/staff/stages.vue`) — контракт и требования UI; вёрстка — 29;
  - `/staff/admin/forms` (`app/pages/staff/admin/forms.vue`) — контракт; вёрстка — 29;
  - `/staff/admin/forms-preview` (`app/pages/staff/admin/forms-preview.vue`) — контракт/предпросмотр; вёрстка — 29 (использует 10);
  - компоненты `admin/SectionForm.vue`, `admin/QuestionForm.vue`, `admin/CriterionForm.vue`, `admin/Items.vue` — контракт; UI — 29;
  - потребители `StageTimeline.vue`, `cabinet/index.vue`, `landing/cta.ts` (состояния этапов) — контракт; UI — 27/28.
- Таблицы / enum: `seasons`, `stages`, `form_sections`, `form_questions`, `criteria`, `markers`, `answers`, `review_scores`, `review_markers`, `audit_logs`; enum `StageKind`, `StageMode`, `QuestionType`, `QuestionFormat`. DML `form_sections`, `assessment_stage`, `excel_markers` — воспроизводится в 03.
- Команды и callback-кнопки бота: не относятся (редактор и этапы — только веб-интерфейс; бот-команды — 06/07/15/19/20/22).
- Задания worker: не относятся собственных; `materializeStageOpen()`/`materializeApplicationDeadline()`/напоминания (21) используют `stage_state`/`current_season` из 09; изменения этапов в 09 не ставят доставки напрямую.
- Скрипты: собственных нет; DML и перенос портрета/сида — 03; `scripts/co-reopen-cant.ts` — 03/14; `scripts/import-bot-test.ts` — 03.
- Тесты-источники: `lib/stages.test.ts`, `lib/admin/forms.test.ts`; косвенно `lib/applications/candidate.test.ts`/`form.test.ts` (10), `lib/admin/interview-guide.test.ts`/`quiz.test.ts` (19/25), `lib/applications/accept-by-staff.test.ts` (использует stageState, 23).

## 16. Оценка

Ориентир: 4–6 человеко-дней. Основные риски по срокам: точное воспроизведение `lib/admin/forms.ts` (порядок/перестановка/переименование разделов и все запреты), совпадение сортировки enum и сообщений zod, аккуратные транзакции при переименовании/перенумерации, тесты на гонки с ответами/баллами. Вёрстка редактора и страницы этапов — в тикете 29; 09 должен дать ей стабильный и полностью описанный контракт.
