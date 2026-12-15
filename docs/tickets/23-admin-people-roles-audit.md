# 23 — Люди, роли, приглашения и журнал аудита

## 1. Цель и результат

Перенести административное управление организаторами: поиск людей, выдачу и отзыв ролей, блокировку, удаление с передачей работы, привязку Telegram, приглашения, редактор ролей и прав, журнал действий, навигацию и состав команды, а также личный кабинет организатора. Результат: владелец может полностью укомплектовать команду на новом бэкенде, не имея доступа к базе, а каждое действие остаётся в журнале.

## 2. Источник в старом проекте

- `server/api/admin/people.get.ts`.
- `server/api/admin/people/`: `accept-application.post.ts`, `block.post.ts`, `delete-check.get.ts`, `delete.post.ts`, `grant.post.ts`, `invite.post.ts`, `reset-nick.post.ts`, `revoke.post.ts`, `telegram.post.ts`; тест `accept-application.test.ts`.
- `server/api/admin/roles.get.ts`, `roles/save.post.ts`, `roles/delete.post.ts`.
- `server/api/admin/audit.get.ts`.
- `server/api/staff/team.get.ts`, `staff/colleagues.get.ts`, `staff/nav.get.ts`, `staff/invites.post.ts`, `staff/me.get.ts`, `staff/me/profile.post.ts`, `staff/roles.get.ts`.
- `lib/admin/people.ts` (270 строк): `searchPeople`, `grantRole`, `revokeRole`, `setBlocked`, `deleteCheck`, `deleteOrganizer`, типы `PersonRow`, `DeleteCheck`, `DeleteResult`.
- `lib/admin/roles.ts`: `listRoles`, `saveRole`, `roleName`, `deleteRole`, `AdminResult`.
- `lib/admin/audit.ts`: `AUDIT_PAGE = 50`, `listAudit` с фильтрами `action`, `group`, `actorId`, `before`.
- `lib/admin/audit-labels.ts` — человеческие названия действий.
- `lib/auth/invite.ts` — приглашение с хешем токена.
- `lib/permissions.ts` — каталог и `canGrantRole`.
- `lib/profile/nickname.ts` — правила ника (сброс ника).
- Страницы: `app/pages/staff/admin/people.vue`, `roles.vue`, `audit.vue`, `app/pages/staff/index.vue`, `app/pages/staff/me.vue`; компоненты `app/components/admin/*`.
- Тесты: `lib/admin/{people,people-delete,roles,audit}.test.ts`, `server/api/admin/people/accept-application.test.ts`.

## 3. Текущее поведение и контракт

### 3.1 Вход и валидация

- `GET /api/admin/people` — поиск по строке, фильтры роли/статуса, страницы; возвращает людей с ролями, статусом, Telegram, активностью.
- `POST /api/admin/people/grant` / `revoke` — `{ userId, roleId }`.
- `POST /api/admin/people/block` — `{ userId, blocked: boolean }`.
- `GET /api/admin/people/delete-check?userId=` — что произойдёт при удалении.
- `POST /api/admin/people/delete` — `{ userId, successorId: string | null }`: удаление с передачей работы.
- `POST /api/admin/people/invite` — `{ userId }`: приглашение, по которому человек задаёт пароль.
- `POST /api/admin/people/telegram` — `{ id, telegram: string (до 64) }`: `@ник` или числовой ID.
- `POST /api/admin/people/reset-nick` — `{ id }`.
- `POST /api/admin/people/accept-application` — `{ userId, sessionId }`: требует одновременно `users.manage` и `applications.assign` (принятие анкеты привязанным сотрудником).
- `GET /api/admin/roles`, `POST /api/admin/roles/save`, `POST /api/admin/roles/delete` — название, описание, цвет, приоритет, права.
- `GET /api/admin/audit` — фильтры и пагинация по 50.
- `GET /api/staff/team`, `colleagues`, `nav`, `roles`, `me`; `POST /api/staff/invites`, `POST /api/staff/me/profile`.

### 3.2 Выход и ошибки

- Действия — `{ ok, message }` с русскими текстами из `people.ts`/`roles.ts`.
- `delete-check` для неизвестного пользователя → 404 «Человек не найден.».
- Удаление возвращает `{ ok: true, name, moved }`.
- Список аудита отдаёт строки с человеческим названием действия, автором, сущностью, временем, `meta`, и следующую страницу.
- Поиск людей и роли отдают данные без хешей паролей и токенов.

### 3.3 Права и условия доступа

- `users.manage` для людей и приглашений; `roles.manage` для ролей и удаления; `audit.view` для журнала.
- Выдать роль можно только если все её права есть у выдающего (`canGrantRole`); отозвать/изменить роль аналогично проверяется.
- Владелец обходит проверки; через админку его нельзя лишить доступа или удалить.
- Нельзя заблокировать/удалить себя или оставить систему без владельца.
- Удаление требует `users.manage` + `roles.manage` и передачи работы, если она есть.
- `accept-application` требует оба права.
- Приглашения и Telegram-привязки не раскрывают существование аккаунта посторонним.

### 3.4 Побочные эффекты и аудит

- `role.grant`, `role.revoke` (`meta { roleId, name }`), `user.block`, `user.delete`, `invite.create`, `user.telegram`, `profile.reset_nick`.
- Роли: `role.save`, `role.delete`.
- Приглашение создаёт `StaffInvite` с хешем токена и сроком; старый токен не хранится в открытом виде.
- Блокировка немедленно лишает доступа через проверку сессии (05).
- Удаление переносит анкеты/оценки/приглашения на преемника по правилам `deleteOrganizer`.
- Все изменения видны в журнале.

## 4. Входит в объём

1. Перенос модулей `people`, `roles`, `audit`, `audit-labels`.
2. Перенос 21 HTTP-маршрута (10 людей, 3 роли, 1 аудит, 7 staff-кабинет).
3. Перенос ограничений на владельца, себя и преемника.
4. Перенос приглашения и привязки Telegram.
5. Перенос страниц админки в части данных (клиент в 29).
6. Перенос тестов и добавление тестов прав.

## 5. Не входит в объём

- Аутентификация и сессии как таковые — 05–07.
- Профиль кандидата, аватар и ник как пользовательская функция — 08.
- Рассылки и контент сайта — 24.
- Экран дашбордов — 26.

## 6. Зависимости

- Требует: 04, 05, 06–07 (приглашение/вход), 08 (профиль), 11 (оценки, передаваемые при удалении), 21 (`notify`).
- Даёт: 15 (права на скан), 24 (контент), 28–29 (экраны), 30 (безопасность).

## 7. Пошаговый план реализации

1. Перенести каталог прав и `canGrantRole` (05), затем `roles` CRUD.
2. Перенести поиск людей и выдачу/отзыв ролей с ограничениями.
3. Перенести блокировку и удаление с передачей.
4. Перенести приглашение и Telegram-привязку.
5. Перенести `delete-check`.
6. Перенести `accept-application` с двойной проверкой прав.
7. Перенести журнал с фильтрами и страницами.
8. Перенести staff-навигацию, команду, коллег, `me` и обновление профиля.
9. Подключить страницы данных.
10. Прогнать тесты на восстановленной копии.

## 8. Схема данных и Alembic

Изменения схемы не требуются: `users`, `roles`, `user_roles`, `staff_invites`, `sessions`, `audit_logs`, `applications`, `reviews`, `notifications`. Все индексы и каскады уже в baseline (02).

## 9. Транзакции, блокировки, идемпотентность, повторные запросы

- Выдача роли: уникальность `(userId, roleId)`, повтор не создаёт дубль.
- Удаление: одна транзакция «перенести работу → удалить пользователя → аудит», иначе частичный перенос.
- Блокировка: короткая транзакция; сессия пользователя удаляется или становится недействительной по статусу.
- Приглашение: один активный токен по правилам исходника; повтор создаёт новый или переиспользует существующий в зависимости от кода.
- Telegram-привязка: уникальность `telegramId`; конкурентная привязка одного Telegram двум людям невозможна.
- Журнал только читается.

## 10. Интерфейс, PWA, Telegram

- Админка людей: поиск, таблица, роли, блокировка, приглашение, Telegram, удаление с предпросмотром последствий.
- Роли: список, редактор прав по группам, цвет, приоритет, удаление системных запрещено.
- Журнал: фильтры и пагинация.
- Шапка организатора: вкладки по правам, команда, коллеги, личный кабинет.
- Telegram-привязка: @username или ID, ошибки понятны.
- Мобильный вид и таблицы проверяются в 29.

## 11. Тесты

- Модульные: перенести `people.test.ts`, `people-delete.test.ts`, `roles.test.ts`, `audit.test.ts`.
- Интеграционные на PostgreSQL 16:
  - выдать роль можно только с правами не шире своих;
  - владельца нельзя заблокировать/удалить;
  - удаление переносит работу преемнику и пишет аудит;
  - блокировка закрывает доступ;
  - приглашение хранится хешем и работает один раз;
  - Telegram уникален;
  - журнал фильтруется по действию, группе, автору и времени;
  - в ответах нет `passwordHash` и токенов.
- Контрактные: JSON списка людей, ролей, аудита, `me`, `nav`.
- Гонки: две выдачи одной роли; привязка одного Telegram двум людям; удаление и одновременная оценка.
- Браузерные: экраны людей/ролей/журнала в 29.
- Ручная проверка: пригласить нового организатора на копии и войти.

## 12. Измеримые критерии приёмки

- [ ] Все 21 маршрут отвечает на тех же путях и методах.
- [ ] Права проверяются на сервере для каждого маршрута; прямой запрос без права получает 403.
- [ ] Выдача роли с правами шире собственных невозможна.
- [ ] Владелец не блокируется и не удаляется через админку.
- [ ] Удаление атомарно переносит работу и не оставляет сирот.
- [ ] Приглашение хранится хешем и одноразово.
- [ ] Telegram-привязка уникальна.
- [ ] Журнал отдаёт 50 строк и фильтры работают.
- [ ] Ответы не содержат хешей паролей, токенов и `tempPasswordHash`.
- [ ] Все изменения пишут аудит.
- [ ] Перенесённые тесты проходят.

## 13. Артефакты и документация

`app/domain/admin/{people,roles,audit,labels}.py`, `app/api/admin/{people,roles,audit}.py`, `app/api/staff/{team,me,nav,invites}.py`, тесты `app/tests/admin/*`, `docs/admin.md`.

## 14. Риски и открытые вопросы

- Риск: ошибка в удалении может потерять оценки или анкеты. Мера: транзакция и тест «до/после».
- Риск: эскалация прав через редактор ролей. Мера: `canGrantRole` на сохранении и выдаче, тесты.
- Риск: в журнал попадут секреты через `meta`. Мера: правила записи и тест на запрещённые ключи.
- Открытый вопрос: можно ли владельцу снять право у самого себя. По умолчанию запрещено.
- Открытый вопрос: срок жизни приглашения и повторная выдача. Решается по `lib/auth/invite.ts` и существующим тестам.

## 15. Чек-лист покрытия

- Маршруты API (19): `GET /api/admin/people`, `POST /api/admin/people/accept-application`, `POST /api/admin/people/block`, `GET /api/admin/people/delete-check`, `POST /api/admin/people/delete`, `POST /api/admin/people/grant`, `POST /api/admin/people/invite`, `POST /api/admin/people/reset-nick`, `POST /api/admin/people/revoke`, `POST /api/admin/people/telegram`, `GET /api/admin/roles`, `POST /api/admin/roles/save`, `POST /api/admin/roles/delete`, `GET /api/admin/audit`, `GET /api/staff/team`, `GET /api/staff/colleagues`, `GET /api/staff/nav`, `POST /api/staff/invites`, `GET /api/staff/me`, `POST /api/staff/me/profile`, `GET /api/staff/roles`.
- Публичные маршруты: нет.
- Страницы: `staff/admin/people.vue`, `roles.vue`, `audit.vue`, `staff/index.vue`, `staff/me.vue`.
- Таблицы / enum: `users`, `roles`, `user_roles`, `staff_invites`, `sessions`, `audit_logs`, `applications`, `reviews`, `notifications`.
- Команды и callback-кнопки бота: вход приглашённого и `/password` (20); уведомления о ролях (21).
- Задания worker: доставка приглашений и уведомлений (21).
- Скрипты: `set-password.ts` (03).
- Тесты-источники: `lib/admin/people.test.ts`, `people-delete.test.ts`, `roles.test.ts`, `audit.test.ts`, `server/api/admin/people/accept-application.test.ts`.

## 16. Оценка

6–8 человеко-дней. Главный риск — не ослабить правила выдачи прав и удаления.
