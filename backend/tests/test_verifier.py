"""Offline symbolic verifier fixtures from the project playbook."""

import json
import time
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

import pytest
import sympy as sp

from app.models import Problem, StudentStep, Transcription
from app.verifier import algebra
from app.verifier.bounded import bounded
from app.verifier.parse import parse_expression, parse_line
from app.verifier.steps import Transition, _inspect, check_final, check_transition, verify_steps

CASES = json.loads((Path(__file__).parent / "fixtures/verifier_cases.json").read_text("utf-8"))
PAIRS = {c["id"]: c for c in CASES["transitions"]}


@lru_cache
def transition(case_id: str) -> Transition:
    case = PAIRS[case_id]
    return check_transition(case["previous"], case["current"])


@pytest.mark.parametrize("case", CASES["transitions"], ids=lambda c: c["id"])
def test_transition(case: dict) -> None:
    result = transition(case["id"])
    assert result.status == case["status"]
    if "reason" in case:
        assert result.reason_code == case["reason"]


def notebook(original: str, lines: list[str], unclear: list[int]) -> Transcription:
    steps = [StudentStep(index=i, raw=text, normalized=text, alt_readings=[],
                         legibility="unclear" if i in unclear else "clear")
             for i, text in enumerate(lines, start=1)]
    problem = Problem(raw=original, normalized=original, topic="quadratic_equation", legibility="clear")
    return Transcription(problem=problem, steps=steps, final_answer=None, notes="")


@pytest.mark.parametrize("case", CASES["reports"], ids=lambda c: c["id"])
def test_report(case: dict) -> None:
    data = notebook(case["problem"], case["steps"], case["unclear"])
    report = verify_steps(data)
    assert [r.status for r in report.steps] == case["statuses"]
    assert report.first_broken is None
    if case["unclear"]:
        assert verify_steps(data, confirmed=True).steps[0].status == "ok"


def forced_check(mode: str, previous: str, current: str) -> Transition:
    def substitute(*args: object) -> None:
        if mode == "exception":
            raise ValueError("undecided")
        if mode == "timeout":
            time.sleep(30)
        return None

    # Patch inside the spawned process so the test exercises the real Windows watchdog.
    with patch.object(algebra, "compare_solutions", substitute):
        return _inspect(previous, current, None)


@pytest.mark.parametrize("mode", CASES["undecided"]["modes"], ids=lambda m: "V23-" + m)
def test_uncertain(mode: str) -> None:
    case = CASES["undecided"]
    result = bounded(forced_check, mode, case["previous"], case["current"])
    if mode == "timeout":
        assert result is None
    else:
        assert result is not None
    with patch("app.verifier.steps.bounded", return_value=result):
        assert check_transition(case["previous"], case["current"]).status == "uncertain"


def parsed_roots(text: str) -> list[int | str] | str:
    return algebra.set_values(algebra.real_solutions(parse_line(text, sp.Symbol("x", real=True))))


@pytest.mark.parametrize("form", CASES["roots"]["forms"], ids=lambda f: "V25-" + f)
def test_roots(form: str) -> None:
    assert bounded(parsed_roots, form) == CASES["roots"]["values"]


@pytest.mark.parametrize("case", CASES["probes"], ids=lambda c: c["id"])
def test_probe(case: dict) -> None:
    assert transition(case["transition"]).facts["probe"] == case["expected"]


@pytest.mark.parametrize("case", CASES["finals"], ids=lambda c: c["id"])
def test_final(case: dict) -> None:
    assert check_final(case["original"], case["claimed"]).status == case["status"]


def parser_equivalent(written: str, expected: str) -> bool:
    x = sp.Symbol("x", real=True)
    return algebra.equal_expr(parse_expression(written, x), parse_expression(expected, x))


@pytest.mark.parametrize("written,expected", CASES["parser"])
def test_parser(written: str, expected: str) -> None:
    assert bounded(parser_equivalent, written, expected) is True


def test_first_break_keeps_its_line_number() -> None:
    case = PAIRS["V11"]
    data = notebook(case["previous"], [case["previous"], case["current"], "unreadable"], [])
    report = verify_steps(data)
    assert report.first_broken == 2
    assert report.uncertain_steps == [3]


def test_cancelled_denominator_loses_a_root() -> None:
    result = check_transition("y^2 - 1 = 0", "(y^2 - 1)/(y - 1) = 0")
    assert (result.status, result.reason_code) == ("broken", "lost_root")
    assert result.facts["probe"]["value"] == 1


def test_square_with_flipped_cross_term() -> None:
    result = check_transition("(m+4)^2 = 36", "m^2 - 8m + 16 = 36")
    assert (result.status, result.reason_code) == ("broken", "square_expansion")


def test_extra_nonreal_claim_is_preserved() -> None:
    original = "x^2-1=0"
    claimed = "x=1 or x=-1 or x=sqrt(-1)"
    assert check_transition(original, claimed).reason_code == "extra_root"
    assert check_final(original, claimed).status == "broken"


def test_infinite_extra_roots_have_a_counterexample() -> None:
    verdict = check_transition("y^2 - 9 = 0", "y = y")
    assert verdict.reason_code == "extra_root"
    assert verdict.facts["probe"] == {
        "variable": "y", "value": 1, "prev_holds": False, "next_holds": True,
    }


@pytest.mark.parametrize(
    "problem,discriminant_line",
    [
        ("x^2 - 5x + 6 = 0", "D = (-5)^2 - 4(1)(6) = 1"),
        ("x^2 - 2x - 1 = 0", "D = 4 + 4 = 8"),
        ("2x^2 - 7x + 3 = 0", "D = (-7)^2 - 4(2)(3) = 25"),
    ],
    ids=["D-quad-1", "D-quad-8", "D-quad-25"],
)
def test_formula_discriminant_chains_not_false_flagged(problem: str, discriminant_line: str) -> None:
    verdict = check_transition(problem, discriminant_line)
    assert verdict.status == "ok"


def test_numeric_chain_does_not_overwrite_equation_anchor() -> None:
    data = notebook("x^2 - 5x + 6 = 0", ["25 - 24 = 1", "x = (5 ± 1)/2", "x = 3 or x = 2"], [])
    report = verify_steps(data)
    assert [s.status for s in report.steps] == ["ok", "ok", "ok"]
    assert report.first_broken is None and not report.uncertain_steps
    assert report.final_check.status == "ok"


@pytest.mark.parametrize(
    "problem,broken_line",
    [
        ("x^2 - 2x - 1 = 0", "D = 4 + 4 = 9"),
        ("x^2 - 5x + 6 = 0", "D = (-5)^2 - 4(1)(6) = 49"),
    ],
    ids=["D-slip-9", "D-slip-49"],
)
def test_formula_discriminant_arithmetic_slips_still_broken(problem: str, broken_line: str) -> None:
    verdict = check_transition(problem, broken_line)
    assert (verdict.status, verdict.reason_code) == ("broken", "arithmetic_slip")


@pytest.mark.parametrize(
    "problem,steps",
    [
        ("2x^2 - 10x + 12 = 0", ["x^2 - 5x + 6 = 0", "(x - 3)(x - 2) = 0", "x = 3 or x = 2"]),
        ("x^2 - 5x + 6 = 0", ["(x - 3)(x - 2) = 0", "x = 3 or x = 2"]),
        (
            "x^2 + 6x - 16 = 0",
            ["x^2 + 6x = 16", "x^2 + 6x + 9 = 16 + 9", "(x + 3)^2 = 25", "x + 3 = 5 or x + 3 = -5", "x = 2 or x = -8"],
        ),
        ("x^2 - 5x + 6 = 0", ["6 = 5x - x^2", "0 = x^2 - 5x + 6", "(x - 3)(x - 2) = 0", "x = 3 or x = 2"]),
    ],
    ids=["divide-by-constant", "different-factor-order", "completing-the-square", "moving-terms-across"],
)
def test_valid_unusual_quadratic_paths_never_false_flagged(problem: str, steps: list[str]) -> None:
    report = verify_steps(notebook(problem, steps, []))
    assert all(s.status == "ok" for s in report.steps)
    assert report.first_broken is None and not report.uncertain_steps
    assert report.final_check.status == "ok"


def test_variable_chain_arrows_rational_and_surd_roots() -> None:
    # Variable-starting chain: valid root passes, bad arithmetic still fails as arithmetic_slip.
    assert check_transition("2x - 6 = 0", "x = (5 + 1)/2 = 3").status == "ok"
    assert check_transition("2x - 6 = 0", "x = (5 + 1)/2 = 4").reason_code == "arithmetic_slip"
    # Leading implication arrows strip cleanly without false flags.
    rep = verify_steps(notebook("x^2 - 5x + 6 = 0", ["⇒ (x - 2)(x - 3) = 0", "-> x = 2 or x = 3"], []))
    assert [s.status for s in rep.steps] == ["ok", "ok"] and rep.final_check.status == "ok"
    # Rational cross-multiplication and exact surd / double roots pass cleanly.
    assert check_transition("x + 1/x = 3", "x^2 + 1 = 3x").status == "ok"
    assert check_transition("x^2 - 2x - 1 = 0", "x = 1 ± √2").status == "ok"
    assert check_final("x^2 - 6x + 9 = 0", "x = 3, 3").status == "ok"
    # Symbolic formula lines never false-flag as broken.
    for line in ("a = 1, b = -5, c = 6", "D = b^2 - 4ac", "x = (-b ± √D)/2a"):
        assert check_transition("x^2 - 5x + 6 = 0", line).status == "uncertain"
    assert check_transition("x^2 - 5x + 6 = 0", "√25 = 5").status == "ok"


@pytest.mark.parametrize(
    "problem,steps",
    [
        ("x^2 - 5x + 6 = 0", ["x = (5+1)/2 = 3", "x = (5-1)/2 = 2"]),
        ("x^2 - 5x + 6 = 0", ["(x - 2)(x - 3) = 0", "x - 2 = 0", "x - 3 = 0", "x = 2", "x = 3"]),
        ("x^2 - 5x + 6 = 0", ["x = (5 ± 1)/2", "x = 3", "x = 2"]),
        ("x^2 - 5x + 6 = 0", ["x = 2", "x = 3"]),
    ],
    ids=["sep-formula-chains", "sep-linear-factors", "sep-after-pm", "sep-plain-roots"],
)
def test_separate_line_roots_cover_solution_set(problem: str, steps: list[str]) -> None:
    report = verify_steps(notebook(problem, steps, []))
    assert all(s.status == "ok" for s in report.steps)
    assert report.first_broken is None and not report.uncertain_steps
    assert report.final_check.status == "ok"


@pytest.mark.parametrize(
    "problem,steps,expected_break",
    [
        ("x^2 - 9 = 0", ["x = 3"], 1),
        ("x^2 - 5x + 6 = 0", ["x = 2"], 1),
        ("x^2 - 5x + 6 = 0", ["x = 2", "x = 5"], 1),
        ("x^2 - 5x + 6 = 0", ["x = 3", "x^2 = 9"], 1),
    ],
    ids=["V17-single-root", "missing-second-root", "wrong-second-root", "unrelated-followup"],
)
def test_separate_line_roots_still_flag_real_lost_root(problem: str, steps: list[str], expected_break: int) -> None:
    report = verify_steps(notebook(problem, steps, []))
    assert report.first_broken == expected_break
    assert report.steps[expected_break - 1].reason_code == "lost_root"




