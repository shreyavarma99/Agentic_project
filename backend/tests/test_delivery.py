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

    def _burst_audio(self, burst):
        """Speech at 0-2s and 8-10s, quiet room, and `burst` (0.4s) at 5s."""
        rng = np.random.default_rng(0)
        audio = rng.normal(0, 0.001, SAMPLE_RATE * 10).astype(np.float32)
        audio[: SAMPLE_RATE * 2] += 0.2
        audio[SAMPLE_RATE * 8 :] += 0.2
        audio[SAMPLE_RATE * 5 : SAMPLE_RATE * 5 + len(burst)] = burst
        words = _words([(" hi", 0.0, 2.0), (" bye", 8.0, 10.0)])
        return delivery_timeline(words, audio)

    def test_noisy_burst_between_words_is_a_cough(self):
        cough = np.random.default_rng(1).normal(0, 0.3, int(SAMPLE_RATE * 0.4))
        timeline = self._burst_audio(cough.astype(np.float32))
        noise = _types(timeline, "noise")
        self.assertEqual(len(noise), 1)
        self.assertAlmostEqual(noise[0]["start"], 5.0, delta=0.1)
        self.assertEqual(_types(timeline, "filler"), [])

    def test_hummed_um_whisper_missed_is_a_filler(self):
        t = np.arange(int(SAMPLE_RATE * 0.4)) / SAMPLE_RATE
        um = 0.3 * np.sin(2 * np.pi * 140 * t) + 0.15 * np.sin(2 * np.pi * 280 * t)
        timeline = self._burst_audio(um.astype(np.float32))
        fillers = _types(timeline, "filler")
        self.assertEqual(len(fillers), 1)
        self.assertAlmostEqual(fillers[0]["start"], 5.0, delta=0.1)
        self.assertIn("um", fillers[0]["label"])
        self.assertEqual(_types(timeline, "noise"), [])


class AudioCrossCheckTests(unittest.TestCase):
    """Whisper's word list is checked against what the audio actually contains."""

    @staticmethod
    def _hum(seconds, amp=0.3):
        t = np.arange(int(SAMPLE_RATE * seconds)) / SAMPLE_RATE
        return (amp * np.sin(2 * np.pi * 140 * t) + amp / 2 * np.sin(2 * np.pi * 280 * t)).astype(np.float32)

    def _clip(self, *parts):
        """Quiet 10 s clip with (start_seconds, samples) pasted in."""
        rng = np.random.default_rng(0)
        audio = rng.normal(0, 0.001, SAMPLE_RATE * 10).astype(np.float32)
        for start, samples in parts:
            i = int(start * SAMPLE_RATE)
            audio[i : i + len(samples)] = samples
        return audio

    def test_misplaced_whisper_um_is_snapped_not_duplicated(self):
        # The "um" is really at 5.0-5.4 s, but Whisper says 5.6 s with zero length.
        audio = self._clip((0, self._hum(2)), (5.0, self._hum(0.4)), (8, self._hum(2)))
        words = _words([(" hi", 0.0, 2.0), (" um,", 5.6, 5.6), (" bye", 8.0, 10.0)])
        fillers = _types(delivery_timeline(words, audio), "filler")
        self.assertEqual(len(fillers), 1)
        self.assertAlmostEqual(fillers[0]["start"], 5.0, delta=0.1)
        self.assertEqual(fillers[0]["label"], 'Filler word: "um"')

    def test_gap_with_skipped_speech_is_not_a_pause(self):
        # Whisper lists no words for 2-8 s, but someone is talking at 3-6.5 s.
        audio = self._clip((0, self._hum(2)), (3, self._hum(3.5)), (8, self._hum(2)))
        words = _words([(" hi", 0.0, 2.0), (" bye", 8.0, 10.0)])
        timeline = delivery_timeline(words, audio)
        self.assertEqual(_types(timeline, "pause"), [])
        # Too long to be an "um" or a cough, so it is left unmarked rather than guessed.
        self.assertEqual(_types(timeline, "filler") + _types(timeline, "noise"), [])

    def test_quiet_gap_is_a_pause(self):
        audio = self._clip((0, self._hum(2)), (8, self._hum(2)))
        words = _words([(" hi", 0.0, 2.0), (" bye", 8.0, 10.0)])
        pauses = _types(delivery_timeline(words, audio), "pause")
        self.assertEqual(len(pauses), 1)
        self.assertGreaterEqual(pauses[0]["end"] - pauses[0]["start"], 5.5)

    def test_pace_ignores_fillers_and_word_pieces(self):
        # 15 real words + 15 "uh"s in 10 s is 90 wpm of content, not 180.
        spec = []
        for i in range(15):
            spec += [(" word", i * 0.66, i * 0.66 + 0.2), (" uh", i * 0.66 + 0.3, i * 0.66 + 0.5)]
        spec += [(" 3", 9.9, 9.92), (".15", 9.92, 9.95)]
        self.assertEqual(_types(delivery_timeline(_words(spec), None), "fast"), [])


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
