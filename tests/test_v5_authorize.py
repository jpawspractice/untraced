"""v5 (Zero-Trust candidate) unit tests: witness independence in
the evidence layer, policy-file binding in the Release DNA, and the
claim-authorization gate's scoping. The end-to-end head-to-head
evidence lives in the campaign harness, not here.
"""

import unittest

from untraced.authorize import authorize_claims, identity_drift
from untraced.channels import TraceCapture
from untraced.evstate import _trace_item, ES_UNKNOWN, ES_VERIFIED


def _capture(pair):
    capture = TraceCapture()
    if pair is not None:
        capture.observed_pairs["DF-T-01"] = pair
    return capture


class WitnessIndependenceTests(unittest.TestCase):
    def test_pair_without_kernel_corroboration_is_unknown(self):
        capture = _capture({"begin_us": 100, "end_us": 200,
                            "reply_blocked_us": None})
        item = _trace_item("DF-T-01", capture, True)
        self.assertEqual(item.state, ES_UNKNOWN)
        self.assertIn("not independent", " ".join(item.reasons))

    def test_pair_with_kernel_corroboration_is_verified(self):
        capture = _capture({"begin_us": 100, "end_us": 200,
                            "reply_blocked_us": 40})
        item = _trace_item("DF-T-01", capture, True)
        self.assertEqual(item.state, ES_VERIFIED)


def _dna(**overrides):
    dna = {
        "source": {"commit": "UNAVAILABLE", "working_tree_dirty": None},
        "requirements": {"DF-F-01": "h1", "DF-F-02": "h2",
                         "DF-T-01": "h3"},
        "tests": {"registry_sha256": "reg",
                  "tests": [{"id": "T-01", "verifies": ["DF-F-01"],
                             "kind": "target", "cases": ["c1"]}]},
        "binaries": {
            "devfix_server": {"extracted_sha256": "s1",
                              "shipped_size": 10,
                              "requirements": ["DF-F-01", "DF-F-02"]},
            "devfix_client": {"extracted_sha256": "c1",
                              "shipped_size": 20,
                              "requirements": ["DF-T-01"]},
        },
        "image": {"listing_sha256": "L", "members": ["a", "b"]},
        "execution": {"run_ids": ["r1"], "targets": ["t"]},
        "policy": {"tool_version": "0.4.0",
                   "rules_version": "untraced-rules/2"},
        "policy_files": {"witness_contracts_sha256": "w",
                         "image_manifest_sha256": "m",
                         "project_config_sha256": None},
        "evidence": {},
    }
    dna.update(overrides)
    return dna


def _claim(req_id, tests, binaries):
    return {"req_id": req_id, "gate_pass": True, "gate_reasons": [],
            "tests": tests, "binaries": binaries}


CLAIMS = [
    _claim("DF-F-01", ["T-01"], ["devfix_server"]),
    _claim("DF-F-02", [], ["devfix_server"]),
    _claim("DF-T-01", [], ["devfix_client"]),
]


class AuthorizationScopingTests(unittest.TestCase):
    def test_identical_identity_authorizes_everything(self):
        drift = identity_drift(_dna(), _dna())
        verdicts = authorize_claims(CLAIMS, drift, True,
                                    {"c0ffee"}, True)
        self.assertTrue(all(v["authorized"] for v in verdicts))

    def test_binary_drift_scopes_to_its_own_claims(self):
        current = _dna()
        current["binaries"] = dict(current["binaries"])
        current["binaries"]["devfix_server"] = {
            "extracted_sha256": "s2", "shipped_size": 10,
            "requirements": ["DF-F-01", "DF-F-02"]}
        drift = identity_drift(_dna(), current)
        verdicts = {v["req_id"]: v for v in authorize_claims(
            CLAIMS, drift, True, {"c0ffee"}, True)}
        self.assertFalse(verdicts["DF-F-01"]["authorized"])
        self.assertFalse(verdicts["DF-F-02"]["authorized"])
        self.assertTrue(verdicts["DF-T-01"]["authorized"])
        self.assertIn("devfix_server",
                      " ".join(verdicts["DF-F-01"]["refusals"]))

    def test_requirement_drift_scopes_to_that_requirement(self):
        current = _dna()
        current["requirements"] = dict(current["requirements"])
        current["requirements"]["DF-F-01"] = "h1-amended"
        drift = identity_drift(_dna(), current)
        verdicts = {v["req_id"]: v for v in authorize_claims(
            CLAIMS, drift, True, {"c0ffee"}, True)}
        self.assertFalse(verdicts["DF-F-01"]["authorized"])
        self.assertTrue(verdicts["DF-F-02"]["authorized"])
        self.assertTrue(verdicts["DF-T-01"]["authorized"])

    def test_policy_file_drift_refuses_every_claim(self):
        current = _dna()
        current["policy_files"] = dict(current["policy_files"])
        current["policy_files"]["witness_contracts_sha256"] = "w2"
        drift = identity_drift(_dna(), current)
        verdicts = authorize_claims(CLAIMS, drift, True,
                                    {"c0ffee"}, True)
        self.assertFalse(any(v["authorized"] for v in verdicts))
        self.assertIn("witness.toml",
                      " ".join(verdicts[0]["refusals"]))

    def test_pre_v5_baseline_fails_closed_on_policy(self):
        baseline = _dna()
        del baseline["policy_files"]
        drift = identity_drift(baseline, _dna())
        verdicts = authorize_claims(CLAIMS, drift, True,
                                    {"c0ffee"}, True)
        self.assertFalse(any(v["authorized"] for v in verdicts))

    def test_mixed_execution_commits_refuse(self):
        drift = identity_drift(_dna(), _dna())
        verdicts = authorize_claims(CLAIMS, drift, False,
                                    {"c0ffee", "deadbeef"}, True)
        self.assertFalse(any(v["authorized"] for v in verdicts))
        self.assertIn("execution identity is not single",
                      " ".join(verdicts[0]["refusals"]))

    def test_incomplete_report_refuses(self):
        drift = identity_drift(_dna(), _dna())
        verdicts = authorize_claims(CLAIMS, drift, True,
                                    {"c0ffee"}, False)
        self.assertFalse(any(v["authorized"] for v in verdicts))


if __name__ == "__main__":
    unittest.main()
