import json
import tempfile
import unittest
from pathlib import Path

from untraced.ingest import ingest_files, load_results, parse_qtclog_text

CLEAN = """noise line from the harness
TRACE-REQ SG-F-01 TEST=TEST-01 CASE=reading-ack RESULT=PASS MEASURED_MS=3 LIMIT_MS=50
TRACE-REQ SG-T-01 TEST=TEST-05 CASE=reply-roundtrip RESULT=PASS MEASURED_MS=42 LIMIT_MS=50
SUMMARY tests=2 failures=0
"""

CONTRADICTION = """TRACE-REQ SG-T-01 TEST=TEST-05 CASE=reply-roundtrip RESULT=PASS MEASURED_MS=63 LIMIT_MS=50
"""


class ParseTests(unittest.TestCase):
    def test_clean_log(self):
        records, findings = parse_qtclog_text(CLEAN, "run.log")
        self.assertEqual(len(records), 2)
        self.assertEqual(findings, [])
        self.assertTrue(all(r["verdict"] == "PASS" for r in records))

    def test_contradiction_recomputed_to_fail(self):
        records, _ = parse_qtclog_text(CONTRADICTION, "run.log")
        self.assertEqual(records[0]["claimed"], "PASS")
        self.assertEqual(records[0]["verdict"], "FAIL")
        self.assertTrue(records[0]["contradiction"])

    def test_measured_equal_to_limit_is_a_pass(self):
        text = ("TRACE-REQ SG-S-02 TEST=TEST-09 CASE=evidence-binding "
                "RESULT=PASS MEASURED_MS=0 LIMIT_MS=0\n")
        records, _ = parse_qtclog_text(text, "run.log")
        self.assertEqual(records[0]["verdict"], "PASS")
        self.assertFalse(records[0]["contradiction"])

    def test_malformed_marker_warns_never_silent(self):
        records, findings = parse_qtclog_text(
            "TRACE-REQ SG-F-01 RESULT=MAYBE\n", "run.log")
        self.assertEqual(records, [])
        self.assertEqual([f.code for f in findings], ["MALFORMED_MARKER"])

    def test_summary_mismatch_warns(self):
        text = CLEAN.replace("tests=2", "tests=7")
        _, findings = parse_qtclog_text(text, "run.log")
        self.assertEqual([f.code for f in findings], ["LOG_SUMMARY_MISMATCH"])

    def test_qtc_result_form(self):
        text = 'QTC-RESULT test=T-01 verdict=PASS duration_ms=48 detail="ok"\n'
        records, findings = parse_qtclog_text(text, "run.log")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["test_id"], "T-01")
        self.assertEqual(records[0]["detail"], "ok")


class IngestFilesTests(unittest.TestCase):
    def _project(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "evidence").mkdir()
        log = root / "evidence" / "run.log"
        log.write_text(CLEAN, encoding="utf-8")
        return root, log

    def test_manifest_and_results_written(self):
        root, log = self._project()
        manifest, findings = ingest_files(
            root, [log], commit="a1b2c3d4" * 5, target="qemu-x86_64-qnx800",
            exit_code=0)
        self.assertEqual(findings, [])
        self.assertEqual(manifest["commit"], "a1b2c3d4" * 5)
        self.assertIn("tool_version", manifest)
        self.assertEqual(manifest["source_files"][0]["records"], 2)
        self.assertTrue(manifest["source_files"][0]["sha256"])
        run_file = root / "evidence" / "runs" / f"{manifest['run_id']}.json"
        self.assertTrue(run_file.is_file())
        results = load_results(root)
        self.assertEqual(len(results), 2)
        self.assertTrue(all(r.commit == "a1b2c3d4" * 5 for r in results))

    def test_test_map_applied(self):
        root, log = self._project()
        (root / "evidence" / "test-map.toml").write_text(
            '[map]\n"TEST-01" = "T-01"\n"TEST-05" = "T-05"\n',
            encoding="utf-8")
        ingest_files(root, [log], commit="a1b2c3d4" * 5, exit_code=0)
        ids = sorted(r.test_id for r in load_results(root))
        self.assertEqual(ids, ["T-01", "T-05"])

    def test_aborted_run_marks_everything_error(self):
        root, log = self._project()
        _, findings = ingest_files(
            root, [log], commit="a1b2c3d4" * 5, exit_code=139)
        self.assertIn("RUN_ABORTED", [f.code for f in findings])
        results = load_results(root)
        self.assertTrue(all(r.verdict == "ERROR" and r.run_crash
                            for r in results))

    def test_results_append_across_runs(self):
        root, log = self._project()
        ingest_files(root, [log], commit="a1b2c3d4" * 5, exit_code=0)
        ingest_files(root, [log], commit="b2c3d4e5" * 5, exit_code=0)
        self.assertEqual(len(load_results(root)), 4)


if __name__ == "__main__":
    unittest.main()
