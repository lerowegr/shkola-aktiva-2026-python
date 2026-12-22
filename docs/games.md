# Мини-игры, ежедневное задание, рейтинг и «Тест про ША»

Документ описывает перенос тикета 25. Код разделён на чистые правила, работу с
базой и HTTP-маршруты; интерфейс игр и страницы админки перенесены и
интегрированы в тикетах 28–29. Схема базы и Alembic не менялись:
используются таблицы `game_results`, `daily_solutions`, `quiz_questions`,
`quiz_attempts` и enum `GameKind`.

## Модули

| Модуль | Назначение |
|---|---|
| `app/domain/games/rules.py` | 8 видов игр, `RATED_GAMES` (все, кроме `QUIZ`), правила и диапазоны, `implausible` (античит), `is_better`, `clock`, `describe_result`, `game_by_slug` |
| `app/domain/games/results.py` | сохранение партии, защита от слишком частых результатов, личный рекорд и место, `standings`, `games_activity` |
| `app/domain/games/board.py` | публичные таблицы `game_board` и `overall_board`, ранговые баллы, псевдонимы и `fullName` только для staff |
| `app/domain/games/daily.py` | московская дата/час, сид дня, ротация вида, стрик, `daily_status`, `solve_daily` |
| `app/domain/quiz/test.py` | чистый подсчёт теста `grade`, снимок ответов `read_answers`, статистика `test_stats`, экранирование CSV `csv_cell` |
| `app/domain/quiz/store.py` | вопросы сезона, одна попытка, поиск и привязка старой попытки бота по Telegram, строки и итоги, CRUD вопросов |
| `app/api/cabinet/games.py` | 6 маршрутов кабинета: игры, таблица, результат, ежедневное, решение, общий рейтинг |
| `app/api/cabinet/test.py` | 2 маршрута теста: вопросы/результат и сдача |
| `app/api/admin/quiz.py` | 6 маршрутов админки теста: список, сохранение, удаление, порядок, итоги, CSV |
| `app/games/*.py` | чистые правила клиентских игр (пары, пятнашки, «Лови», тетрис, пиксели, змейка, викторина, 2048) без DOM и Vue |

## Правила игр и античит

`RATED_GAMES`: `MEMORY`, `SLIDE`, `CATCH`, `TETRIS`, `PIXEL`, `SNAKE`, `MERGE`.
`QUIZ` — не партия и в рейтинг не входит.

| Игра | slug | Лучше | Очки | Ходы | Время, мс |
|---|---|---|---|---|---|
| `MEMORY` | `memory` | меньше | 8…400 | 8…400 | 4 000…3 600 000 |
| `SLIDE` | `puzzle` | меньше | 2 000…3 600 000 (равно времени) | 2…5 000 | 2 000…3 600 000 |
| `CATCH` | `catch` | больше | −500…300 | — | 44 000…46 000 |
| `TETRIS` | `tetris` | больше | 0…200 000 | — | 1 000…125 000 |
| `PIXEL` | `pixels` | больше | 0…3 000 | — | 5 000…305 000 |
| `SNAKE` | `snake` | больше | 0…120 | — | 1 000…95 000 |
| `QUIZ` | `quiz` | больше | 0…2 500 | — | 5 000…200 000 |
| `MERGE` | `merge` | больше | 0…100 000 | — | 3 000…310 000 |

`implausible` возвращает русскую причину отказа или `None`. Нецелые значения,
`bool` и строки отклоняются. Дополнительно `SLIDE` требует `score == durationMs`.
При сохранении партии `save_result` дополнительно отклоняет результат, если с
предыдущей партии того же человека в ту же игру прошло меньше `durationMs * 0.9`
(«Результаты приходят быстрее, чем идёт игра. Сыграйте ещё раз.»). Каждая
успешная партия — новая запись `game_results`; рекорд сравнивается с лучшей
партией до вставки.

## Рейтинг и псевдонимы

В рейтинг попадают только активные кандидаты: `isOwner = false`, `status = ACTIVE`,
нет ни одной записи `user_roles`. Организаторы и владелец могут играть и видеть
свой лучший результат в `standing`, но их место `null` и в таблицы они не входят.

- `game_board` — лучший результат каждого кандидата по игре, место
  `1 + число кандидатов с результатом лучше` (равные очки решает меньшее время;
  для игр «меньше — лучше» направление обратное). По умолчанию 20 строк; своя
  строка добавляется в конец, если не попала в видимую часть.
- `overall_board` — сумма ранговых баллов по всем `RATED_GAMES`:
  `round(1000 * (1 - (rank - 1) / players))`; сортировка по баллам, числу игр и
  `seq` (стабильно). Место в общем зачёте — индекс в полном списке.
- Наружу отдаются `name` (ник или `Игрок XXXX` из `display_name`), `avatar`,
  очки/место и `fullName: null`. `fullName` заполняется ФИО только когда смотрит
  staff (`user.is_staff`). Email, Telegram, телефон, `seq`, `userId` и настоящие
  имена в публичный ответ не попадают.
- `games_activity` возвращает `{players, plays}` для дашборда (кандидаты без
  ролей и владельца).

## Ежедневное задание

- День `YYYY-MM-DD` и час считаются по `Europe/Moscow`; вид задания —
  ротация `MEMORY → PIXEL → QUIZ` по числу суток от 1970-01-01; сид —
  FNV-1a от даты. Один и тот же день даёт всем одинаковый сид и вид.
- `daily_status` возвращает `{date, kind, seed, solved, streak, best}`. Стрик:
  `current` — серия подряд до сегодня, а если сегодня ещё не решено — до вчера;
  `best` — лучшая серия за всё время.
- `solve_daily` проверяет, что вид совпадает с сегодняшним, прогоняет
  `implausible` и вставляет `daily_solutions`. Уникальный ключ `(userId, date)`
  даёт одну попытку: повтор получает «Сегодняшнее задание уже решено.».
  Гонка двух запросов также разрешается уникальным ключом и `SAVEPOINT`.
- `GET /api/cabinet/daily` после 10:00 МСК для нерешившего создаёт через
  `notify` уведомление `SYSTEM` с ключом `daily:<date>` (одно на день).

## «Тест про ША»

- Вопросы текущего сезона (`quiz_questions`, `isActive = true`, порядок `order`).
  Клиенту уходят только `id`, `text`, `options`; верный индекс `correct` остаётся
  на сервере.
- `grade` принимает ответы `{questionId, chosen, ms}`, проверяет полноту,
  уникальность вопросов и допустимость индекса, режет время вопросов в
  `0…600000` мс, считает баллы по серверному `correct` и сохраняет снимок
  ответов (`questionId`, `question`, `chosen`, `correct`, `ms`). Клиентские
  очки не принимаются.
- Одна попытка на сезон: уникальность `(seasonId, userId)` и
  `(seasonId, telegramId)`. При сохранении `QuizAttempt` ловит `IntegrityError`
  и отвечает «Вы уже прошли тест — засчитывается первая попытка.» — двойное
  нажатие и гонка не создают вторую попытку.
- Старая попытка с `source = BOT` находится по `telegramId` пользователя; при
  первом обращении `userId` привязывается к человеку (чтобы результат был виден
  и дальше, привязка коммитится). Повторная сдача после этого отклоняется.
- Сдача требует только входа, но не пройденного знакомства; временный пароль
  (`mustChangePassword`) блокирует сдачу с сообщением «Сначала задайте свой
  пароль вместо временного.». `GET /api/cabinet/test` отдаёт либо вопросы, либо
  `{done: {score, total, completedAt, fromBot}, questions: []}`.
- `test_stats` считает участников, средний балл, распределение 0…max(10,total),
  долю верных и среднее время по вопросам (вопросы текущего теста в порядке
  теста, удалённые/неактивные — в конце; ответы бота без `id` сопоставляются по
  тексту), а также число попыток `SITE`/`BOT`.

### Админка теста

- Вопросы: `load_quiz`, `save_quiz_question` (текст обрезается, варианты
  обрезаются и дедуплицируются, 2…6 вариантов, корректный номер в диапазоне),
  `delete_quiz_question`, `move_quiz_question` (обмен `order` соседей в одной
  транзакции). Все операции ограничены текущим сезоном.
- Аудит в той же транзакции: `quiz.question` (`entityType=question`,
  `entityId=body.id`, `meta={text}`), `quiz.delete` (`entityId=id`),
  `quiz.export` (`meta={rows}`).
- `GET /api/admin/quiz/results` под правом `forms.manage` возвращает
  `{stats, canExport}` без ФИО, телефонов, почт и Telegram; `canExport` считается
  через `can(actor, "applications.view_all")`.
- `GET /api/admin/quiz/results.csv` требует `applications.view_all`. Формат:
  `text/csv; charset=utf-8`, `Content-Disposition: attachment; filename="sha-test.csv"`,
  `Cache-Control: no-store`, BOM `\ufeff`, разделитель `;`, строки `\r\n`.
  Колонки: `ФИО;Telegram;Курс;Факультет;Студбилет;Телефон;Балл;Из;Время, с;Где прошёл;Когда (МСК);в1…вN;в1, с…вN, с`.
  Время — с точностью 0.1 с, дата — по Москве в формате `ДД.ММ.ГГГГ, ЧЧ:ММ`,
  источник — `бот`/`сайт`. `csv_cell` экранирует `;`, кавычки, переводы строк и
  формулы (`=`, `@`, `+`/`-` перед не-цифрой), не портя телефон `+7…`.
- Приоритет данных строки: знакомство на сайте → анкета сезона → `display_name`
  пользователя → профиль бота → «Без имени». Контакты: пользователь → анкета
  (`studentId`) → профиль бота.

## 14 HTTP-маршрутов

| Метод и путь | Доступ | Контракт |
|---|---|---|
| `GET /api/cabinet/games` | вход (`require_user`, 401) | `{games: standings[7], staff}` |
| `GET /api/cabinet/games/board?game=<slug>` | вход (401); неизвестная игра — 404 | `gameBoard`; `fullName` только staff |
| `POST /api/cabinet/games/result` | `require_signed_in` (действие, 403) | `{game, score, moves?, durationMs}` → `{ok, record, standing}` или `{ok:false, message}` |
| `GET /api/cabinet/daily` | вход (401) | `dailyStatus` + напоминание после 10:00 МСК |
| `POST /api/cabinet/daily/solve` | `require_signed_in` (действие) | `{kind, score, moves?, durationMs}` → `{ok, streak, best}` или отказ |
| `GET /api/cabinet/rating` | вход (401) | `overallBoard`, псевдонимы |
| `GET /api/cabinet/test` | вход (401), можно до знакомства | `{done, questions}` без `correct` |
| `POST /api/cabinet/test/submit` | `require_signed_in`, запрет при `mustChangePassword` | `{answers:[{questionId, chosen, ms}]}` → `{ok, score, total}` или отказ |
| `GET /api/admin/quiz` | `forms.manage` | `{questions}` |
| `POST /api/admin/quiz/save` | `forms.manage` | `{id?, text, options, correct, isActive}` → `{ok, message}` + аудит |
| `POST /api/admin/quiz/delete` | `forms.manage` | `{id}` → `{ok, message}` + аудит |
| `POST /api/admin/quiz/move` | `forms.manage` | `{id, dir:"up"|"down"}` → `{ok, message?}` |
| `GET /api/admin/quiz/results` | `forms.manage` | `{stats, canExport}` |
| `GET /api/admin/quiz/results.csv` | `applications.view_all` | CSV `sha-test.csv` + аудит `quiz.export` |

Ошибки действий сохраняют контракт `defineAction`: неверное тело — HTTP 200
`{ok:false, message}`, отказ входа/прав — HTTP 403 `{ok:false, message}`. GET
отдают 401/403/404 в форме h3 `{statusCode, statusMessage}`. Внутренняя ошибка —
500 с общим русским текстом.

## Подключение роутеров (выполнено)

Роутеры `cabinet_games`, `cabinet_test` и `admin_quiz` подключены в
`app/main.py`; страницы `/cabinet/games*` и `/staff/admin/quiz` подключены
через `candidate_pages_router` и `staff_pages_router` (тикеты 28–29).
Загрузчики страниц игр, рейтинга, задания дня и теста вызывают доменные
функции (`daily_status`, `overallBoard`, `standings`, `game_board`,
`loadCandidateTest`).

## Тесты

Тесты лежат в `app/tests/games/`:

- `test_rules.py` — правила, границы `implausible`, `is_better`, `clock`, `describe_result`;
- `test_daily.py` — московский день/час, `seed_from_date`, `daily_kind`, `add_days`, `streak_of`, ежедневное задание и стрик в БД;
- `test_results.py` — сохранение партии, лимит частоты, рекорд, места, `games_activity`, отсутствие записей в `reviews`;
- `test_board.py` — таблицы игры и общий зачёт, псевдонимы, staff-ФИО, рекурсивная проверка отсутствия имён/почт/Telegram;
- `test_quiz.py`, `test_quiz_store.py` — подсчёт теста, снимок, статистика, CSV-ячейка, одна попытка, бот-результат, CRUD вопросов;
- `test_api_games.py`, `test_api_quiz.py` — контракты кабинетных и админских маршрутов, права, аудит, точный эталон CSV, отсутствие утечки ответов и персональных данных;
- `test_races.py` — одновременные `solve` и сдача теста (уникальные ключи, одна победа);
- `test_game_engines.py` — чистые движки игр из `app/games/`.

Запуск (нужен PostgreSQL 16 и применённый baseline):

```bash
DATABASE_URL=postgresql+psycopg://sha:sha@localhost:5432/sha_test ruff check .
DATABASE_URL=postgresql+psycopg://sha:sha@localhost:5432/sha_test mypy app
DATABASE_URL=postgresql+psycopg://sha:sha@localhost:5432/sha_test pytest app/tests/games
```

## Что осталось вне тикета 25 (смежные зоны, интегрированы)

- Vue-страницы и компоненты игр, ежедневного задания, рейтинга, теста и
  админки теста — реализованы в тикетах 28–29 и работают через
  `app/web/candidate_pages.py` и `app/web/staff_pages.py`.
- Дашборды, использующие `gamesActivity`/`testRows`/`testStats` — тикет 26
  (маршруты `/api/staff/dashboards*` подключены).
- Импорт старых результатов бота из внешнего источника — скрипт `import-bot-test`
  тикета 03; этот тикет читает уже перенесённые попытки `source=BOT` по Telegram.
- Старые результаты обычных игр не импортируются: источника, кроме текущей базы,
  нет (открытый вопрос тикета закрыт документально).
