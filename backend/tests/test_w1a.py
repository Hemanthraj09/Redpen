"""W1a offline fixtures: linear, cubic, surd and pi single-variable equations with '='."""

import pytest

from app.models import Transcription
from app.tutor.ladder import reply, show_hint, start
from app.tutor.leakcheck import safe_message
from app.tutor.maths import Guidance, prepare
from app.tutor.messages import hint_prompt
from app.verifier.bounded import bounded
from app.verifier.steps import check_final, check_transition, verify_steps


class SilentFakeLLM:
    def generate(self, schema, system, prompt, **kwargs):
        import json
        from app.tutor.messages import Message
        from app.tutor.replies import Classification

        data = json.loads(prompt.split("\n")[0])
        if schema is Message:
            out = Message(message=data["instruction"])
        else:
            out = Classification(state="NO_IDEA", explanation="none", numbers=[], rationale="fixture")
        return out, out.model_dump_json()


def make_notebook(problem: str, steps: list[str], *, topic: str = "single_variable_equation",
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


# --- 1. Valid & broken transitions across linear, cubic, surd, and pi equations ---

W1A_TRANSITIONS = [
    # Linear: valid and wrong step
    ("W01-linear-ok", "3x - 7 = 11", "3x = 18", "ok", None),
    ("W02-linear-roots", "3x = 18", "x = 6", "ok", None),
    ("W03-linear-wrong", "3x - 7 = 11", "3x = 4", "broken", "sign_error"),
    # Cubic: valid and wrong step
    ("W04-cubic-ok", "x^3 - x = 0", "x(x - 1)(x + 1) = 0", "ok", None),
    ("W05-cubic-roots", "x(x - 1)(x + 1) = 0", "x = -1 or x = 0 or x = 1", "ok", None),
    ("W06-cubic-wrong", "x^3 - x = 0", "x^2 - 1 = 0", "broken", "lost_root"),
    # Surd equations: valid and wrong step
    ("W07-surd-ok", "x - √2 = 3√2", "x = 4*sqrt(2)", "ok", None),
    ("W08-surd-roots", "x^2 = 8", "x = 2*sqrt(2) or x = -2*sqrt(2)", "ok", None),
    ("W09-surd-wrong", "x - sqrt(2) = 3*sqrt(2)", "x = 2*sqrt(2)", "broken", "sign_error"),
    ("W10-surd-wrong-roots", "x^2 = 8", "x = 4*sqrt(2) or x = -4*sqrt(2)", "broken", None),
    # Pi equations: valid and wrong step
    ("W11-pi-ok", "2*pi*x = 10*pi", "x = 5", "ok", None),
    ("W12-pi-unicode-ok", "2πx + π = 7π", "2πx = 6π", "ok", None),
    ("W13-pi-wrong", "2*pi*x = 10*pi", "x = 5*pi", "broken", None),
    ("W14-pi-lost-root", "pi*x^2 = 9*pi", "x = 3", "broken", "lost_root"),
    # False-flag guards: valid shortcuts / real-domain cubics / simplified surds MUST NOT be flagged
    ("W15-guard-pi-shortcut", "2*pi*r - 4*pi = 6*pi", "r = 5", "ok", None),
    ("W16-guard-cubic-real-root", "x^3 - 8 = 0", "x = 2", "ok", None),
    ("W17-guard-surd-simplify", "x^2 = 12", "x = 2√3 or x = -2√3", "ok", None),
    # Unparseable / unsupported (e.g. bare expression without '=' stays uncertain in W1a)
    ("W18-bare-stays-uncertain", "x^2 - 1", "(x - 1)(x + 1)", "uncertain", None),
]


@pytest.mark.parametrize("case_id,prev,curr,status,reason", W1A_TRANSITIONS, ids=[c[0] for c in W1A_TRANSITIONS])
def test_w1a_transitions(case_id, prev, curr, status, reason):
    verdict = check_transition(prev, curr)
    assert verdict.status == status
    if reason is not None:
        assert verdict.reason_code == reason


def test_w1a_false_flag_guard_full_notebook():
    # Complete correct pi + cubic notebooks must verify ok with zero false flags.
    pi_nb = make_notebook("2*pi*r - 4*pi = 6*pi", ["2*pi*r = 10*pi", "r = 5"], final="r = 5")
    report = verify_steps(pi_nb)
    assert report.first_broken is None and not report.uncertain_steps
    assert report.final_check.status == "ok"

    cubic_nb = make_notebook("x^3 - x = 0", ["x(x - 1)(x + 1) = 0", "x = -1 or x = 0 or x = 1"])
    report_c = verify_steps(cubic_nb)
    assert report_c.first_broken is None and report_c.final_check.status == "ok"

    assert check_final("x^2 = 8", "x = 2*sqrt(2) or x = -2*sqrt(2)").status == "ok"
    assert check_final("2*pi*x = 10*pi", "x = 5*pi").status == "broken"


# --- 2. Topic gate, verified R5 repair, R5 refusal on unverified repair, generic fallback wording ---

def test_w1a_topic_gate_and_repairs():
    model = SilentFakeLLM()
    for problem, wrong, fix in [
        ("3x - 7 = 11", "3x = 4", "3x = 18"),
        ("x^3 - x = 0", "x^2 - 1 = 0", "x*(x - 1)*(x + 1) = 0"),
        ("x - sqrt(2) = 3*sqrt(2)", "x = 2*sqrt(2)", "x = 4*sqrt(2)"),
        ("2*pi*x = 10*pi", "x = 5*pi", "x = 5"),
    ]:
        nb = make_notebook(problem, [wrong])
        s, turn = start(nb, model)
        assert turn.status == "tutoring", f"expected tutoring for {problem}, got {turn}"
        assert s.guide is not None and s.guide.corrected
        # R5 must only reveal a SymPy-verified repair.
        assert check_transition(problem, s.guide.corrected).status == "ok"
        repaired = reply(s, "corrected_line", fix, model)
        assert repaired.status in {"repaired", "solved"}


def test_w1a_r5_refused_when_no_verified_repair():
    # If Guidance has no SymPy-verified repair, reaching R5 (or give_up) refuses R5 and becomes uncertain.
    model = SilentFakeLLM()
    nb = make_notebook("3x - 7 = 11", ["3x = 4"])
    s, _ = start(nb, model)
    assert s.guide is not None
    s.guide.corrected = ""
    turn = reply(s, "give_up", "", model)
    assert turn.status == "blocked_uncertain"


def test_w1a_generic_fallback_wording():
    # For unclassified_break: R2 asks "what did you do here?"; R4 avoids "both sides" on non-equations.
    g_eq = Guidance(
        previous="2*pi*x = 10*pi", current="x = 5*pi", previous_index=0, index=1,
        reason="unclassified_break", corrected="x = 5", corrected_side="5",
        difference="", roots=["5"], variable="x", is_equation=True,
    )
    _p2, t2 = hint_prompt(g_eq, 2)
    assert "what did you do here?" in t2.lower()

    g_non_eq = Guidance(
        previous="", current="25 - 24 = 2", previous_index=0, index=1,
        reason="unclassified_break", corrected="25 - 24 = 1", corrected_side="1",
        difference="", roots=[], variable="x", is_equation=False,
    )
    _p4, t4 = hint_prompt(g_non_eq, 4)
    assert "both sides" not in t4.lower()


# --- 3. Leak-check fixtures for sqrt, pi/π, cubic ³, and bare constant answers without "=" ---

W1A_LEAKS = [
    # Surd leaks (corrected x = 4*sqrt(2))
    (
        "L11-surd-bare",
        Guidance("x - sqrt(2) = 3*sqrt(2)", "x = 2*sqrt(2)", 0, 1, "sign_error",
                 "x = 4*sqrt(2)", "4*sqrt(2)", "", ["4*sqrt(2)"], "x"),
        2, "You end up with 4*sqrt(2).", False,
    ),
    (
        "L12-surd-unicode",
        Guidance("x - sqrt(2) = 3*sqrt(2)", "x = 2*sqrt(2)", 0, 1, "sign_error",
                 "x = 4*sqrt(2)", "4*sqrt(2)", "", ["4*sqrt(2)"], "x"),
        3, "Moving the term gives 4√2.", False,
    ),
    (
        "L13-surd-equivalent-form",
        Guidance("x - sqrt(2) = 3*sqrt(2)", "x = 2*sqrt(2)", 0, 1, "sign_error",
                 "x = 4*sqrt(2)", "4*sqrt(2)", "", ["4*sqrt(2)"], "x"),
        3, "The simplified value is sqrt(32).", False,
    ),
    (
        "L14-surd-safe-r1",
        Guidance("x - sqrt(2) = 3*sqrt(2)", "x = 2*sqrt(2)", 0, 1, "sign_error",
                 "x = 4*sqrt(2)", "4*sqrt(2)", "", ["4*sqrt(2)"], "x"),
        1, "Does line 1 (x = 2*sqrt(2)) follow from x - sqrt(2) = 3*sqrt(2)?", True,
    ),
    # Pi leaks (corrected 2*pi*x = 6*pi and x = 5*pi)
    (
        "L15-pi-bare-symbol",
        Guidance("2*pi*x + pi = 7*pi", "2*pi*x = 8*pi", 0, 1, "sign_error",
                 "2*pi*x = 6*pi", "6*pi", "", ["3"], "x"),
        2, "The right side should be 6π.", False,
    ),
    (
        "L16-pi-ascii",
        Guidance("2*pi*x + pi = 7*pi", "2*pi*x = 8*pi", 0, 1, "sign_error",
                 "2*pi*x = 6*pi", "6*pi", "", ["3"], "x"),
        3, "Subtracting gives 6*pi.", False,
    ),
    (
        "L17-pi-safe-r2",
        Guidance("2*pi*x + pi = 7*pi", "2*pi*x = 8*pi", 0, 1, "sign_error",
                 "2*pi*x = 6*pi", "6*pi", "", ["3"], "x"),
        2, "Check how you moved π across the equals sign in line 1.", True,
    ),
    # Cubic unicode superscript ³ leak
    (
        "L18-cubic-unicode",
        Guidance("(x + 1)^3 = 8", "x^3 + 1 = 8", 0, 1, "unclassified_break",
                 "x^3 + 3*x^2 + 3*x + 1 = 8", "x^3 + 3*x^2 + 3*x + 1", "3*x^2 + 3*x", ["1"], "x"),
        3, "Expanding gives x³ + 3x² + 3x + 1.", False,
    ),
    # Bare constant answer without "=" (linear 3x - 7 = 11 -> 3x = 4, corrected 3x = 18)
    (
        "L19-bare-constant",
        Guidance("3x - 7 = 11", "3x = 4", 0, 1, "sign_error",
                 "3*x = 18", "18", "", ["6"], "x"),
        2, "Adding 7 to both sides gives 18.", False,
    ),
    (
        "L20-bare-constant-safe-line-ref",
        Guidance("3x - 7 = 11", "3x = 4", 0, 1, "sign_error",
                 "3*x = 18", "18", "", ["6"], "x"),
        1, "Does line 1 follow from the question? Try checking 3x - 7 = 11.", True,
    ),
    # Non-polynomial algebraic expression with pi (2*pi*x + 2*pi)
    (
        "L21-nonpoly-pi-expr",
        Guidance("2*pi*(x + 1) = 10*pi", "2*pi*x + 1 = 10*pi", 0, 1, "unclassified_break",
                 "2*pi*x + 2*pi = 10*pi", "2*pi*x + 2*pi", "2*pi - 1", ["4"], "x"),
        3, "Distributing gives 2πx + 2π.", False,
    ),
    # Surd and pi roots leaked when corrected_side is empty
    (
        "L22-surd-roots",
        Guidance("x^2 = 8", "x = 4*sqrt(2) or x = -4*sqrt(2)", 0, 1, "unclassified_break",
                 "x = -2*sqrt(2) or x = 2*sqrt(2)", "", "", ["-2*sqrt(2)", "2*sqrt(2)"], "x"),
        2, "The roots are 2√2 and -2√2.", False,
    ),
    (
        "L23-pi-root-only",
        Guidance("x - 2*pi = 3*pi", "x = pi", 0, 1, "sign_error",
                 "x = 5*pi", "", "", ["5*pi"], "x"),
        2, "The answer is 5π.", False,
    ),
]


@pytest.mark.parametrize("case_id,guide,rung,message,passes", W1A_LEAKS, ids=[c[0] for c in W1A_LEAKS])
def test_w1a_leakcheck(case_id, guide, rung, message, passes):
    assert safe_message(message, guide, rung) is passes


# --- 4. Regressions from real photos: word problems, LaTeX syntax, pi=22/7, radical squaring ---

def test_w1a_latex_syntax_and_jammed_or():
    assert check_transition(r"\frac{22}{7} r^2 \times 1 = 154", r"r^2 = 154 \times \frac{7}{22}").status == "ok"
    assert check_transition(r"\frac{22}{7} r^2 \times 1 = 154", r"r^2 = 154 \times \frac{22}{7}").status == "broken"
    assert check_transition(r"\sqrt{2x+9}+x=13", r"\sqrt{2x+9}=13-x").status == "ok"
    assert check_transition("(x - 20)(x - 8) = 0", "x=20orx=8").status == "ok"


def test_w1a_word_problem_anchors_on_first_single_var_step():
    # Word problem with no equation in problem.normalized + 2-var formula in step 1 + mistake in step 3.
    nb = Transcription.model_validate({
        "problem": {
            "raw": "Find the radius of a cylinder if its volume is 154 cm^3 and height is 1 cm",
            "normalized": "",
            "topic": "single_variable_equation",
            "legibility": "clear",
        },
        "steps": [
            {"index": 1, "raw": "pi r^2 h = 154", "normalized": r"\pi r^2 h = 154", "legibility": "clear", "alt_readings": []},
            {"index": 2, "raw": "(22/7) r^2 * 1 = 154", "normalized": r"\frac{22}{7} r^2 \times 1 = 154", "legibility": "clear", "alt_readings": []},
            {"index": 3, "raw": "r^2 = 154 * 22/7", "normalized": r"r^2 = 154 \times \frac{22}{7}", "legibility": "clear", "alt_readings": []},
            {"index": 4, "raw": "r = 22", "normalized": "r = 22", "legibility": "clear", "alt_readings": []},
        ],
        "final_answer": {"raw": "r = 22", "normalized": "r = 22"},
        "notes": "",
    })
    report = verify_steps(nb)
    assert report.first_broken == 3
    model = SilentFakeLLM()
    s, turn = start(nb, model)
    assert turn.status == "tutoring" and turn.highlight_index == 3
    fixed = reply(s, "corrected_line", "r^2 = 49", model)
    assert fixed.status == "repaired"


def test_w1a_explicit_pi_approx_no_false_flag():
    # Question explicitly states pi = 22/7; substituting pi -> 22/7 must verify ok with zero false flags.
    nb = Transcription.model_validate({
        "problem": {"raw": "(3) D = 30, π = 22/7", "normalized": r"D = 30, \pi = \frac{22}{7}", "topic": "single_variable_equation", "legibility": "clear"},
        "steps": [
            {"index": 1, "raw": "2πr = 2r + 30", "normalized": "2πr = 2r + 30", "legibility": "clear", "alt_readings": []},
            {"index": 2, "raw": "2r(π - 1) = 30", "normalized": "2r(π - 1) = 30", "legibility": "clear", "alt_readings": []},
            {"index": 3, "raw": "2r(22/7 - 1) = 30", "normalized": "2r(22/7 - 1) = 30", "legibility": "clear", "alt_readings": []},
            {"index": 4, "raw": "2r(15/7) = 30", "normalized": "2r(15/7) = 30", "legibility": "clear", "alt_readings": []},
            {"index": 5, "raw": "30r/7 = 30", "normalized": "30r/7 = 30", "legibility": "clear", "alt_readings": []},
            {"index": 6, "raw": "r = 7", "normalized": "r = 7", "legibility": "clear", "alt_readings": []},
        ],
        "final_answer": {"raw": "r = 7", "normalized": "r = 7"},
        "notes": "",
    })
    report = verify_steps(nb)
    assert report.first_broken is None and not report.uncertain_steps
    assert report.final_check.status == "ok"


def test_w1a_radical_squaring_and_extraneous_root_final_check():
    # Squaring both sides of a radical equation is allowed; extraneous root is caught at final check.
    assert check_transition("sqrt(x + 5) = x - 1", "(sqrt(x + 5))^2 = (x - 1)^2").status == "ok"
    # Wrong expansion after squaring is still caught as square_expansion.
    verdict = check_transition("(sqrt(x + 5))^2 = (x - 1)^2", "x + 5 = x^2 - 1")
    assert verdict.status == "broken" and verdict.reason_code == "square_expansion"

    # Full notebook keeping extraneous root x = 20 fails final substitution check.
    nb = make_notebook(
        "sqrt(2x + 9) + x = 13",
        [
            "sqrt(2x + 9) = 13 - x",
            "(sqrt(2x + 9))^2 = (13 - x)^2",
            "2x + 9 = 169 - 26x + x^2",
            "x^2 - 28x + 160 = 0",
            "(x - 20)(x - 8) = 0",
            "x = 20 or x = 8",
        ],
        final="x = 20 or x = 8",
    )
    report = verify_steps(nb)
    assert report.first_broken is None and not report.uncertain_steps
    assert report.final_check.status == "broken"
    assert report.final_check.details.get("invalid_root") == 20

