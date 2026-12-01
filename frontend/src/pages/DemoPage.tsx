import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  DemoInvestorRehearsal,
  getDemoInvestorQuestion,
  analyzeTranscript,
} from "../api";

export default function DemoPage() {
  const [demo, setDemo] = useState<DemoInvestorRehearsal | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [transcript, setTranscript] = useState("");
  const [loading, setLoading] = useState(false);

  async function submitTranscript() {
    setLoading(true);
    setError(null);
    try {
      setDemo(await analyzeTranscript(transcript));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Analysis failed");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    getDemoInvestorQuestion()
      .then((result) => {
        setDemo(result);
        setTranscript(result.transcript);
      })
      .catch((reason: Error) => setError(reason.message));
  }, []);

  if (!demo)
    return (
      <p role="status" className="text-white/50">
        {error || "Loading pitch fixture..."}
      </p>
    );

  return (
    <div>
      <Link to="/" className="text-sm text-accent hover:underline">
        Back to upload
      </Link>
      <h1 className="text-2xl font-bold mt-4 mb-2">
        PitchLab transcript rehearsal
      </h1>
      <p className="text-sm text-white/50 mb-6">
        Starts with a hand-authored fixture containing deliberate invalid
        claims. Try your own transcript using the rule-based fallback; no API
        key or database is needed.
      </p>

      <section className="bg-surface border border-white/10 rounded-xl p-5 mb-4">
        <label htmlFor="transcript" className="block font-semibold mb-2">
          Try a transcript
        </label>
        <textarea
          id="transcript"
          value={transcript}
          maxLength={20000}
          onChange={(event) => setTranscript(event.target.value)}
          rows={6}
          className="w-full bg-bg border border-white/20 rounded p-3"
        />
        <button
          onClick={submitTranscript}
          disabled={loading || !transcript.trim()}
          className="bg-accent rounded px-4 py-2 mt-2 disabled:opacity-50"
        >
          {loading ? "Analyzing..." : "Analyze transcript"}
        </button>
        {error && (
          <p role="alert" className="text-red-400 mt-2">
            {error}
          </p>
        )}
      </section>

      <section className="bg-surface border border-white/10 rounded-xl p-5 mb-4">
        <h2 className="font-semibold mb-2">Pitch transcript</h2>
        <p className="text-white/70 leading-relaxed">{demo.transcript}</p>
      </section>

      <section className="bg-surface border border-accent/30 rounded-xl p-5 mb-4">
        <p className="text-xs uppercase tracking-wide text-accent mb-2">
          {demo.topic_label}
        </p>
        <h2 className="text-lg font-semibold">{demo.question}</h2>
        <p className="text-sm text-white/50 mt-2">
          Topics not detected: {demo.missing_topics.join(", ")}
        </p>
      </section>

      <p className="text-sm text-white/60 mb-4">
        {demo.selection_reason} Topic detection uses conservative keyword rules
        and may miss meaning or negation.
      </p>
      <ul className="grid grid-cols-2 gap-2 mb-4">
        {demo.coverage.map((item) => (
          <li key={item.topic} className="text-sm">
            {item.label}:{" "}
            {item.status === "detected" ? "Detected" : "Not detected"}
          </li>
        ))}
      </ul>
      <section className="bg-surface border border-white/10 rounded-xl p-5">
        <h2 className="font-semibold mb-3">Transcript-verified excerpts</h2>
        <ul className="space-y-2">
          {demo.validated_claims.map((claim, index) => (
            <li key={`${claim.topic}-${index}`} className="text-sm">
              <span className="text-accent">{claim.topic}</span>
              <p className="text-white/70 mt-1">{claim.evidence}</p>
            </li>
          ))}
        </ul>
        {demo.rejected_claims.length > 0 && (
          <p className="text-sm text-amber-300 mt-4">
            {demo.rejected_claims.length} claim(s) rejected:
            {demo.rejected_claims.map((claim) => (
              <span key={claim.index} className="block">
                Claim {claim.index + 1}: {claim.reason}
              </span>
            ))}
          </p>
        )}
      </section>
    </div>
  );
}
