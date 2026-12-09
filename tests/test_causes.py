"""Root-cause repair grouping (v3 section 6): findings sharing a
cause collapse into ONE block with ONE legitimate repair; the repair
is always a re-execution or re-binding, never an edit to the judged
artifact."""

import hashlib
import tempfile
import unittest
from pathlib import Path

from untraced.analyse import analyse
from untraced.codescan import CodeLink
from untraced.graph import build_graph
from untraced.model import TestDef, TestResult
from untraced.report import HARD_RULE, gaps_json, root_causes
from untraced.reqparse import Requirement

HEAD = "a1b2c3d4" * 5
OLD = "b2c3d4e5" * 5


def make_req(rid, verifies=()):
    return Requirement(id=rid, level="software", title=f"title {rid}",
                       text="body", status="approved",
                       verifies_via=list(verifies))


def make_result(test_id, commit=OLD):
    return TestResult(test_id=test_id, verdict="PASS", commit=commit,
                      evidence_file="evidence/run.log",
                      evidence_sha256="",
                      ingested_at="2026-12-05T00:00:00Z")


class RootCauseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "evidence").mkdir()
        (self.root / "evidence" / "run.log").write_text(
            "log\n", encoding="utf-8")

    def test_shared_stale_commit_groups_into_one_cause(self):
        reqs = [make_req("SG-A-01", ["T-01"]), make_req("SG-A-02", ["T-02"]),
                make_req("SG-A-03", ["T-03"])]
        links = [CodeLink(f"CU:s/a.c:{r.id}", "s/a.c", "f", 1,
                          [r.id], [], []) for r in reqs]
        tests = {f"T-0{i}": TestDef(f"T-0{i}", verifies=[f"SG-A-0{i}"])
                 for i in (1, 2, 3)}
        results = [make_result(f"T-0{i}") for i in (1, 2, 3)]
        graph, findings = build_graph(reqs, links, tests, results, [])
        report = analyse(graph, self.root, HEAD, findings)
        causes = root_causes(report)
        self.assertEqual(len(causes), 1)
        cause = causes[0]
        self.assertEqual(cause["requirements"],
                         ["SG-A-01", "SG-A-02", "SG-A-03"])
        self.assertEqual(cause["finding_codes"], ["STALE_COMMIT"])
        self.assertIn("re-run", cause["repair"])
        # The repair must never suggest editing the judged artifact.
        self.assertNotIn("edit the requirement", cause["repair"].lower())
        # And it is carried into gaps.json.
        self.assertEqual(gaps_json(report)["root_causes"], causes)

    def test_single_requirement_stale_is_not_a_group(self):
        reqs = [make_req("SG-A-01", ["T-01"])]
        links = [CodeLink("CU:s/a.c:f", "s/a.c", "f", 1,
                          ["SG-A-01"], [], [])]
        tests = {"T-01": TestDef("T-01", verifies=["SG-A-01"])}
        graph, findings = build_graph(
            reqs, links, tests, [make_result("T-01")], [])
        report = analyse(graph, self.root, HEAD, findings)
        self.assertEqual(root_causes(report), [])

    def test_hard_rule_text(self):
        self.assertIn("never modifies requirements", HARD_RULE)
        self.assertIn("relaxes limits", HARD_RULE)


if __name__ == "__main__":
    unittest.main()
