"""Choose a counterexample and compute both answers inside the verifier."""

import sympy as sp
from pydantic import JsonValue

from .algebra import equal_expr, json_number, math_text
from .parse import Line

PROBE_VALUES = (1, 2, -1, 3, -2, 0)


def _witness_key(value: sp.Expr) -> tuple[bool, bool, bool, object]:
    # Prefer a non-negative integer/rational root over negative or irrational witnesses (e.g. r = 7 over -7).
    is_neg = bool(value.is_real and value.is_negative)
    return (not value.is_Integer, not value.is_Rational, is_neg, sp.default_sort_key(value))


def make_probe(previous: Line, before: sp.Set, after: sp.Set, reason: str,
               pair: tuple[sp.Expr, sp.Expr] | None) -> dict[str, JsonValue]:
    var = previous.variable
    if pair and reason not in {"lost_root", "extra_root"}:
        a, b = pair
        # Only offer a variable-substitution probe when at least one side actually uses the variable.
        if a.free_symbols or b.free_symbols:
            for value in PROBE_VALUES:
                left, right = a.subs(var, value), b.subs(var, value)
                if left.is_finite and right.is_finite and not equal_expr(left, right):
                    return {
                        "rewrite_pair": {"prev_expr": math_text(a), "next_expr": math_text(b)},
                        "difference": math_text(sp.expand(a - b)),
                        "probe": {"variable": var.name, "value": value,
                                  "prev_expr_value": json_number(left), "next_expr_value": json_number(right)},
                    }

    # A lost or added root directly demonstrates which equation the value satisfies.
    for witnesses, prev_holds in ((before - after, True), (after - before, False)):
        if isinstance(witnesses, sp.FiniteSet) and len(witnesses) > 0:
            root = min(witnesses, key=_witness_key)
        elif not isinstance(witnesses, sp.FiniteSet):
            # An identity can add infinitely many roots. Test membership for a small witness.
            root = next((sp.Integer(v) for v in PROBE_VALUES if witnesses.contains(v) is sp.S.true), None)
        else:
            root = None
        if root is not None:
            return {"probe": {"variable": var.name, "value": json_number(root),
                              "prev_holds": prev_holds, "next_holds": not prev_holds}}
    return {}
