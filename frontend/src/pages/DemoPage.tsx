import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  DemoInvestorRehearsal,
  DemoFixture,
  getDemoInvestorQuestion,
  analyzeTranscript,
} from "../api";

export default function DemoPage() {
  const [demo, setDemo] = useState<DemoInvestorRehearsal | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [transcript, setTranscript] = useState("");
  const [loading, setLoading] = useState(false);
  const [fixture, setFixture] = useState<DemoFixture>("synthetic");
  const [fixtureLoading, setFixtureLoading] = useState(true);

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
    let active = true;
    setFixtureLoading(true);
    setDemo(null);
    setError(null);
    getDemoInvestorQuestion(fixture)
      .then((result) => {
        if (!active) return;
        setDemo(result);
        setTranscript(result.transcript);
      })
      .catch((reason: Error) => {
        if (active) setError(reason.message);
      })
      .finally(() => {
        if (active) setFixtureLoading(false);
      });
    return () => {
      active = false;
    };
  }, [fixture]);

  return (
    <div>
      <Link to="/" className="text-sm text-accent hover:underline">
        Back to upload
      </Link>
      <h1 className="text-2xl font-bold mt-4 mb-2">
        PitchLab transcript rehearsal
      </h1>
      <p className="text-sm text-white/50 mb-6">
        Replay synthetic test data or a captured Gemini analysis. Neither replay
        calls Gemini, MongoDB, or storage. You can also analyze typed text using
        the rule-based fallback.
      </p>
      <label htmlFor="fixture" className="block font-semibold mb-2">
        Replay example
      </label>
      <select
        id="fixture"
        value={fixture}
        disabled={loading}
        onChange={(event) => setFixture(event.target.value as DemoFixture)}
        className="bg-bg border border-white/20 rounded p-3 mb-4"
      >
        <option value="synthetic">Synthetic adversarial test data</option>
        <option value="recorded">Recorded Gemini analysis — StudySpot</option>
      </select>
      {fixtureLoading && <p role="status">Loading pitch fixture...</p>}
      {error && (
        <p role="alert" className="text-red-400 mt-2">
          {error}
        </p>
      )}
      {demo && (
        <>
          <p className="text-sm text-accent mb-4">
            {demo.provenance?.kind === "recorded"
              ? `Recorded Gemini data · ${demo.provenance.model} · captured ${demo.provenance.captured_at}. ${demo.provenance.source}`
              : demo.provenance?.kind === "synthetic"
                ? "Synthetic test data: hand-authored, with three deliberately invalid claims. Not a recorded model response."
                : "Typed transcript: rule-based extraction. No Gemini analysis was performed."}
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
              disabled={loading || fixtureLoading || !transcript.trim()}
              className="bg-accent rounded px-4 py-2 mt-2 disabled:opacity-50"
            >
              {loading ? "Analyzing..." : "Analyze transcript"}
            </button>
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
            {demo.selection_reason} Topic detection uses conservative keyword
            rules and may miss meaning or negation.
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
            <p className="text-sm text-white/60 mb-3">
              {demo.validated_claims.length} validated claims ·{" "}
              {demo.rejected_claims.length} rejected claims
            </p>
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
        </>
      )}
    </div>
  );
}
