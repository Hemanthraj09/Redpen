"""Symbolic equivalence and real-domain operations used inside timed workers."""

import sympy as sp
from sympy.calculus.util import continuous_domain

from .parse import Line


PI_VALUES = {"22/7": sp.Rational(22, 7), "3.14": sp.Rational(314, 100)}
TRIG_FUNCS = (sp.sin, sp.cos, sp.tan, sp.sec, sp.csc, sp.cot)


def _apply_pi(expr: sp.Expr, pi_approx: str | None) -> sp.Expr:
    approx = PI_VALUES.get(pi_approx or "")
    return expr.subs(sp.pi, approx) if approx is not None else expr


def equal_expr(left: sp.Expr, right: sp.Expr, pi_approx: str | None = None) -> bool:
    left, right = _apply_pi(left, pi_approx), _apply_pi(right, pi_approx)
    diff = left - right
    if diff.has(*TRIG_FUNCS):
        diff = sp.trigsimp(diff)
    answer = diff.equals(0)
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
        diff = sp.trigsimp(left - right) if (left - right).has(*TRIG_FUNCS) else (left - right)
        if diff.equals(0) is True:
            roots: sp.Set = domain
        else:
            roots = sp.solveset(diff, line.variable, domain=domain)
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


def trig_atomic_solutions(line: Line, pi_approx: str | None = None) -> tuple[sp.Expr, sp.Set] | None:
    """When an equation uses one trig function (e.g. cos(theta)), solve for u = f(theta).

    Avoids periodic ImageSet comparisons that return None in SymPy's symmetric_difference.
    """
    if line.kind != "equation" or len(line.branches) != 1:
        return None
    left, right = (_apply_pi(e, pi_approx) for e in line.branches[0])
    atoms = {f for f in (left - right).atoms(*TRIG_FUNCS) if f.args == (line.variable,)}
    if len(atoms) != 1:
        return None
    atom = next(iter(atoms))
    u = sp.Symbol("_u", real=True)
    reduced = (left - right).subs(atom, u)
    if reduced.has(line.variable):
        return None
    domain = sp.Interval(-1, 1) if atom.func in {sp.sin, sp.cos} else sp.S.Reals
    roots = sp.solveset(reduced, u, domain=domain)
    if roots.has(sp.ConditionSet):
        return None
    return atom, roots


def compare_solutions(previous: Line, current: Line,
                      pi_approx: str | None = None) -> tuple[bool | None, sp.Set, sp.Set]:
    """Return equivalence and the two sets used to explain a proven mismatch."""
    prev_trig = trig_atomic_solutions(previous, pi_approx)
    curr_trig = trig_atomic_solutions(current, pi_approx)
    if prev_trig and curr_trig:
        p_atom, p_vals = prev_trig
        c_atom, c_vals = curr_trig
        if p_atom == c_atom:
            return p_vals.symmetric_difference(c_vals).is_empty, p_vals, c_vals
        # Link sin(x) = c -> cos^2(x) + c^2 = 1 (and vice versa) via the Pythagorean identity.
        if {p_atom.func, c_atom.func} == {sp.sin, sp.cos} and isinstance(p_vals, sp.FiniteSet) and len(p_vals) == 1:
            c_val = next(iter(p_vals))
            implied = sp.solveset(sp.Symbol("_u", real=True) ** 2 + c_val ** 2 - 1,
                                  sp.Symbol("_u", real=True), domain=sp.Interval(-1, 1))
            if implied.symmetric_difference(c_vals).is_empty is True:
                return True, p_vals, c_vals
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
