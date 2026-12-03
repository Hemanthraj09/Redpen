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


def reason_for(previous: Line, current: Line, before: sp.Set, after: sp.Set,
               pair: tuple[sp.Expr, sp.Expr] | None) -> str:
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
        if not (old_residual.is_polynomial(previous.variable) and new_residual.is_polynomial(previous.variable)):
            return "unclassified_break"
        old = sp.Poly(old_residual, previous.variable)
        new = sp.Poly(new_residual, previous.variable)
        for term, coefficient in old.terms():
            flipped = old.as_expr() - 2 * coefficient * previous.variable ** term[0]
            if equal_expr(flipped, new.as_expr()):
                return "sign_error"
    return "unclassified_break"
