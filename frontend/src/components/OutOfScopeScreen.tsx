import { BookOpen, RotateCcw } from "lucide-react";

interface OutOfScopeScreenProps {
  message: string;
  problemText: string;
  onReset: () => void;
}

export function OutOfScopeScreen({ message, problemText, onReset }: OutOfScopeScreenProps) {
  return (
    <section aria-labelledby="oos-heading" className="mx-auto max-w-xl">
      <div className="notebook-sheet rounded-xl border border-rule p-6 sm:p-8">
        <div className="inline-flex items-center gap-2 rounded-full border border-rule bg-paper px-3 py-1 text-xs font-medium text-graphite">
          <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
          Outside current topic
        </div>

        <h2 id="oos-heading" className="mt-4 font-serif text-2xl font-medium text-ink sm:text-3xl">
          I can check single-variable equations and expressions right now.
        </h2>
        <p className="mt-2.5 text-base text-graphite">{message}</p>

        {problemText.trim() && (
          <div className="mt-4 rounded-lg border border-rule bg-paper px-4 py-3 text-sm text-graphite">
            <span className="font-medium text-ink">Read from your page:</span>{" "}
            <span className="font-mono">{problemText}</span>
          </div>
        )}

        <p className="mt-4 text-sm text-graphite">
          Redpen verifies single-variable equations, polynomials, surds, pi and standard trig symbolically rather than guessing on other topics.
        </p>

        <div className="mt-6 border-t border-rule pt-5">
          <button
            type="button"
            onClick={onReset}
            className="inline-flex items-center gap-2 rounded-lg bg-ink px-5 py-2.5 text-sm font-medium text-paper transition-opacity hover:opacity-90 focus:outline-none focus:ring-2 focus:ring-ink focus:ring-offset-2 focus:ring-offset-paper"
          >
            <RotateCcw className="h-4 w-4" aria-hidden="true" />
            Upload another photo
          </button>
        </div>
      </div>
    </section>
  );
}
