import { useEffect, useRef, useState } from "react";
import { askPitch } from "../api";

type Message = { role: "user" | "ai"; text: string };

const SUGGESTIONS = [
  "Where did I lose clarity?",
  "What would a judge ask me after this?",
  "How could I explain my product in one sentence?",
  "Who are my likely competitors?",
];

export default function ChatPanel({
  sessionId,
  history = [],
}: {
  sessionId: string;
  history?: { question: string; answer: string }[];
}) {
  const [messages, setMessages] = useState<Message[]>(() =>
    history.flatMap((t) => [
      { role: "user" as const, text: t.question },
      { role: "ai" as const, text: t.answer },
    ]),
  );
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, loading]);

  async function send(question: string) {
    if (!question.trim() || loading) return;
    setMessages((m) => [...m, { role: "user", text: question }]);
    setInput("");
    setLoading(true);
    try {
      const { answer } = await askPitch(sessionId, question);
      setMessages((m) => [...m, { role: "ai", text: answer }]);
    } catch (e) {
      const detail = e instanceof Error ? e.message : "";
      setMessages((m) => [
        ...m,
        { role: "ai", text: `Sorry, something went wrong answering that. ${detail}`.trim() },
      ]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="bg-surface border border-white/10 rounded-xl p-5 flex flex-col h-full">
      <h3 className="font-semibold">Ask about your pitch</h3>
      <p className="text-sm text-white/50 mb-4">
        Ask anything about your pitch or your product: delivery, positioning, market, likely
        questions, next steps.
      </p>

      {messages.length === 0 && (
        <div className="flex flex-wrap gap-2 mb-4">
          {SUGGESTIONS.map((s) => (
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

      <div ref={scrollRef} className="flex-1 overflow-y-auto space-y-3 mb-3 min-h-[120px]">
        {messages.map((m, i) => (
          <div key={i} className={m.role === "user" ? "text-right" : ""}>
            <span
              className={`inline-block rounded-lg px-3 py-2 text-sm max-w-[85%] whitespace-pre-wrap text-left ${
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
          placeholder="Ask about your pitch or product..."
          maxLength={4000}
          className="flex-1 bg-bg border border-white/15 rounded-lg px-3 py-2 text-sm outline-none focus:border-accent"
        />
        <button
          onClick={() => send(input)}
          disabled={loading || !input.trim()}
          className="bg-accent px-4 py-2 rounded-lg text-sm font-medium hover:opacity-90 disabled:opacity-40"
        >
          Send
        </button>
      </div>
    </div>
  );
}
