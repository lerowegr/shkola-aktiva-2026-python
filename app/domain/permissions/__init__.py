"""Каталог прав и единственная точка проверки доступа.

Права зашиты в код: набор действий определяется кодом, а роли собираются в
админке из этого списка. Отбор единый, поэтому прав «в границах направления»
нет.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PermissionDefinition:
    key: str
    label: str
    description: str


@dataclass(frozen=True)
class PermissionGroup:
    key: str
    label: str
    permissions: tuple[PermissionDefinition, ...]


PERMISSION_GROUPS: tuple[PermissionGroup, ...] = (
    PermissionGroup(
        "selection",
        "Отбор",
        (
            PermissionDefinition(
                "applications.review",
                "Оценивать анкеты",
                "Проверять назначенные анкеты и домашние задания, ставить баллы и маркеры.",
            ),
            PermissionDefinition(
                "applications.view_all",
                "Видеть все анкеты",
                "Открывать любые анкеты и чужие оценки — только для просмотра.",
            ),
            PermissionDefinition(
                "applications.assign", "Распределять анкеты", "Назначать анкеты мастерам отбора и перераспределять их."
            ),
            PermissionDefinition(
                "applications.decide", "Принимать решения", "Переводить кандидатов на следующий этап и объявлять итоги."
            ),
            PermissionDefinition(
                "messages.reply", "Переписываться с кандидатами", "Отвечать кандидатам — ответ приходит им от бота."
            ),
            PermissionDefinition(
                "interviews.manage", "Вести собеседования", "Открывать слоты, проводить собеседования и оценивать их."
            ),
            PermissionDefinition(
                "stages.manage", "Управлять этапами", "Задавать даты этапов, открывать и закрывать их вручную."
            ),
            PermissionDefinition(
                "forms.manage",
                "Настраивать анкету и критерии",
                "Менять вопросы анкеты, домашнее задание и критерии оценки.",
            ),
        ),
    ),
    PermissionGroup(
        "people",
        "Люди и роли",
        (
            PermissionDefinition(
                "users.manage",
                "Управлять организаторами",
                "Приглашать организаторов, выдавать им роли и блокировать доступ.",
            ),
            PermissionDefinition(
                "roles.manage", "Настраивать роли", "Создавать роли и менять их права. Самое сильное право в системе."
            ),
            PermissionDefinition(
                "notifications.broadcast", "Делать рассылки", "Писать кандидатам массово: на сайт, в пуши и в Telegram."
            ),
        ),
    ),
    PermissionGroup(
        "content",
        "Сайт",
        (
            PermissionDefinition(
                "content.manage", "Редактировать сайт", "Менять тексты, даты и фотографии на внешнем сайте."
            ),
        ),
    ),
    PermissionGroup(
        "system",
        "Данные и контроль",
        (
            PermissionDefinition(
                "dashboards.view", "Смотреть дашборды", "Воронка, динамика заявок, прогресс проверки и статистика."
            ),
            PermissionDefinition("audit.view", "Смотреть журнал действий", "Кто, что и когда менял в системе."),
        ),
    ),
)

ALL_PERMISSIONS: tuple[PermissionDefinition, ...] = tuple(
    permission for group in PERMISSION_GROUPS for permission in group.permissions
)
PERMISSION_KEYS: tuple[str, ...] = tuple(permission.key for permission in ALL_PERMISSIONS)
_KNOWN = frozenset(PERMISSION_KEYS)


class Actor(Protocol):
    @property
    def is_owner(self) -> bool: ...

    @property
    def is_active(self) -> bool: ...

    @property
    def permissions(self) -> Sequence[str]: ...


def is_known_permission(key: str) -> bool:
    return key in _KNOWN


def sanitize_permissions(keys: Sequence[str]) -> list[str]:
    """Убирает неизвестные права, сохраняя порядок первого появления."""
    seen: set[str] = set()
    result: list[str] = []
    for key in keys:
        if key in _KNOWN and key not in seen:
            seen.add(key)
            result.append(key)
    return result


def can(actor: Actor, permission: str) -> bool:
    """Единственная точка проверки. Неизвестное право — отказ."""
    if not is_known_permission(permission):
        return False
    if actor.is_owner:
        return True
    if not actor.is_active:
        return False
    return permission in actor.permissions


def can_any(actor: Actor, permissions: Sequence[str]) -> bool:
    return any(can(actor, permission) for permission in permissions)


def missing_permissions(actor: Actor, permissions: Sequence[str]) -> list[str]:
    return [permission for permission in permissions if not can(actor, permission)]


def can_grant_role(actor: Actor, role_permissions: Sequence[str]) -> bool:
    """Роль можно выдать, только если все её права уже есть у выдающего."""
    return not missing_permissions(actor, role_permissions)
