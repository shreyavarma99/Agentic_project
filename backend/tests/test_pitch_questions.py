import json
import unittest
from pathlib import Path

from pitch_questions import build_investor_rehearsal

FIXTURE_PATH = Path(__file__).parents[1] / "fixtures" / "pitch_missing_revenue.json"


class InvestorRehearsalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads(FIXTURE_PATH.read_text())

    def test_missing_revenue_selects_business_model_question(self):
        result = build_investor_rehearsal(
            self.fixture["transcript"], self.fixture["claims"]
        )

        self.assertEqual(result["topic"], "business_model")
        self.assertIn("revenue", result["question"].lower())
        self.assertEqual(result["missing_topics"], ["business_model", "competition"])
        self.assertNotIn("$5", result["question"])

    def test_every_returned_evidence_excerpt_is_in_transcript(self):
        result = build_investor_rehearsal(
            self.fixture["transcript"], self.fixture["claims"]
        )

        for claim in result["validated_claims"]:
            self.assertIn(claim["evidence"], self.fixture["transcript"])

    def test_rejects_nonexistent_citations_and_unsupported_numbers(self):
        result = build_investor_rehearsal(
            self.fixture["transcript"], self.fixture["claims"]
        )

        accepted_texts = [claim["text"] for claim in result["validated_claims"]]
        self.assertNotIn(
            "The prototype has been tried by 200 students.", accepted_texts
        )
        self.assertNotIn("The company earns $5 per student.", accepted_texts)
        self.assertEqual(
            [claim["index"] for claim in result["rejected_claims"]], [4, 5, 6]
        )
        self.assertIn("number", result["rejected_claims"][0]["reason"])
        self.assertIn("transcript", result["rejected_claims"][2]["reason"])

    def test_accepts_numbers_when_the_cited_excerpt_supports_them(self):
        result = build_investor_rehearsal(
            self.fixture["transcript"], self.fixture["claims"]
        )

        traction_claims = [
            claim
            for claim in result["validated_claims"]
            if claim["topic"] == "traction"
        ]
        self.assertEqual(len(traction_claims), 1)
        self.assertIn("20 students", traction_claims[0]["text"])

    def test_transcript_without_claims_asks_the_first_required_topic(self):
        result = build_investor_rehearsal("A short pitch.", [])

        self.assertEqual(result["topic"], "problem")
        self.assertEqual(
            result["missing_topics"],
            [
                "problem",
                "solution",
                "target_market",
                "business_model",
                "traction",
                "competition",
            ],
        )

    def test_malformed_model_claim_is_rejected(self):
        result = build_investor_rehearsal(
            self.fixture["transcript"],
            [{"topic": [], "text": "Claim", "evidence": "Quote"}],
        )

        self.assertEqual(len(result["rejected_claims"]), 1)
        self.assertIn("topic", result["rejected_claims"][0]["reason"])


class GroundingBoundaryTests(unittest.TestCase):
    def test_rejects_reassigned_numbers_even_when_all_numbers_exist(self):
        transcript = "Our pilot has 20 users and costs $5."
        result = build_investor_rehearsal(
            transcript,
            [
                {
                    "topic": "traction",
                    "text": "Our pilot has 5 users and costs $20.",
                    "evidence": transcript,
                }
            ],
        )
        self.assertEqual(result["validated_claims"], [])

    def test_rejects_invented_nonnumeric_claim(self):
        transcript = "Our app shows study rooms."
        result = build_investor_rehearsal(
            transcript,
            [
                {
                    "topic": "solution",
                    "text": "Our app guarantees success.",
                    "evidence": transcript,
                }
            ],
        )
        self.assertEqual(result["validated_claims"], [])

    def test_model_cannot_cover_revenue_by_mislabeling_solution(self):
        transcript = "Our app shows study rooms."
        result = build_investor_rehearsal(
            transcript,
            [
                {
                    "topic": "business_model",
                    "text": transcript,
                    "evidence": transcript,
                }
            ],
        )
        self.assertIn("business_model", result["missing_topics"])

    def test_citations_must_be_exact_including_whitespace(self):
        result = build_investor_rehearsal(
            "Our app shows rooms.",
            [
                {
                    "topic": "solution",
                    "text": "Our app shows rooms.",
                    "evidence": "Our app  shows rooms.",
                }
            ],
        )
        self.assertEqual(result["validated_claims"], [])

    def test_malformed_claim_shapes_do_not_crash(self):
        for claim in [
            None,
            42,
            [],
            {},
            {"topic": {}},
            {"topic": "problem", "text": 3},
            {"topic": "problem", "text": "test", "evidence": []},
        ]:
            with self.subTest(claim=claim):
                result = build_investor_rehearsal("test", [claim])
                self.assertEqual(len(result["rejected_claims"]), 1)

    def test_offline_complete_pitch_has_no_gaps_and_stable_fallback(self):
        from pitch_questions import extract_claims

        transcript = (
            "Students waste time finding rooms. Our app shows available rooms. "
            "We target universities. We charge $12.50 per month. "
            "Our pilot has 20 users. Unlike alternatives we include quietness ratings."
        )
        result = build_investor_rehearsal(transcript, extract_claims(transcript))
        self.assertEqual(result["missing_topics"], [])
        self.assertEqual(result["topic"], "competition")
        self.assertEqual(result["rejected_claims"], [])
        for claim in result["validated_claims"]:
            self.assertIn(claim["text"], transcript)
        self.assertTrue(any("$12.50" in c["text"] for c in result["validated_claims"]))


if __name__ == "__main__":
    unittest.main()
