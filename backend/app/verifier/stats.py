"""Verify Class 10 statistics proofs deterministically with SymPy."""

from dataclasses import dataclass
import re

import sympy as sp
from pydantic import JsonValue

from app.models import FinalCheck, StepResult, Transcription, VerificationReport

from . import algebra
from .bounded import bounded
from .parse import normalize_math_symbols, parse_expression

STATS_CUE_RE = re.compile(
    r"\b(?:mean|median|mode|class\s+interval|frequency|cumulative|step\s+deviation|assumed\s+mean|class\s+size)\b|\bCI\s*[=:]",
    re.I,
)
SUBSCRIPT_TRANS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
DUMMY_VAR = sp.Symbol("_s", real=True)


@dataclass(frozen=True)
class StatsSpec:
    target_kind: str  # "mean" | "median" | "mode"
    method: str  # "grouped" | "step_deviation" | "assumed_mean" | "direct_summary" | "ungrouped"
    target_val: sp.Expr
    intervals: tuple[tuple[sp.Expr, sp.Expr], ...] = ()
    freqs: tuple[sp.Expr, ...] = ()
    class_marks: tuple[sp.Expr, ...] = ()
    cfs: tuple[sp.Expr, ...] = ()
    total_f: sp.Expr | None = None
    sum_fx: sp.Expr | None = None
    median_interval: tuple[sp.Expr, sp.Expr] | None = None
    modal_interval: tuple[sp.Expr, sp.Expr] | None = None
    assumed_a: sp.Expr | None = None
    class_h: sp.Expr | None = None
    summary: str = ""


def _clean_text(text: str) -> str:
    text = text.translate(SUBSCRIPT_TRANS)
    # Flatten braced single-token subscripts like f_{i} before \frac unwrapping.
    text = re.sub(r"_\{([a-zA-Z0-9]+)\}", r"_\1", text)
    text = re.sub(r"\\text\{([^{}]*)\}", r" \1 ", text)
    text = re.sub(r"\\(?:bar|overline)\{x\}", "x_bar", text)
    text = text.replace("x̄", "x_bar").replace("x\u0304", "x_bar")
    text = re.sub(r"\\sum\b", "sum", text)
    text = text.replace("Σ", "sum").replace("∑", "sum")
    text = text.replace("ᵢ", "_i")
    text = re.sub(r"\\(?:left|right)\s*", "", text)
    text = re.sub(r"\\ ", " ", text)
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


def _numeric_segments(text: str) -> list[tuple[str, sp.Expr]]:
    """Return (raw_part, expr) for every '=' segment that parses to a pure SymPy number."""
    cleaned = _clean_text(text)
    out: list[tuple[str, sp.Expr]] = []
    for part in cleaned.split("="):
        stripped = part.strip()
        val = _parse_numeric(stripped)
        if val is not None:
            out.append((stripped, val))
    return out


def _is_simplified_value(raw_part: str) -> bool:
    """True when a numeric segment is already a single number/fraction (not an unevaluated sum/product)."""
    s = raw_part.strip()
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1].strip()
    return bool(re.fullmatch(r"[+-]?\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?", s))


def _extract_grouped_spec(text: str, target_kind: str) -> StatsSpec | None:
    cleaned = _clean_text(text)
    freq_split = re.split(r"\b(?:frequenc(?:y|ies)|freq)\b", cleaned, maxsplit=1, flags=re.I)
    if len(freq_split) != 2:
        return None
    left_part, right_part = freq_split
    raw_intervals = re.findall(r"(\d+(?:\.\d+)?)\s*[-–—]\s*(\d+(?:\.\d+)?)", left_part)
    if len(raw_intervals) < 2:
        return None
    intervals: list[tuple[sp.Expr, sp.Expr]] = []
    for lo_s, hi_s in raw_intervals:
        lo, hi = sp.Rational(lo_s), sp.Rational(hi_s)
        if (hi > lo) is not sp.S.true:
            return None
        intervals.append((lo, hi))
    raw_freqs = re.findall(r"\d+(?:\.\d+)?", right_part)
    if len(raw_freqs) < len(intervals):
        return None
    freqs = [sp.Rational(f) for f in raw_freqs[: len(intervals)]]

    class_marks = tuple(sp.simplify((lo + hi) / 2) for lo, hi in intervals)
    total_f = sp.simplify(sum(freqs, sp.S.Zero))
    if total_f == 0:
        return None
    sum_fx = sp.simplify(sum((f * x for f, x in zip(freqs, class_marks)), sp.S.Zero))

    running = sp.S.Zero
    cfs_list: list[sp.Expr] = []
    for f in freqs:
        running = sp.simplify(running + f)
        cfs_list.append(running)
    cfs = tuple(cfs_list)

    half_n = total_f / 2
    med_idx = next((i for i, cf in enumerate(cfs) if (cf >= half_n) is sp.S.true), len(intervals) - 1)
    med_l, med_u = intervals[med_idx]
    med_h = med_u - med_l
    med_cf_prev = cfs[med_idx - 1] if med_idx > 0 else sp.S.Zero
    med_val = sp.simplify(med_l + (half_n - med_cf_prev) / freqs[med_idx] * med_h)

    mod_idx = max(range(len(freqs)), key=lambda i: float(freqs[i]))
    mod_l, mod_u = intervals[mod_idx]
    mod_h = mod_u - mod_l
    f1 = freqs[mod_idx]
    f0 = freqs[mod_idx - 1] if mod_idx > 0 else sp.S.Zero
    f2 = freqs[mod_idx + 1] if mod_idx + 1 < len(freqs) else sp.S.Zero
    denom = 2 * f1 - f0 - f2
    mod_val = sp.simplify(mod_l + (f1 - f0) / denom * mod_h) if denom != 0 else None

    if target_kind == "median":
        target_val = med_val
    elif target_kind == "mode":
        if mod_val is None:
            return None
        target_val = mod_val
    else:
        target_val = sp.simplify(sum_fx / total_f)

    return StatsSpec(
        target_kind=target_kind,
        method="grouped",
        target_val=target_val,
        intervals=tuple(intervals),
        freqs=tuple(freqs),
        class_marks=class_marks,
        cfs=cfs,
        total_f=total_f,
        sum_fx=sum_fx,
        median_interval=intervals[med_idx],
        modal_interval=intervals[mod_idx],
        summary=text.strip(),
    )


def _extract_summary_spec(text: str, target_kind: str) -> StatsSpec | None:
    cleaned = _clean_text(text)
    if target_kind != "mean":
        return None
    num = r"([+-]?\s*\d+(?:\.\d+)?(?:\s*/\s*\d+)?)"
    a_m = re.search(rf"(?<![a-zA-Z])a\s*=\s*{num}", cleaned)
    fu_m = re.search(rf"(?:sum\s*)?f\s*_?i?\s*\*?\s*u\s*_?i?\s*=\s*{num}", cleaned, re.I)
    fd_m = re.search(rf"(?:sum\s*)?f\s*_?i?\s*\*?\s*d\s*_?i?\s*=\s*{num}", cleaned, re.I)
    fx_m = re.search(rf"(?:sum\s*)?f\s*_?i?\s*\*?\s*x\s*_?i?\s*=\s*{num}", cleaned, re.I)
    f_m = re.search(rf"(?:sum\s*f\s*_?i?(?!\s*\*?\s*[udx])|\bf_i\b|\bN\b)\s*=\s*{num}", cleaned)
    # Accept "class size h = 10", "class size = 10", or OCR-confused "class size n = 10".
    h_m = re.search(rf"(?:class\s*(?:size|width)\s*(?:[hn]\s*)?=?|(?<![a-zA-Z])h\s*=)\s*{num}", cleaned, re.I)

    if not f_m:
        return None
    total_f = _parse_numeric(f_m.group(1))
    if total_f is None or total_f == 0:
        return None

    if a_m and fu_m and h_m:
        a_val = _parse_numeric(a_m.group(1))
        fu_val = _parse_numeric(fu_m.group(1))
        h_val = _parse_numeric(h_m.group(1))
        if a_val is None or fu_val is None or h_val is None:
            return None
        target = sp.simplify(a_val + (fu_val / total_f) * h_val)
        return StatsSpec("mean", "step_deviation", target, total_f=total_f,
                         assumed_a=a_val, class_h=h_val, summary=text.strip())

    if a_m and fd_m:
        a_val = _parse_numeric(a_m.group(1))
        fd_val = _parse_numeric(fd_m.group(1))
        if a_val is None or fd_val is None:
            return None
        target = sp.simplify(a_val + fd_val / total_f)
        return StatsSpec("mean", "assumed_mean", target, total_f=total_f,
                         assumed_a=a_val, summary=text.strip())

    if fx_m:
        fx_val = _parse_numeric(fx_m.group(1))
        if fx_val is None:
            return None
        target = sp.simplify(fx_val / total_f)
        return StatsSpec("mean", "direct_summary", target, total_f=total_f,
                         sum_fx=fx_val, summary=text.strip())
    return None


def _extract_ungrouped_spec(text: str, target_kind: str) -> StatsSpec | None:
    cleaned = _clean_text(text)
    if re.search(r"\d+\s*[-–—]\s*\d+", cleaned):
        return None
    ask = re.search(r"(?:of|data|observations?)\s*:?\s*([+-]?\d+(?:\.\d+)?(?:\s*,\s*[+-]?\d+(?:\.\d+)?){2,})", cleaned, re.I)
    if not ask:
        return None
    nums = [sp.Rational(n) for n in re.findall(r"[+-]?\d+(?:\.\d+)?", ask.group(1))]
    if len(nums) < 3:
        return None
    if target_kind == "mean":
        val = sp.simplify(sum(nums, sp.S.Zero) / len(nums))
    elif target_kind == "median":
        ordered = sorted(nums)
        mid = len(ordered) // 2
        val = ordered[mid] if len(ordered) % 2 == 1 else sp.simplify((ordered[mid - 1] + ordered[mid]) / 2)
    else:
        return None
    return StatsSpec(target_kind, "ungrouped", val, total_f=sp.Integer(len(nums)), summary=text.strip())


def _extract_spec(transcription: Transcription) -> StatsSpec | None:
    text = f"{transcription.problem.raw}\n{transcription.problem.normalized}".strip()
    if transcription.problem.topic != "statistics" and not STATS_CUE_RE.search(text):
        return None
    low = text.lower()
    if re.search(r"\bmedian\b", low):
        target_kind = "median"
    elif re.search(r"\bmode\b", low):
        target_kind = "mode"
    elif re.search(r"\bmean\b|x_bar|x̄", low):
        target_kind = "mean"
    else:
        return None

    for extractor in (_extract_grouped_spec, _extract_summary_spec, _extract_ungrouped_spec):
        spec = extractor(text, target_kind)
        if spec is not None:
            return spec
    return None


def _match_interval_index(text: str, intervals: tuple[tuple[sp.Expr, sp.Expr], ...]) -> int | None:
    for lo_s, hi_s in re.findall(r"(\d+(?:\.\d+)?)\s*[-–—]\s*(\d+(?:\.\d+)?)", text):
        pair = (sp.Rational(lo_s), sp.Rational(hi_s))
        for idx, iv in enumerate(intervals):
            if algebra.equal_expr(iv[0], pair[0]) and algebra.equal_expr(iv[1], pair[1]):
                return idx
    return None


def _is_symbolic_step_deviation_formula(cleaned: str) -> bool:
    return bool(
        re.search(r"(?<![a-zA-Z])a(?![a-zA-Z])", cleaned)
        and re.search(r"f\s*_?i?\s*\*?\s*u\s*_?i?", cleaned, re.I)
        and "=" in cleaned
    )


def _formula_multiplies_by_h(cleaned: str) -> bool:
    """True when a step-deviation mean formula includes the class-width factor h."""
    rhs = cleaned.split("=", 1)[1] if "=" in cleaned else cleaned
    if not re.search(r"(?<![a-zA-Z])h(?![a-zA-Z])", rhs):
        return False
    # Reject adding h instead of multiplying by h (e.g. "+ h").
    return not bool(re.search(r"[+-]\s*h\b", rhs))


def _verify_stats_inner(transcription: Transcription, confirmed: bool) -> VerificationReport | None:
    spec = _extract_spec(transcription)
    if spec is None:
        return None
    if not (confirmed or transcription.problem.legibility == "clear"):
        return None

    results: list[StepResult] = []
    uncertain: list[int] = []
    first_broken: int | None = None
    prev_text = spec.summary
    active_val: sp.Expr | None = None
    active_is_target = False
    evaluated_target = False
    cf_cursor = 0

    for step in transcription.steps:
        raw_text = step.raw.strip() or step.normalized.strip()
        norm_text = step.normalized.strip() or raw_text
        clean_raw = _clean_text(raw_text)
        clean_norm = _clean_text(norm_text)
        if step.legibility == "unclear" and not confirmed:
            results.append(StepResult(index=step.index, status="uncertain"))
            uncertain.append(step.index)
            continue

        # 1. Pure heading or English setup (no '=' and no numbers).
        if "=" not in clean_raw and "=" not in clean_norm and not re.search(r"\d", clean_raw):
            results.append(StepResult(index=step.index, status="ok", facts={"domain": "statistics", "prose_setup": True}))
            continue

        # 2. Median-class or modal-class selection prose line.
        if re.search(r"\bmedian\s+class\b", clean_raw, re.I) and spec.median_interval is not None:
            iv_idx = _match_interval_index(clean_raw, spec.intervals)
            if iv_idx is not None and spec.intervals[iv_idx] != spec.median_interval:
                lo, hi = spec.median_interval
                facts: dict[str, JsonValue] = {
                    "domain": "statistics", "prev": prev_text, "next": raw_text,
                    "expected_repair": f"median class = {algebra.math_text(lo)}-{algebra.math_text(hi)}",
                    "expected_side": f"{algebra.math_text(lo)}-{algebra.math_text(hi)}",
                }
                results.append(StepResult(index=step.index, status="broken", reason_code="stats_formula", facts=facts))
                if first_broken is None:
                    first_broken = step.index
                continue
            results.append(StepResult(index=step.index, status="ok", facts={"domain": "statistics"}))
            prev_text = raw_text
            continue

        if re.search(r"\bmodal\s+class\b", clean_raw, re.I) and spec.modal_interval is not None:
            iv_idx = _match_interval_index(clean_raw, spec.intervals)
            if iv_idx is not None and spec.intervals[iv_idx] != spec.modal_interval:
                lo, hi = spec.modal_interval
                facts = {
                    "domain": "statistics", "prev": prev_text, "next": raw_text,
                    "expected_repair": f"modal class = {algebra.math_text(lo)}-{algebra.math_text(hi)}",
                    "expected_side": f"{algebra.math_text(lo)}-{algebra.math_text(hi)}",
                }
                results.append(StepResult(index=step.index, status="broken", reason_code="stats_formula", facts=facts))
                if first_broken is None:
                    first_broken = step.index
                continue
            results.append(StepResult(index=step.index, status="ok", facts={"domain": "statistics"}))
            prev_text = raw_text
            continue

        # Prefer whichever string preserves more numeric '=' steps (raw often keeps "6+10 = 16" or "10+4 = 14").
        nums_raw = _numeric_segments(raw_text)
        nums_norm = _numeric_segments(norm_text)
        nums = nums_raw if len(nums_raw) >= len(nums_norm) else nums_norm

        # 3. Symbolic formula line (no numeric segments at all).
        if not nums and ("=" in clean_raw or "=" in clean_norm):
            formula_src = clean_raw if "=" in clean_raw else clean_norm
            # Step-deviation formula MUST multiply by class size h when h != 1.
            if (spec.method == "step_deviation" and spec.class_h is not None
                    and not algebra.equal_expr(spec.class_h, sp.S.One)
                    and _is_symbolic_step_deviation_formula(formula_src)):
                if not _formula_multiplies_by_h(formula_src):
                    facts = {
                        "domain": "statistics", "prev": prev_text, "next": raw_text,
                        "expected_repair": "x_bar = a + (sum(f_i*u_i) / sum(f_i)) * h",
                        "expected_side": "",
                        "answer": algebra.math_text(spec.target_val),
                    }
                    results.append(StepResult(index=step.index, status="broken", reason_code="stats_formula", facts=facts))
                    if first_broken is None:
                        first_broken = step.index
                    continue
            results.append(StepResult(index=step.index, status="ok", facts={"domain": "statistics", "formula_note": True}))
            prev_text = raw_text
            continue

        # 4. Class marks (e.g. "For 0-10, x_1 = 5" or "For 0-10, x_1 : 5").
        xm = re.search(r"\bx\s*_?\s*(\d+)\s*[:=]\s*([0-9.+\-*/()\s]+)", clean_raw, re.I) or re.search(
            r"\bx\s*_?\s*(\d+)\s*[:=]\s*([0-9.+\-*/()\s]+)", clean_norm, re.I
        )
        if xm and spec.class_marks:
            idx = _match_interval_index(clean_raw, spec.intervals)
            if idx is None:
                idx = int(xm.group(1)) - 1
            mark_nums = nums or ([(xm.group(2).strip(), v)] if (v := _parse_numeric(xm.group(2))) is not None else [])
            if 0 <= idx < len(spec.class_marks) and mark_nums:
                expected = spec.class_marks[idx]
                if any(not algebra.equal_expr(val, expected) for _, val in mark_nums):
                    facts = {
                        "domain": "statistics", "prev": prev_text, "next": raw_text,
                        "expected_repair": f"x_{idx + 1} = {algebra.math_text(expected)}",
                        "expected_side": algebra.math_text(expected),
                    }
                    results.append(StepResult(index=step.index, status="broken", reason_code="arithmetic_slip", facts=facts))
                    if first_broken is None:
                        first_broken = step.index
                    continue
                results.append(StepResult(index=step.index, status="ok", facts={"domain": "statistics"}))
                prev_text = raw_text
                continue

        # 5. Cumulative frequency lines (e.g. "10-20: cf = 6+10 = 16").
        if re.search(r"\bcf\s*=", clean_raw, re.I) or re.search(r"\bcf\s*=", clean_norm, re.I):
            if spec.cfs and nums:
                idx = _match_interval_index(clean_raw, spec.intervals)
                if idx is None:
                    idx = cf_cursor
                if 0 <= idx < len(spec.cfs):
                    cf_cursor = idx + 1
                    expected = spec.cfs[idx]
                    if any(not algebra.equal_expr(val, expected) for _, val in nums):
                        facts = {
                            "domain": "statistics", "prev": prev_text, "next": raw_text,
                            "expected_repair": f"cf = {algebra.math_text(expected)}",
                            "expected_side": algebra.math_text(expected),
                        }
                        results.append(StepResult(index=step.index, status="broken", reason_code="arithmetic_slip", facts=facts))
                        if first_broken is None:
                            first_broken = step.index
                        continue
                    results.append(StepResult(index=step.index, status="ok", facts={"domain": "statistics"}))
                    prev_text = raw_text
                    continue

        # 6. Total observations / N and N/2 lines (e.g. "total observations N = 20, so N/2 = 10").
        if (re.search(r"\bN\s*=", clean_raw) or re.search(r"\bsum\s*f\s*_?i?\s*=", clean_raw, re.I)) and spec.total_f is not None:
            if not re.search(r"\b(?:mean|x_bar|median|mode)\b", clean_raw, re.I):
                clauses = re.split(r"\s*(?:,|\bso\b|\band\b|;)\s*", clean_raw, flags=re.I)
                clause_broken = False
                for clause in clauses:
                    c_nums = _numeric_segments(clause)
                    if not c_nums:
                        continue
                    expected_c = spec.total_f / 2 if re.search(r"\bN\s*/\s*2\s*=", clause) else spec.total_f
                    if any(not algebra.equal_expr(val, expected_c) for _, val in c_nums):
                        clause_broken = True
                        label = "N/2" if re.search(r"\bN\s*/\s*2\s*=", clause) else "sum(f_i)"
                        facts = {
                            "domain": "statistics", "prev": prev_text, "next": raw_text,
                            "expected_repair": f"{label} = {algebra.math_text(sp.simplify(expected_c))}",
                            "expected_side": algebra.math_text(sp.simplify(expected_c)),
                        }
                        results.append(StepResult(index=step.index, status="broken", reason_code="arithmetic_slip", facts=facts))
                        if first_broken is None:
                            first_broken = step.index
                        break
                if clause_broken:
                    continue
                results.append(StepResult(index=step.index, status="ok", facts={"domain": "statistics"}))
                prev_text = raw_text
                continue

        # 7. Sum of f_i * x_i line (not the final mean ratio).
        if (re.search(r"sum\s*f\s*_?i?\s*\*?\s*x\s*_?i?\s*=", clean_raw, re.I)
                and not re.search(r"\b(?:mean|x_bar)\b", clean_raw, re.I)
                and spec.sum_fx is not None and nums):
            if any(not algebra.equal_expr(val, spec.sum_fx) for _, val in nums):
                facts = {
                    "domain": "statistics", "prev": prev_text, "next": raw_text,
                    "expected_repair": f"sum(f_i*x_i) = {algebra.math_text(spec.sum_fx)}",
                    "expected_side": algebra.math_text(spec.sum_fx),
                }
                results.append(StepResult(index=step.index, status="broken", reason_code="arithmetic_slip", facts=facts))
                if first_broken is None:
                    first_broken = step.index
                continue
            active_val = spec.sum_fx
            active_is_target = False
            results.append(StepResult(index=step.index, status="ok", facts={"domain": "statistics"}))
            prev_text = raw_text
            continue

        # 8. Target statistic evaluation line (mean / x_bar / median / mode).
        is_target_line = bool(
            re.search(r"\b(?:mean|x_bar|median|mode)\b", clean_raw, re.I)
            or re.search(r"\b(?:mean|x_bar|median|mode)\b", clean_norm, re.I)
            or (spec.method == "step_deviation" and re.search(r"^\s*x\s*=", clean_norm, re.I))
        )
        if is_target_line and nums:
            if any(not algebra.equal_expr(val, spec.target_val) for _, val in nums):
                reason = "stats_formula" if (spec.method == "step_deviation" and len(nums) == 1) else "arithmetic_slip"
                facts = {
                    "domain": "statistics", "prev": prev_text, "next": raw_text,
                    "expected_repair": f"{spec.target_kind} = {algebra.math_text(spec.target_val)}",
                    "expected_side": algebra.math_text(spec.target_val),
                }
                results.append(StepResult(index=step.index, status="broken", reason_code=reason, facts=facts))
                if first_broken is None:
                    first_broken = step.index
                continue
            active_val = spec.target_val
            active_is_target = True
            if _is_simplified_value(nums[-1][0]):
                evaluated_target = True
            results.append(StepResult(index=step.index, status="ok", facts={"domain": "statistics"}))
            prev_text = raw_text
            continue

        # 9. Continuation line ("= 25 + 120 + 175", "= 320", "= 10 + 4 = 14", or bare final value).
        if nums:
            expected_here = active_val if active_val is not None else nums[0][1]
            if any(not algebra.equal_expr(val, expected_here) for _, val in nums):
                facts = {
                    "domain": "statistics", "prev": prev_text, "next": raw_text,
                    "expected_repair": f"= {algebra.math_text(sp.simplify(expected_here))}",
                    "expected_side": algebra.math_text(sp.simplify(expected_here)),
                }
                results.append(StepResult(index=step.index, status="broken", reason_code="arithmetic_slip", facts=facts))
                if first_broken is None:
                    first_broken = step.index
                continue
            if active_is_target or (active_val is None and algebra.equal_expr(nums[-1][1], spec.target_val)):
                active_val = spec.target_val
                active_is_target = True
                if _is_simplified_value(nums[-1][0]):
                    evaluated_target = True
            results.append(StepResult(index=step.index, status="ok", facts={"domain": "statistics"}))
            prev_text = raw_text
            continue

        results.append(StepResult(index=step.index, status="uncertain"))
        uncertain.append(step.index)

    final = FinalCheck(status="ok" if (first_broken is None and not uncertain and evaluated_target) else "uncertain")
    return VerificationReport(steps=results, first_broken=first_broken,
                              uncertain_steps=uncertain, final_check=final)


def verify_stats(transcription: Transcription, *, confirmed: bool = False) -> VerificationReport | None:
    """Return a VerificationReport for Class 10 statistics problems, or None otherwise."""
    return bounded(_verify_stats_inner, transcription, confirmed)
