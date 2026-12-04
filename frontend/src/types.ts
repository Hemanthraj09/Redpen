export type Legibility = "clear" | "unclear";

export interface WrittenLine {
  raw: string;
  normalized: string;
}

export interface Problem extends WrittenLine {
  topic:
    | "quadratic_equation"
    | "single_variable_equation"
    | "single_variable_expression"
    | "statistics"
    | "probability"
    | "class10_maths"
    | "other";
  legibility: Legibility;
}

export interface StudentStep extends WrittenLine {
  index: number;
  legibility: Legibility;
  alt_readings: string[];
}

export interface Transcription {
  problem: Problem;
  steps: StudentStep[];
  final_answer: WrittenLine | null;
  notes: string;
}

export interface ProbePrompt {
  variable: string;
  value: number | string;
  prompts: [string, string];
}

export type ExpectsKind =
  | "text"
  | "corrected_line"
  | "probe_values"
  | "probe_yesno"
  | "next_line"
  | "none";

export type SessionStatus =
  | "tutoring"
  | "repaired"
  | "continuing"
  | "solved"
  | "blocked_uncertain"
  | "out_of_scope";

export interface TutorTurn {
  message: string;
  rung: string;
  highlight_index: number | null;
  expects: ExpectsKind;
  probe: ProbePrompt | null;
  status: SessionStatus;
  line_status?: "ok" | "broken" | "uncertain" | null;
}

export interface StartResult {
  id: string;
  turn: TutorTurn;
}

export type ReplyKind =
  | "text"
  | "corrected_line"
  | "probe_values"
  | "probe_yesno"
  | "next_line"
  | "give_up";

export type StepVisualState =
  | "ok"
  | "flagged"
  | "repaired"
  | "uncertain"
  | "ignored"
  | "pending";

export interface WorkspaceStep {
  index: number;
  text: string;
  originalText?: string;
  state: StepVisualState;
}

export interface RepairRecord {
  index: number;
  before: string;
  after: string;
}

export interface ExchangeItem {
  role: "tutor" | "student";
  text: string;
  rung?: string;
  kind?: string;
}
