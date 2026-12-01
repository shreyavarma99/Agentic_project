const API_BASE = import.meta.env.VITE_API_BASE || "/api";

export interface Critique {
  note: string;
  timestamp_seconds: number;
}

export interface Axis {
  name: string;
  score: number;
  critiques: Critique[];
  rewrite_suggestion: string;
}

export interface Scorecard {
  axes: Axis[];
  overall_summary: string;
  transcript?: string;
  claims?: PitchClaim[];
  _timeline?: DeliveryTimeline;
}

export type DeliveryEventType = "filler" | "pause" | "fast" | "noise";

export interface DeliveryTimeline {
  duration: number;
  events: { type: DeliveryEventType; start: number; end: number; label: string }[];
}

export function mediaUrl(sessionId: string) {
  return `${API_BASE}/session/${sessionId}/media`;
}

export async function getTimeline(sessionId: string): Promise<DeliveryTimeline> {
  return readJson(await fetch(`${API_BASE}/session/${sessionId}/timeline`));
}

export interface PitchClaim {
  topic: string;
  text: string;
  evidence: string;
}

export interface InvestorRehearsal {
  schema_version: number;
  selection_reason: string;
  coverage: {
    topic: string;
    label: string;
    status: "detected" | "not_detected";
    evidence: string[];
  }[];
  topic: string;
  topic_label: string;
  question: string;
  missing_topics: string[];
  validated_claims: PitchClaim[];
  rejected_claims: { index: number; reason: string }[];
}

export interface DemoInvestorRehearsal extends InvestorRehearsal {
  transcript: string;
  provenance?: {
    kind: "synthetic" | "recorded";
    description?: string;
    model?: string;
    captured_at?: string;
    source?: string;
  };
}

export type DemoFixture = "synthetic" | "recorded";

export async function analyzeFile(
  file: File,
): Promise<{ session_id: string; scorecard: Scorecard }> {
  const form = new FormData();
  form.append("file", file);

  const res = await fetch(`${API_BASE}/analyze`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) throw new Error((await res.json()).detail || "Analysis failed");
  return res.json();
}

export async function getSession(sessionId: string) {
  const res = await fetch(`${API_BASE}/session/${sessionId}`);
  if (!res.ok) throw new Error("Session not found");
  return res.json();
}

export async function getSharedSession(sessionId: string) {
  const res = await fetch(`${API_BASE}/share/${sessionId}`);
  if (!res.ok) throw new Error("Session not found");
  return res.json();
}

export async function askPitch(
  sessionId: string,
  question: string,
): Promise<{ answer: string }> {
  const res = await fetch(`${API_BASE}/chat/${sessionId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  return readJson(res);
}

export async function getInvestorQuestion(
  sessionId: string,
): Promise<InvestorRehearsal> {
  const res = await fetch(`${API_BASE}/investor-question/${sessionId}`);
  if (!res.ok) {
    const body = await res.json();
    throw new Error(body.detail || "Could not generate an investor question");
  }
  return res.json();
}

export async function getDemoInvestorQuestion(
  fixture: DemoFixture = "synthetic",
): Promise<DemoInvestorRehearsal> {
  const suffix = fixture === "recorded" ? "/recorded" : "";
  const res = await fetch(`${API_BASE}/demo/investor-question${suffix}`);
  if (!res.ok)
    throw new Error(`Could not load the ${fixture} investor-question demo`);
  return res.json();
}

export async function analyzeTranscript(
  transcript: string,
): Promise<DemoInvestorRehearsal> {
  const res = await fetch(`${API_BASE}/rehearsal/transcript`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ transcript }),
  });
  if (!res.ok)
    throw new Error("Transcript analysis failed. Enter 1–20,000 characters.");
  return res.json();
}

// ---------------------------------------------------------------------------
// Mock investor interview
// ---------------------------------------------------------------------------

export interface InterviewQuestion {
  topic: string;
  question: string;
  why: string;
}

export interface AnswerMetrics {
  mode: "voice" | "text";
  word_count: number;
  filler_count: number;
  fillers: string[];
  seconds?: number;
  words_per_minute?: number;
}

export interface AnswerFeedback {
  criteria: { name: string; score: number; comment: string }[];
  strengths: string[];
  improvements: string[];
  stronger_answer: string;
  overall: number | null;
  metrics: AnswerMetrics;
}

async function postJson<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return readJson<T>(res);
}

async function readJson<T>(res: Response): Promise<T> {
  const text = await res.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    /* non-JSON error page */
  }
  if (!res.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    throw new Error(
      typeof detail === "string" ? detail : `Request failed (${res.status})`,
    );
  }
  return data as T;
}

export function startInterview(
  sessionId: string,
): Promise<{ questions: InterviewQuestion[] }> {
  return postJson(`/interview/${sessionId}/start`);
}

export async function transcribeAnswer(
  sessionId: string,
  audio: Blob,
): Promise<{ text: string }> {
  const ext = audio.type.includes("mp4") ? "mp4" : audio.type.includes("ogg") ? "ogg" : "webm";
  const form = new FormData();
  form.append("file", audio, `answer.${ext}`);
  const res = await fetch(`${API_BASE}/interview/${sessionId}/transcribe`, {
    method: "POST",
    body: form,
  });
  return readJson(res);
}

export function saveAnswer(
  sessionId: string,
  body: {
    question_index: number;
    answer: string;
    mode: "voice" | "text";
    seconds?: number;
  },
): Promise<{ metrics: AnswerMetrics }> {
  return postJson(`/interview/${sessionId}/answer`, body);
}

export function getAnswerFeedback(
  sessionId: string,
  questionIndex: number,
): Promise<AnswerFeedback> {
  return postJson(`/interview/${sessionId}/feedback`, {
    question_index: questionIndex,
  });
}
