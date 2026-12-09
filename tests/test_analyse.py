import hashlib
import tempfile
import unittest
from pathlib import Path

from untraced.analyse import analyse, derive_verdict
from untraced.codescan import CodeLink
from untraced.graph import build_graph
from untraced.model import TestDef, TestResult
from untraced.reqparse import Requirement

HEAD = "a1b2c3d4" * 5


def make_req(rid, verifies=(), status="approved"):
    return Requirement(id=rid, level="software", title=f"title {rid}",
                       text="body", status=status,
                       verifies_via=list(verifies))


def make_result(test_id, verdict="PASS", commit=HEAD, req_id=None,
                evidence_file="evidence/run.log", evidence_sha256=""):
    return TestResult(test_id=test_id, verdict=verdict, commit=commit,
                      req_id=req_id, evidence_file=evidence_file,
                      evidence_sha256=evidence_sha256,
                      ingested_at="2026-12-05T00:00:00Z")


class AnalyseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "evidence").mkdir()
        log = self.root / "evidence" / "run.log"
        log.write_text("log body\n", encoding="utf-8")
        self.log_hash = hashlib.sha256(b"log body\n").hexdigest()

    def _report(self, reqs, links, tests, results):
        graph, findings = build_graph(reqs, links, tests, results, [])
        return analyse(graph, self.root, HEAD, findings)

    def test_orphan_classes_and_verified(self):
        reqs = [
            make_req("SG-A-01", verifies=["T-01"]),   # fully verified
            make_req("SG-A-02", verifies=["T-02"]),   # code missing -> NO_CODE
            make_req("SG-A-03"),                       # test missing -> NO_TEST
            make_req("SG-A-04"),                       # neither -> FULL
        ]
        links = [
            CodeLink("CU:s/a.c:f1", "s/a.c", "f1", 1, ["SG-A-01"], [], []),
            CodeLink("CU:s/a.c:f3", "s/a.c", "f3", 9, ["SG-A-03"], [], []),
        ]
        tests = {
            "T-01": TestDef("T-01", verifies=["SG-A-01"]),
            "T-02": TestDef("T-02", verifies=["SG-A-02"]),
        }
        results = [
            make_result("T-01", evidence_sha256=self.log_hash),
            make_result("T-02", evidence_sha256=self.log_hash),
        ]
        report = self._report(reqs, links, tests, results)
        by_id = {row.req.id: row for row in report.rows}
        self.assertEqual(by_id["SG-A-01"].state, "VERIFIED")
        self.assertIsNone(by_id["SG-A-01"].orphan)
        self.assertEqual(by_id["SG-A-02"].orphan, "ORPHAN_NO_CODE")
        # A no-code orphan can still be VERIFIED by state: the state
        # machine judges test evidence; orphanage is reported separately.
        self.assertEqual(by_id["SG-A-02"].state, "VERIFIED")
        self.assertEqual(by_id["SG-A-03"].orphan, "ORPHAN_NO_TEST")
        self.assertEqual(by_id["SG-A-04"].orphan, "ORPHAN_FULL")
        self.assertEqual(report.metrics["implementation"], (2, 4))
        self.assertEqual(report.metrics["verification"], (2, 4))
        self.assertEqual(report.metrics["test_linkage"], (2, 4))
        self.assertFalse(report.complete)

    def test_failing_result(self):
        reqs = [make_req("SG-A-01", verifies=["T-01"])]
        links = [CodeLink("CU:s/a.c:f1", "s/a.c", "f1", 1, ["SG-A-01"], [], [])]
        tests = {"T-01": TestDef("T-01", verifies=["SG-A-01"])}
        results = [make_result("T-01", verdict="FAIL",
                               evidence_sha256=self.log_hash)]
        report = self._report(reqs, links, tests, results)
        self.assertEqual(report.rows[0].state, "FAILING")

    def test_commit_drift_is_stale(self):
        reqs = [make_req("SG-A-01", verifies=["T-01"])]
        links = [CodeLink("CU:s/a.c:f1", "s/a.c", "f1", 1, ["SG-A-01"], [], [])]
        tests = {"T-01": TestDef("T-01", verifies=["SG-A-01"])}
        results = [make_result("T-01", commit="b2c3d4e5" * 5,
                               evidence_sha256=self.log_hash)]
        report = self._report(reqs, links, tests, results)
        self.assertEqual(report.rows[0].state, "STALE")
        self.assertIn("STALE_COMMIT", [f.code for f in report.findings])

    def test_hash_mismatch_is_stale_and_error(self):
        reqs = [make_req("SG-A-01", verifies=["T-01"])]
        links = [CodeLink("CU:s/a.c:f1", "s/a.c", "f1", 1, ["SG-A-01"], [], [])]
        tests = {"T-01": TestDef("T-01", verifies=["SG-A-01"])}
        results = [make_result("T-01", evidence_sha256="0" * 64)]
        report = self._report(reqs, links, tests, results)
        self.assertEqual(report.rows[0].state, "STALE")
        stale = [f for f in report.findings if f.code == "STALE_ARTIFACT_HASH"]
        self.assertEqual(len(stale), 1)
        self.assertEqual(stale[0].severity, "ERROR")

    def test_unknown_commit_caps_at_stale(self):
        reqs = [make_req("SG-A-01", verifies=["T-01"])]
        links = [CodeLink("CU:s/a.c:f1", "s/a.c", "f1", 1, ["SG-A-01"], [], [])]
        tests = {"T-01": TestDef("T-01", verifies=["SG-A-01"])}
        results = [make_result("T-01", commit="UNKNOWN",
                               evidence_sha256=self.log_hash)]
        report = self._report(reqs, links, tests, results)
        self.assertEqual(report.rows[0].state, "STALE")

    def test_dangling_and_one_sided(self):
        reqs = [make_req("SG-A-01", verifies=["T-01"])]
        links = [CodeLink("CU:s/a.c:f1", "s/a.c", "f1", 1,
                          ["SG-A-01", "SG-Z-99"], [], [])]
        tests = {"T-01": TestDef("T-01", verifies=[])}  # one-sided
        graph, findings = build_graph(reqs, links, tests, [], [])
        codes = [f.code for f in findings]
        self.assertIn("DANGLING_CODE_LINK", codes)
        self.assertIn("ONE_SIDED_LINK", codes)

    def test_derive_verdict(self):
        r_pass = make_result("T-01")
        r_fail = make_result("T-02", verdict="FAIL")
        r_skip = make_result("T-03", verdict="SKIP")
        self.assertEqual(derive_verdict([], {}), "NONE")
        self.assertEqual(
            derive_verdict(["T-01"], {"T-01": r_pass}), "PASS")
        self.assertEqual(
            derive_verdict(["T-01", "T-02"],
                           {"T-01": r_pass, "T-02": r_fail}), "FAIL")
        self.assertEqual(
            derive_verdict(["T-01", "T-02"], {"T-01": r_pass}), "PARTIAL")
        self.assertEqual(
            derive_verdict(["T-03"], {"T-03": r_skip}), "NONE")


if __name__ == "__main__":
    unittest.main()
