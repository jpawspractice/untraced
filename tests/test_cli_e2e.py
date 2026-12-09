"""End-to-end CLI test over a self-contained fixture project built in a
temp dir: scan -> ingest -> check -> report, with real exit codes."""

import json
import tempfile
import unittest
from pathlib import Path

from untraced.__main__ import main

COMMIT = "a1b2c3d4" * 5

REQS = """## DEMO-F-01
```qtc-req
id: DEMO-F-01
level: software
title: First demo requirement
status: approved
verifies_via: T-01
```
The system shall do the first thing.

## DEMO-F-02
```qtc-req
id: DEMO-F-02
level: software
title: Second demo requirement
status: approved
verifies_via: T-02
```
The system shall do the second thing.
"""

C_SRC = """/* @req DEMO-F-01 */
int first_thing(void)
{
    return 1;
}

/* @req DEMO-F-02 */
int second_thing(void)
{
    return 2;
}
"""

TESTS_TOML = """[[test]]
id = "T-01"
title = "first"
verifies = ["DEMO-F-01"]
kind = "target"

[[test]]
id = "T-02"
title = "second"
verifies = ["DEMO-F-02"]
kind = "target"
"""

TEST_MAP = '[map]\n"TEST-01" = "T-01"\n"TEST-02" = "T-02"\n'


def build_project(root: Path, second_verdict: str) -> Path:
    (root / "requirements").mkdir(parents=True)
    (root / "requirements" / "demo.md").write_text(REQS, encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "demo.c").write_text(C_SRC, encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "tests.toml").write_text(TESTS_TOML, encoding="utf-8")
    (root / "evidence").mkdir()
    (root / "evidence" / "test-map.toml").write_text(TEST_MAP,
                                                     encoding="utf-8")
    log = root / "evidence" / "run.log"
    log.write_text(
        "TRACE-REQ DEMO-F-01 TEST=TEST-01 CASE=first RESULT=PASS "
        "MEASURED_MS=3 LIMIT_MS=50\n"
        f"TRACE-REQ DEMO-F-02 TEST=TEST-02 CASE=second "
        f"RESULT={second_verdict} MEASURED_MS=4 LIMIT_MS=50\n",
        encoding="utf-8")
    return log


class CliE2ETests(unittest.TestCase):
    def _run_project(self, second_verdict):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        log = build_project(root, second_verdict)
        self.assertEqual(main(["--root", str(root), "scan"]), 0)
        self.assertTrue((root / "out" / "graph.json").is_file())
        self.assertEqual(
            main(["--root", str(root), "ingest", str(log),
                  "--commit", COMMIT, "--exit-code", "0"]), 0)
        return root

    def test_failing_project_exits_1_and_reports_verdict_first(self):
        root = self._run_project("FAIL")
        self.assertEqual(main(["--root", str(root), "check"]), 1)
        self.assertEqual(main(["--root", str(root), "report"]), 1)
        html_text = (root / "out" / "matrix.html").read_text(
            encoding="utf-8")
        self.assertIn("PACK: INCOMPLETE", html_text)
        self.assertLess(html_text.index("PACK: INCOMPLETE"),
                        html_text.index("Traceability matrix"))
        gaps = json.loads((root / "out" / "gaps.json").read_text(
            encoding="utf-8"))
        self.assertFalse(gaps["complete"])
        self.assertEqual(gaps["states"]["FAILING"], 1)
        self.assertEqual(gaps["states"]["VERIFIED"], 1)

    def test_clean_project_exits_0(self):
        root = self._run_project("PASS")
        self.assertEqual(main(["--root", str(root), "check"]), 0)
        gaps_html = main(["--root", str(root), "report"])
        self.assertEqual(gaps_html, 0)
        html_text = (root / "out" / "matrix.html").read_text(
            encoding="utf-8")
        self.assertIn("PACK: COMPLETE", html_text)


if __name__ == "__main__":
    unittest.main()
