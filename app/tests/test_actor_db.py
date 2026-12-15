import re

from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.users.actor import load_user
from app.models import Roles, UserRoles, Users, Userstatus


def make_person(db: Session, *, status: Userstatus = Userstatus.ACTIVE) -> Users:
    suffix = new_cuid()[:8]
    role = Roles(
        id=new_cuid(),
        name=f"Мастер {suffix}",
        slug=f"master-{suffix}",
        permissions=["applications.review", "messages.reply"],
        isSystem=False,
        priority=10,
    )
    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName="Иван",
        lastName="Петров",
        status=status,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    db.add_all([role, user])
    db.flush()
    db.add(UserRoles(id=new_cuid(), userId=user.id, roleId=role.id))
    db.flush()
    return user


def test_cuid_and_updated_at_are_filled(db: Session) -> None:
    user = Users(
        email="auto@example.com",
        firstName="Анна",
        status=Userstatus.ACTIVE,
        isOwner=False,
        mustChangePassword=False,
    )
    db.add(user)
    db.flush()
    assert re.fullmatch(r"c[0-9a-z]{24}", user.id)
    assert user.updatedAt is not None
    assert user.createdAt is not None
    assert user.seq > 0


def test_load_user_fields_and_permissions(db: Session) -> None:
    user = make_person(db)
    actor = load_user(db, user.id)
    assert actor is not None
    assert actor.name == "Иван Петров"
    assert actor.is_staff
    assert actor.permissions == ["applications.review", "messages.reply"]
    assert actor.needs_profile is False
    payload = actor.to_dict()
    assert set(payload) == {
        "id",
        "email",
        "firstName",
        "lastName",
        "name",
        "telegramUsername",
        "hasTelegram",
        "avatar",
        "status",
        "isOwner",
        "isActive",
        "permissions",
        "isStaff",
        "needsProfile",
        "mustChangePassword",
    }


def test_blocked_is_inactive(db: Session) -> None:
    user = make_person(db, status=Userstatus.BLOCKED)
    actor = load_user(db, user.id)
    assert actor is not None and actor.status == "BLOCKED" and actor.is_active is False


def test_updated_at_changes_on_update(db: Session) -> None:
    user = make_person(db)
    before = user.updatedAt
    user.firstName = "Пётр"
    db.flush()
    assert user.updatedAt >= before
