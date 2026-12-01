"""Delivery timeline markers and video streaming."""

import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import numpy as np
from fastapi.testclient import TestClient

from delivery import SAMPLE_RATE, delivery_timeline
from main import app


def _words(spec):
    return [{"word": w, "start": s, "end": e} for w, s, e in spec]


def _types(timeline, kind):
    return [e for e in timeline["events"] if e["type"] == kind]


class DeliveryTimelineTests(unittest.TestCase):
    def test_fillers_are_strict(self):
        words = _words(
            [
                (" Um,", 0.0, 0.3),
                (" we", 0.4, 0.5),
                (" like", 0.6, 0.8),
                (" uh", 1.0, 1.2),
            ]
        )
        fillers = _types(delivery_timeline(words, None), "filler")
        self.assertEqual([e["start"] for e in fillers], [0.0, 1.0])
        self.assertEqual(fillers[0]["label"], 'Filler word: "Um"')

    def test_long_gaps_are_pauses(self):
        words = _words([(" a", 0.0, 0.5), (" b", 0.9, 1.2), (" c", 4.0, 4.3)])
        pauses = _types(delivery_timeline(words, None), "pause")
        self.assertEqual(len(pauses), 1)
        self.assertEqual((pauses[0]["start"], pauses[0]["end"]), (1.2, 4.0))

    def test_fast_speech_is_flagged(self):
        fast = _words([(" w", i * 0.25, i * 0.25 + 0.2) for i in range(40)])  # 240 wpm
        slow = _words([(" w", i * 0.5, i * 0.5 + 0.4) for i in range(20)])  # 120 wpm
        self.assertEqual(len(_types(delivery_timeline(fast, None), "fast")), 1)
        self.assertEqual(_types(delivery_timeline(slow, None), "fast"), [])

    def test_loud_burst_between_words_is_noise(self):
        audio = np.full(SAMPLE_RATE * 10, 0.001, dtype=np.float32)
        audio[: SAMPLE_RATE * 2] = 0.2  # speech 0-2s
        audio[SAMPLE_RATE * 8 :] = 0.2  # speech 8-10s
        audio[int(SAMPLE_RATE * 5) : int(SAMPLE_RATE * 5.4)] = 0.3  # cough at 5s
        words = _words([(" hi", 0.0, 2.0), (" bye", 8.0, 10.0)])
        noise = _types(delivery_timeline(words, audio), "noise")
        self.assertEqual(len(noise), 1)
        self.assertAlmostEqual(noise[0]["start"], 5.0, delta=0.1)


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        tmp = tempfile.NamedTemporaryFile(suffix=".mp4", delete=False)
        tmp.write(bytes(range(256)) * 4)  # 1024 bytes
        tmp.close()
        self.path = tmp.name
        db = MagicMock()
        db.sessions.find_one.return_value = {"_id": "s1", "file_uri": self.path}
        self.patcher = patch("main.get_db", return_value=db)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        os.unlink(self.path)

    def test_full_and_range_requests(self):
        full = self.client.get("/api/session/s1/media")
        self.assertEqual(full.status_code, 200)
        self.assertEqual(len(full.content), 1024)
        self.assertEqual(full.headers["accept-ranges"], "bytes")

        part = self.client.get(
            "/api/session/s1/media", headers={"Range": "bytes=10-19"}
        )
        self.assertEqual(part.status_code, 206)
        self.assertEqual(part.content, bytes(range(10, 20)))
        self.assertEqual(part.headers["content-range"], "bytes 10-19/1024")

        tail = self.client.get("/api/session/s1/media", headers={"Range": "bytes=-4"})
        self.assertEqual(tail.content, bytes(range(252, 256)))

        bad = self.client.get("/api/session/s1/media", headers={"Range": "bytes=5000-"})
        self.assertEqual(bad.status_code, 416)

    def test_non_video_upload_has_no_media(self):
        with patch("main._load_session", return_value={"file_uri": "slides.pdf"}):
            self.assertEqual(self.client.get("/api/session/s1/media").status_code, 404)


if __name__ == "__main__":
    unittest.main()
