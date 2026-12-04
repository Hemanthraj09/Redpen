"""Private symbolic facts for the tutor, computed inside the verifier deadline."""

from dataclasses import dataclass, field

import sympy as sp

from app.verifier.algebra import TRIG_FUNCS, compare_solutions, equal_expr, json_number, math_text, real_solutions
from app.verifier.parse import Line, parse_expression, parse_line, variable_for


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


def _verify_equation_repair(prior: Line, candidate: str, variable: sp.Symbol,
                            pi_approx: str | None = None) -> bool:
    try:
        repaired = parse_line(candidate, variable)
        same, _, _ = compare_solutions(prior, repaired, pi_approx)
        return same is True
    except Exception:
        return False


def _verify_expression_repair(prev_expr: sp.Expr, candidate: str, variable: sp.Symbol,
                              pi_approx: str | None = None) -> bool:
    try:
        repaired = parse_expression(candidate, variable)
        return equal_expr(prev_expr, repaired, pi_approx)
    except Exception:
        return False


def prepare(previous: str, current: str, original: str, previous_index: int, index: int,
            reason: str, facts: dict, pi_approx: str | None = None) -> Guidance:
    if facts.get("triangle") or facts.get("domain") in {"statistics", "probability"}:
        answer = str(facts.get("answer", ""))
        return Guidance(
            previous=str(facts.get("prev", previous)),
            current=current,
            previous_index=previous_index,
            index=index,
            reason=reason,
            corrected=str(facts.get("expected_repair", "")),
            corrected_side=str(facts.get("expected_side", "")),
            difference="",
            roots=[answer] if answer else [],
            variable=str(facts.get("angle", "x")),
            is_equation=True,
        )
    variable = variable_for(original or current)
    problem = parse_line(original, variable) if original.strip() else None
    if problem is not None and problem.kind in {"equation", "roots"}:
        original_roots = real_solutions(problem, pi_approx)
        roots = [math_text(v) for v in original_roots] if isinstance(original_roots, sp.FiniteSet) else []
    else:
        roots = []
    line = parse_line(current, variable)
    prior = parse_line(previous, variable) if line.kind != "chain" else None
    pair = facts.get("rewrite_pair", {})
    difference = facts.get("difference", "")
    product = ""
    expr_repair = line.kind == "expression" or (prior is not None and prior.kind == "expression")
    is_equation = line.kind in {"equation", "roots"} and not expr_repair
    corrected = ""
    side = ""

    if line.kind == "chain" and not expr_repair:
        # Repair the first false link. A previous equation has no bearing on this sum.
        parts = line.branches[0]
        left, _right = next((a, b) for a, b in zip(parts, parts[1:]) if not equal_expr(a, b, pi_approx))
        side = math_text(sp.simplify(left))
        corrected = f"{math_text(left)} = {side}"
    elif expr_repair and prior is not None:
        prev_expr = prior.branches[0][0]
        expr_candidates: list[sp.Expr] = []
        if reason == "square_expansion" and prev_expr.is_Pow and prev_expr.base.is_Add:
            product = f"({math_text(prev_expr.base)})({math_text(prev_expr.base)})"
            expr_candidates.append(sp.expand(prev_expr))
        elif reason == "bad_factorisation":
            expr_candidates.append(sp.factor(prev_expr))
        if prev_expr.has(*TRIG_FUNCS):
            expr_candidates.append(sp.trigsimp(prev_expr))
        expr_candidates.extend([sp.simplify(prev_expr), sp.expand(prev_expr), sp.factor(prev_expr)])
        prev_norm = math_text(prev_expr)
        for cand_expr in expr_candidates:
            cand_text = math_text(cand_expr)
            if cand_text != prev_norm and _verify_expression_repair(prev_expr, cand_text, variable, pi_approx):
                corrected = side = cand_text
                break
    else:
        assert prior is not None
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
            # General single-variable equation: prefer simplifying the previous sides (e.g. (3/5)^2 -> 9/25),
            # then keeping the student's isolated LHS when linear/constant.
            if reason != "bad_factorisation" and len(line.branches) == 1:
                simp_l, simp_r = math_text(sp.simplify(old_left)), math_text(sp.simplify(old_right))
                if f"{simp_l} = {simp_r}" != f"{math_text(old_left)} = {math_text(old_right)}":
                    candidates.append((f"{simp_l} = {simp_r}", simp_l))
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
            if _verify_equation_repair(prior, cand_eq, variable, pi_approx):
                corrected, side = cand_eq, cand_side
                break

    return Guidance(previous, current, previous_index, index, reason, corrected, side, difference,
                    roots, variable.name, product, facts.get("probe", {}).copy(), pair, is_equation)


def match_number(written: str, expected: str, variable: str) -> bool:
    symbol = sp.Symbol(variable, real=True)
    value = parse_expression(written, symbol)
    return not value.free_symbols and equal_expr(value, parse_expression(expected, symbol))


def easier_probe(g: Guidance) -> dict | None:
    if not g.pair or isinstance(g.probe.get("value"), str) and str(g.probe["value"]).endswith("°"):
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
