"""Mission 95+ section 9: the six-line assurance coverage split.

Controlled fixtures: every line's (n, N) is asserted exactly against
construction. In particular a requirement VERIFIED by host-origin
evidence must not count toward target-verified coverage, and a
witness contract that is not satisfied on record must not count
toward corroborated coverage.
"""

import hashlib
import tempfile
import unittest
from pathlib import Path

from untraced.analyse import analyse
from untraced.codescan import CodeLink
from untraced.graph import build_graph
from untraced.model import TestDef, TestResult
from untraced.obligations import WitnessContract
from untraced.reqparse import Requirement

HEAD = "a1b2c3d4" * 5


def make_req(rid, verifies=(), method=None):
    return Requirement(id=rid, level="software", title=f"title {rid}",
                       text="body", status="approved",
                       verifies_via=list(verifies),
                       verification_method=method)


def make_result(test_id, origin="target", verdict="PASS"):
    return TestResult(test_id=test_id, verdict=verdict, commit=HEAD,
                      evidence_file="evidence/run.log",
                      evidence_sha256=LOG_HASH,
                      ingested_at="2026-12-09T00:00:00Z",
                      evidence_origin=origin)


LOG_HASH = ""


class StubTrace:
    def __init__(self, statuses, pairs=None):
        self._statuses = statuses
        self.observed_pairs = pairs or {}

    def channel_for(self, req_id):
        return self._statuses.get(req_id, "absent")


class CoverageSplitTests(unittest.TestCase):
    def setUp(self):
        global LOG_HASH
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "evidence").mkdir()
        log = self.root / "evidence" / "run.log"
        log.write_text("log body\n", encoding="utf-8")
        LOG_HASH = hashlib.sha256(b"log body\n").hexdigest()

    def _report(self, reqs, links, tests, results, contracts=None,
                trace=None):
        graph, findings = build_graph(reqs, links, tests, results, [])
        return analyse(graph, self.root, HEAD, findings,
                       contracts=contracts or {}, trace=trace)

    def test_six_lines_exact(self):
        # R1: verified, no contract, target-origin result.
        # R2: verified, observed-trace contract, trace observed.
        # R3: observed-trace contract, trace absent -> not VERIFIED.
        # R4: no test at all.
        # R5: verified by host-origin evidence under artifact method.
        reqs = [
            make_req("V6-01", verifies=["T-01"]),
            make_req("V6-02", verifies=["T-02"]),
            make_req("V6-03", verifies=["T-03"]),
            make_req("V6-04"),
            make_req("V6-05", verifies=["T-05"], method="artifact"),
        ]
        links = [CodeLink(f"CU:s/a.c:f{i}", "s/a.c", f"f{i}", i,
                          [f"V6-0{i}"], [], []) for i in (1, 2, 3, 5)]
        tests = {
            "T-01": TestDef("T-01", verifies=["V6-01"]),
            "T-02": TestDef("T-02", verifies=["V6-02"]),
            "T-03": TestDef("T-03", verifies=["V6-03"]),
            "T-05": TestDef("T-05", verifies=["V6-05"], kind="host"),
        }
        results = [
            make_result("T-01"),
            make_result("T-02"),
            make_result("T-03"),
            make_result("T-05", origin="host"),
        ]
        contracts = {
            "V6-02": WitnessContract(
                req_id="V6-02", channels=["reported", "observed:trace"]),
            "V6-03": WitnessContract(
                req_id="V6-03", channels=["reported", "observed:trace"]),
        }
        trace = StubTrace(
            {"V6-02": "observed", "V6-03": "absent"},
            pairs={"V6-02": {"begin_us": 0, "end_us": 10,
                             "reply_blocked_us": 4}})
        report = self._report(reqs, links, tests, results,
                              contracts=contracts, trace=trace)
        by_id = {row.req.id: row for row in report.rows}
        self.assertEqual(by_id["V6-01"].state, "VERIFIED")
        self.assertEqual(by_id["V6-02"].state, "VERIFIED")
        self.assertNotEqual(by_id["V6-03"].state, "VERIFIED")
        self.assertEqual(by_id["V6-05"].state, "VERIFIED")
        m = report.metrics
        # Declared: code+test links -> R1, R2, R3, R5 (R4 has neither).
        self.assertEqual(m["declared_traceability"], (4, 5))
        # Test-result: every requirement except R4 has a verdict.
        self.assertEqual(m["test_result_coverage"], (4, 5))
        # Eligible witness: R2 and R3 carry Observed-channel contracts.
        self.assertEqual(m["eligible_witness_coverage"], (2, 5))
        # Corroborated: only R2 (contract satisfied + VERIFIED).
        self.assertEqual(m["corroborated_coverage"], (1, 5))
        # Target-verified: R1 and R2 (target origin). R5 is host
        # origin and must NOT count; R3 is not VERIFIED.
        self.assertEqual(m["target_verified_coverage"], (2, 5))
        # Unproven: R3 and R4.
        self.assertEqual(m["unproven"], (2, 5))
        # The champion lines are untouched.
        self.assertEqual(m["implementation"], (4, 5))
        self.assertEqual(m["test_linkage"], (4, 5))

    def test_empty_project_denominators(self):
        report = self._report([], [], {}, [])
        for name in ("declared_traceability", "test_result_coverage",
                     "eligible_witness_coverage",
                     "corroborated_coverage",
                     "target_verified_coverage", "unproven"):
            self.assertEqual(report.metrics[name], (0, 0), name)


if __name__ == "__main__":
    unittest.main()
