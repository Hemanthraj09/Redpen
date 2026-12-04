"""Small smoke-test evaluation harness for Redpen.

Reads owner-authored labels from eval/expected.json and runs transcription + SymPy
verification on eval/Test-cases/* (and eval/heldout/* ONLY when --include-heldout is passed).

Expected JSON shape (authored by the repo owner before the first eval run):
{
  "cases": [
    {
      "photo": "Test-cases/sample.jpg",
      "split": "dev",
      "expected_steps": ["(y - 4)^2 = 9", "y^2 + 16 = 9"],
      "expected_first_broken": 2,
      "expected_outcome": "broken"
    }
  ]
}
`expected_first_broken` is a 1-based step index or null/"none".
`expected_outcome` is one of "ok", "broken", "uncertain", or "out_of_scope".
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.models import SUPPORTED_TOPICS, Transcription  # noqa: E402
from app.transcribe import Reading, transcribe  # noqa: E402
from app.verifier.steps import verify_steps  # noqa: E402


def canonical_ws(text: str) -> str:
    """Normalise whitespace only, so transcription comparisons stay strict on maths symbols."""
    return re.sub(r"\s+", "", text.strip())


def normalize_expected_break(value: int | str | None) -> int | None:
    if value is None or (isinstance(value, str) and value.strip().lower() in {"", "none", "null"}):
        return None
    return int(value)


@dataclass
class CaseOutcome:
    photo: str
    split: str
    matched_steps: int
    expected_step_count: int
    actual_step_count: int
    expected_first_broken: int | None
    actual_first_broken: int | None
    first_broken_match: bool
    false_flag: bool
    uncertain_steps: int
    actual_outcome: str
    expected_outcome: str
    cached: bool
    elapsed: float


def actual_outcome_for(transcription: Transcription, first_broken: int | None,
                       uncertain_steps: list[int], final_status: str) -> str:
    if transcription.problem.topic not in SUPPORTED_TOPICS:
        return "out_of_scope"
    if first_broken is not None:
        return "broken"
    if uncertain_steps or transcription.problem.legibility == "unclear":
        return "uncertain"
    if final_status == "broken":
        return "broken"
    return "ok" if final_status == "ok" else "uncertain"


def evaluate_case(
    case: dict,
    eval_dir: Path,
    *,
    use_cache: bool = True,
    reader: Callable[..., Reading] = transcribe,
) -> CaseOutcome:
    photo_rel = str(case["photo"])
    photo_path = eval_dir / photo_rel
    reading = reader(photo_path.read_bytes(), use_cache=use_cache)
    transcription = reading.transcription

    expected_steps = [canonical_ws(s) for s in case.get("expected_steps", [])]
    actual_steps = [canonical_ws(s.normalized.strip() or s.raw.strip()) for s in transcription.steps]
    matched_steps = sum(
        1 for exp, act in zip(expected_steps, actual_steps) if exp == act
    )

    if transcription.problem.topic in SUPPORTED_TOPICS:
        report = verify_steps(transcription, confirmed=False)
        actual_first_broken = report.first_broken
        # Per PLAYBOOK A2 / HANDOFF 5.3 step 5, ignore uncertain steps after a proven break.
        visible_uncertain = [
            idx for idx in report.uncertain_steps
            if actual_first_broken is None or idx < actual_first_broken
        ]
        actual_outcome = actual_outcome_for(
            transcription, actual_first_broken, visible_uncertain, report.final_check.status
        )
    else:
        actual_first_broken = None
        visible_uncertain = []
        actual_outcome = "out_of_scope"

    expected_first_broken = normalize_expected_break(case.get("expected_first_broken"))
    expected_outcome = str(case.get("expected_outcome", "ok")).strip().lower()
    first_broken_match = actual_first_broken == expected_first_broken

    # A false flag is a valid line marked broken (either no break expected, or flagged earlier than real break).
    false_flag = actual_first_broken is not None and (
        expected_first_broken is None or actual_first_broken < expected_first_broken
    )

    return CaseOutcome(
        photo=photo_rel,
        split=str(case.get("split", "dev")),
        matched_steps=matched_steps,
        expected_step_count=len(expected_steps),
        actual_step_count=len(actual_steps),
        expected_first_broken=expected_first_broken,
        actual_first_broken=actual_first_broken,
        first_broken_match=first_broken_match,
        false_flag=false_flag,
        uncertain_steps=len(visible_uncertain),
        actual_outcome=actual_outcome,
        expected_outcome=expected_outcome,
        cached=reading.cached,
        elapsed=reading.elapsed,
    )


def format_markdown(outcomes: list[CaseOutcome], *, include_heldout: bool) -> str:
    total_matched = sum(o.matched_steps for o in outcomes)
    total_expected = sum(o.expected_step_count for o in outcomes)
    break_matches = sum(1 for o in outcomes if o.first_broken_match)
    false_flags = sum(1 for o in outcomes if o.false_flag)
    uncertain_total = sum(o.uncertain_steps for o in outcomes)
    scope_note = "dev + held-out" if include_heldout else "dev set only (held-out not run)"

    lines = [
        "# Redpen evaluation results",
        "",
        f"> **Smoke test only ({len(outcomes)} photos, {scope_note}). Not an accuracy claim.**",
        "",
        "## Summary",
        "",
        f"- **Step-level transcription exact match (whitespace-canonicalised):** {total_matched} / {total_expected}",
        f"- **First-broken-step match:** {break_matches} / {len(outcomes)}",
        f"- **False flags (valid line marked broken):** {false_flags}",
        f"- **Uncertain steps surfaced:** {uncertain_total}",
        "",
        "## Per-photo breakdown",
        "",
        "| Photo | Split | Step match | Expected break | Actual break | Break match | False flag | Uncertain steps | Outcome | Latency |",
        "|---|---|---:|---:|---:|---|---|---:|---|---:|",
    ]
    for o in outcomes:
        exp_b = "none" if o.expected_first_broken is None else str(o.expected_first_broken)
        act_b = "none" if o.actual_first_broken is None else str(o.actual_first_broken)
        tag = "cache" if o.cached else "live"
        lines.append(
            f"| `{o.photo}` | {o.split} | {o.matched_steps}/{o.expected_step_count} "
            f"(got {o.actual_step_count}) | {exp_b} | {act_b} | "
            f"{'yes' if o.first_broken_match else 'no'} | {'YES' if o.false_flag else 'no'} | "
            f"{o.uncertain_steps} | `{o.actual_outcome}` (exp `{o.expected_outcome}`) | "
            f"{o.elapsed:.2f}s ({tag}) |"
        )
    lines.append("")
    return "\n".join(lines)


def run_eval(
    eval_dir: Path,
    *,
    include_heldout: bool = False,
    use_cache: bool = True,
    reader: Callable[..., Reading] = transcribe,
) -> tuple[list[CaseOutcome], str]:
    expected_path = eval_dir / "expected.json"
    if not expected_path.is_file():
        raise FileNotFoundError(
            f"Missing {expected_path}. Author eval/expected.json with your ground-truth labels before running."
        )
    raw = json.loads(expected_path.read_text(encoding="utf-8"))
    cases = raw.get("cases", raw) if isinstance(raw, dict) else raw
    selected = [
        c for c in cases
        if include_heldout or (str(c.get("split", "dev")) != "heldout" and "heldout" not in str(c.get("photo", "")))
    ]
    outcomes = [evaluate_case(case, eval_dir, use_cache=use_cache, reader=reader) for case in selected]
    report = format_markdown(outcomes, include_heldout=include_heldout)
    (eval_dir / "RESULTS.md").write_text(report, encoding="utf-8")
    return outcomes, report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Redpen smoke-test evaluation against eval/expected.json.")
    parser.add_argument("--eval-dir", type=Path, default=ROOT / "eval")
    parser.add_argument("--include-heldout", action="store_true", help="Include eval/heldout/* entries (final run only).")
    parser.add_argument("--no-cache", action="store_true", help="Bypass the transcription cache.")
    args = parser.parse_args()
    try:
        _outcomes, report = run_eval(
            args.eval_dir,
            include_heldout=args.include_heldout,
            use_cache=not args.no_cache,
        )
    except Exception as exc:
        parser.exit(1, f"Eval failed: {exc}\n")
    print(report)


if __name__ == "__main__":
    main()
