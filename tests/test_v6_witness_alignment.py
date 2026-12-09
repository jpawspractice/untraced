"""Mission 95+ fix D-E1-1: report path / evidence path alignment.

E1's blind corpus found that the champion's report/pack path
accepted a claimant-authored BEGIN/END trace pair as Observed
corroboration (pack GREEN), while its own evidence layer blocked
the same case (UNKNOWN: no kernel-authored reply-blocked interval
inside the window). These tests pin the aligned rule:

- pair + contained kernel interval  -> contract satisfied;
- pair only (reply_blocked_us None) -> WITNESS_MISMATCH, not VERIFIED.
"""

import hashlib
import tempfile
import unittest
from pathlib import Path

from untraced.analyse import analyse
from untraced.channels import TraceCapture
from untraced.codescan import CodeLink
from untraced.graph import build_graph
from untraced.model import TestDef, TestResult
from untraced.obligations import WitnessContract
from untraced.reqparse import Requirement

HEAD = "a1b2c3d4" * 5


class WitnessAlignmentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "evidence").mkdir()
        log = self.root / "evidence" / "run.log"
        log.write_text("log body\n", encoding="utf-8")
        self.log_hash = hashlib.sha256(b"log body\n").hexdigest()

    def _report(self, reply_blocked_us):
        req = Requirement(id="WA-01", level="software", title="t",
                          text="body", status="approved",
                          verifies_via=["T-01"],
                          verification_method="target-timing")
        link = CodeLink("CU:s/a.c:f1", "s/a.c", "f1", 1, ["WA-01"],
                        [], [])
        tests = {"T-01": TestDef("T-01", verifies=["WA-01"])}
        results = [TestResult(
            test_id="T-01", verdict="PASS", commit=HEAD,
            evidence_file="evidence/run.log",
            evidence_sha256=self.log_hash,
            ingested_at="2026-12-09T00:00:00Z")]
        graph, findings = build_graph([req], [link], tests, results,
                                      [])
        capture = TraceCapture(observed_pairs={
            "WA-01": {"begin_us": 100, "end_us": 200,
                      "reply_blocked_us": reply_blocked_us}})
        contracts = {"WA-01": WitnessContract(
            req_id="WA-01", channels=["reported", "observed:trace"])}
        return analyse(graph, self.root, HEAD, findings,
                       contracts=contracts, trace=capture)

    def test_pair_with_kernel_interval_verifies(self):
        report = self._report(reply_blocked_us=40)
        self.assertEqual(report.rows[0].state, "VERIFIED")
        self.assertNotIn("WITNESS_MISMATCH",
                         [f.code for f in report.findings])
        self.assertEqual(report.metrics["corroborated_coverage"],
                         (1, 1))

    def test_claimant_only_pair_is_blocked(self):
        report = self._report(reply_blocked_us=None)
        self.assertNotEqual(report.rows[0].state, "VERIFIED")
        self.assertIn("WITNESS_MISMATCH",
                      [f.code for f in report.findings])
        self.assertEqual(report.metrics["corroborated_coverage"],
                         (0, 1))
        self.assertFalse(report.complete)


if __name__ == "__main__":
    unittest.main()
