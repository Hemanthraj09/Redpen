import type { ReplyKind, StartResult, Transcription, TutorTurn } from "../types";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function readError(response: Response, fallback: string): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body?.detail === "string" && body.detail.trim()) {
      return body.detail;
    }
    if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
      return String(body.detail[0].msg);
    }
  } catch {
    // Non-JSON error response; fall through to the friendly fallback.
  }
  return fallback;
}

export async function checkHealth(signal?: AbortSignal): Promise<boolean> {
  try {
    const response = await fetch("/api/health", { signal });
    if (!response.ok) return false;
    const body = await response.json();
    return body?.status === "ok";
  } catch {
    return false;
  }
}

export async function transcribePhoto(file: File): Promise<Transcription> {
  const form = new FormData();
  form.append("image", file);
  let response: Response;
  try {
    response = await fetch("/api/transcribe", { method: "POST", body: form });
  } catch {
    throw new ApiError("Could not reach the local Redpen server. Is it running?", 0);
  }
  if (!response.ok) {
    throw new ApiError(
      await readError(response, "Could not read that photo. Please try a clearer JPEG or PNG."),
      response.status
    );
  }
  return (await response.json()) as Transcription;
}

export async function startSession(
  transcription: Transcription,
  confirmedUnclear: number[]
): Promise<StartResult> {
  let response: Response;
  try {
    response = await fetch("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        transcription,
        confirmed: true,
        confirmed_unclear: confirmedUnclear,
      }),
    });
  } catch {
    throw new ApiError("Could not reach the local Redpen server to start the check.", 0);
  }
  if (!response.ok) {
    throw new ApiError(
      await readError(response, "Could not start the session. Please check your lines and try again."),
      response.status
    );
  }
  return (await response.json()) as StartResult;
}

export async function sendReply(
  sessionId: string,
  type: ReplyKind,
  payload: string | [string, string] | [boolean, boolean] | null
): Promise<TutorTurn> {
  let response: Response;
  try {
    response = await fetch(`/api/session/${encodeURIComponent(sessionId)}/reply`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ type, payload }),
    });
  } catch {
    throw new ApiError("Lost connection to the local server. Please try again.", 0);
  }
  if (!response.ok) {
    throw new ApiError(
      await readError(response, "Could not send your reply. Please try again."),
      response.status
    );
  }
  return (await response.json()) as TutorTurn;
}
