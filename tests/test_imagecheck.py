"""Image reconciliation against the frozen fixture corpus: the clean
image produces no findings; the GAP-2 image produces exactly the
planted UNTRACED_ARTIFACT (+ SHIPPED_NOT_OBSERVED) for legacy_diag."""

import shutil
import tempfile
import unittest
from pathlib import Path

from untraced.imagecheck import check_image, load_image

FIXTURES = Path(__file__).parent / "fixtures" / "image"


def _project(variant: str) -> Path:
    tmp = tempfile.TemporaryDirectory()
    self_cleanup = tmp.cleanup
    root = Path(tmp.name)
    image = root / "image"
    image.mkdir(parents=True)
    shutil.copy(FIXTURES / "image-manifest.json",
                image / "image-manifest.json")
    shutil.copytree(FIXTURES / "extracted", image / "extracted")
    if variant == "clean":
        shutil.copy(FIXTURES / "dumpifs-clean.txt",
                    image / "dumpifs-clean.txt")
        shutil.copy(FIXTURES / "ifs-clean.build",
                    image / "ifs-clean.build")
    else:
        shutil.copy(FIXTURES / "dumpifs-gap2.txt",
                    image / "dumpifs-gap2.txt")
        shutil.copy(FIXTURES / "ifs-gap2.build",
                    image / "ifs-gap2.build")
    _project.cleanups.append(self_cleanup)
    return root


_project.cleanups = []


class ImageCheckTests(unittest.TestCase):
    def tearDown(self):
        while _project.cleanups:
            _project.cleanups.pop()()

    def test_clean_image_no_findings(self):
        root = _project("clean")
        self.assertEqual(check_image(root), [])
        inv = load_image(root)
        # Binary identity comes from the extracted members' hashes.
        self.assertIn("safegate_server", inv.extracted)
        self.assertEqual(len(inv.extracted["safegate_server"]), 64)

    def test_gap2_untraced_binary(self):
        root = _project("gap2")
        findings = check_image(root)
        codes = {(f.code, f.node_id) for f in findings}
        self.assertIn(("UNTRACED_ARTIFACT", "legacy_diag"), codes)
        self.assertIn(("SHIPPED_NOT_OBSERVED", "legacy_diag"), codes)
        # Nothing else may be flagged: the allowlist and the declared
        # project binaries stay silent.
        self.assertEqual(len(findings), 2)


if __name__ == "__main__":
    unittest.main()
