"""Offline tests for Class 10 probability, statistics, and general class10_maths topics."""

import pytest

from app.llm import LocalModelError
from app.models import Transcription
from app.tutor.ladder import reply, start
from app.tutor.leakcheck import safe_message
from app.verifier.steps import verify_steps


class SilentFakeLLM:
    def generate(self, schema, system, prompt, *, image=None, temperature=0):
        raise LocalModelError("offline test")


def make_nb(problem_raw: str, steps: list[tuple[str, str] | str], *, topic: str,
            problem_norm: str = "", final: str | None = None) -> Transcription:
    step_dicts = []
    for idx, item in enumerate(steps, 1):
        raw, norm = item if isinstance(item, tuple) else (item, item)
        step_dicts.append({"index": idx, "raw": raw, "normalized": norm, "legibility": "clear", "alt_readings": []})
    return Transcription.model_validate({
        "problem": {"raw": problem_raw, "normalized": problem_norm, "topic": topic, "legibility": "clear"},
        "steps": step_dicts,
        "final_answer": {"raw": final, "normalized": final} if final else None,
        "notes": "",
    })


# --- Probability ---

def test_probability_two_dice_catches_additive_total_and_guides_repair():
    nb = make_nb(
        "Two dice are thrown at the same time. Find the probability that the sum of two numbers appearing on top is 8",
        [
            ("total possib outcomes = 6+6=12", "6 + 6 = 12"),
            ("Favourable outcome = (2,6),(3,5),(4,4),(5,3)", "(2,6),(3,5),(4,4),(5,3)"),
            ("(6,2)", "(6,2)"),
            ("P(sum is 8) = 5/12", r"P(\text{sum is } 8) = \frac{5}{12}"),
        ],
        topic="probability",
    )
    report = verify_steps(nb)
    assert report.first_broken == 1
    assert report.steps[0].reason_code == "counting_outcomes"

    model = SilentFakeLLM()
    s, t1 = start(nb, model)
    assert t1.status == "tutoring" and t1.highlight_index == 1 and t1.rung == "R1"
    assert s.guide is not None
    # Leak check must block 36 and final answer 5/36 before R5.
    assert not safe_message("There are 36 total outcomes.", s.guide, 2)
    assert not safe_message("The final answer is 5/36.", s.guide, 2)
    assert safe_message("Check line 1: how many outcomes do two dice give?", s.guide, 1)

    t2 = reply(s, "text", "idk", model)
    assert t2.rung == "R2" and "outcomes" in t2.message.lower()
    # Wrong repair stalls; valid repair advances to continuation.
    assert reply(s, "corrected_line", "total outcomes = 12", model).status == "tutoring"
    repaired = reply(s, "corrected_line", "total outcomes = 6 * 6 = 36", model)
    assert repaired.status == "repaired" and repaired.expects == "next_line"
    solved = reply(s, "next_line", "P(sum is 8) = 5/36", model)
    assert solved.status == "solved"


def test_probability_two_coins_correct_solves_cleanly():
    nb = make_nb(
        "Two unbiased coins are tossed simultaneously. Find the probability of getting atleast 1 head",
        [
            "possible outcomes = {HH, HT, TH, TT}",
            "total outcomes = 4",
            "1 or 2 heads = {HH, HT, TH}",
            "P(at least 1 head) = 3/4 = 0.75",
        ],
        topic="probability",
    )
    report = verify_steps(nb)
    assert report.first_broken is None and not report.uncertain_steps
    assert report.final_check.status == "ok"
    _, turn = start(nb, SilentFakeLLM())
    assert turn.status == "solved"


def test_probability_balls_cards_and_complement():
    balls_ok = make_nb(
        "A bag contains 3 red and 5 black balls. Find the probability of drawing a red ball.",
        ["total outcomes = 3 + 5 = 8", "favourable outcomes = 3", "P(red) = 3/8"],
        topic="probability",
    )
    assert verify_steps(balls_ok).final_check.status == "ok"

    balls_bad = make_nb(
        "A bag contains 3 red and 5 black balls. Find the probability of drawing a red ball.",
        ["total outcomes = 8", "P(red) = 3/5"],
        topic="probability",
    )
    rep = verify_steps(balls_bad)
    assert rep.first_broken == 2 and rep.steps[1].reason_code == "probability_formula"

    cards_ok = make_nb(
        "One card is drawn from a deck of 52 cards. Find the probability of getting a face card.",
        ["total outcomes = 52", "favourable outcomes = 12", "P(face card) = 12/52 = 3/13"],
        topic="probability",
    )
    assert verify_steps(cards_ok).final_check.status == "ok"

    comp_ok = make_nb(
        "If P(E) = 0.05, what is the probability of 'not E'?",
        ["P(not E) = 1 - 0.05 = 0.95"],
        topic="probability",
    )
    assert verify_steps(comp_ok).final_check.status == "ok"


# --- Statistics ---

def test_stats_grouped_mean_direct_correct_and_broken():
    ok_nb = make_nb(
        "Find the mean of the following distribution\nClass interval: 0-10, 10-20, 20-30\nFrequency: 5, 8, 7",
        [
            ("Solution:- class marks = (upper limit + lower limit) / 2", r"class\ marks=\frac{upper+lower}{2}"),
            ("For 0-10, x₁ = 5", "x_1=5"),
            ("For 10-20, x₂ = 15", "x_2=15"),
            ("For 20-30, x₃ = 25", "x_3=25"),
            ("Σ fᵢxᵢ = (5 × 5) + (8 × 15) + (7 × 25)", r"\sum f_ix_i=(5\times 5)+(8\times 15)+(7\times 25)"),
            ("= 25 + 120 + 175", "=25+120+175"),
            ("= 320", "=320"),
            ("Σ fᵢ = 5 + 8 + 7 = 20", r"\sum f_i=5+8+7=20"),
            ("Mean = x̄ = Σ fᵢxᵢ / Σ fᵢ = 320 / 20 = 16", r"\bar{x}=\frac{\sum f_ix_i}{\sum f_i}=\frac{320}{20}=16"),
        ],
        topic="statistics",
    )
    rep = verify_steps(ok_nb)
    assert rep.first_broken is None and not rep.uncertain_steps
    assert rep.final_check.status == "ok"

    bad_nb = make_nb(
        "Find the mean of the distribution. Class interval: 0-10, 10-20, 20-30. Frequency: 5, 8, 7",
        [
            "For 0-10, x_1 = 5",
            "For 10-20, x_2 = 15",
            "For 20-30, x_3 = 25",
            "sum f_i x_i = (5*5) + (8*15) + (7*25)",
            "= 25 + 120 + 175",
            "= 310",
        ],
        topic="statistics",
    )
    bad_rep = verify_steps(bad_nb)
    assert bad_rep.first_broken == 6 and bad_rep.steps[5].reason_code == "arithmetic_slip"


def test_stats_grouped_median_correct_and_wrong_class():
    ok_nb = make_nb(
        "Find median CI = 0-10, 10-20, 20-30 frequency = 6, 10, 4",
        [
            ("cumulative frequency", ""),
            ("0-10: cf = 6", "cf=6"),
            ("10-20: cf = 6+10 = 16", "cf=16"),
            ("20-30: cf = 16+4 = 20", "cf=20"),
            ("total observations N = 20, so N/2 = 10", "N=20,N/2=10"),
            ("cf > 10 is 16 which makes 10-20 the median class", "cf>10,median=10-20"),
            ("median = l + (N/2 - cf) / f * h", "median=l+(N/2-cf)/f*h"),
            ("median = 10 + ((10-6)/10) * 10", "median=10+(10-6)/10*10"),
            ("= 10 + 4 = 14", "=14"),
        ],
        topic="statistics",
    )
    rep = verify_steps(ok_nb)
    assert rep.first_broken is None and not rep.uncertain_steps
    assert rep.final_check.status == "ok"

    bad_cf = make_nb(
        "Find median CI = 0-10, 10-20, 20-30 frequency = 6, 10, 4",
        ["0-10: cf = 6", "10-20: cf = 6+10 = 18"],
        topic="statistics",
    )
    assert verify_steps(bad_cf).first_broken == 2


def test_stats_step_deviation_missing_h_caught_and_repaired():
    nb = make_nb(
        "Given a = 50, Σ fᵢuᵢ = -12, Σ fᵢ = 40, class size h = 10, find mean",
        [
            ("x̄ = a + (Σ fᵢuᵢ / Σ fᵢ)", r"\bar{x} = a + \frac{\sum f_i u_i}{\sum f_i}"),
            ("x̄ = 50 + (-12/40)", r"\bar{x} = 50 + (-12/40)"),
            ("x̄ = 50 - 0.3", r"\bar{x} = 50 - 0.3"),
            ("x̄ = 49.7", r"\bar{x} = 49.7"),
        ],
        topic="statistics",
    )
    rep = verify_steps(nb)
    assert rep.first_broken == 1
    assert rep.steps[0].reason_code == "stats_formula"

    model = SilentFakeLLM()
    s, t1 = start(nb, model)
    assert t1.status == "tutoring" and t1.highlight_index == 1
    assert s.guide is not None
    assert not safe_message("The final answer is 47.", s.guide, 2)

    repaired = reply(s, "corrected_line", "x_bar = a + (sum(f_i*u_i) / sum(f_i)) * h", model)
    assert repaired.status == "repaired" and repaired.expects == "next_line"
    mid = reply(s, "next_line", "x_bar = 50 + (-12/40) * 10", model)
    assert mid.status == "continuing"
    done = reply(s, "next_line", "x_bar = 47", model)
    assert done.status == "solved"

    # OCR reading handwritten "class size h = 10" as "class size n = 10" must still catch missing h.
    ocr_h = make_nb(
        "given a = 50, Σ fi ui = -12, Σ fi = 40, class size n = 10, find mean",
        [r"\bar{x} = a + (\sum f_i u_i)/(\sum f_i)"],
        topic="statistics",
    )
    assert verify_steps(ocr_h).first_broken == 1


def test_probability_prefers_verbatim_raw_over_silently_repaired_normalized():
    nb = make_nb(
        "Two dice are thrown at the same time. Find the probability that the sum is 8",
        [("total possible outcomes = 6 + 6 = 12", r"total possible outcomes = 6 \times 6 = 36")],
        topic="probability",
    )
    rep = verify_steps(nb)
    assert rep.first_broken == 1 and rep.steps[0].reason_code == "counting_outcomes"


def test_stats_grouped_mode_and_ungrouped_mean():
    mode_nb = make_nb(
        "Find mode. Class interval: 10-20, 20-30, 30-40. Frequency: 4, 12, 8",
        ["modal class is 20-30", "mode = 20 + ((12 - 4) / (2*12 - 4 - 8)) * 10", "= 20 + 20/3 = 80/3"],
        topic="statistics",
    )
    assert verify_steps(mode_nb).final_check.status == "ok"

    ungrouped = make_nb(
        "Find the mean of 4, 8, 12, 16",
        ["mean = (4 + 8 + 12 + 16) / 4 = 10"],
        topic="statistics",
    )
    assert verify_steps(ungrouped).final_check.status == "ok"


# --- General Class 10 topics never say out_of_scope ---

def test_general_class10_maths_never_refused_as_out_of_scope():
    ap_nb = make_nb(
        "Find the 10th term of the AP 3, 8, 13, ...",
        ["a = 3, d = 5", "a_10 = 3 + 9 * 5 = 45"],
        topic="class10_maths",
    )
    _, turn = start(ap_nb, SilentFakeLLM())
    assert turn.status != "out_of_scope"

    ap_arith = make_nb(
        "Find the 10th term of the AP 3, 8, 13, ...",
        ["3 + 9 * 5 = 45"],
        topic="class10_maths",
    )
    _, turn2 = start(ap_arith, SilentFakeLLM())
    assert turn2.status == "tutoring" and turn2.highlight_index == 1
