"""Offline unit tests for right-triangle SOH-CAH-TOA + Pythagoras verification."""

import pytest

from app.llm import LocalModelError
from app.models import Transcription
from app.tutor.ladder import reply, start
from app.verifier.steps import verify_steps
from app.verifier.triangle import verify_triangle


class SilentFakeLLM:
    def generate(self, schema, system, prompt, *, image=None, temperature=0.3):
        raise LocalModelError("offline test")


def make_triangle_nb(problem_raw: str, steps: list[str], *, problem_norm: str = "", final_norm: str | None = None) -> Transcription:
    return Transcription.model_validate({
        "problem": {"raw": problem_raw, "normalized": problem_norm, "topic": "single_variable_expression", "legibility": "clear"},
        "steps": [
            {"index": i, "raw": text, "normalized": text, "legibility": "clear", "alt_readings": []}
            for i, text in enumerate(steps, 1)
        ],
        "final_answer": {"raw": final_norm, "normalized": final_norm} if final_norm else None,
        "notes": "",
    })


def test_triangle_correct_tan_proof_with_latex_and_scale():
    nb = make_triangle_nb(
        "1 Given tan A = 4/3, find the value of sin A + cos A",
        [
            r"tan A = 4 / 3, \text{let } \text{opp} = 4k \text{ and } \text{adj} = 3k",
            r"hyp = \sqrt{(4k)^2 + (3k)^2} = \sqrt{16k^2 + 9k^2}",
            r"= \sqrt{25k^2}",
            "= 5k",
            r"\sin A = \frac{4k}{5k} = \frac{4}{5}, \cos A = \frac{3}{5}",
            r"\sin A + \cos A = \frac{7}{5}",
        ],
        final_norm=r"\sin A + \cos A = \frac{7}{5}",
    )
    rep = verify_steps(nb)
    assert rep.first_broken is None
    assert rep.uncertain_steps == []
    assert rep.final_check.status == "ok"
    _s, turn = start(nb, SilentFakeLLM())
    assert turn.status == "solved"


def test_triangle_correct_with_coeff_perp_base_and_pythagoras_squared():
    nb = make_triangle_nb(
        "Given 15 cot θ = 8, find sin θ",
        [
            "cot θ = 8/15, let base = 8k and perp = 15k",
            "hyp^2 = opp^2 + adj^2",
            "hyp^2 = (15k)^2 + (8k)^2 = 289k^2",
            "hyp = 17k",
            "sin θ = 15k / 17k = 15/17",
        ],
    )
    rep = verify_steps(nb)
    assert rep.first_broken is None
    assert rep.uncertain_steps == []
    assert rep.final_check.status == "ok"


def test_triangle_irrational_side_and_numeric_no_scale():
    nb_irr = make_triangle_nb(
        "If sin B = 3/4, calculate cos B",
        [
            "opp = 3k, hyp = 4k",
            "adj = sqrt((4k)^2 - (3k)^2) = sqrt(7)*k",
            "cos B = sqrt(7)/4",
        ],
    )
    rep_irr = verify_steps(nb_irr)
    assert rep_irr.first_broken is None and rep_irr.final_check.status == "ok"

    nb_num = make_triangle_nb(
        "If cos θ = 12/13, evaluate tan θ",
        [
            "adj = 12, hyp = 13",
            "opp = sqrt(13^2 - 12^2) = 5",
            "tan θ = 5/12",
        ],
    )
    rep_num = verify_steps(nb_num)
    assert rep_num.first_broken is None and rep_num.final_check.status == "ok"


def test_triangle_incomplete_attempt_is_not_solved():
    nb = make_triangle_nb(
        "Given tan A = 4/3, find sin A + cos A",
        [
            "let opp = 4k and adj = 3k",
            "hyp = sqrt(16k^2 + 9k^2) = 5k",
        ],
    )
    rep = verify_steps(nb)
    assert rep.first_broken is None
    assert rep.uncertain_steps == []
    assert rep.final_check.status == "uncertain"


@pytest.mark.parametrize("name,steps,expected_broken,expected_reason", [
    (
        "swapped_opp_adj",
        ["tan A = 4/3, let opp = 3k and adj = 4k", "hyp = 5k"],
        1,
        "trig_ratio",
    ),
    (
        "wrong_pythagoras_minus",
        ["let opp = 4k and adj = 3k", "hyp = sqrt((4k)^2 - (3k)^2)"],
        2,
        "trig_ratio",
    ),
    (
        "bad_sqrt_continuation",
        ["let opp = 4k and adj = 3k", "hyp = sqrt(16k^2 + 9k^2)", "= sqrt(25k^2)", "= 25k"],
        4,
        "arithmetic_slip",
    ),
    (
        "swapped_sin_ratio",
        ["let opp = 4k and adj = 3k", "hyp = 5k", "sin A = 3/5"],
        3,
        "trig_ratio",
    ),
    (
        "wrong_final_sum",
        ["let opp = 4k and adj = 3k", "hyp = 5k", "sin A = 4/5, cos A = 3/5", "sin A + cos A = 7/10"],
        4,
        "arithmetic_slip",
    ),
])
def test_triangle_catches_student_mistakes(name, steps, expected_broken, expected_reason):
    nb = make_triangle_nb("Given tan A = 4/3, find sin A + cos A", steps)
    rep = verify_steps(nb)
    assert rep.first_broken == expected_broken, name
    assert rep.steps[expected_broken - 1].reason_code == expected_reason, name


def test_triangle_tutor_guides_repair_and_continuation():
    nb = make_triangle_nb(
        "Given tan A = 4/3, find sin A + cos A",
        [
            "let opp = 4k and adj = 3k",
            "hyp = 5k",
            "sin A = 4/5, cos A = 4/5",
        ],
    )
    model = SilentFakeLLM()
    s, t1 = start(nb, model)
    assert t1.status == "tutoring" and t1.highlight_index == 3 and t1.rung == "R1"
    assert "3/5" not in t1.message

    t2 = reply(s, "text", "idk", model)
    assert t2.rung == "R2" and "3/5" not in t2.message

    t5 = reply(s, "give_up", None, model)
    assert t5.rung == "R5" and "3/5" in t5.message

    repaired = reply(s, "corrected_line", "sin A = 4/5, cos A = 3/5", model)
    assert repaired.status == "repaired"

    done = reply(s, "next_line", "sin A + cos A = 7/5", model)
    assert done.status == "solved"


def test_triangle_does_not_capture_identity_only_trig():
    nb = Transcription.model_validate({
        "problem": {"raw": "If sin θ = 12/13, find cos θ", "normalized": "sin θ = 12/13",
                    "topic": "single_variable_equation", "legibility": "clear"},
        "steps": [
            {"index": 1, "raw": "sin^2 θ + cos^2 θ = 1", "normalized": "sin^2 θ + cos^2 θ = 1",
             "legibility": "clear", "alt_readings": []},
        ],
        "final_answer": None,
        "notes": "",
    })
    assert verify_triangle(nb) is None
