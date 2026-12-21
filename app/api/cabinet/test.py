"""«Тест про ША» в кабинете кандидата: вопросы и сдача одной попыткой."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.actions import ActionPayload, action
from app.api.deps import require_signed_in, require_user
from app.core.errors import ForbiddenError
from app.core.serialization import json_ready
from app.db.session import get_db
from app.domain.quiz.store import load_candidate_test, submit_test
from app.domain.quiz.test import Submission
from app.domain.users.actor import CurrentUser

router = APIRouter()


class TestAnswerBody(BaseModel):
    questionId: str = Field(min_length=1, max_length=40)
    chosen: int
    ms: int


class TestSubmitBody(BaseModel):
    answers: list[TestAnswerBody] = Field(max_length=50)

    @field_validator("answers")
    @classmethod
    def _not_empty(cls, value: list[TestAnswerBody]) -> list[TestAnswerBody]:
        if not value:
            raise ValueError("Ответьте на все вопросы — тогда тест засчитается.")
        return value


@router.get("/api/cabinet/test")
def test_get(
    session: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> JSONResponse:
    test = load_candidate_test(session, user.id)
    # Привязка старой попытки из бота сохраняется сразу, как и в исходнике.
    session.commit()
    return JSONResponse(json_ready(test))


@router.post("/api/cabinet/test/submit")
def test_submit(
    payload: Annotated[ActionPayload[TestSubmitBody], Depends(action(TestSubmitBody))],
    user: Annotated[CurrentUser, Depends(require_signed_in)],
) -> dict[str, object]:
    if user.must_change_password:
        raise ForbiddenError("Сначала задайте свой пароль вместо временного.")
    submission = [
        Submission(question_id=answer.questionId, chosen=answer.chosen, ms=answer.ms) for answer in payload.body.answers
    ]
    result = submit_test(payload.session, user.id, submission)
    # Даже при отказе могла привязаться старая попытка из бота — сохраняем.
    payload.session.commit()
    return result
