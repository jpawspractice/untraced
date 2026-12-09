"""Observed-channel parsers against the frozen fixture corpus:
traceprinter pairs, reply-blocked containment, discontinuity
detection, and slog2 code extraction. Expected values are the
ground truth frozen in tests/fixtures/ground-truth/ground-truth.json."""

import unittest
from pathlib import Path

from untraced.channels import parse_slog2_text, parse_traceprinter_text

FIXTURES = Path(__file__).parent / "fixtures"


class TraceParserTests(unittest.TestCase):
    def test_clean_capture_pairs_and_intervals(self):
        text = (FIXTURES / "traceprinter" / "trace-sg-t01-clean.txt"
                ).read_text(encoding="utf-8")
        capture = parse_traceprinter_text(text)
        self.assertEqual(capture.discontinuities, [])
        t01 = capture.observed_pairs["SG-T-01"]
        # Ground truth: BEGIN/END delta 42000 us; THREPLY contained.
        self.assertEqual(t01["end_us"] - t01["begin_us"], 42000)
        self.assertIsNotNone(t01["reply_blocked_us"])
        self.assertLess(t01["reply_blocked_us"], 42000)
        t02 = capture.observed_pairs["SG-T-02"]
        # Ground truth: reply-blocked interval 52000 us for SG-T-02.
        self.assertEqual(t02["reply_blocked_us"], 52000)
        self.assertEqual(capture.channel_for("SG-T-01"), "observed")
        self.assertIn("safegate_server", capture.process_creates)

    def test_discontinuity_marks_window_unreliable(self):
        text = (FIXTURES / "traceprinter" / "trace-discontinuity.txt"
                ).read_text(encoding="utf-8")
        capture = parse_traceprinter_text(text)
        self.assertTrue(capture.discontinuities)
        # The ground truth: the SG-T-02 interval in this capture is
        # UNRELIABLE and must not be used as timing evidence.
        self.assertEqual(capture.channel_for("SG-T-02"), "unreliable")


class SlogParserTests(unittest.TestCase):
    def test_complete_capture_codes_by_requirement(self):
        text = (FIXTURES / "slog2" / "safegate-slog2-complete.txt"
                ).read_text(encoding="utf-8")
        by_req = parse_slog2_text(text)
        self.assertIn(101, by_req["SG-F-02"])
        self.assertIn(102, by_req["SG-T-02"])
        self.assertIn(103, by_req["SG-X-01"])

    def test_missing_rejection_code_is_absent(self):
        text = (FIXTURES / "slog2" /
                "safegate-slog2-missing-rejection.txt"
                ).read_text(encoding="utf-8")
        by_req = parse_slog2_text(text)
        self.assertNotIn(101, by_req.get("SG-F-04", set()))
        self.assertIn(102, by_req["SG-T-02"])


if __name__ == "__main__":
    unittest.main()
