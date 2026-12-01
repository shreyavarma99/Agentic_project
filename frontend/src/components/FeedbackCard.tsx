import type { AnswerFeedback } from "../api";

function scoreColor(score: number) {
  if (score >= 4) return "bg-green-400";
  if (score >= 3) return "bg-yellow-400";
  return "bg-red-400";
}

export default function FeedbackCard({ feedback }: { feedback: AnswerFeedback }) {
  const m = feedback.metrics;
  return (
    <div className="space-y-5">
      <div className="flex items-baseline gap-3">
        <span className="text-4xl font-bold">{feedback.overall ?? "–"}</span>
        <span className="text-white/50">/ 5 overall</span>
      </div>

      <div className="flex flex-wrap gap-2 text-xs">
        <span className="rounded-full border border-white/15 px-3 py-1 text-white/70">
          {m.mode === "voice" ? "Spoken" : "Typed"} · {m.word_count} words
        </span>
        {m.seconds !== undefined && (
          <span className="rounded-full border border-white/15 px-3 py-1 text-white/70">
            {m.seconds}s
          </span>
        )}
        {m.words_per_minute !== undefined && (
          <span className="rounded-full border border-white/15 px-3 py-1 text-white/70">
            {m.words_per_minute} words/min
          </span>
        )}
        <span className="rounded-full border border-white/15 px-3 py-1 text-white/70">
          {m.filler_count} filler word{m.filler_count === 1 ? "" : "s"}
          {m.fillers.length > 0 && ` (${m.fillers.join(", ")})`}
        </span>
      </div>

      <ul className="space-y-3">
        {feedback.criteria.map((c) => (
          <li key={c.name}>
            <div className="flex items-center justify-between text-sm mb-1">
              <span className="font-medium">{c.name}</span>
              <span className="text-white/60">{c.score}/5</span>
            </div>
            <div className="h-1.5 rounded-full bg-white/10 mb-1.5">
              <div
                className={`h-full rounded-full ${scoreColor(c.score)}`}
                style={{ width: `${(c.score / 5) * 100}%` }}
              />
            </div>
            <p className="text-sm text-white/60">{c.comment}</p>
          </li>
        ))}
      </ul>

      <div className="grid md:grid-cols-2 gap-4">
        <div>
          <h4 className="text-sm font-semibold text-green-400 mb-2">What worked</h4>
          <ul className="space-y-1 text-sm text-white/70 list-disc pl-5">
            {feedback.strengths.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ul>
        </div>
        <div>
          <h4 className="text-sm font-semibold text-yellow-400 mb-2">To improve</h4>
          <ul className="space-y-1 text-sm text-white/70 list-disc pl-5">
            {feedback.improvements.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ul>
        </div>
      </div>

      <div className="text-sm bg-accent/10 border border-accent/20 rounded-lg p-4">
        <p className="text-accent font-medium mb-1">A stronger answer</p>
        <p className="text-white/80 leading-relaxed">{feedback.stronger_answer}</p>
      </div>
    </div>
  );
}
