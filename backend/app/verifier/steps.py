"""Verify notebook lines, select the first break and check claimed final roots."""

from dataclasses import dataclass, field

import sympy as sp
from pydantic import JsonValue

from app.models import FinalCheck, Status, StepResult, Transcription, VerificationReport

from . import algebra
from .bounded import bounded
from .parse import Line, parse_line, pi_override, variable_for
from .probes import make_probe
from .reasons import reason_for, rewrite_pair


@dataclass
class Transition:
    status: Status
    parseable: bool = False
    reason_code: str | None = None
    facts: dict[str, JsonValue] = field(default_factory=dict)


def _parse_kind(text: str) -> str | None:
    if not text.strip():
        return None
    return parse_line(text, variable_for(text)).kind


def _infer_variable(previous: str, current: str, variable_name: str | None) -> sp.Symbol:
    if variable_name:
        return sp.Symbol(variable_name, real=True)
    # Prefer the current line's variable so unparseable/empty problem text never forces 'x'.
    var = variable_for(current)
    if current.strip() and any(ch.isalpha() for ch in current) and var.name in current:
        return var
    try:
        return variable_for(previous) if previous.strip() else var
    except ValueError:
        return var


def _compare(previous: Line, current: Line, old_text: str, new_text: str,
             pi_approx: str | None = None) -> Transition:
    if previous.kind == "chain":
        return Transition("uncertain", True)
    comparison = (algebra.compare_solutions(previous, current, pi_approx)
                  if pi_approx else algebra.compare_solutions(previous, current))
    if comparison is None:
        return Transition("uncertain", True)
    same, before, after = comparison
    if same is None:
        return Transition("uncertain", True)
    if same or algebra.squared_radical_step(previous, current, before, after, pi_approx):
        return Transition("ok", True)

    pair = rewrite_pair(previous, current)
    reason = reason_for(previous, current, before, after, pair)
    facts = {
        "prev": old_text, "next": new_text,
        "solution_sets": {"prev": algebra.set_values(before), "next": algebra.set_values(after)},
        **make_probe(previous, before, after, reason, pair),
    }
    return Transition("broken", True, reason, facts)


def _inspect(previous: str, current: str, variable_name: str | None,
             pi_approx: str | None = None) -> Transition:
    var = _infer_variable(previous, current, variable_name)
    line = parse_line(current, var)
    try:
        if line.kind == "chain":
            parts = line.branches[0]
            for left, right in zip(parts, parts[1:]):
                if not algebra.equal_expr(left, right, pi_approx):
                    return Transition("broken", True, "arithmetic_slip", {"prev": previous, "next": current})
            return Transition("ok", True)
        return _compare(parse_line(previous, var), line, previous, current, pi_approx)
    except Exception:
        # Parsing succeeded, so A1 still permits this line to anchor the next check.
        return Transition("uncertain", True)


def check_transition(previous: str, current: str, variable_name: str | None = None,
                     pi_approx: str | None = None) -> Transition:
    return bounded(_inspect, previous, current, variable_name, pi_approx) or Transition("uncertain")


def _final(original: str, claimed: str, pi_approx: str | None = None) -> FinalCheck:
    variable = variable_for(original)
    problem = parse_line(original, variable)
    answer = parse_line(claimed, variable)
    roots = algebra.stated_roots(answer, pi_approx)
    if problem.kind != "equation" or roots is None:
        return FinalCheck(status="uncertain")
    expected = algebra.real_solutions(problem, pi_approx)
    left, right = problem.branches[0]
    for root in roots:
        if root.is_real is False or not algebra.equal_expr(
            left.subs(variable, root), right.subs(variable, root), pi_approx
        ):
            return FinalCheck(status="broken", details={"invalid_root": algebra.json_number(root)})
    complete = expected.symmetric_difference(roots).is_empty
    if complete is None:
        return FinalCheck(status="uncertain")
    return FinalCheck(status="ok" if complete else "broken",
                      details={"missing": algebra.set_values(expected - roots)})


def check_final(original: str, claimed: str, pi_approx: str | None = None) -> FinalCheck:
    return bounded(_final, original, claimed, pi_approx) or FinalCheck(status="uncertain")


def verify_steps(transcription: Transcription, *, confirmed: bool = False) -> VerificationReport:
    problem = transcription.problem
    pi_approx = pi_override(problem.raw) or pi_override(transcription.notes)
    problem_clear = confirmed or problem.legibility == "clear"
    problem_kind = bounded(_parse_kind, problem.normalized) if problem_clear else None
    # A comma-separated list of givens (e.g. "a = 5, pi = 22/7") parses as 'roots', not an equation to solve.
    anchor = problem.normalized if problem_kind == "equation" else ""
    origin = anchor
    results: list[StepResult] = []
    uncertain: list[int] = []
    first_broken = None

    for step in transcription.steps:
        step_text = step.normalized.strip() or step.raw.strip()
        if step.legibility == "unclear" and not confirmed:
            verdict = Transition("uncertain")
        elif not anchor:
            # Word problem or givens header with no question equation: anchor on the first 1-variable equation step.
            step_kind = bounded(_parse_kind, step_text)
            if step_kind == "equation" and problem_clear:
                anchor = origin = step_text
                verdict = Transition("ok", True, facts={"anchor_from_step": True})
            elif step_kind == "chain":
                verdict = check_transition("", step_text, pi_approx=pi_approx)
                if verdict.parseable:
                    anchor = step_text
            else:
                verdict = Transition("uncertain")
        else:
            verdict = check_transition(anchor, step_text, pi_approx=pi_approx)
            if verdict.parseable:
                anchor = step_text
        results.append(StepResult(index=step.index, status=verdict.status,
                                  reason_code=verdict.reason_code, facts=verdict.facts))
        if verdict.status == "uncertain":
            uncertain.append(step.index)
        if first_broken is None and verdict.status == "broken":
            first_broken = step.index

    final = FinalCheck(status="uncertain")
    # Fall back to the last step if OCR omitted final_answer, or if the student edited steps on confirm.
    last_step = (transcription.steps[-1].normalized.strip() or transcription.steps[-1].raw.strip()) if transcription.steps else ""
    claimed = (transcription.final_answer.normalized if transcription.final_answer else last_step)
    if first_broken is None and not uncertain and origin and claimed and problem_clear:
        final = check_final(origin, claimed, pi_approx=pi_approx)
    return VerificationReport(steps=results, first_broken=first_broken,
                              uncertain_steps=uncertain, final_check=final)
