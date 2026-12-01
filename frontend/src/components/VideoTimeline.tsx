import { RefObject, useEffect, useMemo, useState } from "react";
import type { Axis, DeliveryTimeline } from "../api";

type Category = "coach" | "filler" | "pause" | "fast" | "noise";

interface Marker {
  id: string;
  category: Category;
  start: number;
  end: number;
  title: string;
  detail?: string;
}

const CATEGORIES: Record<Category, { label: string; dot: string; band: string; text: string }> = {
  coach: { label: "Coach notes", dot: "bg-accent", band: "bg-accent/40", text: "text-accent" },
  filler: { label: "Filler words", dot: "bg-yellow-400", band: "bg-yellow-400/40", text: "text-yellow-300" },
  noise: { label: "Coughs & noises", dot: "bg-red-400", band: "bg-red-400/40", text: "text-red-300" },
  pause: { label: "Long pauses", dot: "bg-sky-400", band: "bg-sky-400/40", text: "text-sky-300" },
  fast: { label: "Rushing", dot: "bg-orange-400", band: "bg-orange-400/40", text: "text-orange-300" },
};
const ORDER: Category[] = ["coach", "filler", "noise", "pause", "fast"];

export function clock(seconds: number) {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export default function VideoTimeline({
  src,
  axes,
  timeline,
  timelineStatus,
  videoRef,
  onSeek,
}: {
  src: string;
  axes: Axis[];
  timeline: DeliveryTimeline | null;
  timelineStatus: "loading" | "ready" | "error";
  videoRef: RefObject<HTMLVideoElement>;
  onSeek: (seconds: number) => void;
}) {
  const [duration, setDuration] = useState(timeline?.duration ?? 0);
  const [current, setCurrent] = useState(0);
  const [hidden, setHidden] = useState<Set<Category>>(new Set());
  const [selected, setSelected] = useState<Marker | null>(null);
  const [videoError, setVideoError] = useState(false);

  useEffect(() => {
    if (!duration && timeline?.duration) setDuration(timeline.duration);
  }, [timeline, duration]);

  const markers = useMemo<Marker[]>(() => {
    const coach = axes.flatMap((axis) =>
      axis.critiques.map((c, i) => ({
        id: `coach-${axis.name}-${i}`,
        category: "coach" as const,
        start: c.timestamp_seconds,
        end: c.timestamp_seconds,
        title: axis.name,
        detail: c.note,
      })),
    );
    const delivery = (timeline?.events ?? []).map((e, i) => ({
      id: `${e.type}-${i}`,
      category: e.type as Category,
      start: e.start,
      end: e.end,
      title: e.label,
    }));
    return [...coach, ...delivery].sort((a, b) => a.start - b.start);
  }, [axes, timeline]);

  const counts = useMemo(() => {
    const c: Record<Category, number> = { coach: 0, filler: 0, noise: 0, pause: 0, fast: 0 };
    markers.forEach((m) => c[m.category]++);
    return c;
  }, [markers]);

  const visible = markers.filter((m) => !hidden.has(m.category));
  const total = duration || timeline?.duration || Math.max(1, ...markers.map((m) => m.end));
  const pct = (t: number) => `${Math.min(100, Math.max(0, (t / total) * 100))}%`;

  function toggle(category: Category) {
    setHidden((h) => {
      const next = new Set(h);
      if (next.has(category)) next.delete(category);
      else next.add(category);
      return next;
    });
  }

  function choose(marker: Marker) {
    setSelected(marker);
    onSeek(Math.max(0, marker.start - (marker.category === "coach" ? 1 : 0.5)));
  }

  function seekFromBar(e: React.MouseEvent<HTMLDivElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    onSeek(((e.clientX - rect.left) / rect.width) * total);
  }

  const lane = (cats: Category[]) =>
    visible.filter((m) => cats.includes(m.category));

  return (
    <section className="bg-surface border border-white/10 rounded-xl p-5 mb-8">
      {videoError ? (
        <p className="text-sm text-white/50 mb-4">The video for this pitch isn't available.</p>
      ) : (
        <video
          ref={videoRef}
          src={src}
          controls
          preload="metadata"
          onLoadedMetadata={(e) => setDuration(e.currentTarget.duration || 0)}
          onTimeUpdate={(e) => setCurrent(e.currentTarget.currentTime)}
          onError={() => setVideoError(true)}
          className="w-full max-h-[420px] rounded-lg bg-black mb-5"
        />
      )}

      <div className="flex items-center justify-between text-xs text-white/40 mb-1">
        <span>Coach notes</span>
        <span className="tabular-nums">
          {clock(current)} / {clock(total)}
        </span>
      </div>
      <Lane markers={lane(["coach"])} pct={pct} total={total} current={current} selected={selected} onPick={choose} onBar={seekFromBar} />
      <div className="text-xs text-white/40 mt-3 mb-1">Delivery</div>
      <Lane markers={lane(["filler", "noise", "pause", "fast"])} pct={pct} total={total} current={current} selected={selected} onPick={choose} onBar={seekFromBar} />
      {timelineStatus === "loading" && (
        <p className="text-xs text-white/40 mt-2">
          Listening for filler words, pauses, and noises… (about 30 seconds the first time)
        </p>
      )}
      {timelineStatus === "error" && (
        <p className="text-xs text-amber-300 mt-2">Delivery markers couldn't be loaded.</p>
      )}

      <div className="flex flex-wrap gap-2 mt-4">
        {ORDER.map((c) => (
          <button
            key={c}
            onClick={() => toggle(c)}
            className={`flex items-center gap-2 text-xs rounded-full border px-3 py-1 transition-opacity ${
              hidden.has(c) ? "border-white/10 opacity-40" : "border-white/20"
            }`}
          >
            <span className={`h-2.5 w-2.5 rounded-full ${CATEGORIES[c].dot}`} />
            {CATEGORIES[c].label} ({counts[c]})
          </button>
        ))}
      </div>

      {selected && (
        <div className="mt-4 rounded-lg border border-white/10 bg-bg p-3 text-sm">
          <p className={`font-medium ${CATEGORIES[selected.category].text}`}>
            {clock(selected.start)}
            {selected.end - selected.start >= 1 && `–${clock(selected.end)}`} · {selected.title}
          </p>
          {selected.detail && <p className="text-white/70 mt-1">{selected.detail}</p>}
        </div>
      )}

      {timelineStatus === "ready" && counts.filler === 0 && (
        <p className="text-xs text-white/30 mt-3">
          No filler words found. The speech model sometimes misses quiet "um"s, so a clean
          result isn't a guarantee.
        </p>
      )}
    </section>
  );
}

function Lane({
  markers,
  pct,
  total,
  current,
  selected,
  onPick,
  onBar,
}: {
  markers: Marker[];
  pct: (t: number) => string;
  total: number;
  current: number;
  selected: Marker | null;
  onPick: (m: Marker) => void;
  onBar: (e: React.MouseEvent<HTMLDivElement>) => void;
}) {
  return (
    <div className="relative h-7 rounded-md bg-white/5 cursor-pointer" onClick={onBar}>
      <div className="absolute inset-y-0 left-0 bg-white/10 rounded-l-md" style={{ width: pct(current) }} />
      {markers.map((m) => {
        const style = CATEGORIES[m.category];
        const isRange = m.end - m.start >= 1;
        const isSelected = selected?.id === m.id;
        return (
          <button
            key={m.id}
            title={`${clock(m.start)} · ${m.title}${m.detail ? ` — ${m.detail}` : ""}`}
            onClick={(e) => {
              e.stopPropagation();
              onPick(m);
            }}
            className={`absolute top-1/2 -translate-y-1/2 rounded-full transition-transform hover:scale-125 ${
              isRange ? `h-3 ${style.band}` : `h-3.5 w-3.5 -ml-[7px] ${style.dot} ring-2 ring-surface`
            } ${isSelected ? "scale-125 ring-white" : ""}`}
            style={{
              left: pct(m.start),
              width: isRange ? `max(6px, ${(((m.end - m.start) / total) * 100).toFixed(2)}%)` : undefined,
            }}
          />
        );
      })}
      <div className="absolute inset-y-0 w-0.5 bg-white/70" style={{ left: pct(current) }} />
    </div>
  );
}
