"""Symbolic equivalence and real-domain operations used inside timed workers."""

import sympy as sp
from sympy.calculus.util import continuous_domain

from .parse import Line


PI_VALUES = {"22/7": sp.Rational(22, 7), "3.14": sp.Rational(314, 100)}


def _apply_pi(expr: sp.Expr, pi_approx: str | None) -> sp.Expr:
    approx = PI_VALUES.get(pi_approx or "")
    return expr.subs(sp.pi, approx) if approx is not None else expr


def equal_expr(left: sp.Expr, right: sp.Expr, pi_approx: str | None = None) -> bool:
    left, right = _apply_pi(left, pi_approx), _apply_pi(right, pi_approx)
    answer = (left - right).equals(0)
    if answer is None:
        raise ValueError("Undecided expression equality")
    return bool(answer)


def real_solutions(line: Line, pi_approx: str | None = None) -> sp.Set:
    result = sp.S.EmptySet
    for left, right in line.branches:
        left, right = _apply_pi(left, pi_approx), _apply_pi(right, pi_approx)
        # Keep the original domain even when subtraction cancels a denominator.
        domain = continuous_domain(left, line.variable, sp.S.Reals).intersect(
            continuous_domain(right, line.variable, sp.S.Reals)
        )
        roots = sp.solveset(left - right, line.variable, domain=domain)
        if roots.has(sp.ConditionSet):
            raise ValueError("Undecided solution set")
        result = result.union(roots)
    return result


def stated_roots(line: Line, pi_approx: str | None = None) -> sp.Set | None:
    if line.kind != "roots" or any(a is not line.variable or b.free_symbols for a, b in line.branches):
        return None
    # Solving each claim over the reals would silently discard a student's imaginary answer.
    return sp.FiniteSet(*(_apply_pi(value.doit(), pi_approx) for _, value in line.branches))


def step_values(line: Line, pi_approx: str | None = None) -> sp.Set:
    claimed = stated_roots(line, pi_approx)
    return real_solutions(line, pi_approx) if claimed is None else claimed


def compare_solutions(previous: Line, current: Line,
                      pi_approx: str | None = None) -> tuple[bool | None, sp.Set, sp.Set]:
    """Return equivalence and the two sets used to explain a proven mismatch."""
    before = step_values(previous, pi_approx)
    after = step_values(current, pi_approx)
    same = before.symmetric_difference(after).is_empty
    return same, before, after


def squared_radical_step(previous: Line, current: Line, before: sp.Set, after: sp.Set,
                         pi_approx: str | None = None) -> bool:
    """Allow squaring both sides (L=R -> L^2=R^2) when a side has a variable radical.

    Extraneous roots introduced by squaring are still caught by the final substitution check.
    """
    if previous.kind != "equation" or current.kind != "equation":
        return False
    if len(previous.branches) != 1 or len(current.branches) != 1:
        return False
    left, right = previous.branches[0]
    has_var_sqrt = any(
        p.exp == sp.Rational(1, 2) and p.base.free_symbols
        for side in (left, right) for p in side.atoms(sp.Pow)
    )
    if not has_var_sqrt or not before.is_subset(after):
        return False
    squared_line = Line("equation", ((left ** 2, right ** 2),), previous.variable)
    squared_roots = real_solutions(squared_line, pi_approx)
    return squared_roots.symmetric_difference(after).is_empty is True


def math_text(value: sp.Expr) -> str:
    return sp.sstr(value).replace("**", "^")


def json_number(value: sp.Expr) -> int | str:
    reduced = sp.simplify(value)
    return int(reduced) if isinstance(reduced, sp.Integer) else math_text(reduced)


def set_values(values: sp.Set) -> list[int | str] | str:
    if isinstance(values, sp.FiniteSet) or values is sp.S.EmptySet:
        return [json_number(v) for v in sorted(values, key=sp.default_sort_key)]
    return sp.sstr(values)
