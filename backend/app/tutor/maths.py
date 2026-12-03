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
    is_equation: bool = True


def _verify_equation_repair(prior_solutions: sp.Set, candidate: str, variable: sp.Symbol,
                            pi_approx: str | None = None) -> bool:
    try:
        repaired = parse_line(candidate, variable)
        return prior_solutions.symmetric_difference(real_solutions(repaired, pi_approx)).is_empty is True
    except Exception:
        return False


def prepare(previous: str, current: str, original: str, previous_index: int, index: int,
            reason: str, facts: dict, pi_approx: str | None = None) -> Guidance:
    variable = variable_for(original)
    problem = parse_line(original, variable)
    original_roots = real_solutions(problem, pi_approx)
    roots = [math_text(v) for v in original_roots] if isinstance(original_roots, sp.FiniteSet) else []
    line = parse_line(current, variable)
    pair = facts.get("rewrite_pair", {})
    difference = facts.get("difference", "")
    product = ""
    is_equation = line.kind in {"equation", "roots"}
    corrected = ""
    side = ""

    if line.kind == "chain":
        # Repair the first false link. A previous equation has no bearing on this sum.
        parts = line.branches[0]
        left, _right = next((a, b) for a, b in zip(parts, parts[1:]) if not equal_expr(a, b, pi_approx))
        side = math_text(sp.simplify(left))
        corrected = f"{math_text(left)} = {side}"
    else:
        prior = parse_line(previous, variable)
        prior_solutions = real_solutions(prior, pi_approx)
        old_left, old_right = prior.branches[0]
        candidates: list[tuple[str, str]] = []

        if len(prior.branches) > 1 or line.kind == "roots":
            if isinstance(prior_solutions, sp.FiniteSet) and len(prior_solutions) > 0:
                ordered = sorted(prior_solutions, key=sp.default_sort_key)
                roots_line = " or ".join(f"{variable} = {math_text(v)}" for v in ordered)
                single_side = math_text(ordered[0]) if len(ordered) == 1 else ""
                candidates.append((roots_line, single_side))
        elif reason == "square_expansion" and pair:
            squared = parse_expression(pair["prev_expr"], variable)
            exp_side = math_text(sp.expand(squared))
            product = f"({math_text(squared.base)})({math_text(squared.base)})"
            eq = (f"{exp_side} = {math_text(old_right)}" if equal_expr(old_left, squared, pi_approx)
                  else f"{math_text(old_left)} = {exp_side}")
            candidates.append((eq, exp_side))
        elif reason == "sign_error":
            new_left = line.branches[0][0]
            rhs = math_text(sp.simplify(sp.expand(new_left - (old_left - old_right))))
            candidates.append((f"{math_text(new_left)} = {rhs}", rhs))
        else:
            # General single-variable equation: prefer keeping the student's isolated LHS when linear/constant.
            if reason != "bad_factorisation" and len(line.branches) == 1:
                new_left = line.branches[0][0]
                rhs_expr = sp.simplify(sp.expand(new_left - (old_left - old_right)))
                if new_left.free_symbols and not rhs_expr.free_symbols:
                    rhs = math_text(rhs_expr)
                    candidates.append((f"{math_text(new_left)} = {rhs}", rhs))
            factored = math_text(sp.factor(old_left - old_right))
            candidates.append((f"{factored} = 0", factored))
            if isinstance(prior_solutions, sp.FiniteSet) and len(prior_solutions) > 0:
                ordered = sorted(prior_solutions, key=sp.default_sort_key)
                roots_line = " or ".join(f"{variable} = {math_text(v)}" for v in ordered)
                single_side = math_text(ordered[0]) if len(ordered) == 1 else ""
                candidates.append((roots_line, single_side))

        # Only accept a SymPy-verified repair; if none verifies, R5 will be refused as uncertain.
        for cand_eq, cand_side in candidates:
            if _verify_equation_repair(prior_solutions, cand_eq, variable, pi_approx):
                corrected, side = cand_eq, cand_side
                break

    return Guidance(previous, current, previous_index, index, reason, corrected, side, difference,
                    roots, variable.name, product, facts.get("probe", {}).copy(), pair, is_equation)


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
