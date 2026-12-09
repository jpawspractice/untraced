"""Release DNA + verify outcome taxonomy (v3 sections 3-4), exercised
over the mutation suite's corpus project: a real ingested, packable,
fully traced project."""

import tempfile
import unittest
from pathlib import Path

from untraced.__main__ import _pipeline, main
from untraced.config import load_config
from untraced.mutate import build_corpus, prepare_corpus
from untraced.release import (
    OUTCOME_AUTHENTICITY, OUTCOME_EVIDENCE, OUTCOME_INTEGRITY,
    OUTCOME_RELEASE, build_release_dna, compare_dna, release_id,
    verify_outcomes)


class ReleaseDnaTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        build_corpus(self.root)
        self.baseline = prepare_corpus(self.root)

    def _dna(self):
        graph, rep = _pipeline(self.root, load_config(self.root))
        return build_release_dna(self.root, graph, rep), graph, rep

    def test_release_id_is_stable_and_complete(self):
        dna, _, _ = self._dna()
        self.assertEqual(release_id(dna), release_id(self.baseline))
        for section in ("source", "requirements", "tests", "binaries",
                        "image", "execution", "policy", "evidence"):
            self.assertIn(section, dna)
        self.assertEqual(dna["policy"]["rules_version"],
                         "untraced-rules/2")
        # Binary identity is the extracted bytes' hash.
        self.assertEqual(
            len(dna["binaries"]["demo_server"]["extracted_sha256"]), 64)
        self.assertEqual(dna["execution"]["targets"],
                         ["qemu-x86_64-qnx800"])

    def test_binary_swap_is_binary_hash_mismatch(self):
        (self.root / "image" / "extracted" / "demo_server").write_bytes(
            b"SWAPPED\n")
        dna, _, _ = self._dna()
        classes = {d["class"] for d in compare_dna(self.baseline, dna)}
        self.assertEqual(classes, {"BINARY_HASH_MISMATCH"})

    def test_requirement_edit_is_baseline_drift(self):
        reqs = self.root / "requirements" / "demo.md"
        reqs.write_text(reqs.read_text(encoding="utf-8").replace(
            "reply with an ack.", "reply with an ack and a sequence "
            "number."), encoding="utf-8")
        dna, _, _ = self._dna()
        classes = {d["class"] for d in compare_dna(self.baseline, dna)}
        self.assertEqual(classes, {"BASELINE_DRIFT"})

    def test_fresh_run_is_not_drift(self):
        main(["--root", str(self.root), "ingest", "evidence/run.log",
              "--commit", "c0ffee00" * 5, "--exit-code", "0"])
        dna, _, _ = self._dna()
        self.assertEqual(compare_dna(self.baseline, dna), [])


class VerifyOutcomeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        build_corpus(self.root)
        prepare_corpus(self.root)
        self.assertEqual(main(["--root", str(self.root), "pack"]), 0)
        import json
        manifest = json.loads((self.root / "pack" / "manifest.json"
                               ).read_text(encoding="utf-8"))
        self.recorded_id = manifest["release_id"]
        self.assertTrue(manifest["trust_boundary"])

    def test_outcomes_reported_separately(self):
        graph, rep = _pipeline(self.root, load_config(self.root))
        outcomes = verify_outcomes(
            self.root, self.root / "pack", graph, rep,
            trusted_release_id=self.recorded_id)
        self.assertTrue(outcomes[OUTCOME_INTEGRITY])
        self.assertTrue(outcomes[OUTCOME_EVIDENCE])
        self.assertTrue(outcomes[OUTCOME_RELEASE])
        # Authenticity is unestablished -- stated, never implied.
        self.assertTrue(outcomes[OUTCOME_AUTHENTICITY])
        self.assertEqual(outcomes["release_id"], self.recorded_id)

    def test_release_matched_not_evaluated_without_trusted_id(self):
        graph, rep = _pipeline(self.root, load_config(self.root))
        outcomes = verify_outcomes(self.root, self.root / "pack",
                                   graph, rep)
        self.assertIsNone(outcomes[OUTCOME_RELEASE])

    def test_wrong_trusted_id_does_not_match(self):
        graph, rep = _pipeline(self.root, load_config(self.root))
        outcomes = verify_outcomes(
            self.root, self.root / "pack", graph, rep,
            trusted_release_id="0" * 64)
        self.assertFalse(outcomes[OUTCOME_RELEASE])

    def test_tampered_pack_loses_integrity_only(self):
        target = (self.root / "pack" / "artifacts" / "evidence"
                  / "run.log")
        with target.open("a", encoding="utf-8") as fh:
            fh.write("# tampered\n")
        graph, rep = _pipeline(self.root, load_config(self.root))
        outcomes = verify_outcomes(
            self.root, self.root / "pack", graph, rep,
            trusted_release_id=self.recorded_id)
        self.assertFalse(outcomes[OUTCOME_INTEGRITY])
        # The source project's evidence is untouched and still valid;
        # the outcomes must not collapse into one another.
        self.assertTrue(outcomes[OUTCOME_EVIDENCE])


if __name__ == "__main__":
    unittest.main()
