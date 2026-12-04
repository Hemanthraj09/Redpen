"""Check the text the student will actually see before sending an early hint."""

import re

import sympy as sp

from app.verifier.algebra import equal_expr
from app.verifier.bounded import bounded
from app.verifier.parse import normalize_math_symbols, parse_expression

from .maths import Guidance


def canonical(text: str) -> str:
    cleaned = normalize_math_symbols(text.lower()).replace("(pi)", "pi")
    return re.sub(r"[\s$*]+", "", cleaned.replace("**", "^"))


def _student_sides(g: Guidance, var: sp.Symbol) -> list[sp.Expr]:
    """Collect expressions already shown in the student's own lines so quoting them is allowed."""
    sides: list[sp.Expr] = []
    for line in (g.previous, g.current):
        if not line:
            continue
        for part in re.split(r"=|\bor\b|\band\b|,", line):
            try:
                sides.append(parse_expression(part, var).doit())
            except Exception:
                continue
    return sides


def _safe(message: str, g: Guidance) -> bool:
    normalized = canonical(message)
    if any(canonical(value) in normalized for value in (g.corrected, g.difference) if value):
        return False

    var = sp.Symbol(g.variable, real=True)
    scan_text = normalize_math_symbols(message)
    # Match full expressions including sqrt, pi, trig, theta, superscripts and products.
    # Word boundaries around function/constant names prevent English words like "pick" or "tangent" from matching.
    token = (
        rf"(?:(?<![a-z])(?:sqrt|pi|sin|cos|tan|sec|csc|cot|theta)(?![a-z])|\d+(?:\.\d+)?"
        rf"|(?<![a-z]){re.escape(g.variable)}(?![a-z])|[+*/^()-])"
    )
    fragments: list[tuple[re.Match[str], sp.Expr]] = []
    for match in re.finditer(rf"{token}(?:\s*{token})*", scan_text, re.I):
        fragment = match.group().strip().rstrip(".")
        try:
            fragments.append((match, parse_expression(fragment, var).doit()))
        except Exception:
            # English prose around punctuation like "(x = ...)" can yield unmatched brackets.
            continue

    # Match a stated list of roots (numeric or symbolic surd/pi), ignoring rewrite-pair probe expressions.
    root_text = scan_text.replace("(pi)", "pi")
    for own in (g.pair.values() if g.pair else ()):
        if own:
            own_norm = normalize_math_symbols(own).replace("(pi)", "pi")
            root_text = root_text.replace(own_norm, " ").replace(own, " ")
    matched_roots = bool(g.roots)
    for raw_root in g.roots:
        cv = canonical(raw_root)
        if re.fullmatch(r"-?\d+(?:\.\d+)?", cv):
            # A full stop after a number ends the sentence; only a following digit extends it.
            found = bool(re.search(r"(?<![\d.-])" + re.escape(cv) + r"(?!\.?\d)", root_text))
        else:
            found = cv in normalized
            if not found:
                try:
                    root_expr = parse_expression(raw_root, var).doit()
                    found = any(not e.free_symbols and equal_expr(e, root_expr) for _, e in fragments)
                except (ValueError, TypeError, SyntaxError):
                    found = False
        if not found:
            matched_roots = False
            break
    if matched_roots and (
        re.search(r"\b(roots?|solutions?|answers?)\b", message, re.I)
        or (len(g.roots) > 1 and any(join in normalized for join in (",", "and", "or")))
    ):
        return False

    if not g.corrected_side:
        return True

    target = parse_expression(g.corrected_side, var).doit()
    own_sides = _student_sides(g, var)
    if not target.free_symbols:
        # Constant targets (e.g. 18, 4*sqrt(2), 6*pi, 1/2): reject even without "=", except line numbers,
        # the allowed probe value, or values already present in the student's own lines.
        probe_val = g.probe.get("value")
        probe_expr = None
        if probe_val is not None:
            try:
                probe_expr = parse_expression(str(probe_val), var).doit()
            except Exception:
                probe_expr = None

        for match, expr in fragments:
            if expr.free_symbols or not equal_expr(expr, target):
                continue
            prefix = scan_text[:match.start()]
            if re.search(r"\b(?:line|step|rung)\s+$", prefix, re.I):
                continue
            if probe_expr is not None and equal_expr(expr, probe_expr) and re.search(
                rf"\b{re.escape(g.variable)}\s*=\s*$", prefix, re.I
            ):
                continue
            if any(not s.free_symbols and equal_expr(s, expr) for s in own_sides):
                continue
            return False
        return True

    # Non-constant target: allow product-form reframes and quotes of the student's own lines;
    # reject any other already-expanded equivalent expression (polynomial, surd, pi or trig).
    for _, expr in fragments:
        if any(expr == s or (expr == sp.expand(expr) and s == sp.expand(s) and equal_expr(expr, s)) for s in own_sides):
            continue
        if expr == sp.expand(expr) and equal_expr(expr, target):
            return False
    return True


def safe_message(message: str, g: Guidance, rung: int) -> bool:
    if rung == 5:
        return True
    return bounded(_safe, message, g) is True
