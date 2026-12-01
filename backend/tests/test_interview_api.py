"""Mock-interview routes with Claude and MongoDB patched out."""

import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from interview_metrics import answer_metrics
from main import app

QUESTIONS = [
    {
        "topic": "business_model",
        "question": "How do you make money?",
        "why": "Tests revenue.",
    },
    {"topic": "competition", "question": "Who else does this?", "why": "Tests moat."},
]


def _db(session):
    db = MagicMock()
    db.sessions.find_one.return_value = session
    return db


class InterviewApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, raise_server_exceptions=False)
        self.session = {
            "_id": "s1",
            "scorecard": {"transcript": "Students waste time.", "claims": []},
            "interview": {"questions": QUESTIONS, "answers": {}},
        }

    def test_start_generates_and_stores_questions(self):
        db = _db(self.session)
        with (
            patch("main.get_db", return_value=db),
            patch("main.generate_interview_questions", return_value=QUESTIONS) as gen,
        ):
            response = self.client.post("/api/interview/s1/start")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["questions"], QUESTIONS)
        self.assertIn("business_model", gen.call_args.args[1])
        db.sessions.update_one.assert_called_once()

    def test_answer_saves_metrics(self):
        db = _db(self.session)
        with patch("main.get_db", return_value=db):
            response = self.client.post(
                "/api/interview/s1/answer",
                json={
                    "question_index": 0,
                    "answer": "Um, we charge schools a subscription.",
                    "mode": "voice",
                    "seconds": 6,
                },
            )
        self.assertEqual(response.status_code, 200)
        metrics = response.json()["metrics"]
        self.assertEqual(metrics["word_count"], 6)
        self.assertEqual(metrics["filler_count"], 1)
        self.assertEqual(metrics["words_per_minute"], 60)

    def test_answer_rejects_unknown_question_and_blank(self):
        with patch("main.get_db", return_value=_db(self.session)):
            missing = self.client.post(
                "/api/interview/s1/answer",
                json={"question_index": 9, "answer": "x", "mode": "text"},
            )
            blank = self.client.post(
                "/api/interview/s1/answer",
                json={"question_index": 0, "answer": "   ", "mode": "text"},
            )
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(blank.status_code, 422)

    def test_feedback_requires_answer(self):
        with patch("main.get_db", return_value=_db(self.session)):
            response = self.client.post(
                "/api/interview/s1/feedback", json={"question_index": 0}
            )
        self.assertEqual(response.status_code, 409)

    def test_feedback_grades_saved_answer(self):
        record = {
            "answer": "We charge $5 a month.",
            "mode": "text",
            "metrics": answer_metrics("We charge $5 a month.", "text", None),
            "feedback": None,
        }
        self.session["interview"]["answers"] = {"0": record}
        feedback = {
            "criteria": [],
            "strengths": [],
            "improvements": [],
            "stronger_answer": "",
            "overall": None,
        }
        with (
            patch("main.get_db", return_value=_db(self.session)),
            patch("main.grade_interview_answer", return_value=feedback) as grade,
        ):
            response = self.client.post(
                "/api/interview/s1/feedback", json={"question_index": 0}
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(grade.call_args.args[2], "We charge $5 a month.")
        self.assertEqual(response.json()["metrics"]["mode"], "text")

    def test_unhandled_errors_return_json(self):
        with patch("main.get_db", side_effect=RuntimeError("db down")):
            response = self.client.post("/api/interview/s1/start")
        self.assertEqual(response.status_code, 500)
        self.assertIn("detail", response.json())


class MetricsTests(unittest.TestCase):
    def test_text_answers_have_no_pace(self):
        metrics = answer_metrics("We basically sell to schools.", "text", 30)
        self.assertNotIn("words_per_minute", metrics)
        self.assertEqual(metrics["fillers"], ["basically"])


if __name__ == "__main__":
    unittest.main()
