import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { DemoInvestorRehearsal, getDemoInvestorQuestion } from "../api";

export default function DemoPage() {
  const [demo, setDemo] = useState<DemoInvestorRehearsal | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getDemoInvestorQuestion()
      .then(setDemo)
      .catch((reason: Error) => setError(reason.message));
  }, []);

  if (error) return <p className="text-red-400">{error}</p>;
  if (!demo) return <p className="text-white/50">Loading recorded pitch example...</p>;

  return (
    <div>
      <Link to="/" className="text-sm text-accent hover:underline">Back to upload</Link>
      <h1 className="text-2xl font-bold mt-4 mb-2">Recorded investor-question demo</h1>
      <p className="text-sm text-white/50 mb-6">
        Replays a saved structured-analysis fixture; no Gemini API key or live model call is needed.
      </p>

      <section className="bg-surface border border-white/10 rounded-xl p-5 mb-4">
        <h2 className="font-semibold mb-2">Pitch transcript</h2>
        <p className="text-white/70 leading-relaxed">{demo.transcript}</p>
      </section>

      <section className="bg-surface border border-accent/30 rounded-xl p-5 mb-4">
        <p className="text-xs uppercase tracking-wide text-accent mb-2">{demo.topic_label}</p>
        <h2 className="text-lg font-semibold">{demo.question}</h2>
        <p className="text-sm text-white/50 mt-2">
          Missing topics: {demo.missing_topics.join(", ")}
        </p>
      </section>

      <section className="bg-surface border border-white/10 rounded-xl p-5">
        <h2 className="font-semibold mb-3">Verified evidence</h2>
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
            {demo.rejected_claims.length} unsupported claim(s) were rejected by validation.
          </p>
        )}
      </section>
    </div>
  );
}
