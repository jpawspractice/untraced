"""JUnit adapter tests, run against the frozen fixture corpus
(tests/fixtures/junit/safegate-junit.xml) plus inline documents for the
mapping and error paths.

The fixture is a HOST run: every record it produces must carry the
UNVERIFIED_FOR_TARGET label (v1 E05 -- host evidence is not target
evidence).
"""

import re
import tempfile
import unittest
from pathlib import Path

from untraced.ingest import IngestError, load_results
from untraced.ingest_junit import ingest_junit_files, parse_junit_text

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "junit" / "safegate-junit.xml"
COMMIT = "a1b2c3d4" * 5

TEST_MAP = {
    "safegate.client.test_reading_ack": "TEST-01",
    "safegate.client.test_malformed_reject": "TEST-02",
    "safegate.client.test_stale_detection": "TEST-03",
    "safegate.client.test_reply_roundtrip": "TEST-05",
    "safegate.client.test_reply_timeout": "TEST-06",
    "safegate.pack.test_evidence_binding": "TEST-09",
}


class JunitFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = FIXTURE.read_text(encoding="utf-8")
        cls.records, cls.findings = parse_junit_text(
            cls.text, "junit/safegate-junit.xml")
        cls.by_id = {r["test_id"]: r for r in cls.records}

    def test_fixture_parses_despite_unbound_qtc_prefix(self):
        # The corpus spells the attribute qtc:id without declaring the
        # namespace; the adapter must still parse all 6 testcases.
        self.assertEqual(len(self.records), 6)
        self.assertEqual(self.findings, [])

    def test_verdicts_pass_fail_skip(self):
        self.assertEqual(self.by_id["TEST-01"]["verdict"], "PASS")
        self.assertEqual(self.by_id["TEST-02"]["verdict"], "PASS")
        self.assertEqual(self.by_id["TEST-03"]["verdict"], "FAIL")
        self.assertEqual(self.by_id["TEST-05"]["verdict"], "PASS")
        self.assertEqual(self.by_id["TEST-06"]["verdict"], "PASS")
        self.assertEqual(self.by_id["TEST-09"]["verdict"], "SKIP")

    def test_failure_detail_carried(self):
        self.assertIn("STALE not raised within 2500 ms",
                      self.by_id["TEST-03"]["detail"])

    def test_every_record_labelled_unverified_for_target(self):
        for rec in self.records:
            self.assertIn("UNVERIFIED_FOR_TARGET", rec["detail"])

    def test_durations_converted_to_ms(self):
        self.assertEqual(self.by_id["TEST-05"]["duration_ms"], 44)
        self.assertEqual(self.by_id["TEST-03"]["duration_ms"], 2500)

    def test_absent_tests_have_no_record(self):
        for absent in ("TEST-04", "TEST-07", "TEST-08", "TEST-10"):
            self.assertNotIn(absent, self.by_id)


class JunitMappingTests(unittest.TestCase):
    def test_test_map_fallback_when_no_qtc_id(self):
        text = re.sub(r'\s+qtc:id="[^"]*"', "",
                      FIXTURE.read_text(encoding="utf-8"))
        records, findings = parse_junit_text(text, "x.xml", TEST_MAP)
        self.assertEqual(findings, [])
        self.assertEqual({r["test_id"] for r in records},
                         set(TEST_MAP.values()))

    def test_unmapped_results_kept_with_warning(self):
        text = FIXTURE.read_text(encoding="utf-8")
        text = re.sub(r'\s+qtc:id="[^"]*"', "", text)
        records, findings = parse_junit_text(text, "x.xml")
        self.assertEqual(len(records), 6)
        self.assertEqual(
            sum(1 for f in findings if f.code == "UNMAPPED_TEST"), 6)
        self.assertIn("safegate.client.test_reading_ack",
                      {r["test_id"] for r in records})

    def test_error_element_maps_to_error_verdict(self):
        xml = ('<testsuite name="s" tests="1">'
               '<testcase classname="a.b" name="test_boom" time="0.001">'
               '<error message="harness died"/></testcase></testsuite>')
        records, _ = parse_junit_text(xml, "x.xml")
        self.assertEqual(records[0]["verdict"], "ERROR")

    def test_malformed_xml_raises_ingest_error(self):
        with self.assertRaises(IngestError):
            parse_junit_text("<testsuites><testsuite>", "x.xml")

    def test_wrong_root_raises_ingest_error(self):
        with self.assertRaises(IngestError):
            parse_junit_text("<html></html>", "x.xml")


class JunitIngestTests(unittest.TestCase):
    def test_ingest_writes_manifest_and_labelled_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "evidence").mkdir()
            manifest, findings = ingest_junit_files(
                root, [FIXTURE], commit=COMMIT)
            self.assertEqual(findings, [])
            self.assertEqual(manifest["evidence_class"],
                             "UNVERIFIED_FOR_TARGET")
            self.assertEqual(manifest["source_files"][0]["format"],
                             "junit")
            self.assertEqual(manifest["source_files"][0]["records"], 6)
            results = load_results(root)
            self.assertEqual(len(results), 6)
            by_id = {r.test_id: r for r in results}
            self.assertEqual(by_id["TEST-03"].verdict, "FAIL")
            self.assertEqual(by_id["TEST-09"].verdict, "SKIP")
            for result in results:
                self.assertIn("UNVERIFIED_FOR_TARGET", result.detail)
                self.assertEqual(result.commit, COMMIT)


if __name__ == "__main__":
    unittest.main()
