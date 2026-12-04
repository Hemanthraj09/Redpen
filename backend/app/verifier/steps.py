"""Verify notebook lines, select the first break and check claimed final roots."""

import re
from dataclasses import dataclass, field

import sympy as sp
from pydantic import JsonValue

from app.models import FinalCheck, Status, StepResult, Transcription, VerificationReport

from . import algebra
from .bounded import bounded
from .parse import (
    RESERVED_NAMES, Line, normalize_math_symbols, parse_identity_sides, parse_line, pi_override, variable_for,
)
from .probes import make_expression_probe, make_probe
from .probability import verify_probability
from .reasons import reason_for, reason_for_expression, rewrite_pair
from .stats import verify_stats
from .triangle import verify_triangle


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


def _is_constant_expr(text: str) -> bool:
    if not text.strip():
        return False
    line = parse_line(text, variable_for(text))
    return line.kind == "expression" and not line.branches[0][0].free_symbols


def _is_identity_note(text: str, pi_approx: str | None = None) -> bool:
    """True when a line states a non-trivial algebraic or trig formula (e.g. 1 + tan^2(θ) = sec^2(θ))."""
    sides = parse_identity_sides(text)
    if sides is None:
        return False
    left, right = sides
    # Reject trivial tautologies like y = y (those must still be caught as extra_root).
    if left == right or not (left.free_symbols or right.free_symbols):
        return False
    return algebra.equal_expr(left, right, pi_approx)


def _is_prose_setup(text: str) -> bool:
    """True when an unparseable line before the first equation is plain English setup text."""
    words = set(re.findall(r"[A-Za-z]{4,}", text)) - RESERVED_NAMES - {"theta", "frac", "left", "right", "text", "times", "cdot", "boxed"}
    return bool(words)


def _infer_variable(previous: str, current: str, variable_name: str | None) -> sp.Symbol:
    if variable_name:
        return sp.Symbol(variable_name, real=True)
    # Prefer the current line's variable so unparseable/empty problem text never forces 'x'.
    var = variable_for(current)
    norm_curr = normalize_math_symbols(current)
    if norm_curr.strip() and var.name in norm_curr:
        return var
    try:
        return variable_for(previous) if previous.strip() else var
    except ValueError:
        return var


def _compare(previous: Line, current: Line, old_text: str, new_text: str,
             pi_approx: str | None = None) -> Transition:
    if previous.kind == "chain":
        return Transition("uncertain", True)
    if previous.kind == "expression" and current.kind == "expression":
        prev_expr, curr_expr = previous.branches[0][0], current.branches[0][0]
        if algebra.equal_expr(prev_expr, curr_expr, pi_approx):
            return Transition("ok", True)
        reason = reason_for_expression(prev_expr, curr_expr)
        facts: dict[str, JsonValue] = {
            "prev": old_text, "next": new_text,
            **make_expression_probe(previous.variable, prev_expr, curr_expr, pi_approx),
        }
        return Transition("broken", True, reason, facts)
    if previous.kind == "expression" and current.kind in {"equation", "chain"} and len(current.branches) == 1:
        # Handle "E = rewrite" (or "E = mid = final") directly after a bare expression E.
        prev_expr = previous.branches[0][0]
        parts = current.branches[0]
        if algebra.equal_expr(prev_expr, parts[0], pi_approx):
            for left, right in zip(parts, parts[1:]):
                if not algebra.equal_expr(left, right, pi_approx):
                    reason = reason_for_expression(left, right)
                    facts = {
                        "prev": old_text, "next": new_text,
                        **make_expression_probe(previous.variable, left, right, pi_approx),
                    }
                    return Transition("broken", True, reason, facts)
            return Transition("ok", True, facts={"next_anchor": algebra.math_text(parts[-1])})
        return Transition("uncertain", True)
    if (previous.kind == "expression") != (current.kind == "expression"):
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
    trig_info = algebra.trig_atomic_solutions(previous, pi_approx)
    probe_label = algebra.math_text(trig_info[0]) if trig_info else previous.variable.name
    facts = {
        "prev": old_text, "next": new_text,
        "solution_sets": {"prev": algebra.set_values(before), "next": algebra.set_values(after)},
        **make_probe(previous, before, after, reason, pair, pi_approx, probe_var=probe_label),
    }
    return Transition("broken", True, reason, facts)


def _inspect(previous: str, current: str, variable_name: str | None,
             pi_approx: str | None = None) -> Transition:
    var = _infer_variable(previous, current, variable_name)
    line = parse_line(current, var)
    try:
        if line.kind == "chain":
            parts = line.branches[0]
            # For an auxiliary symbol chain (e.g. D = 4 + 4 = 8), check only the numeric segments after it.
            if (len(parts) >= 3 and isinstance(parts[0], sp.Symbol)
                    and all(not p.free_symbols for p in parts[1:])):
                prev_names = set(re.findall(r"[A-Za-z]+", normalize_math_symbols(previous))) if previous.strip() else set()
                if parts[0].name not in prev_names:
                    parts = parts[1:]
                elif parts[0] is line.variable:
                    if any(not algebra.equal_expr(a, b, pi_approx) for a, b in zip(parts[1:], parts[2:])):
                        return Transition("broken", False, "arithmetic_slip", {"prev": previous, "next": current})
                    return _compare(parse_line(previous, var), Line("roots", ((parts[0], parts[-1]),), var),
                                    previous, current, pi_approx)
            for left, right in zip(parts, parts[1:]):
                if not algebra.equal_expr(left, right, pi_approx):
                    return Transition("broken", False, "arithmetic_slip", {"prev": previous, "next": current})
            # Pure-numeric or auxiliary-symbol chains must not overwrite the active equation anchor.
            return Transition("ok", False)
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
    if problem.kind == "expression" and answer.kind == "expression":
        ok = algebra.equal_expr(problem.branches[0][0], answer.branches[0][0], pi_approx)
        return FinalCheck(status="ok" if ok else "broken")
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


def _branch_group(anchor: str, candidates: list[str], pi_approx: str | None) -> tuple[int, str] | None:
    """Return (count, combined_roots) if consecutive same-kind lines partition anchor's solution set."""
    var = variable_for(anchor)
    expected = algebra.step_values(parse_line(anchor, var), pi_approx)
    if not isinstance(expected, sp.FiniteSet) or len(expected) < 2:
        return None
    kind, covered, roots = None, sp.S.EmptySet, []
    for idx, text in enumerate(candidates):
        line = parse_line(text, var)
        if line.kind == "chain":
            p = line.branches[0]
            if not (len(p) >= 3 and p[0] is var and all(not e.free_symbols for e in p[1:])
                    and all(algebra.equal_expr(a, b, pi_approx) for a, b in zip(p[1:], p[2:]))):
                return None
            line = Line("roots", ((p[0], p[-1]),), var)
        kind = kind or line.kind
        if line.kind not in {"equation", "roots"} or line.kind != kind:
            return None
        vals = algebra.step_values(line, pi_approx)
        if not vals or not vals.is_proper_subset(expected):
            return None
        covered = covered.union(vals)
        if line.kind == "roots":
            roots.append(f"{var} = {algebra.math_text(line.branches[0][1])}")
        if idx >= 1 and covered.symmetric_difference(expected).is_empty is True:
            return idx + 1, (" or ".join(roots) if roots else "")
    return None


def verify_steps(transcription: Transcription, *, confirmed: bool = False) -> VerificationReport:
    # Delegate specialized Class 10 domains (right-triangle trig, statistics, probability) to SymPy verifiers.
    for domain_verifier in (verify_triangle, verify_stats, verify_probability):
        domain_report = domain_verifier(transcription, confirmed=confirmed)
        if domain_report is not None:
            return domain_report
    problem = transcription.problem
    pi_approx = pi_override(problem.raw) or pi_override(transcription.notes)
    problem_clear = confirmed or problem.legibility == "clear"
    problem_kind = bounded(_parse_kind, problem.normalized) if problem_clear else None
    # A comma-separated list of givens (e.g. "a = 5, pi = 22/7") parses as 'roots', not an equation to solve.
    anchor = problem.normalized if problem_kind in {"equation", "expression"} else ""
    origin = anchor
    origin_kind = problem_kind if anchor else None
    results: list[StepResult] = []
    uncertain: list[int] = []
    first_broken = None
    skip_until, grouped_roots = 0, ""

    for pos, step in enumerate(transcription.steps):
        if pos < skip_until:
            results.append(StepResult(index=step.index, status="ok"))
            continue
        step_text = step.normalized.strip() or step.raw.strip()
        if step.legibility == "unclear" and not confirmed:
            verdict = Transition("uncertain")
        elif not anchor:
            # Word problem or givens header with no question equation: anchor on the first 1-variable equation
            # (or first expression only if no earlier step was uncertain).
            step_kind = bounded(_parse_kind, step_text)
            if (step_kind == "equation" or (step_kind == "expression" and not uncertain)) and problem_clear:
                anchor = origin = step_text
                origin_kind = step_kind
                verdict = Transition("ok", True, facts={"anchor_from_step": True})
            elif step_kind == "chain":
                verdict = check_transition("", step_text, pi_approx=pi_approx)
                if verdict.parseable:
                    anchor = step_text
            elif problem_clear and _is_prose_setup(step.raw or step_text):
                verdict = Transition("ok", False, facts={"prose_setup": True})
            else:
                verdict = Transition("uncertain")
        else:
            # For an equation anchor, recognise a formula reminder (e.g. sin^2 θ + cos^2 θ = 1) without losing anchor.
            if origin_kind == "equation" and bounded(_is_identity_note, step_text, pi_approx) is True:
                verdict = Transition("ok", False, facts={"identity_note": True})
            else:
                verdict = check_transition(anchor, step_text, pi_approx=pi_approx)
                if verdict.reason_code == "lost_root":
                    tail = transcription.steps[pos:]
                    stop = next((k for k, s in enumerate(tail) if not confirmed and s.legibility == "unclear"), len(tail))
                    cands = [s.normalized.strip() or s.raw.strip() for s in tail[:stop]]
                    if (group := bounded(_branch_group, anchor, cands, pi_approx)) is not None:
                        skip_until, grouped_roots = pos + group[0], group[1] or grouped_roots
                        verdict = Transition("ok", False)
                if verdict.status == "uncertain" and bounded(_is_identity_note, step_text, pi_approx) is True:
                    verdict = Transition("ok", False, facts={"identity_note": True})
                elif verdict.parseable:
                    anchor = str(verdict.facts["next_anchor"]) if "next_anchor" in verdict.facts else step_text
        results.append(StepResult(index=step.index, status=verdict.status,
                                  reason_code=verdict.reason_code, facts=verdict.facts))
        if verdict.status == "uncertain":
            uncertain.append(step.index)
        if first_broken is None and verdict.status == "broken":
            first_broken = step.index

    final = FinalCheck(status="uncertain")
    # For equations fall back to the last step if final_answer is omitted; for bare expressions check
    # final_answer OR a fully evaluated constant final anchor (e.g. "= 2" or "= 1").
    last_step = (transcription.steps[-1].normalized.strip() or transcription.steps[-1].raw.strip()) if transcription.steps else ""
    if transcription.final_answer:
        claimed = transcription.final_answer.normalized
    elif origin_kind == "expression":
        claimed = anchor if (anchor and bounded(_is_constant_expr, anchor) is True) else ""
    else:
        claimed = grouped_roots if (grouped_roots and skip_until == len(transcription.steps)) else last_step
    if first_broken is None and not uncertain and origin and claimed and problem_clear:
        final = check_final(origin, claimed, pi_approx=pi_approx)
    return VerificationReport(steps=results, first_broken=first_broken,
                              uncertain_steps=uncertain, final_check=final)
