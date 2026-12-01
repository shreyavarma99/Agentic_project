"""Deterministic investor-question selection and evidence validation."""

import re
from typing import Any, TypedDict


class PitchClaim(TypedDict):
    topic: str
    text: str
    evidence: str


REQUIRED_TOPICS = {
    "problem": "Customer problem",
    "solution": "Solution",
    "target_market": "Target market",
    "business_model": "Business model",
    "traction": "Traction",
    "competition": "Competitive advantage",
}

_QUESTIONS = {
    "problem": "What specific customer problem are you solving, and how do you know it matters to them?",
    "solution": "How does your product solve that problem better than the alternatives customers use today?",
    "target_market": "Who is your initial target customer, and how will you reach them?",
    "business_model": "How will this business generate revenue, and what will customers pay for?",
    "traction": "What evidence do you have that customers want this, and what result will you measure next?",
    "competition": "What is the strongest alternative customers have today, and why would they choose you instead?",
}

_NUMBER_PATTERN = re.compile(
    r"(?<![\w.])(?P<currency>[$€£]\s*)?(?P<value>\d[\d,]*(?:\.\d+)?)"
    r"(?P<unit>\s*(?:%|percent|x|k|m|b|thousand|million|billion))?(?![\w.])",
    re.IGNORECASE,
)
_NUMBER_WORD_PATTERN = re.compile(
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|"
    r"thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|"
    r"billion|percent)\b",
    re.IGNORECASE,
)


def _number_tokens(text: str) -> set[str]:
    tokens = set()
    for match in _NUMBER_PATTERN.finditer(text):
        currency = (match.group("currency") or "").replace(" ", "")
        value = match.group("value").replace(",", "")
        unit = (match.group("unit") or "").strip().casefold()
        tokens.add(f"{currency}{value}{unit}")
    tokens.update(word.casefold() for word in _NUMBER_WORD_PATTERN.findall(text))
    return tokens


def _excerpt_is_present(transcript: str, excerpt: str) -> bool:
    if excerpt in transcript:
        return True
    return _normalize_whitespace(excerpt) in _normalize_whitespace(transcript)


def _normalize_whitespace(text: str) -> str:
    return " ".join(text.split())


def build_investor_rehearsal(transcript: str, claims: Any) -> dict[str, Any]:
    """Keep only cited, numerically supported claims and question the first gap."""
    transcript = transcript if isinstance(transcript, str) else ""
    claims = claims if isinstance(claims, list) else []
    accepted_claims: list[PitchClaim] = []
    rejected_claims = []

    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            rejected_claims.append({"index": index, "reason": "Claim must be an object."})
            continue

        topic = claim.get("topic")
        text = claim.get("text")
        evidence = claim.get("evidence")
        if not isinstance(topic, str) or topic not in REQUIRED_TOPICS:
            reason = "Claim topic is not in the required pitch framework."
        elif not isinstance(text, str) or not text.strip():
            reason = "Claim text is missing."
        elif not isinstance(evidence, str) or not evidence.strip():
            reason = "Claim evidence is missing."
        elif not _excerpt_is_present(transcript, evidence.strip()):
            reason = "Cited excerpt does not occur in the transcript."
        elif _number_tokens(text) - _number_tokens(evidence):
            reason = "Claim contains a number that is not present in its cited excerpt."
        else:
            accepted_claims.append({
                "topic": topic,
                "text": text.strip(),
                "evidence": evidence.strip(),
            })
            continue

        rejected_claims.append({"index": index, "reason": reason})

    covered_topics = {claim["topic"] for claim in accepted_claims}
    missing_topics = [
        topic for topic in REQUIRED_TOPICS if topic not in covered_topics
    ]
    question_topic = missing_topics[0] if missing_topics else "competition"

    return {
        "topic": question_topic,
        "topic_label": REQUIRED_TOPICS[question_topic],
        "question": _QUESTIONS[question_topic],
        "missing_topics": missing_topics,
        "validated_claims": accepted_claims,
        "rejected_claims": rejected_claims,
    }
