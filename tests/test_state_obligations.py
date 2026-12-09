"""Exhaustive check of the v3 obligations bit over the original
512-combination state space: with obligations unsatisfied, a state
may only ever move VERIFIED -> PARTIAL; every other state is
unchanged. Monotonicity is preserved by construction."""

import itertools
import unittest
from dataclasses import replace

from untraced.analyse import (
    PARTIAL, STATES, VERIFIED, StateFacts, requirement_state,
    VERDICT_FAIL, VERDICT_NONE, VERDICT_PARTIAL, VERDICT_PASS)

VERDICTS = (VERDICT_NONE, VERDICT_PASS, VERDICT_PARTIAL, VERDICT_FAIL)
BOOLS = (False, True)


class ObligationsBitTests(unittest.TestCase):
    def test_obligations_bit_only_caps_verified(self):
        count = 0
        for combo in itertools.product(
                BOOLS, BOOLS, VERDICTS, BOOLS, BOOLS, BOOLS, BOOLS,
                BOOLS):
            base = StateFacts(
                has_code=combo[0], has_test=combo[1], verdict=combo[2],
                stale_commit=combo[3], stale_hash=combo[4],
                stale_reqtext=combo[5], commit_known=combo[6],
                dirty=combo[7])
            count += 1
            state_ok = requirement_state(base)
            state_blocked = requirement_state(
                replace(base, obligations_ok=False))
            self.assertIn(state_blocked, STATES)
            if state_ok == VERIFIED:
                self.assertEqual(state_blocked, PARTIAL, base)
            else:
                self.assertEqual(state_blocked, state_ok, base)
        self.assertEqual(count, 512)


if __name__ == "__main__":
    unittest.main()
