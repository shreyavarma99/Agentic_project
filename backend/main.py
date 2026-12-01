"""
Pitch Perfect backend — FastAPI service.

Flow:
  POST /api/analyze   -> upload video/slides, transcribe locally + Claude scorecard, persist session
  GET  /api/session/{id} -> fetch a session's scorecard
  POST /api/chat/{id} -> grounded Q&A chat about a specific pitch
  GET  /api/share/{id}-> public, read-only view of a session (for the shareable link)

Run locally:
  uvicorn main:app --reload --port 8000

Deploy: see ../README.md for the Cloud Run steps.
"""

from dotenv import load_dotenv

load_dotenv()

import json
import mimetypes
import os
import re
import uuid
from pathlib import Path

from claude_service import (
    analyze_pitch,
    ask_pitch_question,
    build_timeline,
    generate_interview_questions,
    grade_interview_answer,
    transcribe_answer,
)
from db import get_db
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from interview_metrics import answer_metrics
from pitch_questions import build_investor_rehearsal, extract_claims
from pydantic import BaseModel, Field, field_validator
from typing import Literal
from storage import save_locally, upload_to_gcs

app = FastAPI(title="Pitch Perfect API")

# Loosen for local dev; tighten allow_origins to your deployed frontend URL in prod.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

USE_GCS = os.getenv("USE_GCS", "false").lower() == "true"


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    """Return JSON (not a plain-text page) so the frontend can show the message."""
    print(f"Unhandled error on {request.url.path}: {exc!r}")
    return JSONResponse(
        status_code=500, content={"detail": f"Server error: {type(exc).__name__}"}
    )


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


class TranscriptRequest(BaseModel):
    transcript: str = Field(min_length=1, max_length=20000)

    @field_validator("transcript")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Transcript must contain text")
        return value


@app.post("/api/rehearsal/transcript")
def transcript_rehearsal(req: TranscriptRequest):
    """Stateless, key-free fallback; response is the answer-evaluator handoff."""
    return {
        "transcript": req.transcript,
        **build_investor_rehearsal(req.transcript, extract_claims(req.transcript)),
    }


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...)):
    # Accepts a video file (mp4/mov/webm) or a slide PDF. Returns session_id + scorecard.
    session_id = str(uuid.uuid4())
    raw_bytes = await file.read()

    if len(raw_bytes) > 200 * 1024 * 1024:  # 200MB guardrail
        raise HTTPException(
            status_code=413,
            detail="File too large. Keep uploads under 200MB (~3min video).",
        )

    # Persist the raw file (GCS in prod, local disk in dev) so /api/chat can re-ground later.
    if USE_GCS:
        file_uri = upload_to_gcs(session_id, file.filename, raw_bytes)
    else:
        file_uri = save_locally(session_id, file.filename, raw_bytes)

    try:
        scorecard = analyze_pitch(raw_bytes, file.filename, file.content_type)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Pitch analysis failed: {e}")

    db = get_db()
    db.sessions.insert_one(
        {
            "_id": session_id,
            "filename": file.filename,
            "file_uri": file_uri,
            "scorecard": scorecard,
            "chat_history": [],
        }
    )

    return {"session_id": session_id, "scorecard": scorecard}


@app.get("/api/session/{session_id}")
def get_session(session_id: str):
    db = get_db()
    session = db.sessions.find_one({"_id": session_id})
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return {
        "session_id": session_id,
        "filename": session["filename"],
        "scorecard": session["scorecard"],
        "chat_history": session.get("chat_history", []),
    }


VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".m4v", ".mkv", ".avi"}


def _local_video_path(session: dict) -> str:
    path = session.get("file_uri", "")
    if path.startswith("gs://"):
        raise HTTPException(
            status_code=501, detail="Playback from cloud storage is not set up yet."
        )
    if os.path.splitext(path)[1].lower() not in VIDEO_EXTENSIONS or not os.path.isfile(
        path
    ):
        raise HTTPException(status_code=404, detail="No video for this session.")
    return path


@app.get("/api/session/{session_id}/media")
def session_media(session_id: str, request: Request):
    """Stream the uploaded video with HTTP Range support so the player can seek."""
    path = _local_video_path(_load_session(session_id))
    size = os.path.getsize(path)
    media_type = mimetypes.guess_type(path)[0] or "video/mp4"
    headers = {"Accept-Ranges": "bytes"}

    match = re.fullmatch(r"bytes=(\d*)-(\d*)", request.headers.get("range", ""))
    if not match or (not match.group(1) and not match.group(2)):
        return StreamingResponse(
            _file_chunks(path, 0, size - 1),
            media_type=media_type,
            headers={**headers, "Content-Length": str(size)},
        )
    if match.group(1):
        start = int(match.group(1))
        end = min(int(match.group(2)), size - 1) if match.group(2) else size - 1
    else:  # suffix range: last N bytes
        start, end = max(0, size - int(match.group(2))), size - 1
    if start > end or start >= size:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
    return StreamingResponse(
        _file_chunks(path, start, end),
        status_code=206,
        media_type=media_type,
        headers={
            **headers,
            "Content-Range": f"bytes {start}-{end}/{size}",
            "Content-Length": str(end - start + 1),
        },
    )


def _file_chunks(path: str, start: int, end: int, chunk: int = 1024 * 1024):
    with open(path, "rb") as f:
        f.seek(start)
        remaining = end - start + 1
        while remaining > 0:
            data = f.read(min(chunk, remaining))
            if not data:
                break
            remaining -= len(data)
            yield data


@app.get("/api/session/{session_id}/timeline")
def session_timeline(session_id: str):
    """Delivery markers. Built at upload; older sessions are built once on demand."""
    session = _load_session(session_id)
    timeline = session["scorecard"].get("_timeline")
    if timeline is None:
        path = _local_video_path(session)
        try:
            timeline = build_timeline(path)
        except Exception as e:
            raise HTTPException(
                status_code=502, detail=f"Could not build timeline: {e}"
            )
        get_db().sessions.update_one(
            {"_id": session_id}, {"$set": {"scorecard._timeline": timeline}}
        )
    return timeline


@app.get("/api/investor-question/{session_id}")
def investor_question(session_id: str):
    db = get_db()
    session = db.sessions.find_one({"_id": session_id})
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    scorecard = session["scorecard"]
    transcript = scorecard.get("transcript")
    if not isinstance(transcript, str) or not transcript.strip():
        raise HTTPException(
            status_code=409,
            detail="This session has no transcript. Re-analyze the pitch to create one.",
        )
    return build_investor_rehearsal(transcript, scorecard.get("claims", []))


@app.get("/api/demo/investor-question")
def demo_investor_question():
    return _replay_fixture("pitch_missing_revenue.json")


@app.get("/api/demo/investor-question/recorded")
def recorded_investor_question():
    return _replay_fixture("recorded_missing_revenue.json")


def _replay_fixture(filename: str):
    """Replay a fixed local fixture without model, database, or storage access."""
    fixture_path = Path(__file__).parent / "fixtures" / filename
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    return {
        "transcript": fixture["transcript"],
        "provenance": fixture["provenance"],
        **build_investor_rehearsal(fixture["transcript"], fixture["claims"]),
    }


@app.post("/api/chat/{session_id}")
def chat(session_id: str, req: ChatRequest):
    db = get_db()
    session = db.sessions.find_one({"_id": session_id})
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    try:
        answer = ask_pitch_question(
            file_uri=session["file_uri"],
            scorecard=session["scorecard"],
            question=req.question,
            history=session.get("chat_history", []),
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Chat failed: {e}")

    db.sessions.update_one(
        {"_id": session_id},
        {"$push": {"chat_history": {"question": req.question, "answer": answer}}},
    )
    return {"answer": answer}


@app.get("/api/share/{session_id}")
def share(session_id: str):
    """Public, read-only view — no auth, this is what the shareable link hits."""
    db = get_db()
    session = db.sessions.find_one({"_id": session_id})
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return {
        "filename": session["filename"],
        "scorecard": session["scorecard"],
    }


# ---------------------------------------------------------------------------
# Mock investor interview
# ---------------------------------------------------------------------------


class AnswerRequest(BaseModel):
    question_index: int = Field(ge=0)
    answer: str = Field(min_length=1, max_length=8000)
    mode: Literal["voice", "text"]
    seconds: float | None = Field(default=None, ge=0, le=3600)

    @field_validator("answer")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Answer must contain text")
        return value.strip()


class FeedbackRequest(BaseModel):
    question_index: int = Field(ge=0)


def _load_session(session_id: str) -> dict:
    session = get_db().sessions.find_one({"_id": session_id})
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


def _interview_question(session: dict, index: int) -> dict:
    questions = (session.get("interview") or {}).get("questions") or []
    if index >= len(questions):
        raise HTTPException(status_code=404, detail="Question not found")
    return questions[index]


@app.post("/api/interview/{session_id}/start")
def start_interview(session_id: str):
    session = _load_session(session_id)
    scorecard = session["scorecard"]
    rehearsal = build_investor_rehearsal(
        scorecard.get("transcript", ""), scorecard.get("claims", [])
    )
    try:
        questions = generate_interview_questions(scorecard, rehearsal["missing_topics"])
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not write questions: {e}")
    get_db().sessions.update_one(
        {"_id": session_id},
        {"$set": {"interview": {"questions": questions, "answers": {}}}},
    )
    return {"questions": questions}


@app.post("/api/interview/{session_id}/transcribe")
async def transcribe_interview_answer(session_id: str, file: UploadFile = File(...)):
    _load_session(session_id)
    raw_bytes = await file.read()
    if len(raw_bytes) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Recording is too large.")
    try:
        text = transcribe_answer(raw_bytes, file.filename or "answer.webm")
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Transcription failed: {e}")
    if not text.strip():
        raise HTTPException(
            status_code=422, detail="No speech detected. Check your mic and try again."
        )
    return {"text": text}


@app.post("/api/interview/{session_id}/answer")
def save_interview_answer(session_id: str, req: AnswerRequest):
    session = _load_session(session_id)
    _interview_question(session, req.question_index)
    record = {
        "answer": req.answer,
        "mode": req.mode,
        "metrics": answer_metrics(req.answer, req.mode, req.seconds),
        "feedback": None,
    }
    get_db().sessions.update_one(
        {"_id": session_id},
        {"$set": {f"interview.answers.{req.question_index}": record}},
    )
    return record


@app.post("/api/interview/{session_id}/feedback")
def interview_feedback(session_id: str, req: FeedbackRequest):
    session = _load_session(session_id)
    question = _interview_question(session, req.question_index)
    record = session["interview"]["answers"].get(str(req.question_index))
    if not record:
        raise HTTPException(status_code=409, detail="Answer this question first.")
    try:
        feedback = grade_interview_answer(
            session["scorecard"], question, record["answer"], record["metrics"]
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Could not grade answer: {e}")
    feedback["metrics"] = record["metrics"]
    get_db().sessions.update_one(
        {"_id": session_id},
        {"$set": {f"interview.answers.{req.question_index}.feedback": feedback}},
    )
    return feedback
