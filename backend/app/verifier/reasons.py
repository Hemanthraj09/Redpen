"""Name a proven break using deterministic, ordered detectors."""

import sympy as sp

from .algebra import equal_expr
from .parse import Line


def rewrite_pair(previous: Line, current: Line) -> tuple[sp.Expr, sp.Expr] | None:
    if len(previous.branches) != 1 or len(current.branches) != 1:
        return None
    pairs = zip(previous.branches[0], current.branches[0])
    changes = [(a, b) for a, b in pairs if not equal_expr(a, b)]
    return changes[0] if len(changes) == 1 else None


def bad_square(old: sp.Expr, new: sp.Expr) -> bool:
    if not new.is_Add or not old.is_Pow or not equal_expr(old.exp, sp.Integer(2)) or not old.base.is_Add:
        return False
    terms = old.base.as_ordered_terms()
    if len(terms) != 2:
        return False
    a, b = terms
    candidates = (a**2 + b**2, a**2 - b**2, b**2 - a**2, (a - b)**2)
    return any(equal_expr(new, candidate) for candidate in candidates)


def reason_for_expression(old: sp.Expr, new: sp.Expr) -> str:
    """Classify a broken bare-expression rewrite (never assigns equation-only root codes)."""
    if bad_square(old, new):
        return "square_expansion"
    # Constant numeric expressions (e.g. stacked trig fractions) are arithmetic slips, not factorisations.
    if not old.free_symbols and not new.free_symbols:
        return "arithmetic_slip"
    if new.is_Mul and any(term.is_Add for term in new.args):
        return "bad_factorisation"
    return "unclassified_break"


def reason_for(previous: Line, current: Line, before: sp.Set, after: sp.Set,
               pair: tuple[sp.Expr, sp.Expr] | None) -> str:
    # Lost/extra root checks apply to equations and root statements only.
    if previous.kind in {"equation", "roots"} and current.kind in {"equation", "roots"}:
        if after.is_proper_subset(before):
            return "lost_root"
        if before.is_proper_subset(after):
            return "extra_root"
    if pair and bad_square(*pair):
        return "square_expansion"
    if len(previous.branches) == len(current.branches) == 1:
        left, right = current.branches[0]
        # An incorrect product is a factorisation attempt even if one coefficient flipped sign.
        if pair and pair[1].is_Mul and any(term.is_Add for term in pair[1].args):
            return "bad_factorisation"
        old_left, old_right = previous.branches[0]
        old_residual = old_left - old_right
        new_residual = left - right
        # Check flipping any single term before or after combining sides (catches 3x - 7 = 11 -> 3x = 4 and surds/pi).
        candidates = [old_residual - 2 * t for t in sp.Add.make_args(sp.expand(old_left))]
        candidates += [old_residual + 2 * t for t in sp.Add.make_args(sp.expand(old_right))]
        candidates += [old_residual - 2 * t for t in sp.Add.make_args(sp.expand(old_residual))]
        if any(equal_expr(flipped, new_residual) for flipped in candidates):
            return "sign_error"
    return "unclassified_break"
