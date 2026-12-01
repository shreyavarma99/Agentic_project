"""Exercise actual HTTP validation and routes without Gemini or MongoDB."""

import unittest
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
