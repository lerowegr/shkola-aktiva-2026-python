# Исторические DML-миграции Prisma

В старом проекте было 38 Prisma-миграций. Их DDL-часть полностью вошла в
baseline Alembic (`0001_baseline`, `docs/db-migrations.md`). Семь миграций
содержали DML — данные и обновления строк, а не только схему. В baseline DML
не входит: на пустой базе структуру создаёт `alembic upgrade head`, а
начальные данные — `python -m app.cli seed`. На восстановленной копии боевой
базы результат этих миграций **уже присутствует**.

## Правило для восстановленной базы

1. Сначала сверить схему снимка с эталоном (`scripts/compare_schema.sh` или
   `pg_dump --schema-only`), затем выполнить `alembic stamp 0001_baseline` и
   `alembic upgrade head`. `_prisma_migrations` сохраняется.
2. **Не выполнять** `prisma migrate deploy`, `prisma migrate resolve` и SQL из
   семи DML-миграций повторно: они не идемпотентны (перенумеруют `users.seq`,
   сдвинут порядок этапов, перезапишут `interviewReschedulesUsed`, изменят
   приглашения/маркеры) и могут испортить исторические данные.
3. `python -m app.cli seed` на восстановленной базе безопасен только как
   «создать отсутствующее»: он не перезаписывает существующие строки и не
   повторяет DML. Но для восстановленной копии он обычно не нужен — данные уже
   есть; его применяют к пустым dev/test-базам.
4. Разрушительные CLI-команды (`demo-reset`, `loadtest-clean`, `apply-portrait`,
   `co-reopen-cant --apply`) на восстановленной боевой базе не запускаются.

## Таблица семи DML-миграций

| Миграция (папка) | Что делает (DML) | Где уже применено | Воспроизводить в сиде/CLI? | Как проверяется |
|---|---|---|---|---|
| `20261006010528_profile_nicknames` | Добавляет поля профиля/рейтинга (`nickname`, `nicknameNorm`, `nicknameChangedAt`, `avatarKey`, `seq`), перенумеровывает существующих `users.seq` по `createdAt, id` и настраивает последовательность `users_seq_seq` (`setval` с максимумом). | На всех базах, прошедших Prisma-миграции (боевая, демо, dev, восстановленная копия). В baseline вошли только DDL-поля и default `nextval('users_seq_seq')`. | **Нет.** На пустой базе sequence сам выдаёт `seq` при вставке (`seed`/регистрация); пересчитывать чужие `seq` нельзя — это зерно обезличенного кода. | `alembic check`; на восстановленной базе сохранить `last_value/is_called` sequence; в новой базе проверить уникальность/ненулевой `seq` у созданных пользователей. |
| `20261008114021_form_sections` | Создаёт `form_sections` по уникальным `section` из `form_questions` (порядок — по первому вопросу раздела) и проставляет `minLength = 200` обязательным `LONG_TEXT` вопросам. | На всех базах после Prisma-миграций; в baseline вошли таблица `form_sections` и колонки `format`/`minLength`. | **В сиде — да, в исходном виде нет.** `seed` создаёт разделы и вопросы из актуального портрета (`portrait.json`, включая `minLength`), а не из старых названий разделов, поэтому повторять SQL миграции не нужно. | `seed` на пустой базе: 6 разделов APPLICATION с описаниями/`homework`, 18 вопросов; `alembic check`; сверка natural-key снимка с эталоном. |
| `20261008123644_assessment_stage` | Сдвигает `INTERVIEW`/`RESULTS` на +1 и вставляет этап `ASSESSMENT` («Центр оценки», mode `AUTO`, порядок после `HOMEWORK`) в каждый сезон, где его ещё нет. | На всех базах после Prisma-миграций. В baseline — только DDL/enum; данных этапов нет. | **В сиде — да, в исходном виде нет.** `seed` создаёт сразу 5 этапов сезона (`APPLICATION`, `HOMEWORK`, `ASSESSMENT`, `INTERVIEW`, `RESULTS`) с порядком 1–5; повторный SQL сдвинул бы порядок ещё раз. | `seed`: 5 этапов на сезон с уникальным `(seasonId, kind)`; сверка порядка/названий; на восстановленной базе — сравнение снимка `stages` (порядок не меняется от `seed`). |
| `20261008170044_excel_markers` | Удаляет неиспользуемые старые маркеры (`HOMEWORK`: «Оформление», «Самостоятельность»; `INTERVIEW`: «Сильные стороны», «Что насторожило», «Куда направить»; `APPLICATION`: «Использование ГПТ»), добавляет маркеры из Excel для `HOMEWORK` (Завозность, Мотивация, Девиантность) и `INTERVIEW` (Завозность, Публичные выступления, Опыт участия в похожей деятельности, Мотивация, Девиантность). | На всех базах после Prisma-миграций (там, где маркеры не использовались в оценках). | **В сиде — да, в исходном виде нет.** `seed`/`apply-portrait` создают актуальный набор маркеров портрета (`portrait.json`): APPLICATION 3, HOMEWORK 3, ASSESSMENT 3, INTERVIEW 5; повторный SQL не нужен. | Сверка natural-key снимка `markers`; в тесте `apply-portrait` — 14 маркеров; на восстановленной базе — сохранность `review_markers`. |
| `20261010005932_interview_guide_seed` | Вставляет 13 вопросов сценария собеседования (старая редакция текстов из таблицы) в текущий сезон, только если вопросов у него ещё нет. | На всех базах после Prisma-миграций; на более новых — дополнялось/правилось через `apply-portrait` и админку. В baseline данных нет. | **В сиде — да, в исходном виде нет.** `seed` создаёт актуальный сценарий из `interview_questions.json` (26 вопросов), `apply-portrait` заменяет его тем же набором при отсутствии заметок. Повторный SQL вставил бы дубли/старую редакцию. | `seed`: 26 вопросов (`block`, `text`, `intro`); `alembic check`; на восстановленной базе `seed` не меняет существующие вопросы. |
| `20261027164910_assessment_day_booking` | Добавляет `assessment_groups.faculty`, `assessment_invites.invitedDay/invitedFaculty/reserveOffered` и заполняет `invitedDay` (дата сбора по Москве), `invitedFaculty` (факультет кандидата) у всех действующих приглашений. | На всех базах после Prisma-миграций. В baseline вошли только колонки. | **В сиде — нет** (сид приглашений не создаёт). В рантайме Python-домен (`app/domain/assessment/sessions.py`, `candidate.py`) сам пишет `invitedDay=msk_day_key(...)`, `invitedFaculty=user.faculty` при создании/переносе приглашения; демо-сценарий тоже. Повторный SQL перезаписал бы поля. | На новой базе — тесты assessment/демо проверяют заполнение полей у приглашений; на восстановленной — сверка `assessment_invites` снапшотом (SQL не повторять). |
| `20261101143000_interview_campus_booking` | Добавляет `applications.interviewReschedulesUsed` (default 0) и `interview_slots.room`; пересчитывает `interviewReschedulesUsed = GREATEST(COUNT(interview_bookings) - 1, 0)` по истории записей. | На всех базах после Prisma-миграций. В baseline — только колонки. | **В сиде — нет.** Демо/рантайм создают записи через домен; счётчик переносов инкрементирует код (`app/domain/interviews.py`, админка). Повторный SQL сбросил бы счётчик по старой истории. | На новой базе — тесты собеседований (лимит переноса) и `interview_slots.room`; на восстановленной — сравнение `applications.interviewReschedulesUsed` и `interview_slots.room` до/после `alembic stamp` (значения не меняются). |

## Проверка эквивалентности

- **Эталон старого сида.** В `app/tests/seed/data/expected_seed.json` лежит
  снимок сущностей `prisma/seed.ts` по естественным ключам (роли, сезон,
  этапы, разделы/вопросы, критерии, маркеры, вопросы теста и собеса, задания
  ЦО, владелец). Тест `app/tests/seed/test_equivalence.py` строит базу
  `alembic upgrade head` + `python -m app.cli seed` и сравнивает её с эталоном
  по `app/tests/seed/snapshot.py`; id и временные метки исключены.
- **Реальный A/B.** Для сверки живой базы A (Prisma-миграции + `prisma/seed.ts`)
  и базы B (Alembic + Python seed) есть harness
  `app/tests/seed/equivalence.py::compare_database_urls`. Он запускается
  release-QA с `SEED_AB_SOURCE_URL` и `SEED_AB_TARGET_URL` (например,
  `SEED_AB_SOURCE_URL=… SEED_AB_TARGET_URL=… pytest app/tests/seed/test_equivalence.py`).
- **Восстановленная база.** После `pg_restore` и `alembic stamp 0001_baseline`
  повторный `seed` не должен добавлять дублей существующих сущностей; проверка
  — тот же `seed_snapshot` до/после и `alembic check`. DML-миграции из таблицы
  выше на ней не выполняются.
