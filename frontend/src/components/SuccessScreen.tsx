import { CheckCircle2, RotateCcw } from "lucide-react";
import type { RepairRecord } from "../types";
import { hasProseWords } from "../lib/math";
import { MathText } from "./MathText";

interface SuccessScreenProps {
  problem: string;
  finalRoots: string;
  repairs: RepairRecord[];
  studentWords: string[];
  message: string;
  onReset: () => void;
}

export function SuccessScreen({
  problem,
  finalRoots,
  repairs,
  studentWords,
  message,
  onReset,
}: SuccessScreenProps) {
  return (
    <section aria-labelledby="success-heading" className="mx-auto max-w-2xl">
      <div className="notebook-sheet rounded-xl border border-tick/40 p-6 sm:p-8">
        <div className="inline-flex items-center gap-2 rounded-full border border-tick/35 bg-[#EEF6F1] px-3 py-1 text-xs font-medium text-tick">
          <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
          Solved &amp; verified by SymPy
        </div>

        <h2 id="success-heading" className="mt-4 font-serif text-3xl font-medium text-ink">
          You got there yourself.
        </h2>
        <p className="mt-2 font-serif text-lg text-ink/90">{message}</p>

        {/* Original question & verified final result */}
        <div className="mt-6 grid gap-3 rounded-lg border border-rule bg-paper/80 p-4 sm:grid-cols-2">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-graphite">Original question</p>
            <div className="mt-1.5 text-lg text-ink">
              {!hasProseWords(problem) ? (
                <MathText value={problem} />
              ) : (
                <p className="font-serif text-base text-ink">{problem}</p>
              )}
            </div>
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-tick">
              {finalRoots.includes("=") ? "Verified roots" : "Verified result"}
            </p>
            <div className="mt-1.5 text-lg text-ink">
              <MathText value={finalRoots} />
            </div>
          </div>
        </div>

        {/* Summary of what the student fixed, using their own words when available */}
        {repairs.length > 0 ? (
          <div className="mt-6 border-t border-rule pt-5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-graphite">What you fixed</h3>
            <ul className="mt-3 space-y-3">
              {repairs.map((item) => (
                <li key={`${item.index}-${item.after}`} className="rounded-lg border border-rule bg-white/80 p-3.5">
                  <span className="font-hand text-lg text-graphite">line {item.index}</span>
                  <div className="mt-1 flex flex-wrap items-center gap-3">
                    <span className="text-graphite line-through decoration-redpen/70">
                      <MathText value={item.before} />
                    </span>
                    <span aria-hidden="true" className="text-graphite">→</span>
                    <span className="inline-flex items-center gap-1.5 font-medium text-ink">
                      <CheckCircle2 className="h-4 w-4 text-tick" aria-hidden="true" />
                      <MathText value={item.after} />
                    </span>
                  </div>
                </li>
              ))}
            </ul>

            {studentWords.length > 0 && (
              <div className="mt-4 rounded-lg border-l-2 border-tick bg-paper px-4 py-3">
                <p className="text-xs font-semibold uppercase tracking-wider text-graphite">In your own words</p>
                <p className="mt-1 font-serif text-base italic text-ink">
                  “{studentWords[studentWords.length - 1]}”
                </p>
              </div>
            )}
          </div>
        ) : (
          <p className="mt-5 text-sm text-graphite">
            Every step in your notebook held up under symbolic verification, with no slip to repair.
          </p>
        )}

        <div className="mt-7 border-t border-rule pt-5">
          <button
            type="button"
            onClick={onReset}
            className="inline-flex items-center gap-2 rounded-lg bg-ink px-5 py-2.5 text-sm font-medium text-paper transition-opacity hover:opacity-90 focus:outline-none focus:ring-2 focus:ring-ink focus:ring-offset-2 focus:ring-offset-paper"
          >
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            Check another photo
          </button>
        </div>
      </div>
    </section>
  );
}
