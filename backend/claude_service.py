"""
Wraps all model calls for pitch analysis.

Claude does not accept audio or video, so an uploaded pitch video is handled in two
local steps before Claude sees it:
  1. faster-whisper transcribes the audio into timestamped segments.
  2. PyAV samples evenly spaced frames, which go to Claude as images so it can
     judge the slides and on-screen visuals.
A slide PDF is sent to Claude directly as a document block.
"""

import base64
import io
import json
import os
import tempfile

import anthropic
from delivery import delivery_timeline
from pitch_questions import REQUIRED_TOPICS

MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5")
# Pitches use "small": it hears far more "um"s and repeated words than "base",
# which the delivery timeline depends on. It is slower (~1x real time on CPU), so
# short interview answers keep the faster "base" model.
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "small")
ANSWER_WHISPER_MODEL = os.environ.get("ANSWER_WHISPER_MODEL", "base")
FRAME_COUNT = 12  # frames sampled across the whole video
FILLER_PROMPT = "Umm, so, uh, let me think. Hmm, okay. Um, here's, uh, what we built."
FRAME_MAX_WIDTH = 1024
FALLBACK_BETA = "server-side-fallback-2026-07-01"

_client = None
_whisper: dict = {}


def get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError("ANTHROPIC_API_KEY environment variable is not set.")
        _client = anthropic.Anthropic()
    return _client


def _get_whisper(name: str = WHISPER_MODEL):
    if name not in _whisper:
        from faster_whisper import WhisperModel  # heavy import; load on first use

        _whisper[name] = WhisperModel(name, device="cpu", compute_type="int8")
    return _whisper[name]


SCORECARD_SCHEMA = {
    "type": "object",
    "properties": {
        "claims": {
            "type": "array",
            "description": "Only factual claims directly stated in the pitch.",
            "items": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "enum": list(REQUIRED_TOPICS)},
                    "text": {
                        "type": "string",
                        "description": "Exact excerpt of evidence; no paraphrasing.",
                    },
                    "evidence": {
                        "type": "string",
                        "description": "An exact, contiguous excerpt from TRANSCRIPT.",
                    },
                },
                "required": ["topic", "text", "evidence"],
                "additionalProperties": False,
            },
        },
        "axes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "enum": [
                            "Clarity",
                            "Pacing",
                            "Technical Depth",
                            "Storytelling",
                            "Slide Quality",
                        ],
                    },
                    "score": {"type": "integer", "description": "Score from 1-10"},
                    "critiques": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "note": {"type": "string"},
                                "timestamp_seconds": {"type": "integer"},
                            },
                            "required": ["note", "timestamp_seconds"],
                            "additionalProperties": False,
                        },
                    },
                    "rewrite_suggestion": {"type": "string"},
                },
                "required": ["name", "score", "critiques", "rewrite_suggestion"],
                "additionalProperties": False,
            },
        },
        "overall_summary": {"type": "string"},
    },
    "required": ["claims", "axes", "overall_summary"],
    "additionalProperties": False,
}

SCORECARD_PROMPT = """You are an expert hackathon/pitch coach reviewing a student's pitch.

You are given the pitch material above: for a video, a machine transcript (TRANSCRIPT),
the same speech split into timed segments (SEGMENTS, each starting with [start-end s]),
and still frames sampled from the video, each labelled with its timestamp. For a slide
deck, you are given the PDF.

Extract factual claims that are explicitly stated, assigning each to the closest topic:
problem, solution, target_market, business_model, traction, or competition. Each claim's
evidence must be an exact, contiguous excerpt copied character-for-character from
TRANSCRIPT, and each claim's text must be an exact excerpt of its evidence. Do not infer
missing details, and do not add numbers to a claim unless that exact number appears in
its evidence. If there is no TRANSCRIPT, return no claims.

Score the presentation on exactly these 5 axes: Clarity, Pacing, Technical Depth,
Storytelling, Slide Quality.

For each axis:
- Give a score from 1-10
- Give exactly 2 specific critiques, each grounded to a real timestamp (timestamp_seconds
  must come from a SEGMENT or a frame label, not a guess; use 0 for a slide deck)
- Give 1 concrete rewrite suggestion

Pacing can be judged from the segment timings (words per second, long gaps). Slide
Quality must be judged only from the frames or the PDF you were shown; if no slides are
visible, say so in the critiques.

Be specific and honest — reference what was actually said or shown, not generic pitch advice.
Then write a 2-3 sentence overall_summary.
"""


def _is_pdf(filename: str, content_type: str | None) -> bool:
    return content_type == "application/pdf" or filename.lower().endswith(".pdf")


def _transcribe(path: str, with_timeline: bool = False, model: str = WHISPER_MODEL):
    """Transcribe speech. With with_timeline, also return word-level delivery events."""
    from faster_whisper import decode_audio

    audio = decode_audio(path)
    segments, _info = _get_whisper(model).transcribe(
        audio,
        vad_filter=True,
        word_timestamps=with_timeline,
        # Whisper writes "clean" text and silently drops fillers. A prompt that
        # already contains disfluencies nudges it to keep the "um"s and "uh"s.
        initial_prompt=FILLER_PROMPT,
    )
    segments = list(segments)
    timed = [
        {"start": seg.start, "end": seg.end, "text": seg.text.strip()}
        for seg in segments
        if seg.text.strip()
    ]
    transcript = " ".join(s["text"] for s in timed)
    if not with_timeline:
        return transcript, timed, None
    words = [
        {"word": w.word, "start": float(w.start), "end": float(w.end)}
        for seg in segments
        for w in (seg.words or [])
    ]
    return transcript, timed, delivery_timeline(words, audio)


def build_timeline(path: str) -> dict:
    """Delivery timeline for an already-analyzed video (no Claude call)."""
    _transcript, _timed, timeline = _transcribe(path, with_timeline=True)
    return timeline


def _sample_frames(path: str) -> list[tuple[int, str]]:
    """Return (timestamp_seconds, base64 JPEG) pairs spread evenly over the video."""
    import av

    frames: list[tuple[int, str]] = []
    with av.open(path) as container:
        if not container.streams.video:
            return frames  # audio-only upload
        stream = container.streams.video[0]
        duration = (
            float(stream.duration * stream.time_base)
            if stream.duration
            else (container.duration or 0) / av.time_base
        )
        if duration <= 0:
            return frames
        for i in range(FRAME_COUNT):
            target = duration * (i + 0.5) / FRAME_COUNT
            container.seek(int(target / stream.time_base), stream=stream)
            frame = next(container.decode(stream), None)
            if frame is None:
                continue
            image = frame.to_image()
            if image.width > FRAME_MAX_WIDTH:
                ratio = FRAME_MAX_WIDTH / image.width
                image = image.resize((FRAME_MAX_WIDTH, int(image.height * ratio)))
            buf = io.BytesIO()
            image.convert("RGB").save(buf, format="JPEG", quality=80)
            frames.append(
                (int(target), base64.standard_b64encode(buf.getvalue()).decode())
            )
    return frames


def _video_content(path: str) -> tuple[str, list[dict], dict]:
    transcript, timed, timeline = _transcribe(path, with_timeline=True)
    if not transcript:
        raise RuntimeError("No speech was detected in the uploaded video.")
    segment_lines = "\n".join(
        f"[{s['start']:.0f}-{s['end']:.0f}s] {s['text']}" for s in timed
    )
    content: list[dict] = []
    for ts, data in _sample_frames(path):
        content.append({"type": "text", "text": f"Frame at {ts}s:"})
        content.append(
            {
                "type": "image",
                "source": {"type": "base64", "media_type": "image/jpeg", "data": data},
            }
        )
    content.append(
        {
            "type": "text",
            "text": f"<TRANSCRIPT>\n{transcript}\n</TRANSCRIPT>\n\n"
            f"<SEGMENTS>\n{segment_lines}\n</SEGMENTS>",
        }
    )
    return transcript, content, timeline


def _pdf_content(raw_bytes: bytes) -> list[dict]:
    return [
        {
            "type": "document",
            "source": {
                "type": "base64",
                "media_type": "application/pdf",
                "data": base64.standard_b64encode(raw_bytes).decode(),
            },
        }
    ]


def _create(**kwargs):
    """Call Claude with server-side refusal fallbacks and check the stop reason."""
    response = get_client().beta.messages.create(
        model=MODEL,
        betas=[FALLBACK_BETA],
        fallbacks="default",
        **kwargs,
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude declined to analyze this pitch.")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Claude's response was cut off (max_tokens reached).")
    print(f"Claude call succeeded with model: {response.model}")
    return response


def _text(response) -> str:
    return "".join(b.text for b in response.content if b.type == "text")


def analyze_pitch(raw_bytes: bytes, filename: str, content_type: str | None) -> dict:
    if _is_pdf(filename, content_type):
        transcript, content, timeline = "", _pdf_content(raw_bytes), None
    else:
        suffix = os.path.splitext(filename)[1] or ".mp4"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(raw_bytes)
            tmp_path = tmp.name
        try:
            transcript, content, timeline = _video_content(tmp_path)
        finally:
            os.unlink(tmp_path)

    content.append({"type": "text", "text": SCORECARD_PROMPT})
    response = _create(
        max_tokens=16000,
        output_config={
            "effort": "high",
            "format": {"type": "json_schema", "schema": SCORECARD_SCHEMA},
        },
        messages=[{"role": "user", "content": content}],
    )
    scorecard = json.loads(_text(response))
    scorecard["transcript"] = transcript
    scorecard["_model"] = response.model
    if timeline is not None:
        scorecard["_timeline"] = timeline
    return scorecard


CHAT_HISTORY_TURNS = 10


def ask_pitch_question(
    file_uri: str, scorecard: dict, question: str, history: list | None = None
) -> str:
    # Ground on the saved scorecard (transcript plus timestamped critiques) instead of
    # re-processing the video, so each question takes a few seconds.
    system = f"""You are a friendly, sharp pitch coach and startup advisor. You reviewed this founder's
pitch and produced this scorecard (it includes the full transcript of what they said):
{_public_scorecard(scorecard)}

Answer the founder's questions about their pitch and about the product or startup it describes:
how to improve the delivery, what investors or judges might ask, positioning, market, business
model, competitors, next steps, and so on.
- When you refer to what they said, cite the timestamp or quote from the scorecard.
- The scorecard is all you know about their product. If a question needs details the pitch did
  not mention, say what is missing and answer with clearly labelled general advice or
  questions for them, rather than inventing facts about their product.
- Be concise and specific; use short paragraphs or bullets."""

    messages: list[dict] = []
    for turn in (history or [])[-CHAT_HISTORY_TURNS:]:
        messages.append({"role": "user", "content": turn["question"]})
        messages.append({"role": "assistant", "content": turn["answer"]})
    messages.append({"role": "user", "content": question})

    response = _create(
        max_tokens=16000,
        output_config={"effort": "medium"},
        system=system,
        messages=messages,
    )
    return _text(response)


# ---------------------------------------------------------------------------
# Mock investor interview
# ---------------------------------------------------------------------------

INTERVIEW_QUESTION_COUNT = 5

INTERVIEW_RUBRIC = {
    "Directness": "Answers the exact question asked within the first sentence or two.",
    "Evidence": "Backs the answer with specifics: numbers, customers, results, examples.",
    "Clarity": "Clear structure and plain language; no rambling, hedging, or filler.",
    "Consistency": "Consistent with what the pitch said; no contradictions or new unexplained claims.",
    "Conviction": "Sounds confident and credible; names risks honestly instead of dodging.",
}

INTERVIEW_QUESTIONS_SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "enum": list(REQUIRED_TOPICS)},
                    "question": {"type": "string"},
                    "why": {"type": "string"},
                },
                "required": ["topic", "question", "why"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["questions"],
    "additionalProperties": False,
}

ANSWER_FEEDBACK_SCHEMA = {
    "type": "object",
    "properties": {
        "criteria": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "enum": list(INTERVIEW_RUBRIC)},
                    "score": {"type": "integer", "description": "1-5"},
                    "comment": {"type": "string"},
                },
                "required": ["name", "score", "comment"],
                "additionalProperties": False,
            },
        },
        "strengths": {"type": "array", "items": {"type": "string"}},
        "improvements": {"type": "array", "items": {"type": "string"}},
        "stronger_answer": {"type": "string"},
    },
    "required": ["criteria", "strengths", "improvements", "stronger_answer"],
    "additionalProperties": False,
}


def _public_scorecard(scorecard: dict) -> str:
    return json.dumps({k: v for k, v in scorecard.items() if not k.startswith("_")})


def transcribe_answer(raw_bytes: bytes, filename: str) -> str:
    suffix = os.path.splitext(filename)[1] or ".webm"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(raw_bytes)
        tmp_path = tmp.name
    try:
        transcript, _timed, _timeline = _transcribe(tmp_path, model=ANSWER_WHISPER_MODEL)
    finally:
        os.unlink(tmp_path)
    return transcript


def generate_interview_questions(scorecard: dict, missing_topics: list[str]) -> list:
    prompt = f"""You are a seed-stage investor running a live Q&A with a founder right after their pitch.
Here is the review of their pitch (transcript, extracted claims, scored critiques):
{_public_scorecard(scorecard)}

Topics the pitch did not clearly cover: {", ".join(missing_topics) or "none"}.

Write exactly {INTERVIEW_QUESTION_COUNT} questions you would ask, most important first. Start with the
uncovered topics, then press on the weakest or vaguest parts of what they did say.
- Each question is one or two spoken sentences, natural and direct, as you would say it out loud.
- Make each question specific to this pitch: refer to something they said or left out.
- Ask one thing per question; no multi-part lists.
- "why" is one sentence telling the founder what the question is testing."""
    response = _create(
        max_tokens=8000,
        output_config={
            "effort": "medium",
            "format": {"type": "json_schema", "schema": INTERVIEW_QUESTIONS_SCHEMA},
        },
        messages=[{"role": "user", "content": prompt}],
    )
    return json.loads(_text(response))["questions"][:INTERVIEW_QUESTION_COUNT]


def grade_interview_answer(
    scorecard: dict, question: dict, answer: str, metrics: dict
) -> dict:
    rubric = "\n".join(f"- {name}: {desc}" for name, desc in INTERVIEW_RUBRIC.items())
    prompt = f"""You are a seed-stage investor and pitch coach giving feedback on a founder's answer
in a mock investor interview.

Pitch review (for checking consistency with what they pitched):
{_public_scorecard(scorecard)}

Question asked: {question["question"]}
What the question tests: {question["why"]}

Founder's answer ({metrics["mode"]}):
<answer>
{answer}
</answer>

Delivery metrics: {json.dumps(metrics)}
(For spoken answers the text is a machine transcript, so ignore transcription typos.
120-160 words per minute is a comfortable speaking pace.)

Score the answer on each rubric criterion from 1 (poor) to 5 (excellent):
{rubric}

For each criterion, the comment is one or two sentences that cite what they actually said.
Give 1-3 strengths and 1-3 improvements, each concrete and actionable. Then write
stronger_answer: a model answer in the founder's own voice, about the same length as theirs
or a little shorter, using only facts from their answer or pitch. Where a fact is missing,
use a bracketed placeholder like [number of pilot users] instead of inventing one."""
    response = _create(
        max_tokens=8000,
        output_config={
            "effort": "medium",
            "format": {"type": "json_schema", "schema": ANSWER_FEEDBACK_SCHEMA},
        },
        messages=[{"role": "user", "content": prompt}],
    )
    feedback = json.loads(_text(response))
    by_name = {c["name"]: c for c in feedback["criteria"]}
    feedback["criteria"] = [
        {**by_name[name], "score": max(1, min(5, by_name[name]["score"]))}
        for name in INTERVIEW_RUBRIC
        if name in by_name
    ]
    scores = [c["score"] for c in feedback["criteria"]]
    feedback["overall"] = round(sum(scores) / len(scores), 1) if scores else None
    return feedback
