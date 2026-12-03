"""Verify notebook lines, select the first break and check claimed final roots."""

from dataclasses import dataclass, field

import sympy as sp
from pydantic import JsonValue

from app.models import FinalCheck, Status, StepResult, Transcription, VerificationReport

from . import algebra
from .bounded import bounded
from .parse import Line, parse_line, variable_for
from .probes import make_probe
from .reasons import reason_for, rewrite_pair


@dataclass
class Transition:
    status: Status
    parseable: bool = False
    reason_code: str | None = None
    facts: dict[str, JsonValue] = field(default_factory=dict)


def _compare(previous: Line, current: Line, old_text: str, new_text: str) -> Transition:
    if previous.kind == "chain":
        return Transition("uncertain", True)
    comparison = algebra.compare_solutions(previous, current)
    if comparison is None:
        return Transition("uncertain", True)
    same, before, after = comparison
    if same is None:
        return Transition("uncertain", True)
    if same:
        return Transition("ok", True)

    pair = rewrite_pair(previous, current)
    reason = reason_for(previous, current, before, after, pair)
    facts = {
        "prev": old_text, "next": new_text,
        "solution_sets": {"prev": algebra.set_values(before), "next": algebra.set_values(after)},
        **make_probe(previous, before, after, reason, pair),
    }
    return Transition("broken", True, reason, facts)


def _inspect(previous: str, current: str, variable_name: str | None) -> Transition:
    var = sp.Symbol(variable_name, real=True) if variable_name else variable_for(previous or current)
    line = parse_line(current, var)
    try:
        if line.kind == "chain":
            parts = line.branches[0]
            for left, right in zip(parts, parts[1:]):
                if not algebra.equal_expr(left, right):
                    return Transition("broken", True, "arithmetic_slip", {"prev": previous, "next": current})
            return Transition("ok", True)
        return _compare(parse_line(previous, var), line, previous, current)
    except Exception:
        # Parsing succeeded, so A1 still permits this line to anchor the next check.
        return Transition("uncertain", True)


def check_transition(previous: str, current: str, variable_name: str | None = None) -> Transition:
    return bounded(_inspect, previous, current, variable_name) or Transition("uncertain")


def _final(original: str, claimed: str) -> FinalCheck:
    variable = variable_for(original)
    problem = parse_line(original, variable)
    answer = parse_line(claimed, variable)
    roots = algebra.stated_roots(answer)
    if problem.kind != "equation" or roots is None:
        return FinalCheck(status="uncertain")
    expected = algebra.real_solutions(problem)
    left, right = problem.branches[0]
    for root in roots:
        if root.is_real is False or not algebra.equal_expr(left.subs(variable, root), right.subs(variable, root)):
            return FinalCheck(status="broken", details={"invalid_root": algebra.json_number(root)})
    complete = expected.symmetric_difference(roots).is_empty
    if complete is None:
        return FinalCheck(status="uncertain")
    return FinalCheck(status="ok" if complete else "broken",
                      details={"missing": algebra.set_values(expected - roots)})


def check_final(original: str, claimed: str) -> FinalCheck:
    return bounded(_final, original, claimed) or FinalCheck(status="uncertain")


def verify_steps(transcription: Transcription, *, confirmed: bool = False) -> VerificationReport:
    problem = transcription.problem
    anchor = problem.normalized if confirmed or problem.legibility == "clear" else ""
    results: list[StepResult] = []
    uncertain: list[int] = []
    first_broken = None

    for step in transcription.steps:
        if step.legibility == "unclear" and not confirmed:
            verdict = Transition("uncertain")
        else:
            verdict = check_transition(anchor, step.normalized)
            if verdict.parseable:
                anchor = step.normalized
        results.append(StepResult(index=step.index, status=verdict.status,
                                  reason_code=verdict.reason_code, facts=verdict.facts))
        if verdict.status == "uncertain":
            uncertain.append(step.index)
        if first_broken is None and verdict.status == "broken":
            first_broken = step.index

    final = FinalCheck(status="uncertain")
    # Fall back to the last step if OCR omitted final_answer, or if the student edited steps on confirm.
    claimed = (transcription.final_answer.normalized if transcription.final_answer
               else (transcription.steps[-1].normalized if transcription.steps else ""))
    if first_broken is None and not uncertain and claimed and (confirmed or problem.legibility == "clear"):
        final = check_final(problem.normalized, claimed)
    return VerificationReport(steps=results, first_broken=first_broken,
                              uncertain_steps=uncertain, final_check=final)
