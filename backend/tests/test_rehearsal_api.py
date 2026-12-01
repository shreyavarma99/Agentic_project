"""Exercise actual HTTP validation and routes without Claude or MongoDB."""

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from main import app


class RehearsalApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_fixture_replays_without_external_services(self):
        with patch("main.get_db", side_effect=AssertionError("Database accessed")):
            response = self.client.get("/api/demo/investor-question")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["topic"], "business_model")
        self.assertEqual(len(response.json()["rejected_claims"]), 3)
        self.assertEqual(response.json()["provenance"]["kind"], "synthetic")

    def test_recorded_replay_without_gemini_or_mongodb(self):
        fixture_path = (
            Path(__file__).parents[1] / "fixtures" / "recorded_missing_revenue.json"
        )
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("main.get_db", side_effect=AssertionError("MongoDB accessed")),
            patch(
                "claude_service.get_client",
                side_effect=AssertionError("Claude accessed"),
            ),
            patch("main.analyze_pitch", side_effect=AssertionError("Analysis called")),
            patch("main.ask_pitch_question", side_effect=AssertionError("Chat called")),
        ):
            response = self.client.get("/api/demo/investor-question/recorded")

        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(len(result["validated_claims"]), 4)
        self.assertEqual(result["rejected_claims"], [])
        self.assertEqual(
            {item["topic"]: item["status"] for item in result["coverage"]},
            {
                "problem": "detected",
                "solution": "detected",
                "target_market": "detected",
                "business_model": "not_detected",
                "traction": "detected",
                "competition": "not_detected",
            },
        )
        self.assertEqual(result["missing_topics"], ["business_model", "competition"])
        self.assertEqual(result["topic"], "business_model")
        self.assertEqual(
            result["question"],
            "How will this business generate revenue, and what will customers pay for?",
        )
        self.assertEqual(result["transcript"], fixture["transcript"])
        self.assertEqual(result["validated_claims"], fixture["claims"])
        self.assertEqual(result["provenance"], fixture["provenance"])
        self.assertEqual(result["provenance"]["kind"], "recorded")
        self.assertEqual(result["provenance"]["model"], "gemini-3.6-flash")
        self.assertEqual(result["provenance"]["captured_at"], "2026-11-30")
        for claim in result["validated_claims"]:
            self.assertIn(claim["evidence"], result["transcript"])
            self.assertIn(claim["text"], claim["evidence"])

    def test_transcript_endpoint_returns_evaluator_contract(self):
        with patch("main.get_db", side_effect=AssertionError("Database accessed")):
            response = self.client.post(
                "/api/rehearsal/transcript",
                json={
                    "transcript": "Students waste time. Our app shows rooms. We target colleges."
                },
            )
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["topic"], "business_model")
        self.assertEqual(len(result["coverage"]), 6)
        self.assertEqual(result["rejected_claims"], [])

    def test_invalid_transcripts_return_422(self):
        for body in [
            {},
            {"transcript": ""},
            {"transcript": "  "},
            {"transcript": 12},
            {"transcript": "a" * 20001},
        ]:
            with self.subTest(body_type=type(body.get("transcript"))):
                self.assertEqual(
                    self.client.post(
                        "/api/rehearsal/transcript", json=body
                    ).status_code,
                    422,
                )

    def test_old_video_session_requests_reanalysis(self):
        with patch("main.get_db") as database:
            database.return_value.sessions.find_one.return_value = {"scorecard": {}}
            response = self.client.get("/api/investor-question/old")
        self.assertEqual(response.status_code, 409)

    def test_unknown_video_session_returns_404(self):
        with patch("main.get_db") as database:
            database.return_value.sessions.find_one.return_value = None
            response = self.client.get("/api/investor-question/missing")
        self.assertEqual(response.status_code, 404)
