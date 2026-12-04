import { useState } from "react";
import { AlertTriangle, ArrowLeft, Check, Loader2, Plus, Trash2 } from "lucide-react";
import type { Transcription } from "../types";
import { MathText } from "./MathText";

interface ConfirmScreenProps {
  imageUrl: string;
  initial: Transcription;
  submitting: boolean;
  error: string | null;
  onBack: () => void;
  onConfirm: (edited: Transcription, confirmedUnclear: number[]) => void;
}

export function ConfirmScreen({
  imageUrl,
  initial,
  submitting,
  error,
  onBack,
  onConfirm,
}: ConfirmScreenProps) {
  const [draft, setDraft] = useState<Transcription>(() => {
    const copy = structuredClone(initial);
    // For probability/statistics, raw preserves labels and verbatim mistakes without over-eager normalization.
    const preferRaw = copy.problem.topic === "probability" || copy.problem.topic === "statistics";
    copy.steps = copy.steps.map((s) => {
      const cleanRaw = s.raw.replace(/\s*\n\s*/g, " ").trim();
      const chosen = preferRaw ? cleanRaw || s.normalized.trim() : s.normalized.trim() || cleanRaw;
      return { ...s, normalized: chosen };
    });
    return copy;
  });
  const [confirmedUnclear, setConfirmedUnclear] = useState<number[]>([]);

  function markConfirmed(index: number) {
    setConfirmedUnclear((prev) => (prev.includes(index) ? prev : [...prev, index]));
  }

  function updateProblem(value: string) {
    setDraft((prev) => ({
      ...prev,
      // Keep word-problem / givens text in problem.raw (e.g. "pi = 22/7") when editing the equation.
      problem: { ...prev.problem, normalized: value, raw: prev.problem.raw || value, legibility: "clear" },
    }));
    markConfirmed(0);
  }

  function updateStep(index: number, value: string, keepUnclear = false) {
    setDraft((prev) => ({
      ...prev,
      // Clear stale final_answer when steps are edited so the verifier checks the student's latest last line.
      final_answer: null,
      steps: prev.steps.map((step) =>
        step.index === index
          ? { ...step, normalized: value, raw: value, legibility: keepUnclear ? step.legibility : "clear" }
          : step
      ),
    }));
    if (!keepUnclear) markConfirmed(index);
  }

  function addStep() {
    setDraft((prev) => {
      const nextIndex = prev.steps.length + 1;
      return {
        ...prev,
        final_answer: null,
        steps: [
          ...prev.steps,
          { index: nextIndex, raw: "", normalized: "", legibility: "clear", alt_readings: [] },
        ],
      };
    });
  }

  function removeStep(index: number) {
    setDraft((prev) => {
      const kept = prev.steps
        .filter((step) => step.index !== index)
        .map((step, i) => ({ ...step, index: i + 1 }));
      return { ...prev, final_answer: null, steps: kept };
    });
    setConfirmedUnclear((prev) => prev.filter((i) => i !== index));
  }

  function mergeAsFraction(index: number) {
    setDraft((prev) => {
      const pos = prev.steps.findIndex((step) => step.index === index);
      if (pos < 0 || pos >= prev.steps.length - 1) return prev;
      const top = prev.steps[pos].normalized.trim().replace(/^=\s*/, "");
      const bottom = prev.steps[pos + 1].normalized.trim().replace(/^=\s*/, "");
      if (!top || !bottom) return prev;
      const combined = `(${top}) / (${bottom})`;
      const merged = prev.steps
        .filter((_, i) => i !== pos + 1)
        .map((step, i) =>
          i === pos
            ? { ...step, index: i + 1, raw: combined, normalized: combined, legibility: "clear" as const, alt_readings: [] }
            : { ...step, index: i + 1 }
        );
      return { ...prev, final_answer: null, steps: merged };
    });
    setConfirmedUnclear((prev) => {
      const shifted = prev
        .filter((i) => i !== index + 1)
        .map((i) => (i > index + 1 ? i - 1 : i));
      return shifted.includes(index) ? shifted : [...shifted, index];
    });
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const cleanedSteps = draft.steps
      .map((step) => ({ ...step, normalized: step.normalized.trim(), raw: step.raw.trim() || step.normalized.trim() }))
      .filter((step) => step.normalized.length > 0)
      .map((step, idx) => ({ ...step, index: idx + 1 }));

    const nextDraft: Transcription = {
      ...draft,
      problem: {
        ...draft.problem,
        normalized: draft.problem.normalized.trim(),
        raw: draft.problem.raw.trim() || draft.problem.normalized.trim(),
      },
      steps: cleanedSteps,
    };
    onConfirm(nextDraft, confirmedUnclear);
  }

  const unclearCount =
    (draft.problem.legibility === "unclear" && !confirmedUnclear.includes(0) ? 1 : 0) +
    draft.steps.filter((s) => s.legibility === "unclear" && !confirmedUnclear.includes(s.index)).length;

  return (
    <section aria-labelledby="confirm-heading">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="font-hand text-xl text-redpen">step 1 of 2</p>
          <h2 id="confirm-heading" className="font-serif text-2xl font-medium text-ink sm:text-3xl">
            Check that this matches your notebook
          </h2>
          <p className="mt-1 text-sm text-graphite">
            Fix any misread sign or number below. Nothing is graded until you confirm.
          </p>
        </div>
        <button
          type="button"
          onClick={onBack}
          disabled={submitting}
          className="inline-flex items-center gap-1.5 rounded-lg border border-rule bg-paper px-3 py-2 text-sm text-ink hover:bg-rule/40 focus:outline-none focus:ring-2 focus:ring-ink"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Different photo
        </button>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: original uploaded photo */}
        <div className="lg:col-span-5">
          <div className="overflow-hidden rounded-xl border border-rule bg-[#FFFDF8] p-3">
            <p className="mb-2 text-xs font-medium uppercase tracking-wider text-graphite">Your notebook photo</p>
            <img
              src={imageUrl}
              alt="Uploaded handwritten notebook page"
              className="max-h-[540px] w-full rounded-lg border border-rule/70 object-contain bg-paper"
            />
          </div>
        </div>

        {/* Right: editable transcription */}
        <form onSubmit={handleSubmit} className="lg:col-span-7">
          <div className="notebook-sheet rounded-xl border border-rule p-5 sm:p-6">
            {/* Problem equation */}
            <div
              className={`rounded-lg border p-4 ${
                draft.problem.legibility === "unclear" && !confirmedUnclear.includes(0)
                  ? "border-amber-600/60 bg-amber-50/70"
                  : "border-rule bg-paper/70"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label htmlFor="problem-input" className="text-xs font-semibold uppercase tracking-wider text-graphite">
                  Question equation
                </label>
                {draft.problem.legibility === "unclear" && !confirmedUnclear.includes(0) && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-medium text-amber-900">
                    <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                    Unclear — please check
                  </span>
                )}
              </div>
              <div className="mt-2 min-h-[2rem] text-lg text-ink">
                {draft.problem.normalized.trim() ? (
                  <MathText value={draft.problem.normalized} />
                ) : (
                  <p className="font-serif text-base text-ink">{draft.problem.raw || "Word problem (anchored on step 1)"}</p>
                )}
              </div>
              <input
                id="problem-input"
                type="text"
                value={draft.problem.normalized}
                onChange={(e) => updateProblem(e.target.value)}
                disabled={submitting}
                className="mt-2 w-full rounded-md border border-rule bg-white px-3 py-2 font-mono text-sm text-ink focus:border-ink focus:outline-none focus:ring-1 focus:ring-ink"
                placeholder="Equation from question (leave blank for word problems)"
              />
            </div>

            {/* Numbered steps */}
            <div className="mt-5">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-graphite">
                  Your working ({draft.steps.length} {draft.steps.length === 1 ? "line" : "lines"})
                </h3>
                <button
                  type="button"
                  onClick={addStep}
                  disabled={submitting}
                  className="inline-flex items-center gap-1 text-xs font-medium text-ink underline decoration-rule underline-offset-4 hover:decoration-ink"
                >
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  Add line
                </button>
              </div>

              <ol className="space-y-3">
                {draft.steps.map((step) => {
                  const isUnclear = step.legibility === "unclear" && !confirmedUnclear.includes(step.index);
                  return (
                    <li
                      key={step.index}
                      className={`rounded-lg border p-3.5 transition-colors ${
                        isUnclear ? "border-amber-600/60 bg-amber-50/70" : "border-rule bg-[#FFFDF8]"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <label
                          htmlFor={`step-input-${step.index}`}
                          className="font-hand text-lg leading-none text-graphite"
                        >
                          line {step.index}
                        </label>

                        <div className="flex items-center gap-2">
                          {isUnclear && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">
                              <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                              Unclear sign
                            </span>
                          )}
                          {step.index < draft.steps.length &&
                            step.normalized.trim() &&
                            draft.steps[step.index]?.normalized.trim() && (
                              <button
                                type="button"
                                onClick={() => mergeAsFraction(step.index)}
                                disabled={submitting}
                                title={`Combine line ${step.index} over line ${step.index + 1} as a fraction`}
                                className="rounded border border-rule bg-paper px-2 py-0.5 text-xs text-graphite hover:bg-rule/40 hover:text-ink disabled:opacity-50"
                              >
                                ÷ Merge below
                              </button>
                            )}
                          {draft.steps.length > 1 && (
                            <button
                              type="button"
                              onClick={() => removeStep(step.index)}
                              disabled={submitting}
                              aria-label={`Remove line ${step.index}`}
                              className="rounded p-1 text-graphite hover:bg-rule/40 hover:text-ink"
                            >
                              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                            </button>
                          )}
                        </div>
                      </div>

                      <div className="mt-1.5 min-h-[1.75rem] text-base text-ink">
                        <MathText value={step.normalized} />
                      </div>

                      <input
                        id={`step-input-${step.index}`}
                        type="text"
                        value={step.normalized}
                        onChange={(e) => updateStep(step.index, e.target.value)}
                        disabled={submitting}
                        className="mt-2 w-full rounded-md border border-rule bg-white px-3 py-1.5 font-mono text-sm text-ink focus:border-ink focus:outline-none focus:ring-1 focus:ring-ink"
                      />

                      {isUnclear && (
                        <div className="mt-2.5 flex flex-wrap items-center gap-2">
                          <span className="text-xs text-amber-900">Did you write:</span>
                          {step.alt_readings.map((alt) => (
                            <button
                              key={alt}
                              type="button"
                              onClick={() => updateStep(step.index, alt)}
                              className="rounded-full border border-amber-700/40 bg-white px-3 py-1 font-mono text-xs text-ink hover:bg-amber-100 focus:outline-none focus:ring-2 focus:ring-amber-700"
                            >
                              {alt}
                            </button>
                          ))}
                          <button
                            type="button"
                            onClick={() => {
                              markConfirmed(step.index);
                              setDraft((prev) => ({
                                ...prev,
                                steps: prev.steps.map((s) =>
                                  s.index === step.index ? { ...s, legibility: "clear" } : s
                                ),
                              }));
                            }}
                            className="inline-flex items-center gap-1 rounded-full border border-ink/25 bg-paper px-3 py-1 text-xs font-medium text-ink hover:bg-rule/50"
                          >
                            <Check className="h-3 w-3" aria-hidden="true" />
                            Keep as read
                          </button>
                        </div>
                      )}
                    </li>
                  );
                })}
              </ol>
            </div>

            {unclearCount > 0 && (
              <p className="mt-4 text-xs text-amber-900">
                {unclearCount} {unclearCount === 1 ? "line is" : "lines are"} still marked unclear. You can tap a reading above, edit it, or continue and explain what you wrote.
              </p>
            )}

            {error && (
              <div
                role="alert"
                className="mt-4 flex items-start gap-2.5 rounded-lg border border-redpen/35 bg-[#FDF2F3] px-3.5 py-2.5 text-sm text-ink"
              >
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-redpen" aria-hidden="true" />
                <span>{error}</span>
              </div>
            )}

            <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-rule pt-4">
              <p className="text-xs text-graphite">
                Use <code className="font-mono">^</code> for powers, <code className="font-mono">or</code> between roots.
              </p>
              <button
                type="submit"
                disabled={
                  submitting ||
                  (!draft.problem.normalized.trim() && !draft.steps.some((s) => s.normalized.trim()))
                }
                className="inline-flex items-center gap-2 rounded-lg bg-ink px-5 py-2.5 text-sm font-medium text-paper transition-opacity hover:opacity-90 disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-ink focus:ring-offset-2 focus:ring-offset-paper"
              >
                {submitting ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    Checking your working…
                  </>
                ) : (
                  <>
                    <Check className="h-4 w-4" aria-hidden="true" />
                    This matches my notebook
                  </>
                )}
              </button>
            </div>
          </div>
        </form>
      </div>
    </section>
  );
}
