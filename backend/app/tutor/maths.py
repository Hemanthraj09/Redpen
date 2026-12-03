"""Private symbolic facts for the tutor, computed inside the verifier deadline."""

from dataclasses import dataclass, field

import sympy as sp

from app.verifier.algebra import equal_expr, json_number, math_text, real_solutions
from app.verifier.parse import parse_expression, parse_line, variable_for


@dataclass
class Guidance:
    previous: str
    current: str
    previous_index: int
    index: int
    reason: str
    corrected: str
    corrected_side: str
    difference: str
    roots: list[str]
    variable: str
    product: str = ""
    probe: dict = field(default_factory=dict)
    pair: dict = field(default_factory=dict)


def prepare(previous: str, current: str, original: str, previous_index: int, index: int,
            reason: str, facts: dict) -> Guidance:
    variable = variable_for(original)
    problem = parse_line(original, variable)
    original_roots = real_solutions(problem)
    roots = [math_text(v) for v in original_roots] if isinstance(original_roots, sp.FiniteSet) else []
    line = parse_line(current, variable)
    pair = facts.get("rewrite_pair", {})
    difference = facts.get("difference", "")
    product = ""
    if line.kind == "chain":
        # Repair the first false link. A previous equation has no bearing on this sum.
        parts = line.branches[0]
        left, right = next((a, b) for a, b in zip(parts, parts[1:]) if not equal_expr(a, b))
        side = math_text(sp.simplify(left))
        corrected = f"{math_text(left)} = {side}"
    else:
        prior = parse_line(previous, variable)
        old_left, old_right = prior.branches[0]
        if len(prior.branches) > 1 or line.kind == "roots":
            solutions = real_solutions(prior)
            if not isinstance(solutions, sp.FiniteSet):
                raise ValueError("Cannot represent these roots")
            corrected = " or ".join(f"{variable} = {math_text(v)}" for v in sorted(solutions, key=sp.default_sort_key))
            side = ""
        elif reason == "square_expansion" and pair:
            squared = parse_expression(pair["prev_expr"], variable)
            side = math_text(sp.expand(squared))
            product = f"({math_text(squared.base)})({math_text(squared.base)})"
            corrected = (f"{side} = {math_text(old_right)}" if equal_expr(old_left, squared)
                         else f"{math_text(old_left)} = {side}")
        elif reason == "sign_error":
            new_left = line.branches[0][0]
            side = math_text(sp.expand(new_left - (old_left - old_right)))
            corrected = f"{math_text(new_left)} = {side}"
        else:
            side = math_text(sp.factor(old_left - old_right))
            corrected = f"{side} = 0"
        repaired = parse_line(corrected, variable)
        if real_solutions(prior).symmetric_difference(real_solutions(repaired)).is_empty is not True:
            raise ValueError("Cannot verify this repair")
    return Guidance(previous, current, previous_index, index, reason, corrected, side, difference,
                    roots, variable.name, product, facts.get("probe", {}).copy(), pair)


def match_number(written: str, expected: str, variable: str) -> bool:
    symbol = sp.Symbol(variable, real=True)
    value = parse_expression(written, symbol)
    return not value.free_symbols and equal_expr(value, parse_expression(expected, symbol))


def easier_probe(g: Guidance) -> dict | None:
    if not g.pair:
        return None
    var = sp.Symbol(g.variable, real=True)
    a = parse_expression(g.pair["prev_expr"], var)
    b = parse_expression(g.pair["next_expr"], var)
    # Halves can distinguish the expressions even if zero makes them equal.
    old = sp.sympify(g.probe["value"])
    for value in (sp.S.Zero, old / 2, -old / 2):
        left, right = a.subs(var, value), b.subs(var, value)
        if left.is_finite and right.is_finite and abs(value) < abs(old) and not equal_expr(left, right):
            return {"variable": var.name, "value": json_number(value),
                    "prev_expr_value": json_number(left), "next_expr_value": json_number(right)}
    return None


def same_arithmetic(old: str, new: str, variable: str) -> bool:
    symbol = sp.Symbol(variable, real=True)
    original = parse_line(old, symbol).branches[0]
    proposed = parse_line(new, symbol).branches[0]
    return equal_expr(original[0], proposed[0]) and all(
        equal_expr(a, b) for a, b in zip(proposed, proposed[1:])
    )


def line_kind(text: str, problem: str) -> str:
    return parse_line(text, variable_for(problem)).kind
