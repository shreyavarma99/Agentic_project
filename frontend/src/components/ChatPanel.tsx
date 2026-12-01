import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { askPitch, getInvestorQuestion, InvestorRehearsal } from "../api";

export default function ChatPanel({ sessionId }: { sessionId: string }) {
  const [messages, setMessages] = useState<{ role: "user" | "ai"; text: string }[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [investorQuestion, setInvestorQuestion] = useState<InvestorRehearsal | null>(null);
  const [questionError, setQuestionError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setInvestorQuestion(null);
    setQuestionError(null);
    getInvestorQuestion(sessionId)
      .then((result) => {
        if (active) setInvestorQuestion(result);
      })
      .catch((error: Error) => {
        if (active) setQuestionError(error.message);
      });
    return () => {
      active = false;
    };
  }, [sessionId]);

  const suggestions = [
    "What would a Google engineer ask me here?",
    "Where did I lose clarity?",
    "Rewrite my opening line",
  ];

  async function send(question: string) {
    if (!question.trim()) return;
    setMessages((m) => [...m, { role: "user", text: question }]);
    setInput("");
    setLoading(true);
    try {
      const { answer } = await askPitch(sessionId, question);
      setMessages((m) => [...m, { role: "ai", text: answer }]);
    } catch {
      setMessages((m) => [...m, { role: "ai", text: "Sorry, something went wrong answering that." }]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="bg-surface border border-white/10 rounded-xl p-5 flex flex-col h-full">
      <div className="flex items-center justify-between mb-3">
        <h3 className="font-semibold">Investor rehearsal</h3>
        <Link
          to={`/results/${sessionId}/interview`}
          className="bg-accent px-4 py-2 rounded-lg text-sm font-medium hover:opacity-90"
        >
          Start mock interview →
        </Link>
      </div>

      <section className="rounded-lg border border-accent/30 bg-accent/5 p-3 mb-4">
        <p className="text-xs uppercase tracking-wide text-accent mb-1">
          {investorQuestion ? investorQuestion.topic_label : "Pitch-grounded question"}
        </p>
        {investorQuestion ? (
          <>
            <p className="text-sm text-white/90">{investorQuestion.question}</p>
            <div className="mt-2 space-y-1">
              {investorQuestion.validated_claims.map((claim, index) => (
                <blockquote key={`${claim.topic}-${index}`} className="text-xs text-white/50 border-l border-white/20 pl-2">
                  {claim.evidence}
                </blockquote>
              ))}
              {investorQuestion.rejected_claims.length > 0 && (
                <p className="text-xs text-amber-300">
                  {investorQuestion.rejected_claims.length} unsupported claim(s) excluded.
                </p>
              )}
            </div>
          </>
        ) : questionError ? (
          <p className="text-xs text-amber-300">{questionError}</p>
        ) : (
          <p className="text-sm text-white/50">Selecting a question from the pitch...</p>
        )}
      </section>

      <h4 className="font-semibold mb-3">Ask my pitch</h4>

      {messages.length === 0 && (
        <div className="flex flex-wrap gap-2 mb-4">
          {suggestions.map((s) => (
            <button
              key={s}
              onClick={() => send(s)}
              className="text-xs px-3 py-1.5 rounded-full border border-white/15 text-white/60 hover:border-accent hover:text-accent transition-colors"
            >
              {s}
            </button>
          ))}
        </div>
      )}

      <div className="flex-1 overflow-y-auto space-y-3 mb-3 min-h-[120px]">
        {messages.map((m, i) => (
          <div key={i} className={m.role === "user" ? "text-right" : ""}>
            <span
              className={`inline-block rounded-lg px-3 py-2 text-sm max-w-[85%] ${
                m.role === "user" ? "bg-accent text-white" : "bg-white/5 text-white/80"
              }`}
            >
              {m.text}
            </span>
          </div>
        ))}
        {loading && <p className="text-white/40 text-sm">Thinking...</p>}
      </div>

      <div className="flex gap-2">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send(input)}
          placeholder="Ask about your pitch..."
          className="flex-1 bg-bg border border-white/15 rounded-lg px-3 py-2 text-sm outline-none focus:border-accent"
        />
        <button
          onClick={() => send(input)}
          className="bg-accent px-4 py-2 rounded-lg text-sm font-medium hover:opacity-90"
        >
          Send
        </button>
      </div>
    </div>
  );
}
