"""Verify Class 10 probability proofs deterministically with SymPy."""

from dataclasses import dataclass
from itertools import product
import re

import sympy as sp
from pydantic import JsonValue

from app.models import FinalCheck, StepResult, Transcription, VerificationReport

from . import algebra
from .bounded import bounded
from .parse import normalize_math_symbols, parse_expression

WORD_NUMS = {
    "zero": 0, "no": 0, "one": 1, "a": 1, "an": 1, "single": 1,
    "two": 2, "pair": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}
COLOURS = ("red", "blue", "green", "black", "white", "yellow", "orange", "pink", "purple")
PROB_CUE_RE = re.compile(
    r"\b(?:probability|dice|die|coins?|tossed|thrown|cards?|deck|marbles?|balls?|drawn\s+at\s+random)\b|P\s*\(",
    re.I,
)
TOTAL_CUE_RE = re.compile(
    r"\b(?:total|possible|sample\s+space|all\s+outcomes?)\b|n\s*\(\s*S\s*\)",
    re.I,
)
FAV_CUE_RE = re.compile(
    r"\b(?:favour?able|desired|event|heads?|tails?|doublets?)\b|n\s*\(\s*E\s*\)",
    re.I,
)
PROB_LINE_RE = re.compile(r"\b(?:prob(?:ability)?|p)\s*(?:\([^)]*\))?\s*=", re.I)
DUMMY_VAR = sp.Symbol("_p", real=True)


@dataclass(frozen=True)
class ProbSpec:
    kind: str  # "dice" | "coins" | "balls" | "cards" | "complement"
    total: int | None
    favourable_count: int | None
    prob: sp.Expr
    sample_tokens: frozenset[str] | None
    favourable_tokens: frozenset[str] | None
    summary: str


def _word_int(token: str) -> int | None:
    tok = token.strip().lower()
    if tok.isdigit():
        return int(tok)
    return WORD_NUMS.get(tok)


def _clean_text(text: str) -> str:
    text = re.sub(r"\\text\{([^{}]*)\}", r" \1 ", text)
    text = re.sub(r"\\(?:left|right)\s*", "", text)
    return normalize_math_symbols(text).strip()


def _parse_numeric(text: str) -> sp.Expr | None:
    cleaned = _clean_text(text)
    if not cleaned:
        return None
    try:
        expr = parse_expression(cleaned, DUMMY_VAR)
    except Exception:
        return None
    return expr if not expr.free_symbols else None


def _numeric_segments(text: str) -> list[sp.Expr]:
    """Return every '=' segment that parses to a pure SymPy numeric expression."""
    cleaned = _clean_text(text)
    values: list[sp.Expr] = []
    for part in cleaned.split("="):
        val = _parse_numeric(part.strip())
        if val is not None:
            values.append(val)
    return values


def _extract_outcome_tokens(text: str, kind: str) -> list[str]:
    if kind == "dice":
        pairs = re.findall(r"\(\s*(\d+)\s*,\s*(\d+)\s*\)", text)
        return [f"({a},{b})" for a, b in pairs]
    if kind == "coins":
        # Extract H/T strings like HH, HT, TH, TT (not English words).
        return [tok.upper() for tok in re.findall(r"\b[HT]{1,3}\b", text)]
    return []


def _extract_dice_spec(text: str) -> ProbSpec | None:
    low = text.lower()
    if not re.search(r"\b(?:dice|die)\b", low):
        return None
    if re.search(r"\b(?:two|2|pair\s+of)\b[^.\n]{0,25}\bdice\b", low) or re.search(r"\bdice\b[^.\n]{0,20}\bsame\s+time\b", low):
        n = 2
    elif re.search(r"\b(?:a|one|1|single)\s+(?:unbiased\s+|fair\s+)?(?:die|dice)\b", low):
        n = 1
    else:
        return None

    if n == 2:
        space = [(i, j) for i in range(1, 7) for j in range(1, 7)]
        sample_tokens = frozenset(f"({i},{j})" for i, j in space)
        fav: list[tuple[int, int]] | None = None
        if re.search(r"\b(?:doublet|same\s+number|both\s+same)\b", low):
            fav = [(i, j) for i, j in space if i == j]
        elif re.search(r"\bdifferent\s+number", low):
            fav = [(i, j) for i, j in space if i != j]
        elif m := re.search(r"\bproduct\b[^.\n]{0,35}?\b(?:is|=|equals?|of)\s*(\d+)", low):
            target = int(m.group(1))
            fav = [(i, j) for i, j in space if i * j == target]
        elif m := re.search(r"\bsum\b[^.\n]{0,45}?\b(?:at\s*least|not\s+less\s+than|>=)\s*(\d+)", low):
            target = int(m.group(1))
            fav = [(i, j) for i, j in space if i + j >= target]
        elif m := re.search(r"\bsum\b[^.\n]{0,45}?\b(?:more\s+than|greater\s+than|>)\s*(\d+)", low):
            target = int(m.group(1))
            fav = [(i, j) for i, j in space if i + j > target]
        elif m := re.search(r"\bsum\b[^.\n]{0,45}?\b(?:at\s*most|not\s+more\s+than|<=)\s*(\d+)", low):
            target = int(m.group(1))
            fav = [(i, j) for i, j in space if i + j <= target]
        elif m := re.search(r"\bsum\b[^.\n]{0,45}?\b(?:less\s+than|<)\s*(\d+)", low):
            target = int(m.group(1))
            fav = [(i, j) for i, j in space if i + j < target]
        elif m := re.search(r"\bsum\b[^.\n]{0,45}?\b(?:is|=|equals?|of)\s*(\d+)", low):
            target = int(m.group(1))
            fav = [(i, j) for i, j in space if i + j == target]
        if fav is None:
            return None
        fav_tokens = frozenset(f"({i},{j})" for i, j in fav)
        return ProbSpec("dice", 36, len(fav), sp.Rational(len(fav), 36), sample_tokens, fav_tokens, text.strip())

    # Single die (1..6).
    outcomes = list(range(1, 7))
    fav1: list[int] | None = None
    if re.search(r"\bprime\b", low):
        fav1 = [x for x in outcomes if x in {2, 3, 5}]
    elif re.search(r"\bcomposite\b", low):
        fav1 = [x for x in outcomes if x in {4, 6}]
    elif re.search(r"\beven\b", low):
        fav1 = [x for x in outcomes if x % 2 == 0]
    elif re.search(r"\bodd\b", low):
        fav1 = [x for x in outcomes if x % 2 == 1]
    elif m := re.search(r"\bmultiple\s+of\s+(\d+)", low):
        k = int(m.group(1))
        fav1 = [x for x in outcomes if k > 0 and x % k == 0]
    elif m := re.search(r"\b(?:greater|more)\s+than\s+(\d+)", low):
        k = int(m.group(1))
        fav1 = [x for x in outcomes if x > k]
    elif m := re.search(r"\bless\s+than\s+(\d+)", low):
        k = int(m.group(1))
        fav1 = [x for x in outcomes if x < k]
    elif m := re.search(r"\bat\s*least\s+(\d+)", low):
        k = int(m.group(1))
        fav1 = [x for x in outcomes if x >= k]
    elif m := re.search(r"\bat\s*most\s+(\d+)", low):
        k = int(m.group(1))
        fav1 = [x for x in outcomes if x <= k]
    if fav1 is None:
        return None
    return ProbSpec("dice", 6, len(fav1), sp.Rational(len(fav1), 6), None, None, text.strip())


def _extract_coins_spec(text: str) -> ProbSpec | None:
    low = text.lower()
    if not re.search(r"\bcoins?\b", low):
        return None
    if re.search(r"\b(?:three|3)\b[^.\n]{0,20}\bcoins?\b", low):
        n = 3
    elif re.search(r"\b(?:two|2)\b[^.\n]{0,20}\bcoins?\b", low):
        n = 2
    elif re.search(r"\b(?:a|one|1|single)\b[^.\n]{0,20}\bcoin\b", low):
        n = 1
    else:
        return None

    space = ["".join(o) for o in product("HT", repeat=n)]
    sample_tokens = frozenset(space)
    face = "T" if re.search(r"\btails?\b", low) and not re.search(r"\bheads?\b", low) else "H"
    fav: list[str] | None = None
    if m := re.search(r"\bat\s*least\s+(\d+|one|two|three)\s+(?:head|tail)s?\b", low):
        k = _word_int(m.group(1))
        if k is not None:
            fav = [o for o in space if o.count(face) >= k]
    elif m := re.search(r"\bat\s*most\s+(\d+|one|two|three)\s+(?:head|tail)s?\b", low):
        k = _word_int(m.group(1))
        if k is not None:
            fav = [o for o in space if o.count(face) <= k]
    elif re.search(r"\bno\s+(?:head|tail)s?\b", low):
        fav = [o for o in space if o.count(face) == 0]
    elif re.search(r"\ball\s+(?:head|tail)s?\b", low):
        fav = [o for o in space if o.count(face) == n]
    elif m := re.search(r"\b(?:exactly\s+)?(\d+|one|two|three)\s+(?:head|tail)s?\b", low):
        k = _word_int(m.group(1))
        if k is not None:
            fav = [o for o in space if o.count(face) == k]
    if fav is None:
        return None
    return ProbSpec("coins", len(space), len(fav), sp.Rational(len(fav), len(space)),
                    sample_tokens, frozenset(fav), text.strip())


def _extract_balls_spec(text: str) -> ProbSpec | None:
    low = text.lower()
    colour_pat = "|".join(COLOURS)
    counts: dict[str, int] = {}
    for num_str, col in re.findall(rf"\b(\d+)\s+({colour_pat})\b", low):
        counts[col] = counts.get(col, 0) + int(num_str)
    if len(counts) < 2:
        return None
    total = sum(counts.values())
    ask_match = re.search(r"(?:probability|find|getting|drawn\s+is)\b(.+)$", low, re.S)
    ask = ask_match.group(1) if ask_match else low
    if m := re.search(rf"\bnot\s+(?:a\s+)?({colour_pat})\b", ask):
        col = m.group(1)
        if col in counts:
            fav = total - counts[col]
            return ProbSpec("balls", total, fav, sp.Rational(fav, total), None, None, text.strip())
    mentioned = [c for c in counts if re.search(rf"\b{c}\b", ask)]
    if len(mentioned) == 1:
        fav = counts[mentioned[0]]
        return ProbSpec("balls", total, fav, sp.Rational(fav, total), None, None, text.strip())
    if len(mentioned) > 1 and re.search(r"\bor\b", ask):
        fav = sum(counts[c] for c in mentioned)
        return ProbSpec("balls", total, fav, sp.Rational(fav, total), None, None, text.strip())
    return None


def _extract_cards_spec(text: str) -> ProbSpec | None:
    low = text.lower()
    if not re.search(r"\b(?:52\s+cards?|deck\s+of|pack\s+of|playing\s+cards?)\b", low):
        return None
    total = 52
    negated = bool(re.search(r"\bnot\s+(?:a\s+|an\s+)?", low))
    fav: int | None = None
    if re.search(r"\b(?:red|black)\s+face\s+card", low):
        fav = 6
    elif re.search(r"\b(?:red|black)\s+(?:king|queen|jack|ace)\b", low):
        fav = 2
    elif re.search(r"\bface\s+card", low):
        fav = 12
    elif re.search(r"\b(?:king|queen|jack|ace)\b", low):
        fav = 4
    elif re.search(r"\b(?:heart|diamond|spade|club)s?\b", low):
        fav = 13
    elif re.search(r"\b(?:red|black)\s+card", low):
        fav = 26
    if fav is None:
        return None
    if negated:
        fav = total - fav
    return ProbSpec("cards", total, fav, sp.Rational(fav, total), None, None, text.strip())


def _extract_complement_spec(text: str) -> ProbSpec | None:
    low = text.lower()
    if not re.search(r"\bnot\b|p\s*\(\s*e['’]\s*\)", low):
        return None
    m = re.search(r"p\s*\(\s*[a-z]\s*\)\s*=\s*([0-9./]+)", low)
    if not m:
        return None
    given = _parse_numeric(m.group(1))
    if given is None or (given < 0) is sp.S.true or (given > 1) is sp.S.true:
        return None
    comp = sp.simplify(1 - given)
    return ProbSpec("complement", None, None, comp, None, None, text.strip())


def _extract_spec(transcription: Transcription) -> ProbSpec | None:
    text = f"{transcription.problem.raw} {transcription.problem.normalized}".strip()
    if transcription.problem.topic != "probability" and not PROB_CUE_RE.search(text):
        return None
    for extractor in (_extract_dice_spec, _extract_coins_spec, _extract_balls_spec,
                      _extract_cards_spec, _extract_complement_spec):
        spec = extractor(text)
        if spec is not None:
            return spec
    return None


def _verify_probability_inner(transcription: Transcription, confirmed: bool) -> VerificationReport | None:
    spec = _extract_spec(transcription)
    if spec is None:
        return None
    if not (confirmed or transcription.problem.legibility == "clear"):
        return None

    results: list[StepResult] = []
    uncertain: list[int] = []
    first_broken: int | None = None
    prev_text = spec.summary
    evaluated_target = False
    total_checked = False
    collected_fav: set[str] = set()

    for step in transcription.steps:
        raw_text = step.raw.strip() or step.normalized.strip()
        norm_text = step.normalized.strip() or raw_text
        combined = f"{raw_text} {norm_text}"
        if step.legibility == "unclear" and not confirmed:
            results.append(StepResult(index=step.index, status="uncertain"))
            uncertain.append(step.index)
            continue

        # Prefer verbatim raw numeric segments so a model's over-eager normalization never hides a mistake.
        nums = _numeric_segments(raw_text) or _numeric_segments(norm_text)
        tokens = _extract_outcome_tokens(raw_text, spec.kind) or _extract_outcome_tokens(norm_text, spec.kind)

        # 1. Probability ratio line (e.g. "P(sum is 8) = 5/12" or "P(one head) = 3/4 = 0.75").
        is_prob_line = bool(PROB_LINE_RE.search(raw_text) or PROB_LINE_RE.search(norm_text))
        bare_prob_step = (
            not is_prob_line and not TOTAL_CUE_RE.search(combined) and not FAV_CUE_RE.search(combined)
            and bool(nums) and not tokens
            and (total_checked or spec.total is None)
            and any("/" in s or "." in s for s in (norm_text, raw_text))
        )
        if is_prob_line or bare_prob_step:
            if not nums:
                results.append(StepResult(index=step.index, status="uncertain"))
                uncertain.append(step.index)
                continue
            # Check internal arithmetic consistency across chained '=' values first.
            if any(not algebra.equal_expr(a, b) for a, b in zip(nums, nums[1:])):
                facts: dict[str, JsonValue] = {
                    "domain": "probability", "prev": prev_text, "next": raw_text,
                    "expected_repair": f"P(E) = {algebra.math_text(spec.prob)}",
                    "expected_side": algebra.math_text(spec.prob),
                }
                results.append(StepResult(index=step.index, status="broken", reason_code="arithmetic_slip", facts=facts))
                if first_broken is None:
                    first_broken = step.index
                continue
            claimed = nums[-1]
            if not algebra.equal_expr(claimed, spec.prob):
                facts = {
                    "domain": "probability", "prev": prev_text, "next": raw_text,
                    "expected_repair": f"P(E) = {algebra.math_text(spec.prob)}",
                    "expected_side": algebra.math_text(spec.prob),
                }
                results.append(StepResult(index=step.index, status="broken", reason_code="probability_formula", facts=facts))
                if first_broken is None:
                    first_broken = step.index
                continue
            evaluated_target = True
            results.append(StepResult(index=step.index, status="ok", facts={"domain": "probability"}))
            prev_text = raw_text
            continue

        # 2. Total possible outcomes / sample space line.
        is_total_line = bool(TOTAL_CUE_RE.search(combined))
        bare_total_repair = (
            not is_total_line and not FAV_CUE_RE.search(combined) and not tokens
            and spec.total is not None and not total_checked and bool(nums)
            and all(not ("/" in s or "." in s) for s in (norm_text, raw_text))
        )
        if is_total_line or bare_total_repair:
            if tokens and spec.sample_tokens is not None and not nums:
                tok_set = set(tokens)
                if tok_set != set(spec.sample_tokens):
                    facts = {
                        "domain": "probability", "prev": prev_text, "next": raw_text,
                        "expected_repair": f"total possible outcomes = {spec.total}",
                        "expected_side": str(spec.total),
                    }
                    results.append(StepResult(index=step.index, status="broken", reason_code="counting_outcomes", facts=facts))
                    if first_broken is None:
                        first_broken = step.index
                    continue
                total_checked = True
                results.append(StepResult(index=step.index, status="ok", facts={"domain": "probability"}))
                prev_text = raw_text
                continue
            if nums and spec.total is not None:
                if any(not algebra.equal_expr(a, b) for a, b in zip(nums, nums[1:])):
                    facts = {
                        "domain": "probability", "prev": prev_text, "next": raw_text,
                        "expected_repair": f"total possible outcomes = {spec.total}",
                        "expected_side": str(spec.total),
                    }
                    results.append(StepResult(index=step.index, status="broken", reason_code="arithmetic_slip", facts=facts))
                    if first_broken is None:
                        first_broken = step.index
                    continue
                if not algebra.equal_expr(nums[-1], sp.Integer(spec.total)):
                    facts = {
                        "domain": "probability", "prev": prev_text, "next": raw_text,
                        "expected_repair": f"total possible outcomes = {spec.total}",
                        "expected_side": str(spec.total),
                        "answer": algebra.math_text(spec.prob),
                    }
                    results.append(StepResult(index=step.index, status="broken", reason_code="counting_outcomes", facts=facts))
                    if first_broken is None:
                        first_broken = step.index
                    continue
                total_checked = True
                results.append(StepResult(index=step.index, status="ok", facts={"domain": "probability"}))
                prev_text = raw_text
                continue

        # 3. Favourable outcomes list (supports wrapped lines like "(2,6),(3,5)... \n (6,2)") or count.
        if tokens and spec.favourable_tokens is not None:
            bad = [t for t in tokens if t not in spec.favourable_tokens]
            if bad:
                facts = {
                    "domain": "probability", "prev": prev_text, "next": raw_text,
                    "expected_repair": f"number of favourable outcomes = {spec.favourable_count}",
                    "expected_side": str(spec.favourable_count),
                }
                results.append(StepResult(index=step.index, status="broken", reason_code="counting_outcomes", facts=facts))
                if first_broken is None:
                    first_broken = step.index
                continue
            collected_fav.update(tokens)
            results.append(StepResult(index=step.index, status="ok", facts={"domain": "probability"}))
            prev_text = raw_text
            continue

        if FAV_CUE_RE.search(combined) and nums and spec.favourable_count is not None:
            if any(not algebra.equal_expr(a, b) for a, b in zip(nums, nums[1:])):
                facts = {
                    "domain": "probability", "prev": prev_text, "next": raw_text,
                    "expected_repair": f"favourable outcomes = {spec.favourable_count}",
                    "expected_side": str(spec.favourable_count),
                }
                results.append(StepResult(index=step.index, status="broken", reason_code="arithmetic_slip", facts=facts))
                if first_broken is None:
                    first_broken = step.index
                continue
            if not algebra.equal_expr(nums[-1], sp.Integer(spec.favourable_count)):
                facts = {
                    "domain": "probability", "prev": prev_text, "next": raw_text,
                    "expected_repair": f"favourable outcomes = {spec.favourable_count}",
                    "expected_side": str(spec.favourable_count),
                }
                results.append(StepResult(index=step.index, status="broken", reason_code="counting_outcomes", facts=facts))
                if first_broken is None:
                    first_broken = step.index
                continue
            results.append(StepResult(index=step.index, status="ok", facts={"domain": "probability"}))
            prev_text = raw_text
            continue

        # 4. General numeric chain check or plain-English setup line.
        if len(nums) >= 2:
            if any(not algebra.equal_expr(a, b) for a, b in zip(nums, nums[1:])):
                facts = {
                    "domain": "probability", "prev": prev_text, "next": raw_text,
                    "expected_repair": f"{algebra.math_text(nums[0])} = {algebra.math_text(sp.simplify(nums[0]))}",
                    "expected_side": algebra.math_text(sp.simplify(nums[0])),
                }
                results.append(StepResult(index=step.index, status="broken", reason_code="arithmetic_slip", facts=facts))
                if first_broken is None:
                    first_broken = step.index
                continue
            results.append(StepResult(index=step.index, status="ok", facts={"domain": "probability"}))
            prev_text = raw_text
            continue

        if "=" not in combined and re.search(r"[A-Za-z]{4,}", raw_text):
            results.append(StepResult(index=step.index, status="ok", facts={"domain": "probability", "prose_setup": True}))
            continue

        results.append(StepResult(index=step.index, status="uncertain"))
        uncertain.append(step.index)

    final = FinalCheck(status="ok" if (first_broken is None and not uncertain and evaluated_target) else "uncertain")
    return VerificationReport(steps=results, first_broken=first_broken,
                              uncertain_steps=uncertain, final_check=final)


def verify_probability(transcription: Transcription, *, confirmed: bool = False) -> VerificationReport | None:
    """Return a VerificationReport for Class 10 probability problems, or None otherwise."""
    return bounded(_verify_probability_inner, transcription, confirmed)
