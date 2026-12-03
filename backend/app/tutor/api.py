"""FastAPI endpoints for a confirmed notebook and its in-memory tutor session."""

from typing import Literal

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, model_validator

from app.llm import LocalModel, LocalModelError
from app.models import Transcription
from app.transcribe import transcribe

from .ladder import Session, TutorTurn, reply, start

router = APIRouter(prefix="/api")
sessions: dict[str, Session] = {}
model = LocalModel()


class ConfirmedNotebook(BaseModel):
    transcription: Transcription
    confirmed: Literal[True]
    confirmed_unclear: list[int] = Field(default_factory=list)


class StartResult(BaseModel):
    id: str
    turn: TutorTurn


class ReplyInput(BaseModel):
    type: Literal["text", "corrected_line", "probe_values", "probe_yesno", "next_line", "give_up"]
    payload: str | list[str | int | float | bool] | None = None

    @model_validator(mode="after")
    def check_shape(self) -> "ReplyInput":
        if self.type in {"probe_values", "probe_yesno"}:
            if not isinstance(self.payload, list) or len(self.payload) != 2:
                raise ValueError("A probe needs two answers")
            if self.type == "probe_yesno" and not all(isinstance(v, bool) for v in self.payload):
                raise ValueError("Choose yes or no for both lines")
            if self.type == "probe_values" and any(isinstance(v, bool) for v in self.payload):
                raise ValueError("Enter two numbers")
        elif self.type != "give_up" and not isinstance(self.payload, str):
            raise ValueError("Enter a line or a text reply")
        return self


@router.post("/transcribe", response_model=Transcription)
def read_photo(image: UploadFile = File(...)) -> Transcription:
    try:
        return transcribe(image.file.read(), model=model).transcription
    except LocalModelError as exc:
        raise HTTPException(503, str(exc)) from None
    except (ValueError, OSError):
        raise HTTPException(422, "Could not read that photo. Try a clear JPEG or PNG.") from None


@router.post("/session", response_model=StartResult)
def create_session(request: ConfirmedNotebook) -> StartResult:
    data = request.transcription.model_copy(deep=True)
    indices = [s.index for s in data.steps]
    if indices != sorted(set(indices)) or any(i < 1 for i in indices):
        raise HTTPException(422, "Step numbers must be unique, positive and in order.")
    # A student may confirm the page while leaving a particular sign explicitly unresolved.
    for step in data.steps:
        if step.index in request.confirmed_unclear:
            step.legibility = "clear"
    if 0 in request.confirmed_unclear:
        data.problem.legibility = "clear"
    session, turn = start(data, model)
    sessions[session.id] = session
    return StartResult(id=session.id, turn=turn)


@router.post("/session/{session_id}/reply", response_model=TutorTurn)
def next_turn(session_id: str, request: ReplyInput) -> TutorTurn:
    session = sessions.get(session_id)
    if session is None:
        raise HTTPException(404, "This session is unavailable. Confirm the notebook again.")
    with session.lock:
        return reply(session, request.type, request.payload or "", model)
