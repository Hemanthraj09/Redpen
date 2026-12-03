"""Symbolic equivalence and real-domain operations used inside timed workers."""

import sympy as sp
from sympy.calculus.util import continuous_domain

from .parse import Line


def equal_expr(left: sp.Expr, right: sp.Expr) -> bool:
    answer = (left - right).equals(0)
    if answer is None:
        raise ValueError("Undecided expression equality")
    return bool(answer)


def real_solutions(line: Line) -> sp.Set:
    result = sp.S.EmptySet
    for left, right in line.branches:
        # Keep the original domain even when subtraction cancels a denominator.
        domain = continuous_domain(left, line.variable, sp.S.Reals).intersect(
            continuous_domain(right, line.variable, sp.S.Reals)
        )
        roots = sp.solveset(left - right, line.variable, domain=domain)
        if roots.has(sp.ConditionSet):
            raise ValueError("Undecided solution set")
        result = result.union(roots)
    return result


def stated_roots(line: Line) -> sp.Set | None:
    if line.kind != "roots" or any(a is not line.variable or b.free_symbols for a, b in line.branches):
        return None
    # Solving each claim over the reals would silently discard a student's imaginary answer.
    return sp.FiniteSet(*(value.doit() for _, value in line.branches))


def step_values(line: Line) -> sp.Set:
    claimed = stated_roots(line)
    return real_solutions(line) if claimed is None else claimed


def compare_solutions(previous: Line, current: Line) -> tuple[bool | None, sp.Set, sp.Set]:
    """Return equivalence and the two sets used to explain a proven mismatch."""
    before = step_values(previous)
    after = step_values(current)
    same = before.symmetric_difference(after).is_empty
    return same, before, after


def math_text(value: sp.Expr) -> str:
    return sp.sstr(value).replace("**", "^")


def json_number(value: sp.Expr) -> int | str:
    reduced = sp.simplify(value)
    return int(reduced) if isinstance(reduced, sp.Integer) else math_text(reduced)


def set_values(values: sp.Set) -> list[int | str] | str:
    if isinstance(values, sp.FiniteSet) or values is sp.S.EmptySet:
        return [json_number(v) for v in sorted(values, key=sp.default_sort_key)]
    return sp.sstr(values)
