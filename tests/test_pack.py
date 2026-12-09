"""Pack builder + verify tests over a self-contained fixture project.

Fail-closed contract under test:
- a clean project packs GREEN and verifies with exit 0;
- tampering with a copied artifact inside the pack fails verify;
- changing a cited source file after the pack was built fails verify;
- a project with a failing requirement packs RED (honestly), and
  verify refuses it (exit 1) even though every hash is intact;
- a missing pack is a usage error (exit 2).
"""

import json
import tempfile
import unittest
from pathlib import Path

from untraced.__main__ import _pipeline, main
from untraced.config import load_config
from untraced.pack import verify_pack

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


class PackTests(unittest.TestCase):
    def _project_with_pack(self, second_verdict):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        log = build_project(root, second_verdict)
        self.assertEqual(
            main(["--root", str(root), "ingest", str(log),
                  "--commit", COMMIT, "--exit-code", "0"]), 0)
        pack_rc = main(["--root", str(root), "pack"])
        manifest = json.loads(
            (root / "pack" / "manifest.json").read_text(encoding="utf-8"))
        return root, pack_rc, manifest

    def _verify_findings(self, root):
        graph, rep = _pipeline(root, load_config(root))
        return verify_pack(root, root / "pack", graph, rep)

    def test_clean_pack_is_green_and_verifies(self):
        root, pack_rc, manifest = self._project_with_pack("PASS")
        self.assertEqual(pack_rc, 0)
        self.assertEqual(manifest["verdict"], "GREEN")
        self.assertTrue(manifest["green"])
        self.assertEqual(manifest["counts"]["error_findings"], 0)
        self.assertEqual(manifest["counts"]["failing_requirements"], 0)
        self.assertEqual(manifest["counts"]["verified_requirements"], 2)
        paths = {a["path"] for a in manifest["artifacts"]}
        self.assertIn("artifacts/requirements/demo.md", paths)
        self.assertIn("artifacts/src/demo.c", paths)
        self.assertIn("artifacts/evidence/run.log", paths)
        self.assertIn("index.html", paths)
        findings, green = self._verify_findings(root)
        self.assertEqual(findings, [])
        self.assertTrue(green)
        self.assertEqual(main(["--root", str(root), "verify"]), 0)

    def test_tampered_pack_artifact_fails_verify(self):
        root, _, _ = self._project_with_pack("PASS")
        target = root / "pack" / "artifacts" / "evidence" / "run.log"
        with target.open("a", encoding="utf-8") as fh:
            fh.write("TRACE-REQ DEMO-F-02 TEST=TEST-02 CASE=second "
                     "RESULT=PASS MEASURED_MS=1 LIMIT_MS=50\n")
        findings, green = self._verify_findings(root)
        self.assertFalse(green)
        self.assertIn("PACK_HASH_MISMATCH", {f.code for f in findings})
        self.assertEqual(main(["--root", str(root), "verify"]), 1)

    def test_source_changed_after_pack_fails_verify(self):
        root, _, _ = self._project_with_pack("PASS")
        with (root / "evidence" / "run.log").open(
                "a", encoding="utf-8") as fh:
            fh.write("# re-run pending\n")
        findings, green = self._verify_findings(root)
        self.assertFalse(green)
        self.assertIn("PACK_SOURCE_CHANGED", {f.code for f in findings})
        self.assertEqual(main(["--root", str(root), "verify"]), 1)

    def test_failing_project_packs_red_and_verify_refuses(self):
        root, pack_rc, manifest = self._project_with_pack("FAIL")
        self.assertEqual(pack_rc, 1)
        self.assertEqual(manifest["verdict"], "RED")
        self.assertFalse(manifest["green"])
        self.assertEqual(manifest["counts"]["failing_requirements"], 1)
        # Integrity holds (nothing tampered) -- verify still refuses,
        # because the pack is RED. Fail-closed means exactly this.
        findings, green = self._verify_findings(root)
        self.assertEqual(findings, [])
        self.assertFalse(green)
        self.assertEqual(main(["--root", str(root), "verify"]), 1)

    def test_missing_pack_is_usage_error(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        build_project(root, "PASS")
        self.assertEqual(main(["--root", str(root), "verify"]), 2)


if __name__ == "__main__":
    unittest.main()
