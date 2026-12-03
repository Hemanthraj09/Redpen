import { useEffect, useState } from "react";
import { CheckCircle2, RotateCcw, WifiOff } from "lucide-react";
import { ApiError, checkHealth, sendReply, startSession, transcribePhoto } from "./lib/api";
import type {
  ExchangeItem,
  RepairRecord,
  ReplyKind,
  Transcription,
  TutorTurn,
  WorkspaceStep,
} from "./types";
import { UploadScreen } from "./components/UploadScreen";
import { ConfirmScreen } from "./components/ConfirmScreen";
import { TutorWorkspace } from "./components/TutorWorkspace";
import { SuccessScreen } from "./components/SuccessScreen";
import { OutOfScopeScreen } from "./components/OutOfScopeScreen";

type Screen = "upload" | "confirm" | "workspace" | "solved" | "out_of_scope";

function buildInitialSteps(transcription: Transcription, turn: TutorTurn): WorkspaceStep[] {
  const target = turn.highlight_index;
  return transcription.steps.map((step) => {
    if (target === null) {
      return { index: step.index, text: step.normalized, state: "ok" };
    }
    if (step.index < target) {
      return { index: step.index, text: step.normalized, state: "ok" };
    }
    if (step.index === target) {
      return {
        index: step.index,
        text: step.normalized,
        state: turn.status === "blocked_uncertain" ? "uncertain" : "flagged",
      };
    }
    return {
      index: step.index,
      text: step.normalized,
      state: turn.status === "tutoring" ? "ignored" : "pending",
    };
  });
}

function formatStudentPayload(
  kind: ReplyKind,
  payload: string | [string, string] | [boolean, boolean] | null
): string {
  if (kind === "give_up") return "Show me this step";
  if (Array.isArray(payload)) {
    if (typeof payload[0] === "boolean") {
      return `${payload[0] ? "Yes" : "No"}, ${payload[1] ? "Yes" : "No"}`;
    }
    return `${payload[0]} and ${payload[1]}`;
  }
  return String(payload ?? "");
}

export function App() {
  const [serverReady, setServerReady] = useState<boolean | null>(null);
  const [screen, setScreen] = useState<Screen>("upload");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [transcription, setTranscription] = useState<Transcription | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [problem, setProblem] = useState("");
  const [steps, setSteps] = useState<WorkspaceStep[]>([]);
  const [turn, setTurn] = useState<TutorTurn | null>(null);
  const [history, setHistory] = useState<ExchangeItem[]>([]);
  const [repairs, setRepairs] = useState<RepairRecord[]>([]);
  const [studentWords, setStudentWords] = useState<string[]>([]);
  const [finalRoots, setFinalRoots] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    void checkHealth(controller.signal).then((ok) => {
      if (!controller.signal.aborted) setServerReady(ok);
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    return () => {
      if (imageUrl) URL.revokeObjectURL(imageUrl);
    };
  }, [imageUrl]);

  function resetAll() {
    if (imageUrl) URL.revokeObjectURL(imageUrl);
    setImageUrl(null);
    setTranscription(null);
    setSessionId(null);
    setProblem("");
    setSteps([]);
    setTurn(null);
    setHistory([]);
    setRepairs([]);
    setStudentWords([]);
    setFinalRoots("");
    setError(null);
    setBusy(false);
    setScreen("upload");
  }

  async function handleFile(file: File) {
    setError(null);
    setBusy(true);
    const previewUrl = URL.createObjectURL(file);
    try {
      const reading = await transcribePhoto(file);
      if (imageUrl) URL.revokeObjectURL(imageUrl);
      setImageUrl(previewUrl);
      setTranscription(reading);
      setScreen("confirm");
    } catch (err) {
      URL.revokeObjectURL(previewUrl);
      setError(err instanceof ApiError ? err.message : "Could not read that photo. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirm(edited: Transcription, confirmedUnclear: number[]) {
    setError(null);
    setBusy(true);
    try {
      const started = await startSession(edited, confirmedUnclear);
      setTranscription(edited);
      setSessionId(started.id);
      setProblem(edited.problem.normalized || edited.problem.raw);
      setTurn(started.turn);
      setHistory([{ role: "tutor", text: started.turn.message, rung: started.turn.rung }]);
      setRepairs([]);
      setStudentWords([]);

      if (started.turn.status === "out_of_scope") {
        setScreen("out_of_scope");
        return;
      }
      if (started.turn.status === "solved") {
        const lastStep = edited.steps[edited.steps.length - 1]?.normalized ?? "";
        setFinalRoots(edited.final_answer?.normalized || lastStep);
        setScreen("solved");
        return;
      }
      setSteps(buildInitialSteps(edited, started.turn));
      setScreen("workspace");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not verify your notebook. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  async function handleReply(
    kind: ReplyKind,
    payload: string | [string, string] | [boolean, boolean] | null
  ) {
    if (!sessionId || !turn) return;
    setError(null);
    setBusy(true);
    const prevTurn = turn;
    const displayStudent = formatStudentPayload(kind, payload);

    try {
      const next = await sendReply(sessionId, kind, payload);
      setHistory((prev) => [
        ...prev,
        { role: "student", text: displayStudent, kind },
        { role: "tutor", text: next.message, rung: next.rung },
      ]);

      // Keep meaningful student text replies so the success summary reflects their own words.
      if (kind === "text" && typeof payload === "string") {
        const cleaned = payload.trim();
        if (cleaned.length > 4 && !/^(idk|no idea|i don'?t know|just tell me)/i.test(cleaned)) {
          setStudentWords((prev) => [...prev, cleaned]);
        }
      }

      if (kind === "corrected_line" && typeof payload === "string") {
        const target = prevTurn.highlight_index;
        if (prevTurn.status === "blocked_uncertain" && target === 0) {
          setProblem(payload);
        } else if (
          target !== null &&
          (next.status === "repaired" || next.status === "solved" || next.status === "continuing")
        ) {
          const oldStep = steps.find((s) => s.index === target);
          if (prevTurn.status === "tutoring" && oldStep) {
            setRepairs((prev) => [...prev, { index: target, before: oldStep.text, after: payload }]);
          }
          setSteps((prev) => {
            const updated = prev.map((s) =>
              s.index === target
                ? {
                    ...s,
                    originalText: prevTurn.status === "tutoring" ? s.text : s.originalText,
                    text: payload,
                    state: "repaired" as const,
                  }
                : s
            );
            // Drop old lines after a repaired break so the student continues cleanly from here (A2).
            return prevTurn.status === "tutoring"
              ? updated.filter((s) => s.index <= target)
              : updated;
          });
        } else if (prevTurn.status === "blocked_uncertain" && target !== null) {
          // Recheck moved to a new broken or uncertain step after clarifying an earlier line.
          setSteps((prev) =>
            prev.map((s) => {
              const text = s.index === target ? payload : s.text;
              if (next.highlight_index === null) return { ...s, text, state: "ok" };
              if (s.index < next.highlight_index) return { ...s, text, state: "ok" };
              if (s.index === next.highlight_index) {
                return {
                  ...s,
                  text,
                  state: next.status === "blocked_uncertain" ? "uncertain" : "flagged",
                };
              }
              return { ...s, text, state: next.status === "tutoring" ? "ignored" : "pending" };
            })
          );
        }
        if (next.status === "solved") {
          setFinalRoots(payload);
        }
      } else if (kind === "next_line" && typeof payload === "string") {
        if (next.status === "solved") {
          setSteps((prev) => [...prev, { index: prev.length + 1, text: payload, state: "ok" }]);
          setFinalRoots(payload);
        } else if (next.line_status === "ok") {
          setSteps((prev) => [...prev, { index: prev.length + 1, text: payload, state: "ok" }]);
        } else if (next.status === "tutoring") {
          setSteps((prev) => [
            ...prev,
            {
              index: next.highlight_index ?? prev.length + 1,
              text: payload,
              state: "flagged",
            },
          ]);
        }
      }

      setTurn(next);
      if (next.status === "solved") {
        setScreen("solved");
      } else if (next.status === "out_of_scope") {
        setScreen("out_of_scope");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not send your reply. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-paper text-ink">
      <header className="border-b border-rule bg-paper/95">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <div className="flex items-baseline gap-2.5">
            <h1 className="font-serif text-2xl font-semibold tracking-tight text-ink">
              Red<span className="text-redpen">pen</span>
            </h1>
            <span className="hidden text-xs text-graphite sm:inline">
              Class 10 equation tutor
            </span>
          </div>

          <div className="flex items-center gap-3">
            <span
              className="inline-flex items-center gap-1.5 text-xs text-graphite"
              role="status"
            >
              {serverReady === false ? (
                <>
                  <WifiOff className="h-3.5 w-3.5 text-redpen" aria-hidden="true" />
                  Server offline
                </>
              ) : (
                <>
                  <CheckCircle2 className="h-3.5 w-3.5 text-tick" aria-hidden="true" />
                  {serverReady === true ? "Local verifier ready" : "Connecting…"}
                </>
              )}
            </span>

            {screen !== "upload" && (
              <button
                type="button"
                onClick={resetAll}
                className="inline-flex items-center gap-1.5 rounded-md border border-rule bg-white px-2.5 py-1.5 text-xs font-medium text-ink hover:bg-rule/40 focus:outline-none focus:ring-2 focus:ring-ink"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                Start over
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-4 py-8 sm:px-6 sm:py-10">
        {screen === "upload" && (
          <UploadScreen
            loading={busy}
            error={error}
            serverReady={serverReady}
            onSelectFile={handleFile}
          />
        )}

        {screen === "confirm" && transcription && imageUrl && (
          <ConfirmScreen
            imageUrl={imageUrl}
            initial={transcription}
            submitting={busy}
            error={error}
            onBack={resetAll}
            onConfirm={handleConfirm}
          />
        )}

        {screen === "workspace" && turn && (
          <TutorWorkspace
            problem={problem}
            steps={steps}
            turn={turn}
            history={history}
            busy={busy}
            error={error}
            onReply={handleReply}
          />
        )}

        {screen === "solved" && turn && (
          <SuccessScreen
            problem={problem}
            finalRoots={finalRoots}
            repairs={repairs}
            studentWords={studentWords}
            message={turn.message}
            onReset={resetAll}
          />
        )}

        {screen === "out_of_scope" && turn && (
          <OutOfScopeScreen
            message={turn.message}
            problemText={transcription?.problem.raw ?? problem}
            onReset={resetAll}
          />
        )}
      </main>
    </div>
  );
}
