from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.ids import new_cuid
from app.core.time import utcnow
from app.domain.auth.invites import accept_invite, check_invite, create_invite
from app.models import StaffInvites, Users, Userstatus


def make_user(db: Session, *, status: Userstatus = Userstatus.ACTIVE) -> Users:
    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName="Анна",
        lastName="Смирнова",
        status=status,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    db.add(user)
    db.flush()
    return user


def test_create_check_accept_once(db: Session) -> None:
    user = make_user(db)
    token = create_invite(db, user.id, None)
    check = check_invite(db, token)
    assert check.ok and check.user_id == user.id and check.name == "Анна Смирнова"

    result = accept_invite(db, token, "Надёжный-пароль-2026")
    assert result.ok and result.user_id == user.id

    second = accept_invite(db, token, "Надёжный-пароль-2026")
    assert not second.ok and second.reason == "used"
    assert not check_invite(db, token).ok


def test_weak_password_does_not_consume(db: Session) -> None:
    user = make_user(db)
    token = create_invite(db, user.id, None)
    weak = accept_invite(db, token, "12345678")
    assert not weak.ok and weak.reason == "weak" and weak.message
    assert check_invite(db, token).ok


def test_blocked_and_expired(db: Session) -> None:
    user = make_user(db, status=Userstatus.BLOCKED)
    token = create_invite(db, user.id, None)
    assert check_invite(db, token).reason == "not_found"

    active = make_user(db)
    token2 = create_invite(db, active.id, None)
    db.execute(update(StaffInvites).where(StaffInvites.userId == active.id).values(expiresAt=utcnow()))
    db.flush()
    assert check_invite(db, token2).reason == "expired"


def test_new_invite_closes_previous(db: Session) -> None:
    user = make_user(db)
    first = create_invite(db, user.id, None)
    second = create_invite(db, user.id, None)
    assert not check_invite(db, first).ok
    assert check_invite(db, second).ok
