"""Deterministic delivery events for the scorecard timeline.

Built from Whisper word timings plus a simple audio-energy check, so every marker
points at something measurable: a filler word, a long pause, a rushed stretch, or a
loud non-speech sound (often a cough, laugh, or bump; we can't tell which).
"""

import re

import numpy as np

SAMPLE_RATE = 16000

# Unambiguous fillers only. "like", "so", and "you know" are often real words,
# and Whisper's base model drops many "um"s, so a missing marker is not proof.
_FILLER = re.compile(
    r"^\W*(u+m+|u+h+m*|e+r+m+|e+h+|a+h+|h+m+|m{2,})\W*$", re.IGNORECASE
)

PAUSE_SECONDS = 2.0
PACE_WINDOW = 10.0
PACE_STEP = 5.0
FAST_WPM = 190
MIN_WINDOW_WORDS = 12

NOISE_FRAME = 0.05  # seconds per energy frame
NOISE_MIN, NOISE_MAX = 0.15, 2.0  # plausible cough/laugh length
NOISE_MARGIN = 0.25  # keep away from word edges


def _filler_events(words: list[dict]) -> list[dict]:
    return [
        {
            "type": "filler",
            "start": w["start"],
            "end": w["end"],
            "label": f'Filler word: "{w["word"].strip(" ,.!?")}"',
        }
        for w in words
        if _FILLER.match(w["word"].strip())
    ]


def _pause_events(words: list[dict]) -> list[dict]:
    events = []
    for prev, nxt in zip(words, words[1:]):
        gap = nxt["start"] - prev["end"]
        if gap >= PAUSE_SECONDS:
            events.append(
                {
                    "type": "pause",
                    "start": prev["end"],
                    "end": nxt["start"],
                    "label": f"{gap:.1f}s pause",
                }
            )
    return events


def _pace_events(words: list[dict], duration: float) -> list[dict]:
    """Flag 10-second windows spoken faster than FAST_WPM; merge overlaps."""
    events: list[dict] = []
    t = 0.0
    while t < duration:
        in_window = [w for w in words if t <= w["start"] < t + PACE_WINDOW]
        if len(in_window) >= MIN_WINDOW_WORDS:
            span = in_window[-1]["end"] - in_window[0]["start"]
            wpm = len(in_window) / max(span, 1.0) * 60
            if wpm >= FAST_WPM:
                start, end = in_window[0]["start"], in_window[-1]["end"]
                if events and start <= events[-1]["end"]:
                    events[-1]["end"] = max(events[-1]["end"], end)
                    events[-1]["wpm"] = max(events[-1]["wpm"], round(wpm))
                else:
                    events.append(
                        {"type": "fast", "start": start, "end": end, "wpm": round(wpm)}
                    )
        t += PACE_STEP
    for e in events:
        e["label"] = f"Rushing (~{e.pop('wpm')} words/min)"
    return events


def _noise_events(audio: np.ndarray, words: list[dict]) -> list[dict]:
    """Short loud bursts outside any spoken word."""
    hop = int(NOISE_FRAME * SAMPLE_RATE)
    n = len(audio) // hop
    if n == 0 or not words:
        return []
    rms = np.sqrt(np.mean(audio[: n * hop].reshape(n, hop) ** 2, axis=1))

    speech = np.zeros(n, dtype=bool)
    for w in words:
        a = max(0, int((w["start"] - NOISE_MARGIN) / NOISE_FRAME))
        b = min(n, int((w["end"] + NOISE_MARGIN) / NOISE_FRAME) + 1)
        speech[a:b] = True
    if not speech.any():
        return []
    # A burst must be as loud as typical speech and well above the room's noise floor.
    threshold = max(np.median(rms[speech]), np.percentile(rms, 20) * 4)
    loud = (rms >= threshold) & ~speech

    events = []
    i = 0
    while i < n:
        if not loud[i]:
            i += 1
            continue
        j = i
        while j < n and loud[j]:
            j += 1
        length = (j - i) * NOISE_FRAME
        if NOISE_MIN <= length <= NOISE_MAX:
            events.append(
                {
                    "type": "noise",
                    "start": round(i * NOISE_FRAME, 2),
                    "end": round(j * NOISE_FRAME, 2),
                    "label": "Non-speech sound (cough, laugh, or noise)",
                }
            )
        i = j
    return events


def delivery_timeline(words: list[dict], audio: np.ndarray | None) -> dict:
    duration = len(audio) / SAMPLE_RATE if audio is not None else 0.0
    if words:
        duration = max(duration, words[-1]["end"])
    events = (
        _filler_events(words)
        + _pause_events(words)
        + _pace_events(words, duration)
        + (_noise_events(audio, words) if audio is not None else [])
    )
    for e in events:
        e["start"] = round(float(e["start"]), 2)
        e["end"] = round(float(e["end"]), 2)
    events.sort(key=lambda e: e["start"])
    return {"duration": round(duration, 2), "events": events}
