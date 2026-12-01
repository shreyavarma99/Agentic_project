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


# Conservative coverage rules: not detected does not prove absence.
_TOPIC_PATTERNS = {
    "problem": r"\b(problem|struggle|waste|difficulty|pain|lack)\w*\b",
    "solution": r"\b(our (app|product|platform)|\w+ shows|we (build|offer|provide)|solution)\b",
    "target_market": r"\b(target|customers? are|designed for|serve)\w*\b",
    "business_model": r"\b(charge|subscription|revenue|pay|pricing|sell|commission)\w*\b",
    "traction": r"\b(tried|pilot|users|signed up|paying customers|tested)\b",
    "competition": r"\b(competitor|unlike|alternative|compared|differentiat)\w*\b",
}


def extract_claims(transcript: str) -> list[PitchClaim]:
    """Offline fallback: extract exact sentences matching explicit topic rules."""
    claims = []
    for match in re.finditer(r".+?(?:[.!?](?=\s|$)|\n|$)", transcript, re.DOTALL):
        sentence = match.group().strip()
        for topic, pattern in _TOPIC_PATTERNS.items():
            if re.search(pattern, sentence, re.IGNORECASE):
                claims.append({"topic": topic, "text": sentence, "evidence": sentence})
    return claims


def build_investor_rehearsal(transcript: str, claims: Any) -> dict[str, Any]:
    """Keep only cited, numerically supported claims and question the first gap."""
    transcript = transcript if isinstance(transcript, str) else ""
    claims = claims if isinstance(claims, list) else []
    accepted_claims: list[PitchClaim] = []
    rejected_claims = []

    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            rejected_claims.append(
                {"index": index, "reason": "Claim must be an object."}
            )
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
        elif evidence.strip() not in transcript:
            reason = "Cited excerpt does not occur in the transcript."
        elif _number_tokens(text) - _number_tokens(evidence):
            reason = "Claim contains a number that is not present in its cited excerpt."
        elif text.strip() not in evidence.strip():
            reason = "Claim text must be an exact excerpt of evidence; paraphrases need human review."
        elif not re.search(_TOPIC_PATTERNS[topic], evidence, re.IGNORECASE):
            reason = "Cited excerpt does not match the topic coverage rule."
        else:
            accepted_claims.append(
                {
                    "topic": topic,
                    "text": text.strip(),
                    "evidence": evidence.strip(),
                }
            )
            continue

        rejected_claims.append({"index": index, "reason": reason})

    covered_topics = {claim["topic"] for claim in accepted_claims}
    missing_topics = [topic for topic in REQUIRED_TOPICS if topic not in covered_topics]
    question_topic = missing_topics[0] if missing_topics else "competition"

    return {
        "schema_version": 1,
        "coverage": [
            {
                "topic": topic,
                "label": label,
                "status": "detected" if topic in covered_topics else "not_detected",
                "evidence": [
                    c["evidence"] for c in accepted_claims if c["topic"] == topic
                ],
            }
            for topic, label in REQUIRED_TOPICS.items()
        ],
        "selection_reason": (
            "First topic without validated evidence in framework priority order."
            if missing_topics
            else "All framework topics detected; probe competitive advantage."
        ),
        "topic": question_topic,
        "topic_label": REQUIRED_TOPICS[question_topic],
        "question": _QUESTIONS[question_topic],
        "missing_topics": missing_topics,
        "validated_claims": accepted_claims,
        "rejected_claims": rejected_claims,
    }
