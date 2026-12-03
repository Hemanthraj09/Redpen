"""Verify right-triangle trig-ratio proofs using SymPy (SOH-CAH-TOA + Pythagoras)."""

import re
from dataclasses import dataclass

import sympy as sp
from pydantic import JsonValue
from sympy.parsing.sympy_parser import (
    auto_number, convert_xor, implicit_multiplication, parse_expr, rationalize,
)

from app.models import FinalCheck, StepResult, Transcription, VerificationReport

from . import algebra
from .bounded import bounded
from .parse import RESERVED_NAMES, TRIG_NAMES, normalize_math_symbols

SIDE_NAMES = ("opp", "adj", "hyp")
SIDE_SYMBOLS = {name: sp.Symbol(name, positive=True) for name in SIDE_NAMES}
SIDE_MENTION_RE = re.compile(
    r"\b(?:opposite|opp|perpendicular|perp|adjacent|adj|base|hypotenuse|hyp)\b", re.I
)
GIVEN_RATIO_RE = re.compile(
    rf"(?:(?<!\w)(\d+)\s*\*?\s*)?\b({TRIG_NAMES})\s*\(?\s*(theta|[A-Za-z])\s*\)?\s*=\s*"
    r"([0-9a-zA-Z().+\-*/^√\s]+?)(?=,|;|\band\b|\bfind\b|\bevaluate\b|\bcalculate\b|\bdetermine\b|\bprove\b|\bshow\b|$)",
    re.I,
)
TARGET_ASK_RE = re.compile(
    r"\b(?:find(?:\s+the\s+value\s+of)?|evaluate|calculate|determine)\s+(.+?)(?:\?|\.|$)",
    re.I,
)
TRIANGLE_TOKEN = re.compile(
    r"\d+(?:\.\d+)?|opp|adj|hyp|sqrt|pi|sin|cos|tan|sec|csc|cot|theta|[a-zA-Z]|\*\*|[+*/^()-]"
)
TRANSFORMS = (auto_number, rationalize, convert_xor, implicit_multiplication)
SETUP_PREFIX_RE = re.compile(
    r"^(?:let|given|so|then|hence|therefore|now|we\s+have|from\s+the\s+triangle|by\s+pythagoras(?:\s+theorem)?)\b\s*:?\s*",
    re.I,
)


@dataclass(frozen=True)
class TriangleSpec:
    angle_name: str
    angle_sym: sp.Symbol
    base_sides: tuple[sp.Expr, sp.Expr, sp.Expr]  # Canonical (opp, adj, hyp) up to positive scale.
    trig_values: dict[sp.Expr, sp.Expr]
    target_expr: sp.Expr | None
    target_value: sp.Expr | None
    given_text: str


def _clean_text(text: str) -> str:
    """Unwrap OCR text wrappers and normalise right-triangle side names without changing maths."""
    text = re.sub(r"\\text\{([^{}]*)\}", r" \1 ", text)
    text = normalize_math_symbols(text)
    text = re.sub(r"\b(?:opposite|opp|perpendicular|perp)\b", "opp", text, flags=re.I)
    text = re.sub(r"\b(?:adjacent|adj|base)\b", "adj", text, flags=re.I)
    text = re.sub(r"\b(?:hypotenuse|hyp)\b", "hyp", text, flags=re.I)
    return text.strip()


def _parse_expr(text: str, symbols: dict[str, sp.Symbol]) -> sp.Expr:
    cleaned = _clean_text(text)
    # Parenthesise implicit-product denominators like "4k / 5k" -> "4k / (5k)" before parsing.
    cleaned = re.sub(r"/\s*(\d+\s*[a-zA-Z])\b", r"/(\1)", cleaned)
    if not cleaned or len(cleaned) > 400:
        raise ValueError("Unsupported expression")
    tokens = TRIANGLE_TOKEN.findall(cleaned)
    if "".join(tokens) != re.sub(r"\s+", "", cleaned):
        raise ValueError("Unsupported token")
    allowed_names = set(symbols) | {"sqrt", "pi", "sin", "cos", "tan", "sec", "csc", "cot"}
    for tok in tokens:
        if tok.isalpha() and tok not in allowed_names:
            raise ValueError(f"Unexpected identifier: {tok}")
        if len(tok) > 32:
            raise ValueError("Number too large")
    if re.search(r"\d\s+\d", cleaned):
        raise ValueError("Missing operator")
    allowed = {name: getattr(sp, name) for name in ("Integer", "Float", "Rational", "Pow", "Add", "Mul")}
    allowed["__builtins__"] = {}
    locals_map: dict[str, object] = {
        **symbols, "sqrt": sp.sqrt, "pi": sp.pi,
        "sin": sp.sin, "cos": sp.cos, "tan": sp.tan,
        "sec": sp.sec, "csc": sp.csc, "cot": sp.cot,
    }
    expr = parse_expr(cleaned, local_dict=locals_map, global_dict=allowed,
                      transformations=TRANSFORMS, evaluate=False)
    if not isinstance(expr, sp.Expr):
        raise ValueError("Not an expression")
    for power in expr.atoms(sp.Pow):
        if power.exp.has(sp.Pow) or power.exp.free_symbols or abs(power.exp) > 64:
            raise ValueError("Unsupported power")
    return expr


def _base_sides_from_ratio(func: str, val: sp.Expr) -> tuple[sp.Expr, sp.Expr, sp.Expr] | None:
    """Compute canonical positive (opp, adj, hyp) from one acute right-triangle trig ratio."""
    val = sp.simplify(val)
    if val.free_symbols or val.is_real is False or (val > 0) is not sp.S.true:
        return None
    if func == "sin":
        if (val < 1) is not sp.S.true:
            return None
        return val, sp.sqrt(1 - val**2), sp.S.One
    if func == "cos":
        if (val < 1) is not sp.S.true:
            return None
        return sp.sqrt(1 - val**2), val, sp.S.One
    if func == "tan":
        return val, sp.S.One, sp.sqrt(val**2 + 1)
    if func == "cot":
        return sp.S.One, val, sp.sqrt(val**2 + 1)
    if func == "csc":
        if (val > 1) is not sp.S.true:
            return None
        return sp.S.One, sp.sqrt(val**2 - 1), val
    if func == "sec":
        if (val > 1) is not sp.S.true:
            return None
        return sp.sqrt(val**2 - 1), sp.S.One, val
    return None


def _extract_spec(transcription: Transcription) -> TriangleSpec | None:
    """Detect an acute right-triangle trig-ratio problem when the student uses opp/adj/hyp."""
    step_blob = " ".join((s.normalized or s.raw) for s in transcription.steps)
    if not SIDE_MENTION_RE.search(step_blob):
        return None
    sources = [transcription.problem.normalized, transcription.problem.raw]
    if transcription.steps:
        sources.append(transcription.steps[0].normalized or transcription.steps[0].raw)

    match = None
    for src in sources:
        cleaned = _clean_text(src)
        m = GIVEN_RATIO_RE.search(cleaned)
        if m:
            match = m
            break
    if not match:
        return None

    coeff_str, func_raw, angle_name, rhs_raw = match.groups()
    func = func_raw.lower()
    try:
        val = _parse_expr(rhs_raw.strip(), {})
        if coeff_str:
            val = val / sp.Integer(int(coeff_str))
    except Exception:
        return None
    sides = _base_sides_from_ratio(func, val)
    if sides is None:
        return None
    o0, a0, h0 = sides
    angle_sym = sp.Symbol(angle_name, real=True)
    trig_values: dict[sp.Expr, sp.Expr] = {
        sp.sin(angle_sym): sp.simplify(o0 / h0),
        sp.cos(angle_sym): sp.simplify(a0 / h0),
        sp.tan(angle_sym): sp.simplify(o0 / a0),
        sp.csc(angle_sym): sp.simplify(h0 / o0),
        sp.sec(angle_sym): sp.simplify(h0 / a0),
        sp.cot(angle_sym): sp.simplify(a0 / o0),
    }

    target_expr = target_value = None
    ask_match = TARGET_ASK_RE.search(_clean_text(transcription.problem.raw))
    if ask_match:
        try:
            cand = _parse_expr(ask_match.group(1).strip(), {angle_name: angle_sym})
            if cand.has(*trig_values):
                target_expr = cand
                target_value = sp.simplify(cand.subs(trig_values))
        except Exception:
            pass
    given_text = f"{func}({angle_name}) = {algebra.math_text(val)}"
    return TriangleSpec(angle_name, angle_sym, sides, trig_values, target_expr, target_value, given_text)


def _step_symbols(cleaned: str, angle_name: str, angle_sym: sp.Symbol,
                  scale_sym: sp.Symbol | None) -> tuple[dict[str, sp.Symbol], sp.Symbol | None]:
    names = set(re.findall(r"[A-Za-z]+", cleaned)) - RESERVED_NAMES - set(SIDE_NAMES) - {angle_name, "theta"}
    if len(names) > 1 or any(len(n) != 1 for n in names):
        raise ValueError("Too many unknown variables")
    symbols: dict[str, sp.Symbol] = {**SIDE_SYMBOLS, angle_name: angle_sym}
    if scale_sym is not None:
        symbols[scale_sym.name] = scale_sym
    if names:
        letter = next(iter(names))
        if scale_sym is None:
            # Positive assumption lets SymPy simplify sqrt(25*k^2) -> 5*k for side lengths.
            scale_sym = sp.Symbol(letter, positive=True)
            symbols[letter] = scale_sym
        elif letter != scale_sym.name:
            raise ValueError("Multiple scale variables")
    return symbols, scale_sym


def _evaluate(expr: sp.Expr, spec: TriangleSpec, scale: sp.Expr | None) -> sp.Expr:
    """Substitute SOH-CAH-TOA values and scaled (opp, adj, hyp) sides into expr."""
    s = scale if scale is not None else sp.Symbol("_s", positive=True)
    o0, a0, h0 = spec.base_sides
    subs_map = {
        **spec.trig_values,
        SIDE_SYMBOLS["opp"]: s * o0,
        SIDE_SYMBOLS["adj"]: s * a0,
        SIDE_SYMBOLS["hyp"]: s * h0,
    }
    return sp.simplify(expr.subs(subs_map))


def _verify_triangle_inner(transcription: Transcription, confirmed: bool) -> VerificationReport | None:
    spec = _extract_spec(transcription)
    if spec is None:
        return None
    problem_clear = confirmed or transcription.problem.legibility == "clear"
    if not problem_clear:
        return None

    o0, a0, h0 = spec.base_sides
    base_map = {"opp": o0, "adj": a0, "hyp": h0}
    scale: sp.Expr | None = None
    scale_sym: sp.Symbol | None = None
    active_lhs: sp.Expr | None = None
    active_rhs: sp.Expr | None = None
    prev_text = spec.given_text
    results: list[StepResult] = []
    uncertain: list[int] = []
    first_broken: int | None = None
    evaluated_target = False

    for step in transcription.steps:
        raw_text = step.normalized.strip() or step.raw.strip()
        if step.legibility == "unclear" and not confirmed:
            results.append(StepResult(index=step.index, status="uncertain"))
            uncertain.append(step.index)
            continue

        cleaned = _clean_text(raw_text)
        continuation = bool(re.match(r"^=\s*\S", cleaned))
        body = re.sub(r"^=\s*", "", cleaned).strip() if continuation else cleaned

        # Split comma/and-separated assignments such as "tan A = 4/3, let opp = 4k and adj = 3k".
        raw_clauses = [c.strip() for c in re.split(r"\s*(?:,|;|&|\band\b)\s*", body, flags=re.I) if c.strip()]
        clauses = [SETUP_PREFIX_RE.sub("", c).strip() for c in raw_clauses]
        clauses = [c for c in clauses if c]

        if not clauses:
            results.append(StepResult(index=step.index, status="uncertain"))
            uncertain.append(step.index)
            continue

        # Pure English setup line (e.g. "By Pythagoras theorem") with no maths operators.
        if not continuation and "=" not in body and not re.search(r"\d", body):
            results.append(StepResult(index=step.index, status="ok", facts={"prose_setup": True, "triangle": True}))
            continue

        try:
            symbols, scale_sym = _step_symbols(" ".join(clauses), spec.angle_name, spec.angle_sym, scale_sym)
            parsed_clauses: list[list[sp.Expr]] = []
            for clause in clauses:
                parts = [p.strip() for p in clause.split("=") if p.strip()]
                if not parts:
                    raise ValueError("Empty clause")
                parsed_clauses.append([_parse_expr(part, symbols) for part in parts])
        except Exception:
            results.append(StepResult(index=step.index, status="uncertain"))
            uncertain.append(step.index)
            continue

        step_broken = False
        broken_reason = "trig_ratio"
        expected_repair = ""
        expected_side = ""

        for parts in parsed_clauses:
            if continuation and len(parts) == 1:
                if active_rhs is None and active_lhs is None:
                    step_broken = False
                    results.append(StepResult(index=step.index, status="uncertain"))
                    uncertain.append(step.index)
                    break
                cand = parts[0]
                ref = active_rhs if active_rhs is not None else active_lhs
                assert ref is not None
                ref_val = _evaluate(ref, spec, scale)
                cand_val = _evaluate(cand, spec, scale)
                if not algebra.equal_expr(ref_val, cand_val):
                    step_broken = True
                    broken_reason = "arithmetic_slip"
                    expected_side = algebra.math_text(ref_val)
                    expected_repair = (f"{algebra.math_text(active_lhs)} = {expected_side}"
                                       if active_lhs is not None else f"= {expected_side}")
                    break
                active_rhs = cand
                continue

            if len(parts) < 2:
                # Bare expression continuation (e.g. "5k" after "hyp = sqrt(25k^2)").
                if active_rhs is not None:
                    ref_val = _evaluate(active_rhs, spec, scale)
                    cand_val = _evaluate(parts[0], spec, scale)
                    if not algebra.equal_expr(ref_val, cand_val):
                        step_broken = True
                        broken_reason = "arithmetic_slip"
                        expected_side = algebra.math_text(ref_val)
                        expected_repair = expected_side
                        break
                    active_rhs = parts[0]
                    continue
                results.append(StepResult(index=step.index, status="uncertain"))
                uncertain.append(step.index)
                step_broken = False
                break

            lhs = parts[0]
            # First concrete side assignment (e.g. opp = 4k) fixes the positive scale factor for all three sides.
            if (scale is None and isinstance(lhs, sp.Symbol) and lhs.name in base_map
                    and not parts[1].has(*SIDE_SYMBOLS.values()) and not parts[1].has(*spec.trig_values)):
                candidate_scale = sp.simplify(parts[1] / base_map[lhs.name])
                if (candidate_scale > 0) is sp.S.false:
                    step_broken = True
                    broken_reason = "trig_ratio"
                    break
                scale = candidate_scale

            lhs_val = _evaluate(lhs, spec, scale)
            for right in parts[1:]:
                rhs_val = _evaluate(right, spec, scale)
                if not algebra.equal_expr(lhs_val, rhs_val):
                    step_broken = True
                    broken_reason = "arithmetic_slip" if (lhs.is_Add and not lhs.has(*SIDE_SYMBOLS.values())) else "trig_ratio"
                    expected_side = algebra.math_text(lhs_val)
                    expected_repair = f"{algebra.math_text(lhs)} = {expected_side}"
                    break
            if step_broken:
                break

            active_lhs = lhs
            active_rhs = parts[-1]
            # Check whether this verified clause directly answers the question's target expression.
            if spec.target_expr is not None and spec.target_value is not None:
                if (algebra.equal_expr(lhs, spec.target_expr)
                        and not parts[-1].has(*spec.trig_values)
                        and algebra.equal_expr(_evaluate(parts[-1], spec, scale), spec.target_value)):
                    evaluated_target = True
        else:
            results.append(StepResult(index=step.index, status="ok", facts={"triangle": True}))
            prev_text = raw_text
            continue

        if step_broken:
            facts = {
                "triangle": True,
                "prev": prev_text,
                "next": raw_text,
                "angle": spec.angle_name,
                "expected_repair": expected_repair,
                "expected_side": expected_side,
            }
            results.append(StepResult(index=step.index, status="broken", reason_code=broken_reason, facts=facts))
            if first_broken is None:
                first_broken = step.index

    final = FinalCheck(status="uncertain")
    if first_broken is None and not uncertain:
        if evaluated_target:
            final = FinalCheck(status="ok")
        elif (spec.target_value is not None and active_rhs is not None
              and not active_rhs.has(*spec.trig_values)
              and not active_rhs.has(*SIDE_SYMBOLS.values())
              and algebra.equal_expr(_evaluate(active_rhs, spec, scale), spec.target_value)):
            final = FinalCheck(status="ok")
        elif spec.target_expr is None and transcription.final_answer is not None and results and results[-1].status == "ok":
            final = FinalCheck(status="ok")

    return VerificationReport(steps=results, first_broken=first_broken,
                              uncertain_steps=uncertain, final_check=final)


def verify_triangle(transcription: Transcription, *, confirmed: bool = False) -> VerificationReport | None:
    """Return a VerificationReport for right-triangle trig proofs, or None for standard algebra."""
    return bounded(_verify_triangle_inner, transcription, confirmed)
