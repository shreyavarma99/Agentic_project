import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AnswerFeedback,
  AnswerMetrics,
  InterviewQuestion,
  getAnswerFeedback,
  saveAnswer,
  startInterview,
  transcribeAnswer,
} from "../api";
import FeedbackCard from "../components/FeedbackCard";

const PREP_SECONDS = 30;
const MAX_ANSWER_SECONDS = 120;
const RETAKES_PER_QUESTION = 1;

type Mode = "voice" | "text";
type Phase =
  | "intro"
  | "loading"
  | "prep"
  | "recording"
  | "typing"
  | "transcribing"
  | "review"
  | "saving"
  | "askFeedback"
  | "grading"
  | "feedback"
  | "done";

interface AnswerRecord {
  answer: string;
  mode: Mode;
  metrics: AnswerMetrics;
  feedback?: AnswerFeedback;
}

function clock(seconds: number) {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function speak(text: string) {
  if (!("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.rate = 1;
  window.speechSynthesis.speak(utterance);
}

export default function InterviewPage() {
  const { sessionId = "" } = useParams<{ sessionId: string }>();
  const [phase, setPhase] = useState<Phase>("intro");
  const [mode, setMode] = useState<Mode>("voice");
  const [readAloud, setReadAloud] = useState(true);
  const [questions, setQuestions] = useState<InterviewQuestion[]>([]);
  const [index, setIndex] = useState(0);
  const [answers, setAnswers] = useState<Record<number, AnswerRecord>>({});
  const [retakesUsed, setRetakesUsed] = useState<Record<number, number>>({});
  const [draft, setDraft] = useState("");
  const [answerSeconds, setAnswerSeconds] = useState(0);
  const [countdown, setCountdown] = useState(PREP_SECONDS);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [gradingIndex, setGradingIndex] = useState<number | null>(null);

  const streamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const startedAtRef = useRef(0);

  const question = questions[index];
  const retakesLeft = RETAKES_PER_QUESTION - (retakesUsed[index] ?? 0);

  // Release the microphone and stop speech when leaving the page.
  useEffect(
    () => () => {
      streamRef.current?.getTracks().forEach((t) => t.stop());
      window.speechSynthesis?.cancel();
    },
    [],
  );

  const beginQuestion = useCallback(
    (i: number, qs: InterviewQuestion[] = questions) => {
      setIndex(i);
      setDraft("");
      setError(null);
      setCountdown(PREP_SECONDS);
      setPhase("prep");
      if (readAloud) speak(qs[i].question);
    },
    [questions, readAloud],
  );

  async function begin() {
    setError(null);
    if (mode === "voice") {
      try {
        streamRef.current = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch {
        setError("Microphone access was blocked. Allow it in your browser, or switch to typing.");
        return;
      }
    }
    setPhase("loading");
    try {
      const { questions: qs } = await startInterview(sessionId);
      setQuestions(qs);
      setAnswers({});
      setRetakesUsed({});
      beginQuestion(0, qs);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start the interview");
      setPhase("intro");
    }
  }

  const startAnswering = useCallback(async () => {
    window.speechSynthesis?.cancel();
    setError(null);
    setElapsed(0);
    startedAtRef.current = Date.now();
    if (mode === "text") {
      setPhase("typing");
      return;
    }
    if (!streamRef.current) {
      try {
        streamRef.current = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch {
        setError("Microphone access was blocked. Switch to typing to continue.");
        setMode("text");
        setPhase("typing");
        return;
      }
    }
    const chunks: Blob[] = [];
    const recorder = new MediaRecorder(streamRef.current);
    recorder.ondataavailable = (e) => e.data.size > 0 && chunks.push(e.data);
    recorder.onstop = async () => {
      const seconds = (Date.now() - startedAtRef.current) / 1000;
      setAnswerSeconds(seconds);
      setPhase("transcribing");
      try {
        const blob = new Blob(chunks, { type: recorder.mimeType });
        const { text } = await transcribeAnswer(sessionId, blob);
        setDraft(text);
        setPhase("review");
      } catch (e) {
        setError(e instanceof Error ? e.message : "Transcription failed");
        setDraft("");
        setPhase("review");
      }
    };
    recorderRef.current = recorder;
    recorder.start();
    setPhase("recording");
  }, [mode, sessionId]);

  function stopRecording() {
    if (recorderRef.current?.state === "recording") recorderRef.current.stop();
  }

  // Prep countdown: auto-start answering when it reaches zero.
  useEffect(() => {
    if (phase !== "prep") return;
    if (countdown <= 0) {
      startAnswering();
      return;
    }
    const t = setTimeout(() => setCountdown((c) => c - 1), 1000);
    return () => clearTimeout(t);
  }, [phase, countdown, startAnswering]);

  // Answer timer: auto-stop recording at the limit.
  useEffect(() => {
    if (phase !== "recording" && phase !== "typing") return;
    const t = setInterval(() => {
      const secs = (Date.now() - startedAtRef.current) / 1000;
      setElapsed(secs);
      if (secs >= MAX_ANSWER_SECONDS && phase === "recording") stopRecording();
    }, 250);
    return () => clearInterval(t);
  }, [phase]);

  function retake() {
    setRetakesUsed((r) => ({ ...r, [index]: (r[index] ?? 0) + 1 }));
    setDraft("");
    setError(null);
    setCountdown(PREP_SECONDS);
    setPhase("prep");
  }

  async function submit(answerMode: Mode) {
    if (!draft.trim()) return;
    const seconds =
      answerMode === "voice" ? answerSeconds : (Date.now() - startedAtRef.current) / 1000;
    setPhase("saving");
    setError(null);
    try {
      const { metrics } = await saveAnswer(sessionId, {
        question_index: index,
        answer: draft.trim(),
        mode: answerMode,
        seconds,
      });
      setAnswers((a) => ({ ...a, [index]: { answer: draft.trim(), mode: answerMode, metrics } }));
      setPhase("askFeedback");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save your answer");
      setPhase(answerMode === "voice" ? "review" : "typing");
    }
  }

  async function requestFeedback(i: number, returnTo: Phase) {
    setGradingIndex(i);
    setError(null);
    if (returnTo !== "done") setPhase("grading");
    try {
      const feedback = await getAnswerFeedback(sessionId, i);
      setAnswers((a) => ({ ...a, [i]: { ...a[i], feedback } }));
      if (returnTo !== "done") setPhase("feedback");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not get feedback");
      if (returnTo !== "done") setPhase("askFeedback");
    } finally {
      setGradingIndex(null);
    }
  }

  function next() {
    if (index + 1 < questions.length) beginQuestion(index + 1);
    else {
      streamRef.current?.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
      setPhase("done");
    }
  }

  const isLast = index + 1 >= questions.length;

  return (
    <div>
      <Link to={`/results/${sessionId}`} className="text-sm text-accent hover:underline">
        Back to scorecard
      </Link>
      <div className="flex items-center justify-between mt-4 mb-6">
        <h1 className="text-2xl font-bold">Mock investor interview</h1>
        {questions.length > 0 && phase !== "done" && phase !== "intro" && (
          <span className="text-sm text-white/50">
            Question {index + 1} of {questions.length}
          </span>
        )}
      </div>

      {questions.length > 0 && phase !== "done" && phase !== "intro" && (
        <div className="flex gap-1 mb-6">
          {questions.map((_, i) => (
            <div
              key={i}
              className={`h-1 flex-1 rounded-full ${
                i < index || answers[i] ? "bg-accent" : i === index ? "bg-accent/40" : "bg-white/10"
              }`}
            />
          ))}
        </div>
      )}

      {error && (
        <p role="alert" className="text-red-400 text-sm mb-4">
          {error}
        </p>
      )}

      {phase === "intro" && (
        <section className="bg-surface border border-white/10 rounded-xl p-6 space-y-5">
          <p className="text-white/70">
            An investor will ask you questions about your pitch, one at a time. For each one you
            get {PREP_SECONDS} seconds to think, then up to {MAX_ANSWER_SECONDS / 60} minutes to
            answer. You can retake each answer once. After each answer you can ask for feedback
            scored on a rubric, or move straight on.
          </p>
          <div>
            <p className="text-sm font-semibold mb-2">How do you want to answer?</p>
            <div className="flex gap-2">
              {(["voice", "text"] as Mode[]).map((m) => (
                <button
                  key={m}
                  onClick={() => setMode(m)}
                  className={`px-4 py-2 rounded-lg text-sm border transition-colors ${
                    mode === m
                      ? "border-accent bg-accent/15 text-white"
                      : "border-white/15 text-white/60 hover:border-white/30"
                  }`}
                >
                  {m === "voice" ? "🎙 Speak" : "⌨ Type"}
                </button>
              ))}
            </div>
            <p className="text-xs text-white/40 mt-2">
              You can switch for any single question during prep time.
            </p>
          </div>
          <label className="flex items-center gap-2 text-sm text-white/70">
            <input
              type="checkbox"
              checked={readAloud}
              onChange={(e) => setReadAloud(e.target.checked)}
            />
            Read questions aloud
          </label>
          <button
            onClick={begin}
            className="bg-accent px-5 py-2.5 rounded-lg font-medium hover:opacity-90"
          >
            Start interview
          </button>
        </section>
      )}

      {phase === "loading" && (
        <p role="status" className="text-white/50">
          The investor is reading your pitch and preparing questions...
        </p>
      )}

      {question && !["intro", "loading", "done"].includes(phase) && (
        <section className="bg-surface border border-accent/30 rounded-xl p-6 mb-4">
          <div className="flex items-center justify-between mb-2">
            <p className="text-xs uppercase tracking-wide text-accent">Investor</p>
            {readAloud && (
              <button
                onClick={() => speak(question.question)}
                className="text-xs text-white/50 hover:text-accent"
              >
                🔊 Replay
              </button>
            )}
          </div>
          <h2 className="text-xl font-semibold leading-snug">{question.question}</h2>
        </section>
      )}

      {phase === "prep" && (
        <section className="bg-surface border border-white/10 rounded-xl p-6 text-center space-y-4">
          <p className="text-sm text-white/50">Prep time</p>
          <p className="text-5xl font-bold tabular-nums">{clock(countdown)}</p>
          <p className="text-sm text-white/50">
            {mode === "voice" ? "Recording" : "Typing"} starts automatically when time runs out.
          </p>
          <div className="flex justify-center gap-3">
            <button
              onClick={startAnswering}
              className="bg-accent px-5 py-2.5 rounded-lg font-medium hover:opacity-90"
            >
              {mode === "voice" ? "Start recording now" : "Start typing now"}
            </button>
            <button
              onClick={() => setMode(mode === "voice" ? "text" : "voice")}
              className="border border-white/15 px-4 py-2.5 rounded-lg text-sm text-white/70 hover:border-accent"
            >
              {mode === "voice" ? "Type instead" : "Speak instead"}
            </button>
          </div>
        </section>
      )}

      {phase === "recording" && (
        <section className="bg-surface border border-red-400/40 rounded-xl p-6 text-center space-y-4">
          <p className="flex items-center justify-center gap-2 text-sm text-red-400">
            <span className="h-2.5 w-2.5 rounded-full bg-red-500 animate-pulse" /> Recording
          </p>
          <p className="text-5xl font-bold tabular-nums">
            {clock(elapsed)}
            <span className="text-lg text-white/40"> / {clock(MAX_ANSWER_SECONDS)}</span>
          </p>
          <button
            onClick={stopRecording}
            className="bg-accent px-5 py-2.5 rounded-lg font-medium hover:opacity-90"
          >
            Done answering
          </button>
        </section>
      )}

      {phase === "transcribing" && (
        <p role="status" className="text-white/50">
          Transcribing your answer...
        </p>
      )}

      {(phase === "typing" || phase === "review") && (
        <section className="bg-surface border border-white/10 rounded-xl p-6 space-y-3">
          <div className="flex items-center justify-between text-sm">
            <span className="font-semibold">
              {phase === "review" ? "Your answer (transcribed)" : "Your answer"}
            </span>
            {phase === "typing" && (
              <span className="text-white/50 tabular-nums">
                {clock(elapsed)} / {clock(MAX_ANSWER_SECONDS)} suggested
              </span>
            )}
          </div>
          {phase === "review" && (
            <p className="text-xs text-white/40">
              Fix any words the transcription got wrong. Don't rewrite your answer.
            </p>
          )}
          <textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            rows={7}
            maxLength={8000}
            autoFocus
            placeholder={phase === "typing" ? "Type your answer as you would say it..." : ""}
            className="w-full bg-bg border border-white/15 rounded-lg p-3 text-sm outline-none focus:border-accent"
          />
          <div className="flex gap-3">
            <button
              onClick={() => submit(phase === "review" ? "voice" : "text")}
              disabled={!draft.trim()}
              className="bg-accent px-5 py-2.5 rounded-lg font-medium hover:opacity-90 disabled:opacity-40"
            >
              Submit answer
            </button>
            {retakesLeft > 0 && (
              <button
                onClick={retake}
                className="border border-white/15 px-4 py-2.5 rounded-lg text-sm text-white/70 hover:border-accent"
              >
                Retake ({retakesLeft} left)
              </button>
            )}
          </div>
        </section>
      )}

      {phase === "saving" && <p className="text-white/50">Saving your answer...</p>}

      {phase === "askFeedback" && (
        <section className="bg-surface border border-white/10 rounded-xl p-6 space-y-4">
          <p className="font-semibold">Answer saved. Do you want feedback on this answer?</p>
          <p className="text-sm text-white/50">
            It's scored 1–5 on directness, evidence, clarity, consistency with your pitch, and
            conviction.
          </p>
          <div className="flex gap-3">
            <button
              onClick={() => requestFeedback(index, "feedback")}
              className="bg-accent px-5 py-2.5 rounded-lg font-medium hover:opacity-90"
            >
              Yes, give me feedback
            </button>
            <button
              onClick={next}
              className="border border-white/15 px-4 py-2.5 rounded-lg text-sm text-white/70 hover:border-accent"
            >
              {isLast ? "Skip and finish" : "Skip to next question"}
            </button>
          </div>
        </section>
      )}

      {phase === "grading" && (
        <p role="status" className="text-white/50">
          Scoring your answer against the rubric...
        </p>
      )}

      {phase === "feedback" && answers[index]?.feedback && (
        <section className="bg-surface border border-white/10 rounded-xl p-6 space-y-6">
          <p className="text-xs text-white/40">What this question tests: {question.why}</p>
          <FeedbackCard feedback={answers[index].feedback!} />
          <button
            onClick={next}
            className="bg-accent px-5 py-2.5 rounded-lg font-medium hover:opacity-90"
          >
            {isLast ? "Finish interview" : "Next question"}
          </button>
        </section>
      )}

      {phase === "done" && (
        <DoneSummary
          questions={questions}
          answers={answers}
          gradingIndex={gradingIndex}
          onFeedback={(i) => requestFeedback(i, "done")}
          onRestart={() => setPhase("intro")}
        />
      )}
    </div>
  );
}

function DoneSummary({
  questions,
  answers,
  gradingIndex,
  onFeedback,
  onRestart,
}: {
  questions: InterviewQuestion[];
  answers: Record<number, AnswerRecord>;
  gradingIndex: number | null;
  onFeedback: (i: number) => void;
  onRestart: () => void;
}) {
  const graded = Object.values(answers)
    .map((a) => a.feedback?.overall)
    .filter((s): s is number => typeof s === "number");
  const average = graded.length
    ? (graded.reduce((a, b) => a + b, 0) / graded.length).toFixed(1)
    : null;

  return (
    <div className="space-y-4">
      <section className="bg-surface border border-white/10 rounded-xl p-6 flex items-center justify-between">
        <div>
          <p className="font-semibold">Interview complete</p>
          <p className="text-sm text-white/50">
            {Object.keys(answers).length} of {questions.length} answered · {graded.length} scored
          </p>
        </div>
        {average && (
          <p>
            <span className="text-3xl font-bold">{average}</span>
            <span className="text-white/50"> / 5 average</span>
          </p>
        )}
      </section>

      {questions.map((q, i) => {
        const a = answers[i];
        return (
          <details key={i} className="bg-surface border border-white/10 rounded-xl p-5">
            <summary className="cursor-pointer flex items-center justify-between gap-4">
              <span className="font-medium">
                {i + 1}. {q.question}
              </span>
              <span className="text-sm text-white/50 shrink-0">
                {a?.feedback ? `${a.feedback.overall}/5` : a ? "Not scored" : "Skipped"}
              </span>
            </summary>
            <div className="mt-4 space-y-4">
              {a ? (
                <>
                  <p className="text-sm text-white/70 whitespace-pre-wrap border-l-2 border-white/15 pl-3">
                    {a.answer}
                  </p>
                  {a.feedback ? (
                    <FeedbackCard feedback={a.feedback} />
                  ) : (
                    <button
                      onClick={() => onFeedback(i)}
                      disabled={gradingIndex !== null}
                      className="border border-white/15 px-4 py-2 rounded-lg text-sm text-white/70 hover:border-accent disabled:opacity-40"
                    >
                      {gradingIndex === i ? "Scoring..." : "Get feedback"}
                    </button>
                  )}
                </>
              ) : (
                <p className="text-sm text-white/40">No answer recorded.</p>
              )}
            </div>
          </details>
        );
      })}

      <button
        onClick={onRestart}
        className="bg-accent px-5 py-2.5 rounded-lg font-medium hover:opacity-90"
      >
        Start a new interview
      </button>
    </div>
  );
}
