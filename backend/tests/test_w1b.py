"""W1b offline fixtures: bare expressions (no '='), trig values/identities, degrees and probes."""

import json

import pytest

from app.models import Transcription
from app.tutor.ladder import reply, show_hint, start
from app.tutor.leakcheck import safe_message
from app.tutor.maths import Guidance
from app.tutor.messages import Message, hint_prompt
from app.tutor.replies import Classification
from app.verifier.steps import check_final, check_transition, verify_steps


class SilentFakeLLM:
    def generate(self, schema, system, prompt, **kwargs):
        data = json.loads(prompt.split("\n")[0])
        if schema is Message:
            out = Message(message=data["instruction"])
        else:
            out = Classification(state="NO_IDEA", explanation="none", numbers=[], rationale="fixture")
        return out, out.model_dump_json()


def make_expr_notebook(problem: str, steps: list[str], *,
                       topic: str = "single_variable_expression",
                       final: str | None = None) -> Transcription:
    return Transcription.model_validate({
        "problem": {"raw": problem, "normalized": problem, "topic": topic, "legibility": "clear"},
        "steps": [
            {"index": i, "raw": text, "normalized": text, "legibility": "clear", "alt_readings": []}
            for i, text in enumerate(steps, start=1)
        ],
        "final_answer": {"raw": final, "normalized": final} if final else None,
        "notes": "",
    })


# --- 1. Bare expressions (no '=') and trig transitions ---

W1B_TRANSITIONS = [
    # Bare polynomial expanding & factorising (valid)
    ("B01-expand-ok", "(x + 3)^2", "x^2 + 6x + 9", "ok", None),
    ("B02-factor-quad-ok", "x^2 - 5x + 6", "(x - 2)(x - 3)", "ok", None),
    ("B03-factor-cubic-ok", "x^3 - x", "x(x - 1)(x + 1)", "ok", None),
    ("B04-surd-bare-ok", "sqrt(8) + sqrt(2)", "3*sqrt(2)", "ok", None),
    ("B05-pi-bare-ok", "2*pi*r + 4*pi*r", "6*pi*r", "ok", None),
    # Bare polynomial & surd wrong steps
    ("B06-expand-wrong", "(x + 3)^2", "x^2 + 9", "broken", "square_expansion"),
    ("B07-factor-quad-wrong", "x^2 - 5x + 6", "(x + 2)(x + 3)", "broken", "bad_factorisation"),
    ("B08-factor-cubic-wrong", "x^3 - 8", "(x - 2)(x^2 - 2x + 4)", "broken", "bad_factorisation"),
    ("B09-surd-bare-wrong", "sqrt(8) + sqrt(2)", "4*sqrt(2)", "broken", "arithmetic_slip"),
    # Standard-angle trig values (valid & wrong)
    ("B10-trig-val-chain-ok", "", "sin(30°) + cos(60°) = 1", "ok", None),
    ("B11-trig-val-bare-ok", "sin(30°) + cos(60°)", "1/2 + 1/2", "ok", None),
    ("B12-trig-val-sum-ok", "1/2 + 1/2", "1", "ok", None),
    ("B13-trig-sq-30-ok", "sin^2(30°) + cos^2(30°)", "1", "ok", None),
    ("B14-trig-tan-ok", "tan(45°) + cos(0°)", "2", "ok", None),
    ("B15-trig-60-ok", "sin(60°)", "sqrt(3)/2", "ok", None),
    ("B16-trig-val-wrong", "sin(30°) + cos(60°)", "sqrt(3)/2 + 1/2", "broken", "arithmetic_slip"),
    ("B17-trig-tan-wrong", "", "tan(45°) = 0", "broken", "arithmetic_slip"),
    # Trig identities (valid & wrong)
    ("B18-trig-id-pyth-ok", "1 - cos^2(x)", "sin^2(x)", "ok", None),
    ("B19-trig-id-tan-ok", "sin(x)/cos(x)", "tan(x)", "ok", None),
    ("B20-trig-id-theta-ok", "sin²(θ) + cos²(θ)", "1", "ok", None),
    ("B21-trig-id-diff-sq-ok", "(1 - sin(x))(1 + sin(x))", "cos^2(x)", "ok", None),
    ("B22-trig-id-wrong", "sin^2(x) + cos^2(x)", "sin(x) + cos(x)", "broken", "unclassified_break"),
    ("B23-trig-square-wrong", "(sin(x) + cos(x))^2", "sin^2(x) + cos^2(x)", "broken", "square_expansion"),
    # False-flag guards: correct shortcuts MUST NOT be flagged
    ("B24-guard-trig-compound", "sin(30°)*cos(60°) + cos(30°)*sin(60°)", "1", "ok", None),
    ("B25-guard-diff-cubes", "x^3 - 27", "(x - 3)(x^2 + 3x + 9)", "ok", None),
    ("B26-guard-diff-sq", "(x - 2)(x + 2)", "x^2 - 4", "ok", None),
    # Unsupported constructs stay uncertain, never broken
    ("B27-unsupported-stays-uncertain", "log(x)", "2", "uncertain", None),
]


@pytest.mark.parametrize("case_id,prev,curr,status,reason", W1B_TRANSITIONS, ids=[c[0] for c in W1B_TRANSITIONS])
def test_w1b_transitions(case_id, prev, curr, status, reason):
    verdict = check_transition(prev, curr)
    assert verdict.status == status
    if reason is not None:
        assert verdict.reason_code == reason


# --- 2. Probes for bare expressions, constant surds/trig, and standard-angle trig identities ---

def test_w1b_probes():
    # Variable polynomial bare expression uses small integer probe (x=1 -> 16 vs 10).
    v_poly = check_transition("(x + 3)^2", "x^2 + 9")
    assert v_poly.facts["probe"] == {
        "variable": "x", "value": 1, "prev_expr_value": 16, "next_expr_value": 10,
    }

    # Constant bare expression MUST NOT invent a bogus "Try x = 1" variable probe.
    v_const = check_transition("sqrt(8) + sqrt(2)", "4*sqrt(2)")
    assert "probe" not in v_const.facts

    # Variable trig break uses a Class 10 standard angle in degrees (e.g. 45° or 30°), never 1 radian.
    v_trig = check_transition("(sin(x) + cos(x))^2", "sin^2(x) + cos^2(x)")
    probe = v_trig.facts["probe"]
    assert probe["variable"] == "x"
    assert isinstance(probe["value"], str) and probe["value"].endswith("°")
    assert probe["prev_expr_value"] != probe["next_expr_value"]


# --- 3. Bare-expression tutor loop, verified R5 repair, non-equation R4 wording, final check ---

def test_w1b_tutor_bare_expression_and_trig():
    model = SilentFakeLLM()

    # Bare expression with square expansion slip -> R1 -> R3 probe -> repair -> verified!
    nb = make_expr_notebook("(x + 3)^2", ["x^2 + 9"])
    s, t1 = start(nb, model)
    assert t1.status == "tutoring" and t1.highlight_index == 1
    assert s.guide is not None and s.guide.is_equation is False
    assert check_transition("(x + 3)^2", s.guide.corrected).status == "ok"
    s.rung = 3
    t3 = show_hint(s, model)
    assert t3.expects == "probe_values" and t3.probe["value"] == 1
    assert reply(s, "probe_values", ["16", "10"], model).expects == "text"
    repaired = reply(s, "corrected_line", "x^2 + 6x + 9", model)
    assert repaired.status == "repaired"

    # Trig identity break -> R2 asks "what did you do here?", R4 does NOT say "both sides".
    nb_trig = make_expr_notebook("sin^2(x) + cos^2(x)", ["sin(x) + cos(x)"])
    st, tt1 = start(nb_trig, model)
    assert tt1.status == "tutoring" and st.guide is not None and st.guide.is_equation is False
    _p2, r2_tpl = hint_prompt(st.guide, 2)
    assert "what did you do here?" in r2_tpl.lower()
    _p4, r4_tpl = hint_prompt(st.guide, 4)
    assert "both sides" not in r4_tpl.lower()

    # Constant trig evaluation complete notebook -> solved with zero false flags.
    nb_eval = make_expr_notebook("sin(30°) + cos(60°)", ["1/2 + 1/2", "1"], final="1")
    rep = verify_steps(nb_eval)
    assert rep.first_broken is None and not rep.uncertain_steps and rep.final_check.status == "ok"
    _, solved_turn = start(nb_eval, model)
    assert solved_turn.status == "solved"
    assert check_final("sin(30°) + cos(60°)", "2").status == "broken"


# --- 4. Leak-check fixtures for trig & bare expressions ---

W1B_LEAKS = [
    (
        "L24-trig-identity-leak",
        Guidance("1 - cos^2(x)", "cos^2(x)", 0, 1, "unclassified_break",
                 "sin^2(x)", "sin^2(x)", "", [], "x", is_equation=False),
        2, "It simplifies to sin^2(x).", False,
    ),
    (
        "L25-trig-unicode-leak",
        Guidance("1 - cos^2(x)", "cos^2(x)", 0, 1, "unclassified_break",
                 "sin^2(x)", "sin^2(x)", "", [], "x", is_equation=False),
        3, "You get sin²(x).", False,
    ),
    (
        "L26-trig-own-line-safe",
        Guidance("1 - cos^2(x)", "cos^2(x)", 0, 1, "unclassified_break",
                 "sin^2(x)", "sin^2(x)", "", [], "x", is_equation=False),
        1, "Does line 1 (cos^2(x)) follow from 1 - cos^2(x)?", True,
    ),
    (
        "L27-trig-constant-surd-leak",
        Guidance("sin(60°)", "1/2", 0, 1, "arithmetic_slip",
                 "sqrt(3)/2", "sqrt(3)/2", "", [], "x", is_equation=False),
        2, "The exact value is sqrt(3)/2.", False,
    ),
    (
        "L28-trig-constant-frac-leak",
        Guidance("sin(30°)", "sqrt(3)/2", 0, 1, "arithmetic_slip",
                 "1/2", "1/2", "", [], "x", is_equation=False),
        2, "Check your table — it equals 1/2.", False,
    ),
    (
        "L29-trig-probe-safe",
        Guidance("(sin(theta) + cos(theta))^2", "sin^2(theta) + cos^2(theta)", 0, 1, "square_expansion",
                 "sin^2(theta) + 2*sin(theta)*cos(theta) + cos^2(theta)",
                 "sin^2(theta) + 2*sin(theta)*cos(theta) + cos^2(theta)",
                 "2*sin(theta)*cos(theta)", [], "theta",
                 probe={"variable": "theta", "value": "45°"}, is_equation=False),
        3, "Try theta = 45° in (sin(theta) + cos(theta))^2 and sin^2(theta) + cos^2(theta).", True,
    ),
    (
        "L30-trig-cross-term-leak",
        Guidance("(sin(theta) + cos(theta))^2", "sin^2(theta) + cos^2(theta)", 0, 1, "square_expansion",
                 "sin^2(theta) + 2*sin(theta)*cos(theta) + cos^2(theta)",
                 "sin^2(theta) + 2*sin(theta)*cos(theta) + cos^2(theta)",
                 "2*sin(theta)*cos(theta)", [], "theta", is_equation=False),
        3, "You missed the 2*sin(theta)*cos(theta) term.", False,
    ),
]


@pytest.mark.parametrize("case_id,guide,rung,message,passes", W1B_LEAKS, ids=[c[0] for c in W1B_LEAKS])
def test_w1b_leakcheck(case_id, guide, rung, message, passes):
    assert safe_message(message, guide, rung) is passes


# --- 5. Regressions from real trig photos: sec/csc/cot, //, ∘, ∴, identities, expr->eq, trig u-sub ---

def test_w1b_trig_notation_and_stacked_fractions():
    # Unicode ring operator ∘, trailing //, leading =, middle dot ·, ∴, sec/cot, stacked // fraction.
    assert check_transition("tan(60∘) = h/15", "√3 = h/15").status == "ok"
    assert check_transition("√3 = h/15", "h = 15√3 //").status == "ok"
    assert check_transition("2(1)^2 + (sqrt(3)/2)^2 - (sqrt(3)/2)^2", "= 2(1) + 3/4 - 3/4").status == "ok"
    assert check_transition("= 2(1) + 3/4 - 3/4", "= 2 //").status == "ok"
    assert check_transition("(1 + tan^2(θ))(1 - sin(θ))(1 + sin(θ))", "∴ sec^2(θ)(1 - sin^2(θ))").status == "ok"
    assert check_transition("sec^2(θ) · cos^2(θ)", "= (1/cos^2(θ)) · cos^2(θ) = 1 //").status == "ok"
    assert check_transition("(sin(30°) + tan(45°)) / cos(60°)", "(1/2 + 1) // (1/2)").status == "ok"
    assert check_transition("(3/2) // (2/4)", "3").status == "ok"
    assert check_transition("(sin(30°) + tan(45°)) / cos(60°)", "(1/2 + 1) // (sqrt(3)/2)").status == "broken"


def test_w1b_identity_reminder_lines_and_constant_completion():
    # trig3 pattern: formula notes (1+tan^2=sec^2, (a-b)(a+b)=a^2-b^2) do not break or overwrite anchor.
    nb = make_expr_notebook(
        "(1 + tan^2(θ))(1 - sin(θ))(1 + sin(θ))",
        [
            "1 + tan^2(θ) = sec^2(θ)",
            "(a - b)(a + b) = a^2 - b^2",
            "∴ sec^2(θ)(1 - sin^2(θ))",
            "sec^2(θ) · cos^2(θ)",
            "= (1/cos^2(θ)) · cos^2(θ) = 1 //",
        ],
    )
    rep = verify_steps(nb)
    assert rep.first_broken is None and not rep.uncertain_steps and rep.final_check.status == "ok"

    # trig2 pattern: constant last step (= 2) finishes cleanly even when final_answer is None.
    nb2 = make_expr_notebook(
        "2 tan^2 45° + cos^2 30° - sin^2 60°",
        ["2(1)^2 + (sqrt(3)/2)^2 - (sqrt(3)/2)^2", "= 2(1) + 3/4 - 3/4", "= 2 //"],
    )
    rep2 = verify_steps(nb2)
    assert rep2.first_broken is None and rep2.final_check.status == "ok"


def test_w1b_expression_to_equation_catches_trig7_mistake():
    # Problem is a bare expression; student writes "E = wrong_rewrite" on line 1.
    nb = make_expr_notebook(
        "(1 - cos^2 A) / sin A",
        [
            "(1 - cos^2 A) / sin A = (cos^2 A) / sin A",
            "∴ cot A = cos A / sin A",
            "= cos A · cot A //",
        ],
    )
    rep = verify_steps(nb)
    assert rep.first_broken == 1
    model = SilentFakeLLM()
    s, turn = start(nb, model)
    assert turn.status == "tutoring" and turn.highlight_index == 1
    assert s.guide is not None and s.guide.probe.get("variable") == "A"
    assert str(s.guide.probe.get("value", "")).endswith("°")


def test_w1b_single_trig_equation_catches_trig6_mistake():
    # If sin θ = 12/13, find cos θ; student uses sin²θ + cos²θ = 1 then forgets to square 13.
    nb = Transcription.model_validate({
        "problem": {"raw": "If sin θ = 12/13, find cos θ", "normalized": "sin θ = 12/13",
                    "topic": "single_variable_equation", "legibility": "clear"},
        "steps": [
            {"index": 1, "raw": "∴ sin²θ + cos²θ = 1", "normalized": "sin^2 θ + cos^2 θ = 1", "legibility": "clear", "alt_readings": []},
            {"index": 2, "raw": "(12/13)^2 + cos²θ = 1", "normalized": "(12/13)^2 + cos^2 θ = 1", "legibility": "clear", "alt_readings": []},
            {"index": 3, "raw": "144/13 + cos²θ = 1", "normalized": "144/13 + cos^2 θ = 1", "legibility": "clear", "alt_readings": []},
        ],
        "final_answer": None,
        "notes": "",
    })
    rep = verify_steps(nb)
    assert rep.first_broken == 3
    model = SilentFakeLLM()
    s, turn = start(nb, model)
    assert turn.status == "tutoring" and turn.highlight_index == 3
    fixed = reply(s, "corrected_line", "144/169 + cos^2 θ = 1", model)
    assert fixed.status == "repaired"


def test_w1b_heights_and_distances_word_problem():
    # trig4 pattern: prose lines before tan(60∘) = h/15 -> √3 = h/15 -> h = 15√3.
    nb = Transcription.model_validate({
        "problem": {"raw": "Find the height of the tower.", "normalized": "",
                    "topic": "single_variable_equation", "legibility": "clear"},
        "steps": [
            {"index": 1, "raw": "let h = height of tower", "normalized": "h=height of tower", "legibility": "clear", "alt_readings": []},
            {"index": 2, "raw": "15m be the distance", "normalized": "15m be the distance", "legibility": "clear", "alt_readings": []},
            {"index": 3, "raw": "tan 60° = h/15", "normalized": "tan(60∘)=h/15", "legibility": "clear", "alt_readings": []},
            {"index": 4, "raw": "√3 = h/15", "normalized": "√3=h/15", "legibility": "clear", "alt_readings": []},
            {"index": 5, "raw": "h = 15√3", "normalized": "h=15√3 //", "legibility": "clear", "alt_readings": []},
        ],
        "final_answer": None,
        "notes": "",
    })
    rep = verify_steps(nb)
    assert rep.first_broken is None and not rep.uncertain_steps and rep.final_check.status == "ok"


def test_w1b_constant_stacked_trig_fraction_is_arithmetic_slip():
    # Pure numeric trig fraction evaluation error must classify as arithmetic_slip, never bad_factorisation.
    nb = Transcription.model_validate({
        "problem": {"raw": "Evaluate (sin 30° + tan 45°) / cos 60°",
                    "normalized": r"\frac{\sin 30^\circ + \tan 45^\circ}{\cos 60^\circ}",
                    "topic": "single_variable_expression", "legibility": "clear"},
        "steps": [
            {"index": 1, "raw": "(1/2 + 1) // (sqrt(3)/2)", "normalized": "(1/2 + 1) // (sqrt(3)/2)",
             "legibility": "clear", "alt_readings": []},
            {"index": 2, "raw": "(3/2) // (sqrt(3)/2)", "normalized": "(3/2) // (sqrt(3)/2)",
             "legibility": "clear", "alt_readings": []},
        ],
        "final_answer": None,
        "notes": "",
    })
    rep = verify_steps(nb)
    assert rep.first_broken == 1
    assert rep.steps[0].reason_code == "arithmetic_slip"
    assert rep.steps[1].status == "ok"


