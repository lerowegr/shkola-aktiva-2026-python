from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app.api.actions import GENERIC_ACTION_ERROR, ActionPayload, action
from app.core.errors import ForbiddenError
from app.db.session import get_db
from app.main import create_app

app: FastAPI = create_app()
app.dependency_overrides[get_db] = lambda: None


class Body(BaseModel):
    name: str = Field(min_length=2)


@app.post("/test/ok")
def ok(payload: ActionPayload[Body] = Depends(action(Body))) -> dict[str, object]:  # noqa: B008
    return {"ok": True, "name": payload.body.name}


@app.post("/test/forbidden")
def forbidden(payload: ActionPayload[Body] = Depends(action(Body))) -> dict[str, object]:  # noqa: B008
    raise ForbiddenError("Нельзя.")


@app.post("/test/boom")
def boom(payload: ActionPayload[Body] = Depends(action(Body))) -> dict[str, object]:  # noqa: B008
    raise RuntimeError("секретная подробность")


@app.get("/test/401")
def unauthorized() -> None:
    raise HTTPException(status_code=401, detail="Нужно войти.")


client = TestClient(app, raise_server_exceptions=False)


def test_valid() -> None:
    response = client.post("/test/ok", json={"name": "Анна"})
    assert response.status_code == 200
    assert response.json() == {"ok": True, "name": "Анна"}


def test_invalid_is_200_with_russian_message() -> None:
    response = client.post("/test/ok", json={"name": "A"})
    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert "2" in response.json()["message"]


def test_broken_body_is_treated_as_empty() -> None:
    response = client.post("/test/ok", content=b"{not json", headers={"content-type": "application/json"})
    assert response.status_code == 200
    assert response.json()["ok"] is False
    assert response.json()["message"] == "Заполните обязательное поле."


def test_forbidden() -> None:
    response = client.post("/test/forbidden", json={"name": "Анна"})
    assert response.status_code == 403
    assert response.json() == {"ok": False, "message": "Нельзя."}


def test_unexpected_is_500_without_details() -> None:
    response = client.post("/test/boom", json={"name": "Анна"})
    assert response.status_code == 500
    assert response.json() == {"ok": False, "message": GENERIC_ACTION_ERROR}
    assert "секретная" not in response.text


def test_get_error_keeps_h3_shape() -> None:
    response = client.get("/test/401")
    assert response.status_code == 401
    assert response.json() == {"statusCode": 401, "statusMessage": "Нужно войти."}


def test_foreign_origin_rejected() -> None:
    response = client.post("/test/ok", json={"name": "Анна"}, headers={"origin": "https://evil.example"})
    assert response.status_code == 403
    assert response.json()["statusMessage"] == "Запрос пришёл с чужого сайта и отклонён."
