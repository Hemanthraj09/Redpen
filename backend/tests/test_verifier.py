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

