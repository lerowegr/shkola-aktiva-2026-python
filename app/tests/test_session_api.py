from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from starlette.responses import Response

from app.core.ids import new_cuid
from app.core.security.sessions import COOKIE, start_session
from app.core.time import utcnow
from app.db.session import get_db
from app.main import create_app
from app.models import Sessions, Users, Userstatus


def make_user(db: Session, status: Userstatus = Userstatus.ACTIVE) -> Users:
    user = Users(
        id=new_cuid(),
        email=f"{new_cuid()}@example.com",
        firstName="Полина",
        lastName="Орлова",
        status=status,
        isOwner=False,
        mustChangePassword=False,
        updatedAt=utcnow(),
    )
    db.add(user)
    db.flush()
    return user


def client_for(db: Session) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def test_cookie_gives_user_and_logout_ends_session(db: Session) -> None:
    user = make_user(db)
    response = Response()
    token = start_session(db, user.id, response, secure=False)
    client = client_for(db)
    client.cookies.set(COOKIE, token)

    payload = client.get("/api/session").json()
    assert payload["user"]["id"] == user.id
    assert payload["user"]["name"] == "Полина Орлова"
    assert len(payload["user"]) == 15


def test_expired_session_gives_null(db: Session) -> None:
    user = make_user(db)
    db.add(Sessions(id=new_cuid(), sessionToken="expired-token", userId=user.id, expires=utcnow()))
    db.flush()
    client = client_for(db)
    client.cookies.set(COOKIE, "expired-token")
    assert client.get("/api/session").json() == {"user": None}


def test_blocked_user_gives_null(db: Session) -> None:
    user = make_user(db, status=Userstatus.BLOCKED)
    response = Response()
    token = start_session(db, user.id, response, secure=False)
    client = client_for(db)
    client.cookies.set(COOKIE, token)
    assert client.get("/api/session").json() == {"user": None}
