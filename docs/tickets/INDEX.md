# INDEX тикетов миграции

Сводный реестр 30 тикетов. Собран интегратором после приёмки. Порядок реализации определяется только этим файлом и графом зависимостей ниже.

- Базовая версия исходника: `654630f6b621fa6543e0f0899509a74cb2721ec1`.
- Статус всех тикетов: **принят** (написан и проверен по шаблону).
- Реализация: тикеты 01–29 реализованы и интегрированы в `main`; инфраструктура тикета 30 (Docker, compose, backup/restore, CI/CD, документация) — в репозитории. Перенос боевых данных, переключение домена, публикация публичного репозитория и secret scanning — по отдельной команде владельца.
- Авторы: тикеты 06–09, 11, 16–18, 21–22, 26–27 закончены субагентами до остановки; остальные 18 написаны или проверены оркестратором.

## 1. Реестр

| № | Файл | Батч | Зависит от (сборка) | Статус |
|---|---|---|---|---|
| 01 | `01-baseline-freeze-and-repo.md` | 01–05 | — | принят |
| 02 | `02-models-and-alembic-baseline.md` | 01–05 | 01 | принят |
| 03 | `03-seed-cli-and-legacy-data.md` | 01–05 | 02, 04 | принят |
| 04 | `04-core-runtime-and-action-contract.md` | 01–05 | 01, 02 | принят |
| 05 | `05-auth-security-and-audit-foundation.md` | 01–05 | 02, 04 | принят |
| 06 | `06-auth-api.md` | 06–10 | 05 | принят |
| 07 | `07-telegram-auth-and-miniapp.md` | 06–10 | 06 | принят |
| 08 | `08-profile-onboarding-avatar-nickname.md` | 06–10 | 05, 06, 09, 21 | принят |
| 09 | `09-forms-stages-and-editor.md` | 06–10 | 02, 03, 04, 05 | принят |
| 10 | `10-applications-draft-submit-homework.md` | 06–10 | 04, 05, 08, 09, 21 | принят |
| 11 | `11-reviews-and-history.md` | 11–15 | 04, 05, 08, 09, 10, 13 | принят |
| 12 | `12-decisions-publish-reserve-exports.md` | 11–15 | 04, 05, 11, 21 | принят |
| 13 | `13-assessment-sessions-and-booking.md` | 11–15 | 04, 05, 09, 10, 21 | принят |
| 14 | `14-assessment-groups-experts-notes.md` | 11–15 | 04, 05, 09, 11, 13, 21 | принят |
| 15 | `15-participation-arrival-consent.md` | 11–15 | 04, 05, 10, 12, 21, 23 | принят |
| 16 | `16-interview-schedule-and-reflow.md` | 16–20 | 02, 03, 04, 05, 21 | принят |
| 17 | `17-interview-candidate-booking.md` | 16–20 | 01, 02, 03, 04, 05, 09, 10, 12, 13, 14, 16, 21 | принят |
| 18 | `18-interview-invitations-and-reminders.md` | 16–20 | 01, 02, 03, 04, 05, 09, 11, 12, 13, 14, 16, 17, 21 | принят |
| 19 | `19-interview-guide-notes-and-staff-bot.md` | 16–20 | 04, 05, 11, 16, 17, 21 | принят |
| 20 | `20-interview-candidate-bot-and-legacy-callbacks.md` | 16–20 | 04, 05, 06, 07, 15, 16, 17, 19, 21 | принят |
| 21 | `21-notifications-and-worker.md` | 21–25 | 02, 04, 05, 09 | принят |
| 22 | `22-push-mail-and-messages.md` | 21–25 | 02, 04, 05, 07, 09, 19, 20, 21 | принят |
| 23 | `23-admin-people-roles-audit.md` | 21–25 | 04, 05, 06, 07, 08, 11, 21 | принят |
| 24 | `24-admin-content-site-uploads-public.md` | 21–25 | 04, 05, 09, 21, 23 | принят |
| 25 | `25-games-daily-quiz-ratings.md` | 21–25 | 02, 03, 04, 05, 08, 23 | принят |
| 26 | `26-dashboards-and-admin-exports.md` | 26–30 | 01, 02, 03, 04, 05, 09, 10, 11, 12, 13, 14, 15, 16, 17, 18, 21, 22, 25 | принят |
| 27 | `27-frontend-foundation-landing-pwa.md` | 26–30 | 01, 04, 05, 06, 07, 09, 22, 24, 25 | принят |
| 28 | `28-frontend-candidate-cabinet.md` | 26–30 | 05, 06, 07, 08, 09, 10, 11, 12, 13, 14, 15, 21, 22, 23, 24, 25, 27 | принят |
| 29 | `29-frontend-staff-admin-charts-miniapp.md` | 26–30 | 05, 08, 09, 10, 11, 12, 13, 14, 19, 21, 22, 23, 24, 25, 26, 27 | принят |
| 30 | `30-data-migration-qa-cutover-release.md` | 26–30 | 01–29 | принят |

## 2. Волны реализации

Зависимости — только «нужно для сборки». Совместные проверки (например, 27 и 28–30) не считаются зависимостью и указаны в самих тикетах отдельной строкой.

1. `01`
2. `02`
3. `04`
4. `03` `05`
5. `06` `09`
6. `07` `21`
7. `08` `16`
8. `10`
9. `13`
10. `11`
11. `12` `14` `23`
12. `15` `17` `24` `25`
13. `18` `19`
14. `20`
15. `22`
16. `26` `27`
17. `28` `29`
18. `30`

Критическая цепочка: `01 → 02 → 04 → 03 → 09 → 21 → 08 → 10 → 13 → 11 → 23 → 15 → 20 → 22 → 27 → 29 → 30`. Любая задержка в ядре (01–05) или в анкете/ЦО/оценке сдвигает весь проект.

## 3. Владение общими и пересекающимися маршрутами

Тикет-владелец реализует маршрут. Упоминание маршрута в другом тикете означает контракт, зависимость или совместную проверку, а не второго владельца.

| Маршрут / группа | Владелец |
|---|---|
| `GET /api/session` | 06 (использует 04, строит 05) |
| `POST /api/auth/*` | 06 |
| `POST /api/auth/telegram-*`, `POST /api/telegram/link` | 07 |
| `GET /api/demo/*` | 06 |
| `POST /api/auth/logout` | 06 |
| `GET /api/season` | 09 |
| `GET /api/site` | 24 |
| `GET /api/files/[id]`, `GET /api/avatars/[key]`, `/media/site/*`, `robots.txt`, `sitemap.xml`, `llms.txt` | 24 |
| `POST /api/cabinet/profile/avatar`, `avatar-delete` | 08 |
| `GET/POST /api/notifications/preferences`, `GET /api/notifications`, `POST /api/notifications/read` | 21 |
| `POST /api/notifications/arrival`, `GET /api/cabinet/arrival/[id]` | 15 |
| `POST /api/push/subscribe`, `unsubscribe` | 22 |
| `GET /api/cabinet/application*`, `POST /api/staff/applications/assign-all`, `reassign`, `GET /api/staff/reviewers` | 10 |
| `GET/POST /api/staff/applications/[id]*`, `/staff/reviews/*` | 11 |
| `GET /api/staff/decisions/*` (кроме CSV и скана) | 12 |
| `GET /api/staff/decisions/selection.csv`, `participation-scan` | 15 |
| `GET/POST /api/staff/assessment` (сборы, приглашения, напоминания, уведомления) | 13 |
| `GET/POST /api/staff/assessment` (группы, заметки, явка, переносы, задания) | 14 |
| `/api/staff/interviews/*` (расписание, слоты, импорт, пересчёт, восстановление) | 16 |
| `/api/cabinet/interview/*` | 17 |
| `/api/staff/interviews/*` (приглашения, резерв, экспорт) | 18 |
| `/api/staff/interviews/note`, `notes`, `/api/admin/interview-guide/*` | 19 |
| Callback `iv:*` | 19 |
| Callback `ivc:*`, `arrive:*`, `login:*`, `/start`, `/password` | 20 |
| `/api/staff/me*`, `/api/staff/{team,colleagues,nav,invites,roles}`, `/api/admin/people/*`, `/api/admin/roles/*`, `/api/admin/audit` | 23 |
| `/api/admin/site/*`, `/api/admin/broadcast/preview|send` | 24 |
| `/api/admin/quiz/*`, `/api/cabinet/{games,test,daily,rating}*` | 25 |
| `/api/staff/dashboards*` | 26 |
| `/api/admin/assessment-tasks*` | 14 |

## 4. Результаты приёмки

- 30 файлов, у каждого все 16 разделов шаблона, нет `TBD`/`TODO`, у каждого заполнен чек-лист.
- Покрытие: 166 API-маршрутов, 4 публичных маршрута, 46 страниц, 52 таблицы, 14 enum, 11 скриптов, 93 тестовых файла, все команды и callback бота, 7 заданий worker/материализаторов.
- Граф ациклический; проверено топологической сортировкой (18 волн).
- Исправлено при приёмке:
  - миграций Prisma в исходнике **38**, а не 37 (ориентир из брифа);
  - из `Требует` убраны зависимости «проверяется вместе» и встречные ссылки, создававшие циклы (08↔10↔11↔13, 12↔15, 11↔19, 08↔23, 27↔28↔30 и другие);
  - владение пересекающимися маршрутами сведено в таблицу выше: 08/21 (настройки уведомлений), 08/23 (`/staff/me`), 08/24 (аватар), 12/15 (CSV и скан);
  - в карте исходника исправлены `index`-маршруты Nitro (`.../index.get.ts` → `/api/...`);
  - в 27–29 уточнено распределение 46 страниц: 2 в 27, 18 в 28, 26 в 29.
- Секретов, дампов, uploads и персональных данных в новом репозитории нет; исходный репозиторий не изменён.
- Публичный GitHub-репозиторий не создан: ждёт отдельной команды.

## 5. Порядок запуска реализации

Только после команды «Реализуй»: сначала `core-db` (01–05) один, затем волны 5–11 для серверных зон, затем клиентские 27–29 после стабилизации контрактов, `qa-release` (30) постоянно и финально. Точные границы зон и правила общих файлов описаны в задании на реализацию.
