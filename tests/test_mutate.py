"""The v3 mutation suite, run as a test: every frozen class must be
detected by its mutant, every clean control must stay clean, and
there must be zero invalid-evidence false greens."""

import unittest

from untraced.mutate import FROZEN_CLASSES, run_mutation_suite


class MutationSuiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = run_mutation_suite()

    def test_all_mutants_killed(self):
        self.assertTrue(self.record["passed"], self.record["summary"])
        self.assertEqual(self.record["summary"]["killed"],
                         self.record["summary"]["mutants"])

    def test_every_frozen_class_covered(self):
        detected = set()
        for mutant in self.record["mutants"]:
            self.assertEqual(mutant["outcome"], "KILLED", mutant)
            detected.add(mutant["expected"])
        self.assertEqual(detected, set(FROZEN_CLASSES))

    def test_controls_clean_and_no_false_greens(self):
        for control in self.record["controls"]:
            self.assertEqual(control["outcome"], "CLEAN", control)
            self.assertTrue(control["green"])
        self.assertEqual(self.record["summary"]["false_greens"], 0)


if __name__ == "__main__":
    unittest.main()
