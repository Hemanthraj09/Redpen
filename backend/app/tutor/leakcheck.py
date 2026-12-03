"""Check the text the student will actually see before sending an early hint."""

import re

import sympy as sp

from app.verifier.algebra import equal_expr
from app.verifier.bounded import bounded
from app.verifier.parse import OPERATORS, parse_expression

from .maths import Guidance


def canonical(text: str) -> str:
    return re.sub(r"[\s$]+", "", text.lower().translate(OPERATORS).replace("**", "^").replace("*", ""))


def _safe(message: str, g: Guidance) -> bool:
    normalized = canonical(message)
    if any(canonical(value) in normalized for value in (g.corrected, g.difference) if value):
        return False
    # Match a stated list of roots. A single probe value can itself be one of the roots.
    numbers = [re.escape(canonical(v)) for v in g.roots]
    # A full stop after a number ends the sentence; only a following digit (or decimal) extends it.
    has_roots = numbers and all(re.search(r"(?<![\d.-])" + n + r"(?!\.?\d)",
                                            message.translate(OPERATORS)) for n in numbers)
    if has_roots and (re.search(r"\b(roots?|solutions?|answers?)\b", message, re.I) or
                      (len(numbers) > 1 and any(join in normalized for join in (",", "and", "or")))):
        return False
    if not g.corrected_side:
        return True
    var = sp.Symbol(g.variable, real=True)
    target = parse_expression(g.corrected_side, var)
    if not target.free_symbols:
        return False if re.search(r"=\s*" + re.escape(g.corrected_side) + r"\b", message) else True
    # The lexer keeps full products intact. Only already-expanded polynomial fragments are forbidden.
    token = rf"(?:\d+(?:\.\d+)?|(?<![a-z]){re.escape(g.variable)}(?![a-z])|[+*/^()−²-])"
    for match in re.finditer(rf"{token}(?:\s*{token})*", message, re.I):
        fragment = match.group().strip().rstrip(".")
        try:
            expr = parse_expression(fragment, var).doit()
        except (ValueError, TypeError, SyntaxError):
            continue
        if expr.is_polynomial(var) and expr == sp.expand(expr) and equal_expr(expr, target):
            return False
    return True


def safe_message(message: str, g: Guidance, rung: int) -> bool:
    if rung == 5:
        return True
    return bounded(_safe, message, g) is True
