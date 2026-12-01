"""Deterministic delivery metrics for mock-interview answers."""

import re

_FILLER_PATTERN = re.compile(
    r"\b(?:um+|uh+|er+|ah+|hmm+|you know|i mean|kind of|sort of|basically|actually|literally)\b",
    re.IGNORECASE,
)


def answer_metrics(answer: str, mode: str, seconds: float | None) -> dict:
    words = re.findall(r"[\w'’-]+", answer)
    fillers = [m.group().lower() for m in _FILLER_PATTERN.finditer(answer)]
    metrics: dict = {
        "mode": mode,
        "word_count": len(words),
        "filler_count": len(fillers),
        "fillers": sorted(set(fillers)),
    }
    if mode == "voice" and seconds and seconds > 0:
        metrics["seconds"] = round(seconds)
        metrics["words_per_minute"] = round(len(words) / (seconds / 60))
    return metrics
