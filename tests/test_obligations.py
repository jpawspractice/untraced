"""v3 obligations: verification methods, method enforcement in both
directions, witness contracts, scenario completeness, run binding,
and the multi-finding rule (a requirement carries a SET of codes)."""

import hashlib
import tempfile
import unittest
from pathlib import Path

from untraced.analyse import analyse
from untraced.channels import TraceCapture
from untraced.codescan import CodeLink
from untraced.graph import build_graph
from untraced.model import TestDef, TestResult
from untraced.obligations import (
    WitnessContract, load_witness_contracts, method_for)
from untraced.reqparse import (
    ReqParseError, Requirement, parse_requirement_file)

HEAD = "a1b2c3d4" * 5


def make_req(rid, verifies=(), method=None, status="approved"):
    return Requirement(id=rid, level="software", title=f"title {rid}",
                       text="body", status=status,
                       verifies_via=list(verifies),
                       verification_method=method)


def make_result(test_id, verdict="PASS", commit=HEAD, req_id=None,
                origin="target", evidence_sha256="", run_id="run-1",
                case=""):
    return TestResult(test_id=test_id, verdict=verdict, commit=commit,
                      req_id=req_id, evidence_file="evidence/run.log",
                      evidence_sha256=evidence_sha256,
                      ingested_at="2026-12-05T00:00:00Z",
                      evidence_origin=origin, run_id=run_id, case=case)


class ObligationBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "evidence").mkdir()
        log = self.root / "evidence" / "run.log"
        log.write_text("log body\n", encoding="utf-8")
        self.log_hash = hashlib.sha256(b"log body\n").hexdigest()

    def _report(self, reqs, links, tests, results, **kwargs):
        graph, findings = build_graph(reqs, links, tests, results, [])
        return analyse(graph, self.root, HEAD, findings, **kwargs)

    def _linked(self, rid, tid):
        return [CodeLink(f"CU:s/a.c:{rid}", "s/a.c", "f", 1, [rid], [], [])]


class MethodEnforcementTests(ObligationBase):
    def test_target_requirement_rejects_host_evidence(self):
        reqs = [make_req("SG-A-01", verifies=["T-01"],
                         method="target-functional")]
        tests = {"T-01": TestDef("T-01", verifies=["SG-A-01"],
                                 kind="target")}
        results = [make_result("T-01", origin="host",
                               evidence_sha256=self.log_hash)]
        report = self._report(reqs, self._linked("SG-A-01", "T-01"),
                              tests, results)
        row = report.rows[0]
        self.assertNotEqual(row.state, "VERIFIED")
        self.assertEqual(row.state, "NO_EVIDENCE")
        self.assertIn("EVIDENCE_METHOD_MISMATCH", row.finding_codes)

    def test_target_requirement_accepts_target_evidence(self):
        reqs = [make_req("SG-A-01", verifies=["T-01"],
                         method="target-timing")]
        tests = {"T-01": TestDef("T-01", verifies=["SG-A-01"],
                                 kind="target")}
        results = [make_result("T-01", origin="target",
                               evidence_sha256=self.log_hash)]
        report = self._report(reqs, self._linked("SG-A-01", "T-01"),
                              tests, results)
        self.assertEqual(report.rows[0].state, "VERIFIED")

    def test_host_tool_requirement_verifies_on_host_evidence(self):
        # The SG-S-02/SG-S-03 flaw, fixed: host-evidenced requirements
        # CAN reach VERIFIED when their method's obligations are met.
        reqs = [make_req("SG-A-01", verifies=["T-01"])]  # derived method
        tests = {"T-01": TestDef("T-01", verifies=["SG-A-01"],
                                 kind="host")}
        self.assertEqual(method_for(reqs[0], tests), "host-tool")
        results = [make_result("T-01", origin="host",
                               evidence_sha256=self.log_hash)]
        report = self._report(reqs, self._linked("SG-A-01", "T-01"),
                              tests, results)
        self.assertEqual(report.rows[0].state, "VERIFIED")

    def test_artifact_requirement_accepts_host_evidence(self):
        reqs = [make_req("SG-A-01", verifies=["T-01"], method="artifact")]
        tests = {"T-01": TestDef("T-01", verifies=["SG-A-01"],
                                 kind="host")}
        results = [make_result("T-01", origin="host",
                               evidence_sha256=self.log_hash)]
        report = self._report(reqs, self._linked("SG-A-01", "T-01"),
                              tests, results)
        self.assertEqual(report.rows[0].state, "VERIFIED")

    def test_policy_requirement_accepts_host_evidence(self):
        reqs = [make_req("SG-A-01", verifies=["T-01"],
                         method="policy-compilation")]
        tests = {"T-01": TestDef("T-01", verifies=["SG-A-01"],
                                 kind="host")}
        results = [make_result("T-01", origin="host",
                               evidence_sha256=self.log_hash)]
        report = self._report(reqs, self._linked("SG-A-01", "T-01"),
                              tests, results)
        self.assertEqual(report.rows[0].state, "VERIFIED")


class WitnessContractTests(ObligationBase):
    def _setup(self, channels, codes=()):
        reqs = [make_req("SG-T-01", verifies=["T-05"],
                         method="target-timing")]
        tests = {"T-05": TestDef("T-05", verifies=["SG-T-01"],
                                 kind="target")}
        results = [make_result("T-05", req_id="SG-T-01",
                               evidence_sha256=self.log_hash)]
        contract = WitnessContract(
            req_id="SG-T-01", behaviour="round trip",
            outcome="within limit", evidence_quality="corroborated",
            channels=list(channels), slog2_codes=list(codes))
        return reqs, tests, results, {"SG-T-01": contract}

    def test_marker_alone_never_satisfies_trace_contract(self):
        reqs, tests, results, contracts = self._setup(
            ["reported", "observed:trace"])
        report = self._report(reqs, self._linked("SG-T-01", "T-05"),
                              tests, results, contracts=contracts,
                              trace=TraceCapture())
        row = report.rows[0]
        self.assertEqual(row.state, "PARTIAL")  # capped, never VERIFIED
        self.assertIn("WITNESS_MISMATCH", row.finding_codes)

    def test_observed_pair_satisfies_trace_contract(self):
        reqs, tests, results, contracts = self._setup(
            ["reported", "observed:trace"])
        trace = TraceCapture(observed_pairs={
            "SG-T-01": {"begin_us": 0, "end_us": 42000,
                        "reply_blocked_us": 38800}})
        report = self._report(reqs, self._linked("SG-T-01", "T-05"),
                              tests, results, contracts=contracts,
                              trace=trace)
        self.assertEqual(report.rows[0].state, "VERIFIED")

    def test_unreliable_window_is_evidence_unreliable(self):
        reqs, tests, results, contracts = self._setup(
            ["reported", "observed:trace"])
        trace = TraceCapture(
            observed_pairs={"SG-T-01": {"begin_us": 0, "end_us": 42000,
                                        "reply_blocked_us": None}},
            unreliable_reqs={"SG-T-01"})
        report = self._report(reqs, self._linked("SG-T-01", "T-05"),
                              tests, results, contracts=contracts,
                              trace=trace)
        row = report.rows[0]
        self.assertEqual(row.state, "PARTIAL")
        self.assertIn("EVIDENCE_UNRELIABLE", row.finding_codes)

    def test_slog2_contract_needs_the_server_record(self):
        reqs, tests, results, contracts = self._setup(
            ["reported", "observed:slog2"], codes=[102])
        missing = self._report(reqs, self._linked("SG-T-01", "T-05"),
                               tests, results, contracts=contracts,
                               slog={})
        self.assertIn("WITNESS_MISMATCH",
                      missing.rows[0].finding_codes)
        present = self._report(reqs, self._linked("SG-T-01", "T-05"),
                               tests, results, contracts=contracts,
                               slog={"SG-T-01": {102}})
        self.assertEqual(present.rows[0].state, "VERIFIED")

    def test_contract_loader_round_trip(self):
        tests_dir = self.root / "tests"
        tests_dir.mkdir()
        (tests_dir / "witness.toml").write_text(
            '[contract."SG-T-02"]\n'
            'behaviour = "delayed reply"\n'
            'channels = ["reported", "observed:trace", '
            '"observed:slog2"]\n'
            "slog2_codes = [102]\n", encoding="utf-8")
        contracts, findings = load_witness_contracts(tests_dir)
        self.assertEqual(findings, [])
        contract = contracts["SG-T-02"]
        self.assertEqual(contract.slog2_codes, [102])
        self.assertIn("observed:trace", contract.channels)


class ScenarioAndRunBindingTests(ObligationBase):
    def test_missing_declared_scenario_is_flagged(self):
        reqs = [make_req("SG-A-01", verifies=["T-01"])]
        tests = {"T-01": TestDef("T-01", verifies=["SG-A-01"],
                                 cases=["ack", "overshoot"])}
        results = [make_result("T-01", case="ack",
                               evidence_sha256=self.log_hash)]
        report = self._report(reqs, self._linked("SG-A-01", "T-01"),
                              tests, results)
        self.assertIn("MISSING_SCENARIO",
                      report.rows[0].finding_codes)

    def test_all_scenarios_recorded_is_clean(self):
        reqs = [make_req("SG-A-01", verifies=["T-01"])]
        tests = {"T-01": TestDef("T-01", verifies=["SG-A-01"],
                                 cases=["ack", "overshoot"])}
        results = [make_result("T-01", case="ack",
                               evidence_sha256=self.log_hash),
                   make_result("T-01", case="overshoot",
                               evidence_sha256=self.log_hash)]
        report = self._report(reqs, self._linked("SG-A-01", "T-01"),
                              tests, results)
        self.assertNotIn("MISSING_SCENARIO",
                         report.rows[0].finding_codes)
        self.assertEqual(report.rows[0].state, "VERIFIED")

    def test_foreign_run_id_is_flagged(self):
        runs = self.root / "evidence" / "runs"
        runs.mkdir()
        (runs / "run-1.json").write_text(
            '{"run_id": "run-1"}\n', encoding="utf-8")
        reqs = [make_req("SG-A-01", verifies=["T-01"])]
        tests = {"T-01": TestDef("T-01", verifies=["SG-A-01"])}
        results = [make_result("T-01", req_id="SG-A-01",
                               run_id="run-foreign",
                               evidence_sha256=self.log_hash)]
        report = self._report(reqs, self._linked("SG-A-01", "T-01"),
                              tests, results)
        self.assertIn("RUN_ID_MISMATCH", report.rows[0].finding_codes)


class MultiFindingTests(ObligationBase):
    def test_findings_coexist_never_collapse(self):
        # One requirement, two independent defects at once: stale
        # evidence AND a one-sided link. Both codes must be carried.
        reqs = [make_req("SG-A-01", verifies=["T-01"])]
        tests = {"T-01": TestDef("T-01", verifies=[])}  # one-sided
        results = [make_result("T-01", commit="b2c3d4e5" * 5,
                               evidence_sha256=self.log_hash)]
        report = self._report(reqs, self._linked("SG-A-01", "T-01"),
                              tests, results)
        codes = report.rows[0].finding_codes
        self.assertIn("STALE_COMMIT", codes)
        self.assertIn("ONE_SIDED_LINK", codes)
        self.assertEqual(report.rows[0].state, "STALE")


class MethodHeaderParseTests(unittest.TestCase):
    def test_method_header_parsed_and_validated(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        good = root / "good.md"
        good.write_text(
            "## SG-A-01\n```qtc-req\nid: SG-A-01\nlevel: software\n"
            "title: t\nstatus: approved\nverifies_via: T-01\n"
            "verification_method: artifact\n```\nBody.\n",
            encoding="utf-8")
        reqs = parse_requirement_file(good, root)
        self.assertEqual(reqs[0].verification_method, "artifact")
        bad = root / "bad.md"
        bad.write_text(
            "## SG-A-01\n```qtc-req\nid: SG-A-01\nlevel: software\n"
            "title: t\nstatus: approved\n"
            "verification_method: vibes\n```\nBody.\n",
            encoding="utf-8")
        with self.assertRaises(ReqParseError):
            parse_requirement_file(bad, root)


if __name__ == "__main__":
    unittest.main()
