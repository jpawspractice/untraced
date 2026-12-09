"""EXHAUSTIVE verification of the requirement-state function (v2 D.1).

The state function's input space is finite: has_code x has_test x
verdict(4) x stale_commit x stale_hash x stale_reqtext x commit_known x
dirty = 512 combinations. Every combination is enumerated and checked
for totality, determinism, the precedence rules, the invariant that
staleness never yields VERIFIED, dirty-flag invariance, and
monotonicity (worsening any single input never improves the state).
"""

import itertools
import unittest
from dataclasses import replace

from untraced.analyse import (
    FAILING, NO_EVIDENCE, PARTIAL, STALE, STATES, STATE_RANK, VERIFIED,
    StateFacts, requirement_state,
    VERDICT_FAIL, VERDICT_NONE, VERDICT_PARTIAL, VERDICT_PASS)

VERDICTS = (VERDICT_NONE, VERDICT_PASS, VERDICT_PARTIAL, VERDICT_FAIL)
BOOLS = (False, True)


def all_facts():
    for combo in itertools.product(
            BOOLS, BOOLS, VERDICTS, BOOLS, BOOLS, BOOLS, BOOLS, BOOLS):
        yield StateFacts(
            has_code=combo[0], has_test=combo[1], verdict=combo[2],
            stale_commit=combo[3], stale_hash=combo[4],
            stale_reqtext=combo[5], commit_known=combo[6], dirty=combo[7])


def is_stale(facts):
    return (facts.stale_commit or facts.stale_hash or facts.stale_reqtext
            or not facts.commit_known)


class ExhaustiveStateMachineTests(unittest.TestCase):
    def test_full_space_invariants(self):
        count = 0
        for facts in all_facts():
            count += 1
            state = requirement_state(facts)
            # Totality: exactly one of the five states, always.
            self.assertIn(state, STATES)
            # Determinism.
            self.assertEqual(state, requirement_state(facts))
            # Precedence, as universal implications:
            if facts.verdict == VERDICT_FAIL:
                self.assertEqual(state, FAILING, facts)
            elif is_stale(facts):
                # Staleness => STALE here, and never VERIFIED anywhere.
                self.assertEqual(state, STALE, facts)
            elif not facts.has_test or facts.verdict == VERDICT_NONE:
                self.assertEqual(state, NO_EVIDENCE, facts)
            elif facts.verdict == VERDICT_PARTIAL:
                self.assertEqual(state, PARTIAL, facts)
            else:
                self.assertEqual(state, VERIFIED, facts)
            if is_stale(facts):
                self.assertNotEqual(state, VERIFIED, facts)
            # The dirty flag never changes the state.
            self.assertEqual(
                state,
                requirement_state(replace(facts, dirty=not facts.dirty)),
                facts)
        self.assertEqual(count, 512)

    def test_monotonicity(self):
        verdict_worsen = {
            VERDICT_PASS: (VERDICT_PARTIAL, VERDICT_FAIL),
            VERDICT_PARTIAL: (VERDICT_NONE, VERDICT_FAIL),
            VERDICT_NONE: (VERDICT_FAIL,),
            VERDICT_FAIL: (),
        }
        for facts in all_facts():
            base = STATE_RANK[requirement_state(facts)]
            moves = []
            if facts.has_code:
                moves.append(replace(facts, has_code=False))
            if facts.has_test:
                moves.append(replace(facts, has_test=False))
            if not facts.stale_commit:
                moves.append(replace(facts, stale_commit=True))
            if not facts.stale_hash:
                moves.append(replace(facts, stale_hash=True))
            if not facts.stale_reqtext:
                moves.append(replace(facts, stale_reqtext=True))
            if facts.commit_known:
                moves.append(replace(facts, commit_known=False))
            for worse in verdict_worsen[facts.verdict]:
                moves.append(replace(facts, verdict=worse))
            for moved in moves:
                self.assertGreaterEqual(
                    STATE_RANK[requirement_state(moved)], base,
                    f"monotonicity violated: {facts} -> {moved}")


if __name__ == "__main__":
    unittest.main()
