"""Schemas shared by the transcription and verification stages."""

from typing import Literal

from pydantic import BaseModel, Field, JsonValue

Legibility = Literal["clear", "unclear"]
Status = Literal["ok", "broken", "uncertain"]
Topic = Literal[
    "quadratic_equation",
    "single_variable_equation",
    "single_variable_expression",
    "statistics",
    "probability",
    "class10_maths",
    "other",
]
SUPPORTED_TOPICS = frozenset({
    "quadratic_equation",
    "single_variable_equation",
    "single_variable_expression",
    "statistics",
    "probability",
    "class10_maths",
})


class WrittenLine(BaseModel):
    raw: str
    normalized: str


class Problem(WrittenLine):
    topic: Topic
    legibility: Legibility


class StudentStep(WrittenLine):
    index: int
    legibility: Legibility
    alt_readings: list[str]


class Transcription(BaseModel):
    problem: Problem
    steps: list[StudentStep]
    final_answer: WrittenLine | None
    notes: str


class StepResult(BaseModel):
    index: int
    status: Status
    reason_code: str | None = None
    facts: dict[str, JsonValue] = Field(default_factory=dict)


class FinalCheck(BaseModel):
    status: Status
    details: dict[str, JsonValue] = Field(default_factory=dict)


class VerificationReport(BaseModel):
    steps: list[StepResult]
    first_broken: int | None
    uncertain_steps: list[int]
    final_check: FinalCheck
