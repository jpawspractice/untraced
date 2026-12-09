"""v4 (2.0 candidate) unit tests: blind-spot signals in the trace
parser, four-state precedence, DNA invalidation mechanics and the
minimum-proof greedy cover. The end-to-end head-to-head evidence
lives in the campaign harness, not here.
"""

import unittest
from types import SimpleNamespace

from untraced.channels import parse_traceprinter_text
from untraced.evstate import _worst, ES_GAP, ES_INVALID, ES_UNKNOWN, \
    ES_VERIFIED
from untraced.minproof import plan_minimum_proof

TRACE = """\
e:000101 t:00001234502193 c:0x00001a2b3c CPU:00 PROCESS         :CREATE             pid=4100 name=devfix_server
e:000102 t:00001234502881 c:0x00001a2b3c CPU:00 USREVENT        :USREVENT           code=0x0001 data="DF-T-01 BEGIN" pid=4104 tid=2
e:000112 t:00001234509562 c:0x00001a2b3c CPU:00 USREVENT        :USREVENT           code=0x0001 data="DF-T-02 BEGIN" pid=4104 tid=2
e:000113 t:00001234510562 c:0x00001a2b3c CPU:00 USREVENT        :USREVENT           code=0x0002 data="DF-T-02 END" pid=4104 tid=2
"""


class BlindSpotTests(unittest.TestCase):
    def test_unterminated_begin_is_an_open_req(self):
        capture = parse_traceprinter_text(TRACE)
        self.assertIn("DF-T-01", capture.open_reqs)
        self.assertNotIn("DF-T-02", capture.open_reqs)

    def test_jump_inside_open_window_is_uncontained(self):
        capture = parse_traceprinter_text(TRACE)
        self.assertEqual(capture.uncontained_discontinuities,
                         [(102, 112)])
        self.assertEqual(capture.channel_for("DF-T-02"), "observed")


class PrecedenceTests(unittest.TestCase):
    def test_worst_state_precedence(self):
        self.assertEqual(_worst([ES_VERIFIED, ES_GAP]), ES_GAP)
        self.assertEqual(_worst([ES_GAP, ES_UNKNOWN]), ES_UNKNOWN)
        self.assertEqual(_worst([ES_UNKNOWN, ES_INVALID]), ES_INVALID)
        self.assertEqual(_worst([]), ES_GAP)


class MinProofTests(unittest.TestCase):
    def test_greedy_cover_prefers_multi_gap_test(self):
        def ev(req, state):
            return SimpleNamespace(req_id=req, evidence_state=state)
        graph = SimpleNamespace(tests={
            "T-01": SimpleNamespace(id="T-01", verifies=["DF-F-01"],
                                    cases=["c1"]),
            "T-04": SimpleNamespace(id="T-04", verifies=["DF-T-01"],
                                    cases=["c4"]),
            "T-07": SimpleNamespace(id="T-07",
                                    verifies=["DF-F-01", "DF-T-01"],
                                    cases=["c7"]),
        })
        plan = plan_minimum_proof(
            [ev("DF-F-01", ES_GAP), ev("DF-T-01", ES_GAP)], graph)
        self.assertEqual([a["target"] for a in plan["ranked"]],
                         ["T-07"])
        self.assertTrue(plan["covers_all_closable_gaps"])

    def test_unknown_and_invalid_become_prerequisites(self):
        def ev(req, state):
            return SimpleNamespace(req_id=req, evidence_state=state)
        graph = SimpleNamespace(tests={})
        plan = plan_minimum_proof(
            [ev("R-1", ES_UNKNOWN), ev("R-2", ES_INVALID)], graph)
        kinds = {a["target"]: a["kind"]
                 for a in plan["prerequisites"]}
        self.assertEqual(kinds, {"R-1": "RECOLLECT", "R-2": "RERUN"})


if __name__ == "__main__":
    unittest.main()
