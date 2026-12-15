# Карта исходного проекта

Снимок исходника для авторов тикетов. Источник истины — сам код в `/Users/egor/ША сайт + отбор`.

- Коммит: `654630f` (`654630f6b621fa6543e0f0899509a74cb2721ec1`)
- Дата фиксации: 2026-12-15
- Незакоммиченные файлы исходника: `app/components/dash/DivergingBars.vue`, `app/components/dash/Table.vue`, `docs/plans/2026-11-20-fastapi-migration.md`. В базовую версию без решения владельца не входят.

## Сводка

- API-обработчиков: **166** (GET — 66, POST — 100); API-тестов: 3.
- Публичных HTTP-маршрутов вне `/api`: **4**.
- Страниц: **46**; компонентов `.vue`: **88**.
- Моделей Prisma: **52**; enum: **14**; каталогов миграций: **38** (DML есть в 7).
- Тестовых файлов: **93** (lib — 76, server — 3, bot — 3, app — 11).
- Файлов бота в `bot/`: **10**; файлов в `scripts/`: **11**.

> В предварительных оценках указывалось 37 миграций; фактически каталогов миграций 38. Везде ниже используется фактическое число.

## 1. API-маршруты (`server/api`)

Маршрут показан в нотации Nuxt/Nitro (динамические сегменты — `[id]`). В FastAPI они станут `{id}` при сохранении пути. Колонка «Проверки» извлечена автоматически и может быть неполной для multipart-обработчиков — авторы тикетов обязаны сверить исходник.

### Auth (9)

| Метод | Путь | Исходник | Проверки |
|---|---|---|---|
| POST | `/api/auth/invite-accept` | `server/api/auth/invite-accept.post.ts` | — (см. исходник) |
| GET | `/api/auth/invite-check` | `server/api/auth/invite-check.get.ts` | — (см. исходник) |
| POST | `/api/auth/logout` | `server/api/auth/logout.post.ts` | — (см. исходник) |
| POST | `/api/auth/password-change` | `server/api/auth/password-change.post.ts` | requireSignedIn |
| POST | `/api/auth/password-login` | `server/api/auth/password-login.post.ts` | — (см. исходник) |
| POST | `/api/auth/telegram-code` | `server/api/auth/telegram-code.post.ts` | — (см. исходник) |
| POST | `/api/auth/telegram-login` | `server/api/auth/telegram-login.post.ts` | — (см. исходник) |
| POST | `/api/auth/telegram-miniapp` | `server/api/auth/telegram-miniapp.post.ts` | — (см. исходник) |
| GET | `/api/auth/telegram-status` | `server/api/auth/telegram-status.get.ts` | — (см. исходник) |

### Cabinet (28)

| Метод | Путь | Исходник | Проверки |
|---|---|---|---|
| POST | `/api/cabinet/application/answer` | `server/api/cabinet/application/answer.post.ts` | requireProfile |
| POST | `/api/cabinet/application/profile` | `server/api/cabinet/application/profile.post.ts` | requireProfile |
| POST | `/api/cabinet/application/submit` | `server/api/cabinet/application/submit.post.ts` | requireProfile |
| GET | `/api/cabinet/application` | `server/api/cabinet/application.get.ts` | requireUser |
| GET | `/api/cabinet/arrival/[id]` | `server/api/cabinet/arrival/[id].get.ts` | requireUser |
| POST | `/api/cabinet/assessment/answer` | `server/api/cabinet/assessment/answer.post.ts` | requireProfile |
| GET | `/api/cabinet/assessment` | `server/api/cabinet/assessment/index.get.ts` | requireUser |
| POST | `/api/cabinet/daily/solve` | `server/api/cabinet/daily/solve.post.ts` | requireSignedIn |
| GET | `/api/cabinet/daily` | `server/api/cabinet/daily.get.ts` | requireUser |
| GET | `/api/cabinet/games/board` | `server/api/cabinet/games/board.get.ts` | requireUser |
| POST | `/api/cabinet/games/result` | `server/api/cabinet/games/result.post.ts` | requireSignedIn |
| GET | `/api/cabinet/games` | `server/api/cabinet/games.get.ts` | requireUser |
| POST | `/api/cabinet/interview/book` | `server/api/cabinet/interview/book.post.ts` | requireProfile |
| POST | `/api/cabinet/interview/cancel` | `server/api/cabinet/interview/cancel.post.ts` | requireSignedIn |
| GET | `/api/cabinet/interview` | `server/api/cabinet/interview.get.ts` | requireUser |
| POST | `/api/cabinet/messages/send` | `server/api/cabinet/messages/send.post.ts` | requireSignedIn |
| GET | `/api/cabinet/messages` | `server/api/cabinet/messages.get.ts` | requireUser |
| GET | `/api/cabinet/onboarding` | `server/api/cabinet/onboarding.get.ts` | requireUser |
| POST | `/api/cabinet/onboarding` | `server/api/cabinet/onboarding.post.ts` | requireSignedIn |
| GET | `/api/cabinet/participation` | `server/api/cabinet/participation/index.get.ts` | requireUser |
| POST | `/api/cabinet/participation/submit` | `server/api/cabinet/participation/submit.post.ts` | requireProfile |
| POST | `/api/cabinet/profile/avatar-delete` | `server/api/cabinet/profile/avatar-delete.post.ts` | requireSignedIn |
| POST | `/api/cabinet/profile/avatar` | `server/api/cabinet/profile/avatar.post.ts` | requireSignedIn |
| POST | `/api/cabinet/profile/nickname` | `server/api/cabinet/profile/nickname.post.ts` | requireSignedIn |
| GET | `/api/cabinet/profile` | `server/api/cabinet/profile.get.ts` | requireUser |
| GET | `/api/cabinet/rating` | `server/api/cabinet/rating.get.ts` | requireUser |
| POST | `/api/cabinet/test/submit` | `server/api/cabinet/test/submit.post.ts` | requireSignedIn |
| GET | `/api/cabinet/test` | `server/api/cabinet/test.get.ts` | requireUser |

### Staff (73)

| Метод | Путь | Исходник | Проверки |
|---|---|---|---|
| GET | `/api/staff/applications/[id]/history` | `server/api/staff/applications/[id]/history.get.ts` | requireUser |
| GET | `/api/staff/applications/[id]` | `server/api/staff/applications/[id].get.ts` | requireUser |
| POST | `/api/staff/applications/assign-all` | `server/api/staff/applications/assign-all.post.ts` | requirePermission:applications.assign |
| POST | `/api/staff/applications/reassign` | `server/api/staff/applications/reassign.post.ts` | requirePermission:applications.assign |
| GET | `/api/staff/applications` | `server/api/staff/applications.get.ts` | requireUser |
| GET | `/api/staff/assessment/[id]` | `server/api/staff/assessment/[id].get.ts` | requireUser |
| POST | `/api/staff/assessment/attend` | `server/api/staff/assessment/attend.post.ts` | requirePermission:applications.assign |
| POST | `/api/staff/assessment/experts` | `server/api/staff/assessment/experts.post.ts` | requirePermission:applications.assign |
| POST | `/api/staff/assessment/group-delete` | `server/api/staff/assessment/group-delete.post.ts` | requirePermission:applications.assign |
| POST | `/api/staff/assessment/group-note` | `server/api/staff/assessment/group-note.post.ts` | requirePermission:applications.review |
| POST | `/api/staff/assessment/group` | `server/api/staff/assessment/group.post.ts` | requirePermission:applications.assign |
| GET | `/api/staff/assessment` | `server/api/staff/assessment/index.get.ts` | requireUser |
| POST | `/api/staff/assessment/invite` | `server/api/staff/assessment/invite.post.ts` | requirePermission:applications.assign |
| POST | `/api/staff/assessment/member` | `server/api/staff/assessment/member.post.ts` | requirePermission:applications.assign |
| POST | `/api/staff/assessment/message` | `server/api/staff/assessment/message.post.ts` | requirePermission:applications.assign |
| POST | `/api/staff/assessment/move` | `server/api/staff/assessment/move.post.ts` | requirePermission:applications.assign |
| GET | `/api/staff/assessment/non-attendance` | `server/api/staff/assessment/non-attendance.get.ts` | requireUser |
| GET | `/api/staff/assessment/notes` | `server/api/staff/assessment/notes.get.ts` | requireUser |
| POST | `/api/staff/assessment/notify-change` | `server/api/staff/assessment/notify-change.post.ts` | requirePermission:applications.assign |
| POST | `/api/staff/assessment/remind` | `server/api/staff/assessment/remind.post.ts` | requirePermission:applications.assign |
| POST | `/api/staff/assessment/reserve-invite` | `server/api/staff/assessment/reserve-invite.post.ts` | requirePermission:applications.assign |
| GET | `/api/staff/assessment/session/[id]` | `server/api/staff/assessment/session/[id].get.ts` | requireUser |
| POST | `/api/staff/assessment/session-delete` | `server/api/staff/assessment/session-delete.post.ts` | requirePermission:applications.assign |
| POST | `/api/staff/assessment/session` | `server/api/staff/assessment/session.post.ts` | requirePermission:applications.assign |
| POST | `/api/staff/assessment/task-note` | `server/api/staff/assessment/task-note.post.ts` | requirePermission:applications.review |
| GET | `/api/staff/colleagues` | `server/api/staff/colleagues.get.ts` | requirePermission:applications.review |
| GET | `/api/staff/dashboards/export` | `server/api/staff/dashboards/export.get.ts` | requirePermission:dashboards.view |
| GET | `/api/staff/dashboards` | `server/api/staff/dashboards.get.ts` | requirePermission:dashboards.view |
| POST | `/api/staff/decisions/bulk` | `server/api/staff/decisions/bulk.post.ts` | requirePermission:applications.decide |
| POST | `/api/staff/decisions/comment` | `server/api/staff/decisions/comment.post.ts` | requirePermission:applications.decide |
| GET | `/api/staff/decisions/comments` | `server/api/staff/decisions/comments.get.ts` | requirePermission:applications.decide |
| GET | `/api/staff/decisions/export` | `server/api/staff/decisions/export.get.ts` | requirePermission:applications.decide |
| GET | `/api/staff/decisions/participation-scan` | `server/api/staff/decisions/participation-scan.get.ts` | requirePermission:applications.decide |
| POST | `/api/staff/decisions/promote` | `server/api/staff/decisions/promote.post.ts` | requirePermission:applications.decide |
| POST | `/api/staff/decisions/publish` | `server/api/staff/decisions/publish.post.ts` | requirePermission:applications.decide |
| GET | `/api/staff/decisions/selection.csv` | `server/api/staff/decisions/selection.csv.get.ts` | requirePermission:applications.decide |
| POST | `/api/staff/decisions/set` | `server/api/staff/decisions/set.post.ts` | requirePermission:applications.decide |
| GET | `/api/staff/decisions` | `server/api/staff/decisions.get.ts` | requirePermission:applications.decide |
| GET | `/api/staff/interviewers` | `server/api/staff/interviewers.get.ts` | requirePermission:interviews.manage |
| POST | `/api/staff/interviews/booking` | `server/api/staff/interviews/booking.post.ts` | requirePermission:interviews.manage |
| POST | `/api/staff/interviews/delete` | `server/api/staff/interviews/delete.post.ts` | requirePermission:interviews.manage |
| GET | `/api/staff/interviews/export` | `server/api/staff/interviews/export.get.ts` | requirePermission:interviews.manage |
| POST | `/api/staff/interviews/import` | `server/api/staff/interviews/import.post.ts` | requirePermission:interviews.manage |
| GET | `/api/staff/interviews/invitations` | `server/api/staff/interviews/invitations.get.ts` | requirePermission:interviews.manage |
| POST | `/api/staff/interviews/invite` | `server/api/staff/interviews/invite.post.ts` | requirePermission:interviews.manage |
| POST | `/api/staff/interviews/note` | `server/api/staff/interviews/note.post.ts` | requirePermission:applications.review |
| GET | `/api/staff/interviews/notes` | `server/api/staff/interviews/notes.get.ts` | requireUser |
| POST | `/api/staff/interviews/reflow` | `server/api/staff/interviews/reflow.post.ts` | requirePermission:interviews.manage |
| GET | `/api/staff/interviews/reserve-invitations` | `server/api/staff/interviews/reserve-invitations.get.ts` | requirePermission:interviews.manage |
| POST | `/api/staff/interviews/reserve-invitations` | `server/api/staff/interviews/reserve-invitations.post.ts` | requirePermission:interviews.manage |
| POST | `/api/staff/interviews/restore` | `server/api/staff/interviews/restore.post.ts` | requirePermission:interviews.manage |
| POST | `/api/staff/interviews/room` | `server/api/staff/interviews/room.post.ts` | requireUser |
| POST | `/api/staff/interviews/slot-interviewers` | `server/api/staff/interviews/slot-interviewers.post.ts` | requirePermission:interviews.manage |
| POST | `/api/staff/interviews/slots` | `server/api/staff/interviews/slots.post.ts` | requirePermission:interviews.manage |
| GET | `/api/staff/interviews` | `server/api/staff/interviews.get.ts` | requireUser |
| POST | `/api/staff/invites` | `server/api/staff/invites.post.ts` | requirePermission:users.manage |
| POST | `/api/staff/me/profile` | `server/api/staff/me/profile.post.ts` | requireSignedIn |
| GET | `/api/staff/me` | `server/api/staff/me.get.ts` | requireUser |
| GET | `/api/staff/messages/[id]` | `server/api/staff/messages/[id].get.ts` | requirePermission:messages.reply |
| POST | `/api/staff/messages/open` | `server/api/staff/messages/open.post.ts` | requirePermission:messages.reply |
| POST | `/api/staff/messages/send` | `server/api/staff/messages/send.post.ts` | requirePermission:messages.reply |
| GET | `/api/staff/messages` | `server/api/staff/messages.get.ts` | requirePermission:messages.reply |
| GET | `/api/staff/nav` | `server/api/staff/nav.get.ts` | requireUser |
| GET | `/api/staff/reviewers` | `server/api/staff/reviewers.get.ts` | requirePermission:applications.assign |
| POST | `/api/staff/reviews/release` | `server/api/staff/reviews/release.post.ts` | requirePermission:applications.review |
| POST | `/api/staff/reviews/score` | `server/api/staff/reviews/score.post.ts` | requirePermission:applications.review |
| POST | `/api/staff/reviews/take` | `server/api/staff/reviews/take.post.ts` | requirePermission:applications.review |
| POST | `/api/staff/reviews/text` | `server/api/staff/reviews/text.post.ts` | requirePermission:applications.review |
| POST | `/api/staff/reviews/transfer` | `server/api/staff/reviews/transfer.post.ts` | requirePermission:applications.review |
| GET | `/api/staff/roles` | `server/api/staff/roles.get.ts` | requirePermission:users.manage |
| POST | `/api/staff/stages/update` | `server/api/staff/stages/update.post.ts` | requirePermission:stages.manage |
| GET | `/api/staff/stages` | `server/api/staff/stages.get.ts` | requirePermission:stages.manage |
| GET | `/api/staff/team` | `server/api/staff/team.get.ts` | requirePermission:users.manage |

### Admin (40)

| Метод | Путь | Исходник | Проверки |
|---|---|---|---|
| POST | `/api/admin/assessment-tasks/delete` | `server/api/admin/assessment-tasks/delete.post.ts` | requirePermission:forms.manage |
| POST | `/api/admin/assessment-tasks/save` | `server/api/admin/assessment-tasks/save.post.ts` | requirePermission:forms.manage |
| GET | `/api/admin/assessment-tasks` | `server/api/admin/assessment-tasks.get.ts` | requirePermission:forms.manage |
| GET | `/api/admin/audit` | `server/api/admin/audit.get.ts` | requirePermission:audit.view |
| GET | `/api/admin/broadcast/arrival-results` | `server/api/admin/broadcast/arrival-results.get.ts` | requirePermission:notifications.broadcast |
| GET | `/api/admin/broadcast/preview` | `server/api/admin/broadcast/preview.get.ts` | requirePermission:notifications.broadcast |
| POST | `/api/admin/broadcast/send` | `server/api/admin/broadcast/send.post.ts` | requirePermission:notifications.broadcast |
| POST | `/api/admin/forms/criterion` | `server/api/admin/forms/criterion.post.ts` | requirePermission:forms.manage |
| POST | `/api/admin/forms/delete` | `server/api/admin/forms/delete.post.ts` | requirePermission:forms.manage |
| POST | `/api/admin/forms/marker` | `server/api/admin/forms/marker.post.ts` | requirePermission:forms.manage |
| POST | `/api/admin/forms/move` | `server/api/admin/forms/move.post.ts` | requirePermission:forms.manage |
| POST | `/api/admin/forms/question` | `server/api/admin/forms/question.post.ts` | requirePermission:forms.manage |
| POST | `/api/admin/forms/section` | `server/api/admin/forms/section.post.ts` | requirePermission:forms.manage |
| GET | `/api/admin/forms` | `server/api/admin/forms.get.ts` | requirePermission:forms.manage |
| POST | `/api/admin/interview-guide/delete` | `server/api/admin/interview-guide/delete.post.ts` | requirePermission:forms.manage |
| POST | `/api/admin/interview-guide/move` | `server/api/admin/interview-guide/move.post.ts` | requirePermission:forms.manage |
| POST | `/api/admin/interview-guide/save` | `server/api/admin/interview-guide/save.post.ts` | requirePermission:forms.manage |
| GET | `/api/admin/interview-guide` | `server/api/admin/interview-guide.get.ts` | requirePermission:forms.manage |
| POST | `/api/admin/people/accept-application` | `server/api/admin/people/accept-application.post.ts` | requirePermission:users.manage, requirePermission:applications.assign |
| POST | `/api/admin/people/block` | `server/api/admin/people/block.post.ts` | requirePermission:users.manage |
| GET | `/api/admin/people/delete-check` | `server/api/admin/people/delete-check.get.ts` | requirePermission:users.manage, requirePermission:roles.manage |
| POST | `/api/admin/people/delete` | `server/api/admin/people/delete.post.ts` | requirePermission:users.manage, requirePermission:roles.manage |
| POST | `/api/admin/people/grant` | `server/api/admin/people/grant.post.ts` | requirePermission:users.manage |
| POST | `/api/admin/people/invite` | `server/api/admin/people/invite.post.ts` | requirePermission:users.manage |
| POST | `/api/admin/people/reset-nick` | `server/api/admin/people/reset-nick.post.ts` | requirePermission:users.manage |
| POST | `/api/admin/people/revoke` | `server/api/admin/people/revoke.post.ts` | requirePermission:users.manage |
| POST | `/api/admin/people/telegram` | `server/api/admin/people/telegram.post.ts` | requirePermission:users.manage |
| GET | `/api/admin/people` | `server/api/admin/people.get.ts` | requirePermission:users.manage |
| POST | `/api/admin/quiz/delete` | `server/api/admin/quiz/delete.post.ts` | requirePermission:forms.manage |
| POST | `/api/admin/quiz/move` | `server/api/admin/quiz/move.post.ts` | requirePermission:forms.manage |
| GET | `/api/admin/quiz/results.csv` | `server/api/admin/quiz/results.csv.get.ts` | requirePermission:applications.view_all |
| GET | `/api/admin/quiz/results` | `server/api/admin/quiz/results.get.ts` | requirePermission:forms.manage |
| POST | `/api/admin/quiz/save` | `server/api/admin/quiz/save.post.ts` | requirePermission:forms.manage |
| GET | `/api/admin/quiz` | `server/api/admin/quiz.get.ts` | requirePermission:forms.manage |
| POST | `/api/admin/roles/delete` | `server/api/admin/roles/delete.post.ts` | requirePermission:roles.manage |
| POST | `/api/admin/roles/save` | `server/api/admin/roles/save.post.ts` | requirePermission:roles.manage |
| GET | `/api/admin/roles` | `server/api/admin/roles.get.ts` | requireUser |
| POST | `/api/admin/site/images` | `server/api/admin/site/images.post.ts` | requirePermission:content.manage |
| POST | `/api/admin/site/save` | `server/api/admin/site/save.post.ts` | requirePermission:content.manage |
| GET | `/api/admin/site` | `server/api/admin/site.get.ts` | requirePermission:content.manage |

### Notifications и Push (7)

| Метод | Путь | Исходник | Проверки |
|---|---|---|---|
| POST | `/api/notifications/arrival` | `server/api/notifications/arrival.post.ts` | requireSignedIn |
| GET | `/api/notifications/preferences` | `server/api/notifications/preferences.get.ts` | requireUser |
| POST | `/api/notifications/preferences` | `server/api/notifications/preferences.post.ts` | requireSignedIn |
| POST | `/api/notifications/read` | `server/api/notifications/read.post.ts` | requireSignedIn |
| GET | `/api/notifications` | `server/api/notifications.get.ts` | requireUser |
| POST | `/api/push/subscribe` | `server/api/push/subscribe.post.ts` | requireSignedIn |
| POST | `/api/push/unsubscribe` | `server/api/push/unsubscribe.post.ts` | requireSignedIn |

### Demo, Telegram, файлы, аватары (6)

| Метод | Путь | Исходник | Проверки |
|---|---|---|---|
| GET | `/api/avatars/[key]` | `server/api/avatars/[key].get.ts` | — (см. исходник) |
| GET | `/api/demo/accounts` | `server/api/demo/accounts.get.ts` | requireDemo |
| POST | `/api/demo/login` | `server/api/demo/login.post.ts` | requireDemo |
| POST | `/api/demo/reset` | `server/api/demo/reset.post.ts` | requireDemo |
| GET | `/api/files/[id]` | `server/api/files/[id].get.ts` | requireUser |
| POST | `/api/telegram/link` | `server/api/telegram/link.post.ts` | requireSignedIn |

### Общие (3)

| Метод | Путь | Исходник | Проверки |
|---|---|---|---|
| GET | `/api/season` | `server/api/season.get.ts` | — (см. исходник) |
| GET | `/api/session` | `server/api/session.get.ts` | currentUser |
| GET | `/api/site` | `server/api/site.get.ts` | — (см. исходник) |

API-тесты: `server/api/admin/people/accept-application.test.ts`, `server/api/cabinet/test/submit.test.ts`, `server/api/staff/applications/reassign.test.ts`

## 2. Публичные HTTP-маршруты (`server/routes`)

| Путь | Исходник | Назначение |
|---|---|---|
| `/robots.txt` | `server/routes/robots.txt.ts` | Правила обхода для поисковиков |
| `/sitemap.xml` | `server/routes/sitemap.xml.ts` | Карта сайта |
| `/llms.txt` | `server/routes/llms.txt.ts` | Описание платформы для LLM/поисковых агентов |
| `/media/site/[id]/[file]` | `server/routes/media/site/[id]/[file].ts` | Раздача webp-вариантов фото сайта с вечным кешем |

## 3. Страницы (`app/pages`)

| Маршрут | Файл |
|---|---|
| `/cabinet/application` | `app/pages/cabinet/application.vue` |
| `/cabinet/arrival/[id]` | `app/pages/cabinet/arrival/[id].vue` |
| `/cabinet/assessment` | `app/pages/cabinet/assessment.vue` |
| `/cabinet/daily` | `app/pages/cabinet/daily.vue` |
| `/cabinet/games/[game]` | `app/pages/cabinet/games/[game].vue` |
| `/cabinet/games` | `app/pages/cabinet/games/index.vue` |
| `/cabinet/homework` | `app/pages/cabinet/homework.vue` |
| `/cabinet` | `app/pages/cabinet/index.vue` |
| `/cabinet/interview` | `app/pages/cabinet/interview.vue` |
| `/cabinet/messages` | `app/pages/cabinet/messages.vue` |
| `/cabinet/participation` | `app/pages/cabinet/participation.vue` |
| `/cabinet/profile` | `app/pages/cabinet/profile.vue` |
| `/cabinet/rating` | `app/pages/cabinet/rating.vue` |
| `/cabinet/settings` | `app/pages/cabinet/settings.vue` |
| `/cabinet/welcome` | `app/pages/cabinet/welcome.vue` |
| `/` | `app/pages/index.vue` |
| `/invite/[token]` | `app/pages/invite/[token].vue` |
| `/login` | `app/pages/login.vue` |
| `/password` | `app/pages/password.vue` |
| `/staff/admin/assessment-tasks` | `app/pages/staff/admin/assessment-tasks.vue` |
| `/staff/admin/audit` | `app/pages/staff/admin/audit.vue` |
| `/staff/admin/broadcast` | `app/pages/staff/admin/broadcast.vue` |
| `/staff/admin/forms-preview` | `app/pages/staff/admin/forms-preview.vue` |
| `/staff/admin/forms` | `app/pages/staff/admin/forms.vue` |
| `/staff/admin/guide` | `app/pages/staff/admin/guide.vue` |
| `/staff/admin` | `app/pages/staff/admin/index.vue` |
| `/staff/admin/people` | `app/pages/staff/admin/people.vue` |
| `/staff/admin/quiz` | `app/pages/staff/admin/quiz.vue` |
| `/staff/admin/roles` | `app/pages/staff/admin/roles.vue` |
| `/staff/admin/site` | `app/pages/staff/admin/site.vue` |
| `/staff/all` | `app/pages/staff/all.vue` |
| `/staff/applications/[id]` | `app/pages/staff/applications/[id].vue` |
| `/staff/assessment/[id]` | `app/pages/staff/assessment/[id].vue` |
| `/staff/assessment` | `app/pages/staff/assessment/index.vue` |
| `/staff/assessment/non-attendance` | `app/pages/staff/assessment/non-attendance.vue` |
| `/staff/assessment/session/[id]` | `app/pages/staff/assessment/session/[id].vue` |
| `/staff/dashboards` | `app/pages/staff/dashboards.vue` |
| `/staff/decisions` | `app/pages/staff/decisions.vue` |
| `/staff/homework` | `app/pages/staff/homework.vue` |
| `/staff` | `app/pages/staff/index.vue` |
| `/staff/interviews` | `app/pages/staff/interviews.vue` |
| `/staff/me` | `app/pages/staff/me.vue` |
| `/staff/messages` | `app/pages/staff/messages.vue` |
| `/staff/stages` | `app/pages/staff/stages.vue` |
| `/test` | `app/pages/test.vue` |
| `/tg` | `app/pages/tg.vue` |

Страницы по разделам: публичные — `index`, `login`, `password`, `invite/[token]`, `test`, `tg`; кабинет кандидата — 15 файлов в `app/pages/cabinet/`; кабинет организатора — `app/pages/staff/` и `app/pages/staff/admin/` (25 файлов).

## 4. Компоненты (`app/components`)

- **admin/** (6): `admin/ArrivalPollResults.vue`, `admin/CriterionForm.vue`, `admin/Items.vue`, `admin/PhotoList.vue`, `admin/QuestionForm.vue`, `admin/SectionForm.vue`
- **app/** (13): `app/ApplicationCard.vue`, `app/AssessmentCard.vue`, `app/Chat.vue`, `app/DemoBar.vue`, `app/DemoLogin.vue`, `app/DemoParticipationInvite.vue`, `app/Header.vue`, `app/InterviewCard.vue`, `app/InviteForm.vue`, `app/Mark.vue`, `app/NotificationBell.vue`, `app/StageTimeline.vue`, `app/UpdateBar.vue`
- **dash/** (10): `dash/BarList.vue`, `dash/Card.vue`, `dash/Columns.vue`, `dash/DivergingBars.vue`, `dash/GroupedColumns.vue`, `dash/Histogram.vue`, `dash/LineChart.vue`, `dash/Reviewers.vue`, `dash/Stat.vue`, `dash/Table.vue`
- **form/** (3): `form/Question.vue`, `form/RichHelp.vue`, `form/Wizard.vue`
- **game/** (12): `game/Board.vue`, `game/Catch.vue`, `game/DailyGame.vue`, `game/Memory.vue`, `game/Merge.vue`, `game/Pixel.vue`, `game/Quiz.vue`, `game/Result.vue`, `game/ShaTest.vue`, `game/Slide.vue`, `game/Snake.vue`, `game/Tetris.vue`
- **landing/** (17): `landing/About.vue`, `landing/CtaPanel.vue`, `landing/Faq.vue`, `landing/Finale.vue`, `landing/Footer.vue`, `landing/Header.vue`, `landing/Hero.vue`, `landing/History.vue`, `landing/Interlude.vue`, `landing/Marquee.vue`, `landing/Mascot.vue`, `landing/People.vue`, `landing/PhotoSlider.vue`, `landing/Program.vue`, `landing/Scrollbar.vue`, `landing/Selection.vue`, `landing/Venue.vue`
- **staff/** (18): `staff/AdminNav.vue`, `staff/ApplicationList.vue`, `staff/AssessmentGroupForm.vue`, `staff/AssessmentHomeworkLinks.vue`, `staff/AssessmentMove.vue`, `staff/AssessmentNotes.vue`, `staff/AssessmentSessionForm.vue`, `staff/Avatar.vue`, `staff/FacultyFilter.vue`, `staff/Guide.vue`, `staff/InterviewBookingControl.vue`, `staff/InterviewInvitations.vue`, `staff/InterviewScheduleImport.vue`, `staff/ReserveInterviewInvitations.vue`, `staff/ReviewHistory.vue`, `staff/ReviewPanel.vue`, `staff/StatusPill.vue`, `staff/Thread.vue`
- **ui/** (9): `ui/Button.vue`, `ui/Checkbox.vue`, `ui/DatePicker.vue`, `ui/DateTime.vue`, `ui/Input.vue`, `ui/Notice.vue`, `ui/Select.vue`, `ui/Textarea.vue`, `ui/Time.vue`

Composables (`app/composables`): `useAction.ts`, `useAdminSections.ts`, `useAssessmentNotes.ts`, `useAutosave.ts`, `useFacultyFilter.ts`, `usePush.ts`, `useSession.ts`, `useStopwatch.ts`, `useTelegramLogin.ts`
Утилиты (`app/utils`): `avatar.ts`, `calendar.test.ts`, `calendar.ts`, `chart.ts`, `moscow.ts`, `rich-help.test.ts`, `rich-help.ts`, `telegram.ts`

Ключевые клиентские каталоги: `app/landing/` (Three.js/GSAP/раскладка/лента/CTA), `app/games/` (правила игр и данные квиза), `app/service-worker/sw.ts`, `app/assets/css/main.css`, `app/plugins/`, `app/layouts/`.

## 5. Схема данных (`prisma/schema.prisma`)

Модели (52): `User`, `Role`, `UserRole`, `Session`, `LoginAttempt`, `TelegramLoginCode`, `EmailLoginCode`, `StaffInvite`, `Season`, `Stage`, `FormQuestion`, `FormSection`, `Application`, `Answer`, `Criterion`, `Marker`, `Review`, `ReviewScore`, `ReviewMarker`, `StageDecision`, `FinalDecisionComment`, `Upload`, `Submission`, `InterviewSlot`, `SlotInterviewer`, `InterviewBooking`, `InterviewQuestion`, `InterviewNote`, `Notification`, `NotificationPreference`, `NotificationDelivery`, `PushSubscription`, `TelegramLinkCode`, `MessageThread`, `Message`, `AuditLog`, `GameResult`, `QuizQuestion`, `QuizAttempt`, `DailySolution`, `SiteContent`, `SiteImage`, `Settings`, `AssessmentGroup`, `AssessmentMember`, `AssessmentExpert`, `AssessmentSession`, `AssessmentInvite`, `AssessmentTask`, `AssessmentTaskNote`, `AssessmentGroupNote`, `Participation`

Перечисления (14): `UserStatus`, `StageKind`, `QuestionType`, `QuestionFormat`, `ApplicationStatus`, `NotificationChannel`, `NotificationCategory`, `DeliveryStatus`, `MessageAuthor`, `MessageVia`, `DecisionOutcome`, `StageMode`, `GameKind`, `AssessmentAnswer`

Физические имена таблиц и колонок — camelCase в кавычках; enum-типы названы в PascalCase. Время — `TIMESTAMP(3)` без часового пояса (UTC naive). Подробности типов, индексов и внешних ключей — в `prisma/schema.prisma` и `prisma/migrations/*/migration.sql`.

### Миграции Prisma

- `20260927215930_init`
- `20260930222227_anketa`
- `20261001063235_soobshcheniya`
- `20261001064930_resheniya_i_domashka`
- `20261001070006_sobesedovaniya`
- `20261001125413_site_content`
- `20261001132424_game_results`
- `20261001215715_site_images`
- `20261004172756_tetris_game`
- `20261004181111_pixel_game`
- `20261006010528_profile_nicknames` — **есть DML**
- `20261008114021_form_sections` — **есть DML**
- `20261008123610_assessment_center`
- `20261008123644_assessment_stage` — **есть DML**
- `20261008170044_excel_markers` — **есть DML**
- `20261008181319_review_released`
- `20261008202413_quiz_attempts`
- `20261009001131_user_onboarding`
- `20261009004007_rename_consent`
- `20261010004402_interview_guide`
- `20261010005932_interview_guide_seed` — **есть DML**
- `20261016094859_user_login`
- `20261016100849_temp_password`
- `20261016115648_section_homework`
- `20261016162456_criterion_indicators`
- `20261016211032_criterion_examples`
- `20261024223500_assessment_self_booking`
- `20261025192754_assessment_sessions`
- `20261025202536_assessment_session_capacity`
- `20261025205559_assessment_reserve_queue`
- `20261027164910_assessment_day_booking` — **есть DML**
- `20261101143000_interview_campus_booking` — **есть DML**
- `20261101230621_interview_slot_archive`
- `20261108120000_final_reserve`
- `20261109010000_final_decision_comments`
- `20261118000000_participation`
- `20261126000000_arrival_poll`
- `20261126120000_arrival_poll_options`

DML найден в 7 миграциях: `20261006010528_profile_nicknames`, `20261008114021_form_sections`, `20261008123644_assessment_stage`, `20261008170044_excel_markers`, `20261010005932_interview_guide_seed`, `20261027164910_assessment_day_booking`, `20261101143000_interview_campus_booking`.

### Таблицы и связи

| Модель | Физическая таблица | Назначение (по комментариям схемы) |
|---|---|---|
| `User` | `users` | см. `prisma/schema.prisma` |
| `Role` | `roles` | см. `prisma/schema.prisma` |
| `UserRole` | `user_roles` | см. `prisma/schema.prisma` |
| `Session` | `sessions` | см. `prisma/schema.prisma` |
| `LoginAttempt` | `login_attempts` | см. `prisma/schema.prisma` |
| `TelegramLoginCode` | `telegram_login_codes` | см. `prisma/schema.prisma` |
| `EmailLoginCode` | `email_login_codes` | см. `prisma/schema.prisma` |
| `StaffInvite` | `staff_invites` | см. `prisma/schema.prisma` |
| `Season` | `seasons` | см. `prisma/schema.prisma` |
| `Stage` | `stages` | см. `prisma/schema.prisma` |
| `FormQuestion` | `form_questions` | см. `prisma/schema.prisma` |
| `FormSection` | `form_sections` | см. `prisma/schema.prisma` |
| `Application` | `applications` | см. `prisma/schema.prisma` |
| `Answer` | `answers` | см. `prisma/schema.prisma` |
| `Criterion` | `criteria` | см. `prisma/schema.prisma` |
| `Marker` | `markers` | см. `prisma/schema.prisma` |
| `Review` | `reviews` | см. `prisma/schema.prisma` |
| `ReviewScore` | `review_scores` | см. `prisma/schema.prisma` |
| `ReviewMarker` | `review_markers` | см. `prisma/schema.prisma` |
| `StageDecision` | `stage_decisions` | см. `prisma/schema.prisma` |
| `FinalDecisionComment` | `final_decision_comments` | см. `prisma/schema.prisma` |
| `Upload` | `uploads` | см. `prisma/schema.prisma` |
| `Submission` | `submissions` | см. `prisma/schema.prisma` |
| `InterviewSlot` | `interview_slots` | см. `prisma/schema.prisma` |
| `SlotInterviewer` | `slot_interviewers` | см. `prisma/schema.prisma` |
| `InterviewBooking` | `interview_bookings` | см. `prisma/schema.prisma` |
| `InterviewQuestion` | `interview_questions` | см. `prisma/schema.prisma` |
| `InterviewNote` | `interview_notes` | см. `prisma/schema.prisma` |
| `Notification` | `notifications` | см. `prisma/schema.prisma` |
| `NotificationPreference` | `notification_preferences` | см. `prisma/schema.prisma` |
| `NotificationDelivery` | `notification_deliveries` | см. `prisma/schema.prisma` |
| `PushSubscription` | `push_subscriptions` | см. `prisma/schema.prisma` |
| `TelegramLinkCode` | `telegram_link_codes` | см. `prisma/schema.prisma` |
| `MessageThread` | `message_threads` | см. `prisma/schema.prisma` |
| `Message` | `messages` | см. `prisma/schema.prisma` |
| `AuditLog` | `audit_logs` | см. `prisma/schema.prisma` |
| `GameResult` | `game_results` | см. `prisma/schema.prisma` |
| `QuizQuestion` | `quiz_questions` | см. `prisma/schema.prisma` |
| `QuizAttempt` | `quiz_attempts` | см. `prisma/schema.prisma` |
| `DailySolution` | `daily_solutions` | см. `prisma/schema.prisma` |
| `SiteContent` | `site_contents` | см. `prisma/schema.prisma` |
| `SiteImage` | `site_images` | см. `prisma/schema.prisma` |
| `Settings` | `settings` | см. `prisma/schema.prisma` |
| `AssessmentGroup` | `assessment_groups` | см. `prisma/schema.prisma` |
| `AssessmentMember` | `assessment_members` | см. `prisma/schema.prisma` |
| `AssessmentExpert` | `assessment_experts` | см. `prisma/schema.prisma` |
| `AssessmentSession` | `assessment_sessions` | см. `prisma/schema.prisma` |
| `AssessmentInvite` | `assessment_invites` | см. `prisma/schema.prisma` |
| `AssessmentTask` | `assessment_tasks` | см. `prisma/schema.prisma` |
| `AssessmentTaskNote` | `assessment_task_notes` | см. `prisma/schema.prisma` |
| `AssessmentGroupNote` | `assessment_group_notes` | см. `prisma/schema.prisma` |
| `Participation` | `participation` | см. `prisma/schema.prisma` |

## 6. Telegram-бот (`bot/`)

| Файл | Строк | Назначение / команды |
|---|---|---|
| `bot/arrival.test.ts` | 102 | Тесты опросов явки |
| `bot/arrival.ts` | 20 | Callback `arrive:(yes|no):<id>` для опросов явки |
| `bot/candidate-interviews.ts` | 119 | Кандидат: `! собес`, callback `ivc:`, просмотр и запись/перенос через бота |
| `bot/entry.test.ts` | 31 | Тесты приветствия |
| `bot/entry.ts` | 22 | Приветствие и клавиатура входа в Mini App |
| `bot/interview-panel.ts` | 35 | Сборка inline-панели собеседований |
| `bot/interviews.test.ts` | 172 | Тесты бота собеседований |
| `bot/interviews.ts` | 186 | Мастер собеседований: `/help`, `!помощь`, `/interviews`, `/today`, `/tomorrow`, `/cancel`, callback `iv:`, текстовые черновики |
| `bot/main.ts` | 224 | Точка входа: `/password`, `/start` (`login_`, `link_`, `reset`, `parent_consent`), callback `login:`, `login_no`, сообщения и документы |
| `bot/participation.ts` | 43 | Приём скана родительского согласия и пояснение |

Бот использует grammY и читает общую базу напрямую; исходящие уведомления отправляет worker сайта. Команды и callback-контракты должны быть перенесены дословно, включая совместимость старых кнопок.

## 7. Фоновые задачи и worker

Плагин `server/plugins/notification-worker.ts` запускает интервал 5 секунд. Раз в минуту вызываются материализаторы: `materializeParticipationReminders()` (`lib/participation/store.ts`), `materializeReminders()` (`lib/interviews/reminders.ts`), `materializeStageOpen()` (`lib/notifications/stage-open.ts`), `materializeApplicationDeadline()` и `materializeAssessmentReminders()` (`lib/notifications/selection-reminders.ts`). На каждом проходе: `materializeReserveInvitations()` (`lib/interviews/reserve-invitations.ts`) и `processDeliveries({ senders })` (`lib/notifications/worker.ts`) с отправителями `createTelegramSender()` (`lib/notifications/telegram-sender.ts`) и `createPushSender()` (`lib/notifications/push-sender.ts`).

Worker включается при `NODE_ENV !== "test"` и `NOTIFICATION_WORKER !== "off"`. Бот worker не запускает.

## 8. Скрипты (`scripts/`)

| Файл | Строк | Назначение |
|---|---|---|
| `scripts/apply-portrait.ts` | 177 | Перенос портрета участника (критерии, маркеры, вопросы, задания) из таблиц организаторов; только при отсутствии оценок/ответов |
| `scripts/co-reopen-cant.ts` | 95 | Служебное переоткрытие ответов ЦО для категории CANT (одноразовая операция) |
| `scripts/demo-applications.ts` | 185 | Демо-кандидаты с отправленными анкетами и второй мастер; только не на проде |
| `scripts/demo-reset.ts` | 20 | Сброс демо-данных |
| `scripts/import-bot-test.ts` | 149 | Импорт результатов теста про ША из старого бота (`source=BOT`) |
| `scripts/loadtest-clean.ts` | 37 | Очистка данных нагрузочного стенда |
| `scripts/loadtest-seed.ts` | 97 | Наполнение нагрузочного стенда |
| `scripts/make-stickers.ts` | 110 | Генерация наклеек с белой обводкой для лендинга |
| `scripts/set-password.ts` | 57 | Выдача нового случайного пароля человеку (почта/логин) |
| `scripts/share.sh` | 88 | Временная публичная ссылка через Cloudflare quick tunnel (dev-утилита) |
| `scripts/test-db-sync.ts` | 19 | Накат миграций на тестовую базу `sha_test` |

Служебные команды из `package.json`: `db:migrate`, `db:seed`, `db:demo`, `db:reset`, `user:password`, `bot`, `share`, `loadtest*`.

## 9. Тесты

| Группа | Количество | Файлы |
|---|---|---|
| lib | 76 | `lib/admin/audit.test.ts`, `lib/admin/broadcast.test.ts`, `lib/admin/forms.test.ts`, `lib/admin/interview-guide.test.ts`, `lib/admin/people-delete.test.ts`, `lib/admin/people.test.ts`, `lib/admin/quiz.test.ts`, `lib/admin/roles.test.ts`, `lib/applications/accept-by-staff.test.ts`, `lib/applications/assign.test.ts`, `lib/applications/candidate.test.ts`, `lib/applications/decisions.test.ts`, `lib/applications/final-export.test.ts`, `lib/applications/form.test.ts`, `lib/applications/history.test.ts`, `lib/applications/homework.test.ts`, `lib/applications/review-booking.test.ts`, `lib/applications/review.test.ts`, `lib/applications/staff.test.ts`, `lib/assessment/attendance-report.test.ts`, `lib/assessment/candidate.test.ts`, `lib/assessment/capacity.test.ts`, `lib/assessment/day-booking.test.ts`, `lib/assessment/groups.test.ts`, `lib/assessment/non-attendance.test.ts`, `lib/assessment/notes.test.ts`, `lib/assessment/reserve-queue.test.ts`, `lib/assessment/rules.test.ts`, `lib/assessment/sessions.test.ts`, `lib/assessment/slots.test.ts`, `lib/auth/actor.test.ts`, `lib/auth/invite.test.ts`, `lib/auth/login.test.ts`, `lib/auth/miniapp-entry.test.ts`, `lib/auth/origin.test.ts`, `lib/auth/password-rules.test.ts`, `lib/auth/password.test.ts`, `lib/auth/telegram-init-data.test.ts`, `lib/auth/telegram-users.test.ts`, `lib/auth/temp-password.test.ts`, `lib/dashboards-more.test.ts`, `lib/dashboards.test.ts`, `lib/games/board.test.ts`, `lib/games/daily.test.ts`, `lib/games/results.test.ts`, `lib/games/sha-test-store.test.ts`, `lib/games/sha-test.test.ts`, `lib/interviews/bot-history.test.ts`, `lib/interviews/bot-staff.test.ts`, `lib/interviews/breaks.test.ts`, `lib/interviews/candidate-export.test.ts`, `lib/interviews/export.test.ts`, `lib/interviews/guide.test.ts`, `lib/interviews/import-schedule.test.ts`, `lib/interviews/interviews.test.ts`, `lib/interviews/invitations.test.ts`, `lib/interviews/rules.test.ts`, `lib/messages/bot-inbox.test.ts`, `lib/messages/threads.test.ts`, `lib/notifications/notify.test.ts`, `lib/notifications/schedule.test.ts`, `lib/notifications/selection-reminders.test.ts`, `lib/notifications/stage-open.test.ts`, `lib/notifications/telegram-sender.test.ts`, `lib/participation/participation.test.ts`, `lib/permissions.test.ts`, `lib/profile/display.test.ts`, `lib/profile/faculty.test.ts`, `lib/profile/onboarding-store.test.ts`, `lib/profile/onboarding.test.ts`, `lib/profile/profile.test.ts`, `lib/site/content.test.ts`, `lib/site/images.test.ts`, `lib/site/landing.test.ts`, `lib/stages.test.ts`, `lib/uploads.test.ts` |
| server | 3 | `server/api/admin/people/accept-application.test.ts`, `server/api/cabinet/test/submit.test.ts`, `server/api/staff/applications/reassign.test.ts` |
| bot | 3 | `bot/arrival.test.ts`, `bot/entry.test.ts`, `bot/interviews.test.ts` |
| app | 11 | `app/games/games.test.ts`, `app/games/merge.test.ts`, `app/games/pixel.test.ts`, `app/games/quiz.test.ts`, `app/games/snake.test.ts`, `app/games/tetris.test.ts`, `app/landing/cta.test.ts`, `app/landing/ribbon.test.ts`, `app/landing/stickers.test.ts`, `app/utils/calendar.test.ts`, `app/utils/rich-help.test.ts` |

## 10. Доменные модули `lib/`

| Каталог | Файлов (без тестов/generated) | Ключевые файлы |
|---|---|---|
| `lib/admin/` | 8 | `audit.ts`, `broadcast.ts`, `forms.ts`, `interview-guide.ts`, `people.ts`, `quiz.ts`, `roles.ts`, `segments.ts` |
| `lib/applications/` | 14 | `accept-by-staff.ts`, `assign.ts`, `candidate.ts`, `decisions.ts`, `defaults.ts`, `final-export.ts`, `form.ts`, `history.ts`, `homework.ts`, `notifications.ts`, `portrait.ts`, `review-store.ts` … |
| `lib/assessment/` | 9 | `attendance-report.ts`, `candidate.ts`, `capacity.ts`, `groups.ts`, `non-attendance.ts`, `notes.ts`, `rules.ts`, `sessions.ts`, `sheet.ts` |
| `lib/auth/` | 12 | `actor.ts`, `email.ts`, `invite.ts`, `login.ts`, `miniapp-entry.ts`, `origin.ts`, `password-rules.ts`, `password.ts`, `telegram-init-data.ts`, `telegram-users.ts`, `temp-password.ts`, `throttle.ts` |
| `lib/demo/` | 1 | `scenario.ts` |
| `lib/games/` | 6 | `board.ts`, `daily.ts`, `results.ts`, `rules.ts`, `sha-test-store.ts`, `sha-test.ts` |
| `lib/interviews/` | 23 | `availability.ts`, `booking.ts`, `bot-announcement.ts`, `bot-history.ts`, `bot-rules.ts`, `bot-staff.ts`, `candidate-export.ts`, `eligibility.ts`, `export-data.ts`, `export-workbook.ts`, `export.ts`, `guide.ts` … |
| `lib/messages/` | 2 | `bot-inbox.ts`, `threads.ts` |
| `lib/notifications/` | 9 | `categories.ts`, `inbox.ts`, `notify.ts`, `push-sender.ts`, `schedule.ts`, `selection-reminders.ts`, `stage-open.ts`, `telegram-sender.ts`, `worker.ts` |
| `lib/participation/` | 7 | `arrival-poll.ts`, `arrival-responses.ts`, `export.ts`, `form.ts`, `parent-consent.ts`, `scan.ts`, `store.ts` |
| `lib/profile/` | 6 | `avatar.ts`, `display.ts`, `faculty.ts`, `nickname.ts`, `onboarding-store.ts`, `onboarding.ts` |
| `lib/site/` | 4 | `content.ts`, `images.ts`, `landing.ts`, `store.ts` |
| `lib/test/` | 2 | `assessment.ts`, `db.ts` |
| `lib/` (корень) | 9 | `audit-labels.ts`, `audit.ts`, `dashboards-export.ts`, `dashboards.ts`, `db.ts`, `mail.ts`, `permissions.ts`, `stages.ts`, `uploads.ts` |

Чистые модули, которые используются и на клиенте: `applications/form.ts`, `applications/review.ts`, `auth/password-rules.ts`, `permissions.ts`, `admin/segments.ts`, `site/content.ts`, `site/landing.ts`, `games/rules.ts`, `games/sha-test.ts`, `assessment/rules.ts`, `profile/onboarding.ts`, `profile/faculty.ts`, `auth/login.ts`. Остальные модули могут использовать Prisma и серверные API. Полный перечень файлов — в дереве `lib/`.

