import { useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  CornerDownLeft,
  HelpCircle,
  Loader2,
  PenLine,
  Send,
} from "lucide-react";
import type { ExchangeItem, ReplyKind, TutorTurn, WorkspaceStep } from "../types";
import { hasProseWords } from "../lib/math";
import { MathText } from "./MathText";
import { RedPenCircle } from "./RedPenCircle";

interface TutorWorkspaceProps {
  problem: string;
  steps: WorkspaceStep[];
  turn: TutorTurn;
  history: ExchangeItem[];
  busy: boolean;
  error: string | null;
  onReply: (kind: ReplyKind, payload: string | [string, string] | [boolean, boolean] | null) => void;
}

const RUNG_LABELS = [
  { id: "R1", short: "Locate" },
  { id: "R2", short: "Concept" },
  { id: "R3", short: "Test" },
  { id: "R4", short: "Reframe" },
  { id: "R5", short: "Step shown" },
] as const;

function rungNumber(rung: string): number {
  const parsed = Number.parseInt(rung.replace(/^R/i, ""), 10);
  return Number.isFinite(parsed) ? Math.min(5, Math.max(1, parsed)) : 1;
}

export function TutorWorkspace({
  problem,
  steps,
  turn,
  history,
  busy,
  error,
  onReply,
}: TutorWorkspaceProps) {
  const [mathInput, setMathInput] = useState("");
  const [textInput, setTextInput] = useState("");
  const [probeA, setProbeA] = useState("");
  const [probeB, setProbeB] = useState("");
  const [yesNoA, setYesNoA] = useState<boolean | null>(null);
  const [yesNoB, setYesNoB] = useState<boolean | null>(null);
  // Lets a student switch between answering a question and submitting a fixed line directly.
  const [overrideMode, setOverrideMode] = useState<"default" | "corrected_line" | "text">("default");

  // Reset per-turn draft controls cleanly when the tutor advances.
  useEffect(() => {
    setOverrideMode("default");
    setTextInput("");
    setProbeA("");
    setProbeB("");
    setYesNoA(null);
    setYesNoB(null);
    if (turn.line_status === "ok" || turn.status === "repaired") {
      setMathInput("");
    }
  }, [turn]);

  const currentRung = rungNumber(turn.rung);
  const effectiveMode = overrideMode === "default" ? turn.expects : overrideMode;
  const recentHistory = history.slice(0, -1).slice(-6);

  function submitMath(e: React.FormEvent, kind: "corrected_line" | "next_line") {
    e.preventDefault();
    const trimmed = mathInput.trim();
    if (!trimmed || busy) return;
    onReply(kind, trimmed);
  }

  function submitText(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = textInput.trim();
    if (!trimmed || busy) return;
    onReply("text", trimmed);
  }

  function submitProbeValues(e: React.FormEvent) {
    e.preventDefault();
    if (!probeA.trim() || !probeB.trim() || busy) return;
    onReply("probe_values", [probeA.trim(), probeB.trim()]);
  }

  function submitProbeYesNo(e: React.FormEvent) {
    e.preventDefault();
    if (yesNoA === null || yesNoB === null || busy) return;
    onReply("probe_yesno", [yesNoA, yesNoB]);
  }

  return (
    <section aria-label="Tutor workspace" className="grid gap-6 lg:grid-cols-12">
      {/* Left column: student's numbered notebook steps */}
      <div className="lg:col-span-6">
        <div className="notebook-sheet relative rounded-xl border border-rule p-5 pl-6 sm:p-6 sm:pl-9">
          {/* Subtle vertical notebook margin rule */}
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-y-0 left-3.5 w-px bg-redpen/20 sm:left-5"
          />

          <div className="border-b border-rule pb-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-hand text-lg text-graphite">question</span>
              {turn.status === "blocked_uncertain" && turn.highlight_index === 0 && (
                <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-medium text-amber-900">
                  <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
                  Needs clarification
                </span>
              )}
            </div>
            <div className="mt-1 text-lg font-medium text-ink">
              {!hasProseWords(problem) ? (
                <MathText value={problem} />
              ) : (
                <p className="font-serif text-base font-normal text-ink">{problem}</p>
              )}
            </div>
          </div>

          <ol className="mt-4 space-y-3" aria-label="Your working steps">
            {steps.map((step) => {
              const isFlagged = step.state === "flagged" && turn.highlight_index === step.index;
              const isUncertain = step.state === "uncertain" && turn.highlight_index === step.index;
              const isRepaired = step.state === "repaired";
              const isOk = step.state === "ok";
              const isIgnored = step.state === "ignored";

              return (
                <li
                  key={`${step.index}-${step.state}`}
                  className={`relative rounded-lg px-3 py-2.5 transition-colors ${
                    isFlagged
                      ? "bg-[#FDF2F3]/60"
                      : isUncertain
                      ? "border border-dashed border-amber-700/60 bg-amber-50/70"
                      : isRepaired
                      ? "border border-tick/30 bg-[#EEF6F1]/70"
                      : isIgnored
                      ? "opacity-45"
                      : ""
                  }`}
                >
                  {isFlagged && (
                    <RedPenCircle strokeKey={`break-${step.index}-${step.text}`} />
                  )}

                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span
                      className={`font-hand text-lg leading-none ${
                        isFlagged ? "font-semibold text-redpen" : "text-graphite"
                      }`}
                    >
                      line {step.index}
                    </span>

                    {isFlagged && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-redpen/10 px-2 py-0.5 text-xs font-medium text-redpen">
                        <PenLine className="h-3 w-3" aria-hidden="true" />
                        Check this line
                      </span>
                    )}
                    {isUncertain && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">
                        <HelpCircle className="h-3 w-3" aria-hidden="true" />
                        Unclear step
                      </span>
                    )}
                    {isRepaired && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-[#EEF6F1] px-2 py-0.5 text-xs font-medium text-tick">
                        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                        Fixed
                      </span>
                    )}
                    {isOk && (
                      <span className="inline-flex items-center gap-1 text-xs font-medium text-tick">
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                        Verified
                      </span>
                    )}
                    {isIgnored && (
                      <span className="text-xs text-graphite">Paused until earlier line is fixed</span>
                    )}
                  </div>

                  <div className="mt-1.5 text-base text-ink sm:text-lg">
                    <MathText value={step.text} />
                  </div>

                  {isRepaired && step.originalText && (
                    <p className="mt-1 text-xs text-graphite">
                      Previously:{" "}
                      <span className="font-mono line-through decoration-redpen/60">{step.originalText}</span>
                    </p>
                  )}
                </li>
              );
            })}
          </ol>
        </div>
      </div>

      {/* Right column: tutor desk */}
      <div className="lg:col-span-6">
        <div className="rounded-xl border border-rule bg-[#FFFDF8] p-5 sm:p-6">
          {/* Header with rung progress dots */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-rule pb-4">
            <div className="flex items-center gap-2">
              <PenLine
                className={`h-4 w-4 ${
                  turn.status === "tutoring"
                    ? "text-redpen"
                    : turn.status === "blocked_uncertain"
                    ? "text-amber-700"
                    : "text-tick"
                }`}
                aria-hidden="true"
              />
              <span className="text-xs font-semibold uppercase tracking-wider text-ink">
                {turn.status === "tutoring"
                  ? "Redpen tutor"
                  : turn.status === "blocked_uncertain"
                  ? "Clarifying your step"
                  : "Keep going"}
              </span>
            </div>

            {turn.status === "tutoring" && (
              <div
                className="flex items-center gap-2"
                aria-label={`Hint step ${currentRung} of 5: ${RUNG_LABELS[currentRung - 1].short}`}
              >
                <span className="text-xs text-graphite">
                  {RUNG_LABELS[currentRung - 1].short} ({currentRung}/5)
                </span>
                <ol className="flex items-center gap-1.5" aria-hidden="true">
                  {RUNG_LABELS.map((item, idx) => {
                    const stepNum = idx + 1;
                    const active = stepNum === currentRung;
                    const passed = stepNum < currentRung;
                    return (
                      <li
                        key={item.id}
                        className={`h-2 w-2 rounded-full transition-colors ${
                          active ? "bg-redpen ring-2 ring-redpen/25" : passed ? "bg-ink" : "bg-rule"
                        }`}
                      />
                    );
                  })}
                </ol>
              </div>
            )}
          </div>

          {/* Quiet previous-exchange log so the student can see their trail */}
          {recentHistory.length > 0 && (
            <div className="mt-4 max-h-40 space-y-2 overflow-y-auto border-b border-rule pb-4 pr-1 text-sm">
              {recentHistory.map((item, idx) => (
                <div
                  key={idx}
                  className={item.role === "student" ? "pl-3 border-l-2 border-rule text-graphite" : "text-ink/75"}
                >
                  <span className="mr-1.5 text-xs font-semibold uppercase tracking-wider text-graphite">
                    {item.role === "student" ? "You:" : `Tutor${item.rung ? ` (${item.rung})` : ""}:`}
                  </span>
                  <span className={item.role === "tutor" ? "font-serif" : "font-mono text-xs sm:text-sm"}>
                    {item.text}
                  </span>
                </div>
              ))}
            </div>
          )}

          {/* Current tutor note in Newsreader serif */}
          <div className="mt-5" role="status" aria-live="polite">
            <p className="font-serif text-xl leading-relaxed text-ink sm:text-[1.35rem]">
              {turn.message}
            </p>
          </div>

          {error && (
            <div
              role="alert"
              className="mt-4 flex items-start gap-2.5 rounded-lg border border-redpen/35 bg-[#FDF2F3] px-3.5 py-2.5 text-sm text-ink"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-redpen" aria-hidden="true" />
              <span>{error}</span>
            </div>
          )}

          {/* Input area matching `expects` */}
          <div className="mt-6">
            {effectiveMode === "corrected_line" && (
              <div className="space-y-4">
                <form onSubmit={(e) => submitMath(e, "corrected_line")} className="space-y-3">
                  <label htmlFor="corrected-line-input" className="block text-xs font-semibold uppercase tracking-wider text-graphite">
                    {turn.highlight_index === 0
                      ? "Corrected question equation"
                      : `Corrected line ${turn.highlight_index ?? ""}`}
                  </label>
                  <input
                    id="corrected-line-input"
                    type="text"
                    value={mathInput}
                    onChange={(e) => setMathInput(e.target.value)}
                    disabled={busy}
                    autoComplete="off"
                    className="w-full rounded-lg border border-ink/30 bg-white px-3.5 py-2.5 font-mono text-base text-ink focus:border-ink focus:outline-none focus:ring-2 focus:ring-ink/20"
                    placeholder="Type your fixed line, e.g. x^2 + ..."
                  />
                  {mathInput.trim() && (
                    <div className="rounded-lg border border-rule bg-paper px-3.5 py-2">
                      <p className="text-[11px] font-medium uppercase tracking-wider text-graphite">Preview</p>
                      <div className="mt-1 text-base text-ink">
                        <MathText value={mathInput} />
                      </div>
                    </div>
                  )}
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs text-graphite">
                      Use <code className="font-mono">^</code> for powers, <code className="font-mono">sqrt()</code>,{" "}
                      <code className="font-mono">or</code> for roots.
                    </span>
                    <button
                      type="submit"
                      disabled={busy || !mathInput.trim()}
                      className="inline-flex items-center gap-2 rounded-lg bg-ink px-4 py-2 text-sm font-medium text-paper transition-opacity hover:opacity-90 disabled:opacity-45 focus:outline-none focus:ring-2 focus:ring-ink"
                    >
                      {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <CornerDownLeft className="h-4 w-4" aria-hidden="true" />}
                      {busy ? "Checking…" : "Check fixed line"}
                    </button>
                  </div>
                </form>

                {/* Allow replying in words at R1 (e.g. "I don't know") so confused students climb the ladder */}
                {turn.status === "tutoring" && overrideMode === "default" && (
                  <form onSubmit={submitText} className="border-t border-rule pt-4">
                    <label htmlFor="r1-text-reply" className="block text-xs font-medium text-graphite">
                      Not sure what slipped? Reply to the tutor instead:
                    </label>
                    <div className="mt-2 flex gap-2">
                      <input
                        id="r1-text-reply"
                        type="text"
                        value={textInput}
                        onChange={(e) => setTextInput(e.target.value)}
                        disabled={busy}
                        className="min-w-0 flex-1 rounded-lg border border-rule bg-white px-3 py-2 text-sm text-ink focus:border-ink focus:outline-none focus:ring-1 focus:ring-ink"
                        placeholder="e.g. I'm not sure what is wrong here"
                      />
                      <button
                        type="submit"
                        disabled={busy || !textInput.trim()}
                        className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-ink/25 bg-paper px-3.5 py-2 text-sm font-medium text-ink hover:bg-rule/50 disabled:opacity-45"
                      >
                        <Send className="h-3.5 w-3.5" aria-hidden="true" />
                        Reply
                      </button>
                    </div>
                  </form>
                )}

                {overrideMode === "corrected_line" && (
                  <button
                    type="button"
                    onClick={() => setOverrideMode("default")}
                    className="text-xs font-medium text-graphite underline underline-offset-4 hover:text-ink"
                  >
                    Back to tutor question
                  </button>
                )}
              </div>
            )}

            {effectiveMode === "probe_values" && turn.probe && (
              <form onSubmit={submitProbeValues} className="space-y-4">
                <div className="rounded-lg border border-rule bg-paper p-4">
                  <p className="text-xs font-semibold uppercase tracking-wider text-graphite">
                    Test with{" "}
                    <span className="font-mono text-sm text-ink">
                      {turn.probe.variable} = {turn.probe.value}
                    </span>
                  </p>
                  <div className="mt-3 grid gap-3 sm:grid-cols-2">
                    <div>
                      <label htmlFor="probe-a" className="block text-sm text-ink">
                        Value of <MathText value={turn.probe.prompts[0]} />
                      </label>
                      <input
                        id="probe-a"
                        type="text"
                        inputMode="decimal"
                        value={probeA}
                        onChange={(e) => setProbeA(e.target.value)}
                        disabled={busy}
                        className="mt-1.5 w-full rounded-md border border-ink/30 bg-white px-3 py-2 font-mono text-base text-ink focus:border-ink focus:outline-none focus:ring-2 focus:ring-ink/20"
                        placeholder="Number"
                      />
                    </div>
                    <div>
                      <label htmlFor="probe-b" className="block text-sm text-ink">
                        Value of <MathText value={turn.probe.prompts[1]} />
                      </label>
                      <input
                        id="probe-b"
                        type="text"
                        inputMode="decimal"
                        value={probeB}
                        onChange={(e) => setProbeB(e.target.value)}
                        disabled={busy}
                        className="mt-1.5 w-full rounded-md border border-ink/30 bg-white px-3 py-2 font-mono text-base text-ink focus:border-ink focus:outline-none focus:ring-2 focus:ring-ink/20"
                        placeholder="Number"
                      />
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => setOverrideMode("text")}
                    className="text-xs font-medium text-graphite underline underline-offset-4 hover:text-ink"
                  >
                    Reply in words instead
                  </button>
                  <button
                    type="submit"
                    disabled={busy || !probeA.trim() || !probeB.trim()}
                    className="inline-flex items-center gap-2 rounded-lg bg-ink px-4 py-2 text-sm font-medium text-paper transition-opacity hover:opacity-90 disabled:opacity-45"
                  >
                    {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
                    {busy ? "Checking…" : "Check values"}
                  </button>
                </div>
              </form>
            )}

            {effectiveMode === "probe_yesno" && turn.probe && (
              <form onSubmit={submitProbeYesNo} className="space-y-4">
                <div className="space-y-3 rounded-lg border border-rule bg-paper p-4">
                  <p className="text-xs font-semibold uppercase tracking-wider text-graphite">
                    Check{" "}
                    <span className="font-mono text-sm text-ink">
                      {turn.probe.variable} = {turn.probe.value}
                    </span>{" "}
                    in both lines
                  </p>

                  {[
                    { label: "Earlier line", expr: turn.probe.prompts[0], val: yesNoA, set: setYesNoA },
                    { label: `Line ${turn.highlight_index ?? ""}`, expr: turn.probe.prompts[1], val: yesNoB, set: setYesNoB },
                  ].map((row) => (
                    <div
                      key={row.label}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rule bg-white px-3.5 py-2.5"
                    >
                      <div>
                        <p className="text-xs text-graphite">Does it hold for {row.label}?</p>
                        <div className="mt-0.5 text-base text-ink">
                          <MathText value={row.expr} />
                        </div>
                      </div>
                      <div className="flex gap-2" role="group" aria-label={`Does it hold for ${row.label}?`}>
                        {[
                          { text: "Yes", flag: true },
                          { text: "No", flag: false },
                        ].map((opt) => (
                          <button
                            key={opt.text}
                            type="button"
                            aria-pressed={row.val === opt.flag}
                            onClick={() => row.set(opt.flag)}
                            disabled={busy}
                            className={`rounded-md border px-3.5 py-1.5 text-sm font-medium transition-colors focus:outline-none focus:ring-2 focus:ring-ink ${
                              row.val === opt.flag
                                ? "border-ink bg-ink text-paper"
                                : "border-rule bg-paper text-ink hover:bg-rule/50"
                            }`}
                          >
                            {opt.text}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() => setOverrideMode("text")}
                    className="text-xs font-medium text-graphite underline underline-offset-4 hover:text-ink"
                  >
                    Reply in words instead
                  </button>
                  <button
                    type="submit"
                    disabled={busy || yesNoA === null || yesNoB === null}
                    className="inline-flex items-center gap-2 rounded-lg bg-ink px-4 py-2 text-sm font-medium text-paper transition-opacity hover:opacity-90 disabled:opacity-45"
                  >
                    {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
                    {busy ? "Checking…" : "Check answers"}
                  </button>
                </div>
              </form>
            )}

            {effectiveMode === "text" && (
              <form onSubmit={submitText} className="space-y-3">
                <label htmlFor="student-text-input" className="block text-xs font-semibold uppercase tracking-wider text-graphite">
                  Your reply
                </label>
                <textarea
                  id="student-text-input"
                  rows={2}
                  value={textInput}
                  onChange={(e) => setTextInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      if (textInput.trim() && !busy) onReply("text", textInput.trim());
                    }
                  }}
                  disabled={busy}
                  className="w-full rounded-lg border border-ink/30 bg-white px-3.5 py-2.5 text-sm text-ink focus:border-ink focus:outline-none focus:ring-2 focus:ring-ink/20"
                  placeholder="Type your thought or answer…"
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-3">
                    {turn.status === "tutoring" && (
                      <button
                        type="button"
                        onClick={() => setOverrideMode("corrected_line")}
                        className="text-xs font-medium text-ink underline decoration-rule underline-offset-4 hover:decoration-ink"
                      >
                        I spotted it — type fixed line
                      </button>
                    )}
                    {overrideMode === "text" && (
                      <button
                        type="button"
                        onClick={() => setOverrideMode("default")}
                        className="text-xs font-medium text-graphite underline underline-offset-4 hover:text-ink"
                      >
                        Back to number test
                      </button>
                    )}
                  </div>
                  <button
                    type="submit"
                    disabled={busy || !textInput.trim()}
                    className="inline-flex items-center gap-2 rounded-lg bg-ink px-4 py-2 text-sm font-medium text-paper transition-opacity hover:opacity-90 disabled:opacity-45"
                  >
                    {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Send className="h-4 w-4" aria-hidden="true" />}
                    {busy ? "Thinking…" : "Send reply"}
                  </button>
                </div>
              </form>
            )}

            {effectiveMode === "next_line" && (
              <form onSubmit={(e) => submitMath(e, "next_line")} className="space-y-3">
                <label htmlFor="next-line-input" className="block text-xs font-semibold uppercase tracking-wider text-graphite">
                  Your next line
                </label>
                <input
                  id="next-line-input"
                  type="text"
                  value={mathInput}
                  onChange={(e) => setMathInput(e.target.value)}
                  disabled={busy}
                  autoComplete="off"
                  className="w-full rounded-lg border border-ink/30 bg-white px-3.5 py-2.5 font-mono text-base text-ink focus:border-ink focus:outline-none focus:ring-2 focus:ring-ink/20"
                  placeholder="Next equation, or final roots like x = a or x = b"
                />
                {mathInput.trim() && (
                  <div className="rounded-lg border border-rule bg-paper px-3.5 py-2">
                    <p className="text-[11px] font-medium uppercase tracking-wider text-graphite">Preview</p>
                    <div className="mt-1 text-base text-ink">
                      <MathText value={mathInput} />
                    </div>
                  </div>
                )}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs text-graphite">
                    Type your next algebra step or final roots.
                  </span>
                  <button
                    type="submit"
                    disabled={busy || !mathInput.trim()}
                    className="inline-flex items-center gap-2 rounded-lg bg-ink px-4 py-2 text-sm font-medium text-paper transition-opacity hover:opacity-90 disabled:opacity-45"
                  >
                    {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <CornerDownLeft className="h-4 w-4" aria-hidden="true" />}
                    {busy ? "Checking…" : "Check next line"}
                  </button>
                </div>
              </form>
            )}
          </div>

          {/* Quiet secondary action: give up / show this step */}
          {turn.status === "tutoring" && currentRung < 5 && (
            <div className="mt-6 flex justify-end border-t border-rule pt-4">
              <button
                type="button"
                disabled={busy}
                onClick={() => onReply("give_up", "")}
                className="text-xs text-graphite underline decoration-rule underline-offset-4 hover:text-ink hover:decoration-ink disabled:opacity-45"
              >
                I give up, show me this step
              </button>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
