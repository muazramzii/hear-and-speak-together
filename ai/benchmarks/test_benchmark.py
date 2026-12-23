"""Offline regression checks. No model, credentials or network required."""
import io
import unittest
import wave
from types import SimpleNamespace
from unittest.mock import Mock

from report import distance, measure, normalize, paired, quantile
from run import decode, valid


def audio():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        f.writeframes(bytes(32000))
    return buf.getvalue()


def row(ref, pred, condition="clean", wrong=""):
    return dict(lang="ms", source="synthetic", sample="s0", ref=ref,
                hypothesis=pred, condition=condition, sha256="fixed", ms=100,
                wrong_target=wrong, status="accepted" if pred else "rejected")


class Checks(unittest.TestCase):
    def test_malformed_audio_bypasses_model(self):
        model = Mock()
        for bad in [b"", bytes(2048), audio()[:-2]]:
            self.assertEqual(decode(model, "en", bad), ("invalid", ""))
        model.transcribe.assert_not_called()

    def test_silence_and_threshold(self):
        model = Mock()
        self.assertTrue(valid(audio()))
        for segments in [[], [SimpleNamespace(text="word", no_speech_prob=.6)]]:
            model.transcribe.return_value = segments, None
            self.assertEqual(decode(model, "ms", audio()), ("rejected", ""))
        model.transcribe.return_value = [SimpleNamespace(text=" tiga ", no_speech_prob=.1)], None
        self.assertEqual(decode(model, "ms", audio()), ("accepted", "tiga"))
        self.assertEqual(model.transcribe.call_args.kwargs["language"], "ms")

    def test_no_hidden_fallback(self):
        model = Mock()
        model.transcribe.side_effect = RuntimeError("unavailable")
        with self.assertRaises(RuntimeError):
            decode(model, "en", audio())

    def test_distances_and_interpolation(self):
        self.assertEqual(normalize("  TAK-apa! "), "tak apa")
        self.assertEqual(distance("cat", "cats"), 1)
        self.assertEqual(distance([], ["x"]), 1)
        self.assertEqual(quantile([0, 100], .95), 95)
        self.assertIsNone(quantile([], .5))

    def test_denominators(self):
        m = measure([row("kucing", "ikan", wrong="ikan"), row("ikan", "Ikan!"),
                     row("dua tiga", ""), row("", "noise", "silence")])
        self.assertEqual(m["wer_pct"], 75)
        self.assertEqual(m["word_accuracy_pct"], 50)
        self.assertEqual(m["wrong_accept_pct"], 100)
        self.assertEqual(m["silence_false_accept_pct"], 100)
        self.assertEqual(m["reject_pct"], 33.333)
        self.assertIsNone(measure([row("", "", "silence")])["wer_pct"])
        self.assertEqual(measure([row("ab", "ab c")])["cer_pct"], 50)

    def test_mismatched_audio_is_rejected(self):
        a = dict(model="base", device="cpu", threads=4, decode={}, rows=[row("a", "a")])
        b = dict(a, model="small", rows=[row("a", "b")])
        paired([a, b])
        b["rows"][0]["sha256"] = "other"
        with self.assertRaises(ValueError):
            paired([a, b])
