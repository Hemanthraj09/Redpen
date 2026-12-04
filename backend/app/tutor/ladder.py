"""Manage one student's repair, hint transitions and continuation."""

from dataclasses import dataclass, field
from threading import Lock
from uuid import uuid4

from pydantic import BaseModel

from app.llm import LocalModel
from app.models import SUPPORTED_TOPICS, StudentStep, Transcription, VerificationReport
from app.verifier.bounded import bounded
from app.verifier.parse import pi_override
from app.verifier.probability import verify_probability
from app.verifier.stats import verify_stats
from app.verifier.steps import _parse_kind, check_final, check_transition, verify_steps
from app.verifier.triangle import verify_triangle

from .maths import Guidance, easier_probe, line_kind, prepare
from .messages import hint
from .replies import classify, expected_cause, probe_match


class TutorTurn(BaseModel):
    message: str
    rung: str
    highlight_index: int | None
    expects: str
    probe: dict | None
    status: str
    # SymPy's verdict on the line the student just typed, so the UI can tick or circle it.
    line_status: str | None = None


@dataclass
class Session:
    notebook: Transcription
    report: VerificationReport
    id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "continuing"
    rung: int = 1
    stalls: int = 0
    micro: int = 0
    arithmetic_errors: int = 0
    index: int | None = None
    anchor: str = ""
    anchor_index: int = 0
    origin: str = ""
    pi_approx: str | None = None
    guide: Guidance | None = None
    last: TutorTurn | None = None
    history: list[dict] = field(default_factory=list)
    lock: Lock = field(default_factory=Lock)
    verdict: str | None = None

    def turn(self, message: str, expects: str, probe: dict | None = None) -> TutorTurn:
        self.last = TutorTurn(message=message, rung=f"R{self.rung}", highlight_index=self.index,
                              expects=expects, probe=probe, status=self.status, line_status=self.verdict)
        self.verdict = None  # A verdict belongs to exactly one reply.
        self.history.append({"role": "tutor", "text": message, "meta": {"rung": self.rung}})
        return self.last


def show_hint(s: Session, model: LocalModel) -> TutorTurn:
    g = s.guide
    # Never reveal R5 unless SymPy verified a concrete repair line.
    if g is None or (s.rung == 5 and not g.corrected):
        return ask_uncertain(s)
    message = hint(model, g, s.rung, s.micro)
    public_probe = None
    expects = {1: "corrected_line", 2: "text", 3: "text", 4: "text", 5: "corrected_line"}[s.rung]
    if s.rung == 3 and g.probe:
        pair = "prev_expr_value" in g.probe
        prompts = [g.pair["prev_expr"], g.pair["next_expr"]] if pair else [g.previous, g.current]
        public_probe = {"value": g.probe["value"], "variable": g.probe.get("variable", g.variable), "prompts": prompts}
        expects = "probe_values" if pair else "probe_yesno"
    return s.turn(message, expects, public_probe)


def ask_uncertain(s: Session) -> TutorTurn:
    s.status = "blocked_uncertain"
    if s.index == 0:
        return s.turn("I couldn't read the question clearly. Could you type the equation?", "corrected_line")
    prev = f"line {s.anchor_index}" if s.anchor_index else "the question"
    return s.turn(f"I can't tell how you got from {prev} to line {s.index}. What did you do there?", "text")


def _domain_verifier(report: VerificationReport):
    """Return the specialized SymPy verifier if this report came from a domain module."""
    if any(r.facts.get("triangle") for r in report.steps):
        return "triangle", verify_triangle
    for name, fn in (("statistics", verify_stats), ("probability", verify_probability)):
        if any(r.facts.get("domain") == name for r in report.steps):
            return name, fn
    return None, None


def start(notebook: Transcription, model: LocalModel) -> tuple[Session, TutorTurn]:
    # Confirmation is explicit in the route; all subsequent work uses the student's edited text.
    report = verify_steps(notebook, confirmed=False) if notebook.problem.topic in SUPPORTED_TOPICS else VerificationReport(
        steps=[], first_broken=None, uncertain_steps=[], final_check={"status": "uncertain"})
    pi_approx = pi_override(notebook.problem.raw) or pi_override(notebook.notes)
    problem_kind = bounded(_parse_kind, notebook.problem.normalized) if notebook.problem.legibility == "clear" else None
    initial_anchor = notebook.problem.normalized if problem_kind in {"equation", "expression"} else ""
    s = Session(notebook, report, anchor=initial_anchor, origin=initial_anchor, pi_approx=pi_approx)
    if notebook.problem.topic not in SUPPORTED_TOPICS:
        s.status = "out_of_scope"
        return s, s.turn("I can check Class 10 maths questions right now. Could you upload a photo of a maths problem?", "none")
    if notebook.problem.legibility == "unclear":
        s.index = 0
        return s, ask_uncertain(s)
    target = report.first_broken or next(iter(report.uncertain_steps), None)
    prefer_raw = notebook.problem.topic in {"probability", "statistics"}
    for step, result in zip(notebook.steps, report.steps):
        step_text = (step.raw.strip() or step.normalized.strip()) if prefer_raw else (step.normalized.strip() or step.raw.strip())
        if step.index == target:
            s.index = target
            if target == report.first_broken:
                s.guide = bounded(prepare, s.anchor, step_text, s.origin or s.anchor,
                                  s.anchor_index, target, result.reason_code, result.facts, s.pi_approx)
                if s.guide:
                    s.status = "tutoring"
                    return s, show_hint(s, model)
            return s, ask_uncertain(s)
        if result.facts.get("identity_note") or result.facts.get("prose_setup"):
            continue
        if (result.facts.get("triangle") or result.facts.get("domain") in {"statistics", "probability"}) and step.legibility == "clear":
            s.anchor, s.anchor_index = step_text, step.index
            continue
        if step.legibility == "clear":
            step_kind = bounded(_parse_kind, step_text)
            if step_kind:
                next_anchor = str(result.facts["next_anchor"]) if "next_anchor" in result.facts else step_text
                s.anchor, s.anchor_index = next_anchor, step.index
                if not s.origin and step_kind in {"equation", "expression"}:
                    s.origin = next_anchor
    if report.final_check.status == "ok":
        s.status = "solved"
        domain, _ = _domain_verifier(report)
        if domain == "triangle":
            msg = "Your right-triangle ratios and final value check out."
        elif domain == "statistics":
            msg = "Your statistics steps and final value check out."
        elif domain == "probability":
            msg = "Your outcome counts and final probability check out."
        elif bounded(_parse_kind, s.origin) == "expression":
            msg = "Your final expression matches the original."
        else:
            msg = "Your roots check out in the original equation."
        return s, s.turn(msg, "none")
    if report.final_check.status == "broken":
        return s, s.turn("Re-check your last line against the original equation.", "next_line")
    return s, s.turn("What is your next line?", "next_line")


def advance(s: Session, model: LocalModel) -> TutorTurn:
    s.rung = min(5, s.rung + 1)
    s.stalls = 0
    return show_hint(s, model)


def stall(s: Session, model: LocalModel) -> TutorTurn:
    s.stalls += 1
    if s.stalls >= 2:
        return advance(s, model)
    return s.turn("Take another look at that step. What would you try?", s.last.expects, s.last.probe)


def repair(s: Session, text: str, model: LocalModel) -> TutorTurn:
    if s.index == 0:
        # An unclear question needs a corrected question before its working can be checked.
        updated = s.notebook.model_copy(deep=True)
        updated.problem.raw = updated.problem.normalized = text
        updated.problem.legibility = "clear"
        return recheck(s, updated, model)
    if s.status == "blocked_uncertain":
        updated = s.notebook.model_copy(deep=True)
        step = next((line for line in updated.steps if line.index == s.index), None)
        if step:
            step.raw = step.normalized = text
            step.legibility = "clear"
            return recheck(s, updated, model)
    domain, domain_fn = _domain_verifier(s.report)
    if domain_fn is not None and s.index is not None:
        return _repair_domain(s, text, model, domain_fn)
    result = check_transition(s.anchor, text, pi_approx=s.pi_approx)
    s.verdict = result.status
    if result.status == "uncertain":
        return s.turn("I couldn't verify that reading. Could you retype your line?", "corrected_line")
    if result.status == "broken":
        return stall(s, model)
    # An unrelated true arithmetic chain cannot repair an equation or bare expression.
    origin = s.origin or s.anchor
    submitted_kind = bounded(line_kind, text, origin)
    if s.guide and ((submitted_kind == "chain") != (s.guide.reason == "arithmetic_slip" and not s.guide.is_equation and bounded(_parse_kind, s.guide.current) == "chain")):
        return stall(s, model)
    if s.guide and s.guide.reason == "arithmetic_slip" and bounded(_parse_kind, s.guide.current) == "chain":
        if not arithmetic_repair(s.guide, text):
            return stall(s, model)
    elif text.replace(" ", "") == s.anchor.replace(" ", ""):
        return s.turn("That repeats the earlier line. Can you try the rewrite?", "corrected_line")
    s.anchor, s.anchor_index = text, s.index
    if bounded(line_kind, text, origin) == "roots" and check_final(origin, text, pi_approx=s.pi_approx).status == "ok":
        s.status = "solved"
        return s.turn("That step checks out, and your roots verify in the original equation.", "none")
    s.status = "repaired"
    return s.turn("That step checks out. What is your next line?", "next_line")


def _repair_domain(s: Session, text: str, model: LocalModel, verifier_fn) -> TutorTurn:
    """Re-verify a student's repaired step inside a domain SymPy verifier (triangle/statistics/probability)."""
    updated = s.notebook.model_copy(deep=True)
    updated.steps = [step for step in updated.steps if step.index <= s.index]
    target = next((step for step in updated.steps if step.index == s.index), None)
    if target is None:
        return stall(s, model)
    target.raw = target.normalized = text
    target.legibility = "clear"
    updated.final_answer = None
    rep = verifier_fn(updated, confirmed=True)
    step_res = next((r for r in rep.steps if r.index == s.index), None) if rep else None
    if step_res is None or step_res.status == "uncertain":
        s.verdict = "uncertain"
        return s.turn("I couldn't verify that reading. Could you retype your line?", "corrected_line")
    s.verdict = step_res.status
    if step_res.status == "broken":
        return stall(s, model)
    s.notebook, s.report = updated, rep
    s.anchor, s.anchor_index = text, s.index
    if rep.final_check.status == "ok":
        s.status = "solved"
        return s.turn("That step checks out, and your final value verifies.", "none")
    s.status = "repaired"
    return s.turn("That step checks out. What is your next line?", "next_line")


def arithmetic_repair(g: Guidance, text: str) -> bool:
    from .maths import same_arithmetic
    return bounded(same_arithmetic, g.current, text, g.variable) is True


def recheck(s: Session, updated: Transcription, model: LocalModel) -> TutorTurn:
    revised, turn = start(updated, model)
    for key in ("notebook", "report", "status", "rung", "index", "guide", "anchor", "anchor_index", "origin", "pi_approx", "last"):
        setattr(s, key, getattr(revised, key))
    s.history.extend(revised.history)
    return turn


def continue_line(s: Session, text: str, model: LocalModel) -> TutorTurn:
    s.status = "continuing"
    domain, domain_fn = _domain_verifier(s.report)
    if domain_fn is not None:
        updated = s.notebook.model_copy(deep=True)
        next_idx = len(updated.steps) + 1
        updated.steps.append(StudentStep(index=next_idx, raw=text, normalized=text, legibility="clear", alt_readings=[]))
        updated.final_answer = None
        rep = domain_fn(updated, confirmed=True)
        step_res = rep.steps[-1] if rep and rep.steps else None
        s.verdict = step_res.status if step_res else "uncertain"
        if step_res and step_res.status == "ok":
            s.notebook, s.report = updated, rep
            s.anchor, s.anchor_index, s.index = text, next_idx, None
            if rep.final_check.status == "ok":
                s.status = "solved"
                done_msg = {
                    "triangle": "Your right-triangle ratios and final value check out.",
                    "statistics": "Your statistics steps and final value check out.",
                    "probability": "Your outcome counts and final probability check out.",
                }[domain]
                return s.turn(done_msg, "none")
            return s.turn("That follows. What is your next line?", "next_line")
        if step_res and step_res.status == "broken":
            s.notebook, s.report = updated, rep
            s.index, s.rung = next_idx, 1
            s.stalls = s.micro = s.arithmetic_errors = 0
            s.guide = bounded(prepare, s.anchor, text, s.origin or s.anchor, s.anchor_index,
                              next_idx, step_res.reason_code, step_res.facts, s.pi_approx)
            if s.guide:
                s.status = "tutoring"
                return show_hint(s, model)
        return s.turn("I can't verify that line yet. Could you retype it?", "next_line")
    original = s.origin or s.anchor
    kind = bounded(line_kind, text, original)
    if kind == "roots":
        final = check_final(original, text, pi_approx=s.pi_approx)
        s.verdict = final.status if final.status != "uncertain" else None
        if final.status == "ok":
            s.status = "solved"
            return s.turn("Your roots check out in the original equation.", "none")
        if final.status == "broken":
            return s.turn("Re-check your last line against the original equation.", "next_line")
    result = check_transition(s.anchor, text, pi_approx=s.pi_approx)
    s.verdict = result.status
    if result.status == "ok":
        s.anchor, s.anchor_index = text, s.anchor_index + 1
        s.index = None
        return s.turn("That follows. What is your next line?", "next_line")
    if result.status == "broken":
        s.index, s.rung = s.anchor_index + 1, 1
        s.stalls = s.micro = s.arithmetic_errors = 0
        s.guide = bounded(prepare, s.anchor, text, original, s.anchor_index, s.index,
                          result.reason_code, result.facts, s.pi_approx)
        if s.guide:
            s.status = "tutoring"
            return show_hint(s, model)
    return s.turn("I can't verify that line yet. Could you retype it?", "next_line")


def probe_reply(s: Session, values: list, yes_no: bool) -> TutorTurn:
    g = s.guide
    matches = probe_match(g, values, yes_no)
    if matches is None:
        return s.turn("Could you enter both probe answers again?", s.last.expects, s.last.probe)
    if matches:
        return s.turn("What explains the difference you found?", "text")
    s.arithmetic_errors += 1
    if s.arithmetic_errors < 2:
        if simpler := bounded(easier_probe, g):
            g.probe = simpler
        probe = dict(s.last.probe, value=g.probe["value"])
        return s.turn(f"Try {g.variable} = {probe['value']} and check each result again.", s.last.expects, probe)
    if yes_no:
        values_text = " and ".join("yes" if g.probe[k] else "no" for k in ("prev_holds", "next_holds"))
    else:
        values_text = f"{g.probe['prev_expr_value']} and {g.probe['next_expr_value']}"
    return s.turn(f"The checks give {values_text}. Why do they differ?", "text")


def reply(s: Session, kind: str, payload: str | list, model: LocalModel) -> TutorTurn:
    if s.status in {"solved", "out_of_scope"}:
        return s.last
    s.history.append({"role": "student", "text": str(payload), "meta": {"type": kind}})
    if s.status in {"repaired", "continuing"}:
        if kind == "next_line":
            return continue_line(s, payload, model)
        return s.turn("Please type your next line.", "next_line")
    if kind == "corrected_line":
        return repair(s, payload, model)
    if s.status == "blocked_uncertain":
        return s.turn("Could you type the line as you intended it?", "corrected_line")
    if kind == "give_up":
        s.rung = 5
        return show_hint(s, model)
    if kind in {"probe_values", "probe_yesno"}:
        if s.rung == 3 and s.last.expects == kind:
            return probe_reply(s, payload, kind == "probe_yesno")
        return s.last
    if kind != "text":
        return s.last
    state = classify(model, s.last.message, payload, expected_cause(s.guide))
    if state.state == "NO_IDEA" or (state.state == "ASKS_FOR_ANSWER" and s.rung < 4):
        return advance(s, model)
    if state.state == "ANSWERED":
        if s.rung == 3 and s.last.expects == "probe_values" and len(state.numbers) == 2:
            checked = probe_reply(s, [str(v) for v in state.numbers], False)
            if checked.expects != "text" or state.explanation == "none":
                return checked
        if s.rung == 3 and state.explanation == "unexplained":
            return advance(s, model)
        if s.rung == 4 and s.micro == 0:
            s.micro = 1
            return show_hint(s, model)
        return s.turn("Can you write the corrected line in your own working?", "corrected_line")
    return stall(s, model)
