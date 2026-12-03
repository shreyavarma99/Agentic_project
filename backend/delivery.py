"""Deterministic delivery events for the scorecard timeline.

Built from Whisper word timings plus acoustic checks on the audio itself, so every
marker points at something measurable: a filler ("um"/"uh"), a long silence, a
rushed stretch, or a cough-like noise burst.

Whisper is good at words and bad at disfluencies: it drops some fillers, gives
others the wrong time (or zero length), and sometimes skips repeated words. So
the audio has the final say wherever the two disagree:
  - A filler Whisper heard is snapped onto the voiced sound actually near it.
  - A short voiced hum between words that Whisper skipped is still a filler.
  - A "pause" must actually be quiet, not just a gap in Whisper's word list.
  - A cough is a loud, pitchless, broadband burst, found even when Whisper
    absorbed it into an "uh".
"""

import re

import numpy as np

SAMPLE_RATE = 16000

# Unambiguous fillers only. "like", "so", and "you know" are often real words.
_FILLER = re.compile(
    r"^\W*(u+m+|u+h+m*|e+r+m+|e+h+|a+h+|h+m+|m{2,})\W*$", re.IGNORECASE
)

PAUSE_SECONDS = 2.0
PACE_WINDOW = 10.0
PACE_STEP = 5.0
FAST_WPM = 190
MIN_WINDOW_WORDS = 12

FRAME = 0.02  # seconds per analysis frame
HOP = int(FRAME * SAMPLE_RATE)
PITCH_MIN_HZ, PITCH_MAX_HZ = 70, 400

# A sound "group" is active audio with no quiet gap longer than this inside it.
GROUP_GAP = 0.2
# A lone "um" or cough is short. Longer active stretches outside the words are
# speech Whisper skipped, and we leave them unmarked rather than guess.
GROUP_MIN, GROUP_MAX = 0.15, 1.2
WORD_MARGIN = 0.1  # how close to a real word a group may start or end
SNAP_DISTANCE = 0.5  # how far a Whisper filler may be from its actual sound

# An "um" is a voiced hum: strongly periodic at a speaking pitch.
VOICED_PERIODICITY = 0.5
# A cough is noisy (no pitch), spread evenly across frequencies, and loud.
COUGH_PERIODICITY = 0.35
COUGH_FLATNESS = 0.2
COUGH_MIN_SECONDS = 0.1


def _is_filler(word: str) -> bool:
    return bool(_FILLER.match(word.strip()))


# --- acoustic features --------------------------------------------------------


def _periodicity(chunk: np.ndarray) -> float:
    """Peak normalized autocorrelation in the human pitch range (0 = noise, 1 = pure tone)."""
    x = chunk - chunk.mean()
    energy = float(np.dot(x, x))
    if energy <= 1e-10:
        return 0.0
    lo = SAMPLE_RATE // PITCH_MAX_HZ
    hi = min(len(x) - 1, SAMPLE_RATE // PITCH_MIN_HZ)
    if hi <= lo:
        return 0.0
    spec = np.fft.rfft(x, n=2 * len(x))
    ac = np.fft.irfft(spec * np.conj(spec))[: len(x)]
    return float(ac[lo : hi + 1].max() / energy)


class _Features:
    """Per-frame loudness, pitch strength, and spectral flatness for the whole clip."""

    def __init__(self, audio: np.ndarray):
        self.n = len(audio) // HOP
        frames = audio[: self.n * HOP].reshape(self.n, HOP)
        self.rms = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1))

        # Pitch strength over a 50 ms window starting at each frame (covers 70 Hz).
        win = int(0.05 * SAMPLE_RATE)
        padded = np.pad(audio, (0, win))
        self.periodicity = np.array(
            [_periodicity(padded[i * HOP : i * HOP + win]) for i in range(self.n)]
        )

        # Spectral flatness in 300 Hz - 4 kHz: near 1 for noise, near 0 for tones.
        nfft = 512
        padded = np.pad(audio, (0, nfft))
        idx = np.arange(self.n)[:, None] * HOP + np.arange(nfft)[None, :]
        power = np.abs(np.fft.rfft(padded[idx] * np.hanning(nfft), axis=1)) ** 2
        freqs = np.fft.rfftfreq(nfft, 1 / SAMPLE_RATE)
        band = power[:, (freqs >= 300) & (freqs <= 4000)] + 1e-12
        self.flatness = np.exp(np.log(band).mean(axis=1)) / band.mean(axis=1)

    def frame(self, t: float) -> int:
        return int(np.clip(round(t / FRAME), 0, self.n))


def _mask(n: int, spans, margin: float = 0.0) -> np.ndarray:
    m = np.zeros(n, dtype=bool)
    for start, end in spans:
        a = max(0, int((start - margin) / FRAME))
        b = min(n, int(np.ceil((end + margin) / FRAME)))
        m[a:b] = True
    return m


def _runs(mask: np.ndarray, max_gap: int = 0) -> list[tuple[int, int]]:
    """[start, end) frame runs of True, bridging False gaps up to max_gap frames."""
    runs: list[tuple[int, int]] = []
    i, n = 0, len(mask)
    while i < n:
        if not mask[i]:
            i += 1
            continue
        j = i
        while j < n and mask[j]:
            j += 1
        if runs and i - runs[-1][1] <= max_gap:
            runs[-1] = (runs[-1][0], j)
        else:
            runs.append((i, j))
        i = j
    return runs


# --- events -------------------------------------------------------------------


def _filler_word_events(words: list[dict]) -> list[dict]:
    return [
        {
            "type": "filler",
            "start": w["start"],
            "end": max(w["end"], w["start"] + 0.15),
            "label": f'Filler word: "{w["word"].strip(" ,.!?")}"',
        }
        for w in words
        if _is_filler(w["word"])
    ]


def _pause_events(words: list[dict], feats: "_Features | None", quiet) -> list[dict]:
    events = []
    for prev, nxt in zip(words, words[1:]):
        if nxt["start"] - prev["end"] < PAUSE_SECONDS:
            continue
        spans = [(prev["end"], nxt["start"])]
        if feats is not None:
            # Whisper sometimes skips words; only truly quiet stretches are pauses.
            a, b = feats.frame(prev["end"]), feats.frame(nxt["start"])
            spans = [
                ((a + s) * FRAME, (a + e) * FRAME)
                for s, e in _runs(quiet[a:b], max_gap=int(0.1 / FRAME))
            ]
        for start, end in spans:
            if end - start >= PAUSE_SECONDS:
                events.append(
                    {
                        "type": "pause",
                        "start": start,
                        "end": end,
                        "label": f"{end - start:.1f}s pause",
                    }
                )
    return events


def _pace_events(words: list[dict], duration: float) -> list[dict]:
    """Flag 10-second windows spoken faster than FAST_WPM; merge overlaps.

    Only real words count: fillers are flagged separately, and Whisper's word
    pieces without a leading space ("3" + ".15") are one word.
    """
    spoken = [
        w
        for i, w in enumerate(words)
        if not _is_filler(w["word"]) and (i == 0 or w["word"][:1].isspace())
    ]
    events: list[dict] = []
    t = 0.0
    while t < duration:
        in_window = [w for w in spoken if t <= w["start"] < t + PACE_WINDOW]
        if len(in_window) >= MIN_WINDOW_WORDS:
            span = min(PACE_WINDOW, max(duration - t, 1.0))
            wpm = len(in_window) / span * 60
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


def _sound_events(
    feats: _Features, words: list[dict], loud: np.ndarray, fillers: list[dict]
) -> list[dict]:
    """Classify short sound groups that aren't real words: hums are fillers, noise is a cough.

    Updates `fillers` in place when a Whisper filler is snapped onto its real sound.
    """
    content = [(w["start"], w["end"]) for w in words if not _is_filler(w["word"])]
    near_word = _mask(feats.n, content, WORD_MARGIN)
    events = []
    for a, b in _runs(loud, max_gap=int(GROUP_GAP / FRAME)):
        length = (b - a) * FRAME
        if not (GROUP_MIN <= length <= GROUP_MAX) or near_word[a:b].any():
            continue
        start, end = a * FRAME, b * FRAME

        # Cough: a sustained loud, pitchless, broadband stretch inside the group.
        noisy = (
            loud[a:b]
            & (feats.periodicity[a:b] < COUGH_PERIODICITY)
            & (feats.flatness[a:b] >= COUGH_FLATNESS)
        )
        cough = [r for r in _runs(noisy, max_gap=1) if (r[1] - r[0]) * FRAME >= COUGH_MIN_SECONDS]
        if cough:
            cs, ce = a + cough[0][0], a + cough[-1][1]
            events.append(
                {
                    "type": "noise",
                    "start": cs * FRAME,
                    "end": ce * FRAME,
                    "label": "Cough or noise burst",
                }
            )

        voiced = loud[a:b] & (feats.periodicity[a:b] >= VOICED_PERIODICITY)
        if voiced.sum() * FRAME < GROUP_MIN:
            continue
        vs, ve = (a + r for r in (np.argmax(voiced), len(voiced) - np.argmax(voiced[::-1])))
        v_start, v_end = vs * FRAME, ve * FRAME

        # The same "um" Whisper heard (perhaps at the wrong time)? Snap, don't duplicate.
        nearest = min(
            (f for f in fillers if not f.get("_snapped")),
            key=lambda f: abs((f["start"] + f["end"]) / 2 - (v_start + v_end) / 2),
            default=None,
        )
        if nearest is not None and (
            nearest["start"] - SNAP_DISTANCE <= v_end
            and v_start <= nearest["end"] + SNAP_DISTANCE
        ):
            nearest.update(start=v_start, end=v_end, _snapped=True)
            continue
        events.append(
            {
                "type": "filler",
                "start": v_start,
                "end": v_end,
                "label": 'Filler sound (likely "um" or "uh")',
            }
        )
    for f in fillers:
        f.pop("_snapped", None)
    return events


def delivery_timeline(words: list[dict], audio: np.ndarray | None) -> dict:
    duration = len(audio) / SAMPLE_RATE if audio is not None else 0.0
    if words:
        duration = max(duration, words[-1]["end"])

    fillers = _filler_word_events(words)
    feats = quiet = None
    sounds: list[dict] = []
    if audio is not None and len(audio) >= HOP and words:
        feats = _Features(audio)
        speech = _mask(feats.n, [(w["start"], w["end"]) for w in words])
        speech_level = (
            float(np.median(feats.rms[speech])) if speech.any() else float(feats.rms.max())
        )
        floor = float(np.percentile(feats.rms, 10))
        # "Loud" = a voice-level sound; "quiet" = near the room's background level.
        loud = feats.rms >= max(speech_level * 0.5, floor * 4)
        quiet = feats.rms < max(speech_level * 0.15, floor * 2.5)
        sounds = _sound_events(feats, words, loud, fillers)

    events = (
        fillers
        + sounds
        + _pause_events(words, feats, quiet)
        + _pace_events(words, duration)
    )
    for e in events:
        e["start"] = round(float(e["start"]), 2)
        e["end"] = round(float(e["end"]), 2)
    events.sort(key=lambda e: (e["start"], e["type"]))
    return {"duration": round(duration, 2), "events": events}
