from dataclasses import dataclass

from app.domain.permissions import (
    PERMISSION_KEYS,
    can,
    can_any,
    can_grant_role,
    missing_permissions,
    sanitize_permissions,
)


@dataclass
class Actor:
    is_owner: bool = False
    is_active: bool = True
    permissions: tuple[str, ...] = ()


def test_catalog_has_fourteen_permissions() -> None:
    assert len(PERMISSION_KEYS) == 14
    assert len(set(PERMISSION_KEYS)) == 14


def test_can() -> None:
    assert can(Actor(is_owner=True), "applications.review")
    assert not can(Actor(is_active=False, permissions=("applications.review",)), "applications.review")
    assert can(Actor(permissions=("applications.review",)), "applications.review")
    assert not can(Actor(permissions=("applications.review",)), "roles.manage")
    assert not can(Actor(is_owner=True), "unknown.permission")


def test_any_missing_grant() -> None:
    actor = Actor(permissions=("applications.review", "messages.reply"))
    assert can_any(actor, ("roles.manage", "messages.reply"))
    assert missing_permissions(actor, ("applications.review", "roles.manage")) == ["roles.manage"]
    assert can_grant_role(actor, ("applications.review", "messages.reply"))
    assert not can_grant_role(actor, ("applications.review", "roles.manage"))
    assert can_grant_role(Actor(is_owner=True), ("roles.manage",))


def test_sanitize() -> None:
    assert sanitize_permissions(["applications.review", "unknown", "applications.review"]) == ["applications.review"]
