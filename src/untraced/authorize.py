"""Claim authorization (v5 / Zero-Trust Assurance Firewall candidate).

The champion pipeline PRODUCES claims (per-requirement states, an
evidence resolution, a pack verdict). Nothing in v4 checks those
claims against the release they were produced for: evidence recorded
for one build stays VERIFIED after the shipped binary changes, a
requirement is revised, the witness policy is weakened, or results
from an unrelated execution are pooled in -- the identity data to
detect every one of those exists (Release DNA, evdna bindings), but
it is only ever consulted by an operator who remembers to run a
comparison by hand.

This module is the missing gate, and it is deliberately only a gate:
it consumes the champion Report, the v4 four-state evidence
resolution and the Release DNA unchanged, and decides, per claim,
whether the claim is AUTHORIZED to stand for a specific retained
baseline release. A claim is authorized only when ALL of these hold
(the document's 15-point authorization list, collapsed onto the
checks the data can actually support):

 1. The champion report is complete (the champion's own gate).
 2. The claim's evidence resolves VERIFIED and its champion state
    is VERIFIED (the v4 evidence gate, evstate.gate_pass).
 3. Requirement identity: the requirement's content hash equals
    the baseline's (no silent revision).
 4. Artifact identity: every shipped binary implementing the
    requirement is byte-identical to the baseline's (extracted
    hash, shipped size and requirement mapping all compared).
 5. Test identity: the definitions of the claim's verifying tests
    equal the baseline's.
 6. Policy identity: the tool/rules policy AND the policy files
    (witness contracts, image manifest, project config -- bound
    into the DNA by v5) equal the baseline's. A baseline recorded
    before policy-file binding (v4 or earlier) establishes no
    policy identity: authorization fails closed.
 7. Image identity: the shipped-image listing and member set equal
    the baseline's, beyond the per-binary entries of check 4.
 8. Source identity: when both sides record a source commit, they
    must agree. When a commit is unavailable on either side the
    check is skipped and the payload says so (a caveat, printed --
    never silently treated as established).
 9. Execution identity: the evidence pool must be single-execution
    in the one sense that is checkable from the records -- every
    run manifest and every latest result must cite ONE commit.
    Results pooled from executions at different commits are not
    authorizable, however consistent their labels are. (A genuine
    re-run at the same commit is the normal update flow and passes;
    the DNA execution section itself is never compared, per the
    standing compare_dna rule that a fresh run is a new execution
    identity.)

TRUST BOUNDARY (unchanged, and inherited from obligations.py): the
baseline DNA must be retained independently. Anyone who can replace
both the project and the baseline can recompute every hash; this
gate detects drift against a retained reference, it does not create
authenticity. AUTHENTICITY remains UNESTABLISHED, exactly as
release.verify_outcomes reports.
"""

from __future__ import annotations

import json
from pathlib import Path

from .imagecheck import load_image
from .release import build_release_dna, release_id


def load_baseline_dna(path: Path) -> dict:
    """Load a retained baseline Release DNA (a bare DNA dict, as
    written by `release-id --out`)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "requirements" not in data \
            or "binaries" not in data:
        raise ValueError(f"{path}: not a Release DNA document")
    return data


def identity_drift(baseline: dict, current: dict) -> dict:
    """Section-by-section identity comparison of two Release DNAs.

    Returns scoped drift sets (requirements / binaries / tests) for
    per-claim refusal, global drift reasons (policy / image /
    source) that refuse every claim, and caveats that are reported
    but do not refuse.
    """
    drift = {
        "requirements": {},   # req_id -> reason
        "binaries": {},       # binary name -> reason
        "tests": {},          # test_id -> reason
        "global": [],         # reasons refusing every claim
        "caveats": [],
    }
    base_req = baseline.get("requirements", {})
    cur_req = current.get("requirements", {})
    for req_id in sorted(set(base_req) | set(cur_req)):
        if base_req.get(req_id) != cur_req.get(req_id):
            drift["requirements"][req_id] = (
                f"requirement {req_id} identity differs from the "
                f"retained baseline (content hash changed, or the "
                f"requirement exists on only one side); evidence "
                f"recorded against the baseline revision does not "
                f"authorize the current text")
    base_bin = baseline.get("binaries", {})
    cur_bin = current.get("binaries", {})
    for name in sorted(set(base_bin) | set(cur_bin)):
        b, c = base_bin.get(name), cur_bin.get(name)
        if b == c:
            continue
        if b is None or c is None:
            reason = (f"binary {name} exists on only one side of "
                      f"the baseline comparison")
        else:
            changed = [field for field in
                       ("extracted_sha256", "shipped_size",
                        "requirements") if b.get(field) != c.get(field)]
            reason = (f"binary {name} identity differs from the "
                      f"retained baseline ({', '.join(changed)} "
                      f"changed); evidence produced against the "
                      f"baseline artifact does not authorize this "
                      f"one")
        drift["binaries"][name] = reason
    base_tests = {t["id"]: t for t in
                  baseline.get("tests", {}).get("tests", [])}
    cur_tests = {t["id"]: t for t in
                 current.get("tests", {}).get("tests", [])}
    for test_id in sorted(set(base_tests) | set(cur_tests)):
        if base_tests.get(test_id) != cur_tests.get(test_id):
            drift["tests"][test_id] = (
                f"test {test_id} definition differs from the "
                f"retained baseline; results recorded under the "
                f"baseline definition do not authorize claims under "
                f"the current one")
    if baseline.get("tests", {}).get("registry_sha256") != \
            current.get("tests", {}).get("registry_sha256") \
            and not drift["tests"]:
        drift["caveats"].append(
            "the test registry file's bytes differ from the "
            "baseline but every test definition is identical; "
            "noted, not refused")
    if baseline.get("policy") != current.get("policy"):
        drift["global"].append(
            "verification policy (tool/rules versions) differs "
            "from the retained baseline")
    base_pf = baseline.get("policy_files")
    if base_pf is None:
        drift["global"].append(
            "the retained baseline predates policy-file binding "
            "(recorded by a pre-v5 tool); the witness contracts, "
            "image manifest and project config it was verified "
            "under are unbound, so policy identity is "
            "unestablished and authorization fails closed")
    elif base_pf != current.get("policy_files"):
        labels = {"witness_contracts_sha256": "tests/witness.toml",
                  "image_manifest_sha256": "image/image-manifest.json",
                  "project_config_sha256": "untraced.toml"}
        changed = [labels.get(k, k) for k in sorted(
            set(base_pf) | set(current.get("policy_files", {})))
            if base_pf.get(k) != current.get("policy_files", {}).get(k)]
        drift["global"].append(
            "policy file(s) " + ", ".join(changed) + " differ from "
            "the retained baseline; the claims were verified under "
            "a different policy than the one now in force")
    base_img = baseline.get("image", {})
    cur_img = current.get("image", {})
    if base_img.get("members") != cur_img.get("members"):
        added = sorted(set(cur_img.get("members", []))
                       - set(base_img.get("members", [])))
        removed = sorted(set(base_img.get("members", []))
                         - set(cur_img.get("members", [])))
        drift["global"].append(
            "the shipped image's member set differs from the "
            f"retained baseline (added: {added or 'none'}; "
            f"removed: {removed or 'none'})")
    elif base_img.get("listing_sha256") != cur_img.get("listing_sha256") \
            and not drift["binaries"]:
        drift["global"].append(
            "the shipped image's listing identity differs from "
            "the retained baseline although every bound binary "
            "entry is identical")
    base_commit = baseline.get("source", {}).get("commit")
    cur_commit = current.get("source", {}).get("commit")
    if base_commit and cur_commit \
            and base_commit != "UNAVAILABLE" \
            and cur_commit != "UNAVAILABLE":
        if base_commit != cur_commit:
            drift["global"].append(
                "source commit differs from the retained baseline "
                f"({base_commit[:12]} vs {cur_commit[:12]})")
    else:
        drift["caveats"].append(
            "source commit is unavailable on at least one side; "
            "source identity rests on the remaining bound sections "
            "and is not independently established")
    return drift


def execution_commits(root: Path, graph) -> set:
    """Every commit the project's evidence pool cites: run
    manifests' commit fields plus the latest result per test.
    'UNKNOWN' and empty values are not identities and are ignored."""
    commits: set = set()
    runs_dir = root / "evidence" / "runs"
    if runs_dir.is_dir():
        for path in sorted(runs_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            commit = data.get("commit")
            if commit and commit != "UNKNOWN":
                commits.add(commit)
    latest: dict = {}
    for result in graph.results:
        latest[result.test_id] = result
    for result in latest.values():
        if result.commit and result.commit != "UNKNOWN":
            commits.add(result.commit)
    return commits


def authorize_claims(claims: list, drift: dict,
                     execution_ok: bool, commits: set,
                     report_complete: bool) -> list:
    """Per-claim verdicts. Each claim dict: {req_id, gate_pass,
    gate_reasons, tests, binaries}. Returns the claim dicts with
    'authorized' and 'refusals' added."""
    out: list = []
    for claim in claims:
        refusals: list = []
        if not report_complete:
            refusals.append(
                "the champion report is not complete (an approved "
                "requirement is not VERIFIED, or an ERROR finding "
                "stands); no claim of this release is authorizable")
        if not claim["gate_pass"]:
            refusals.extend(
                "evidence gate: " + r for r in claim["gate_reasons"])
        if claim["req_id"] in drift["requirements"]:
            refusals.append(drift["requirements"][claim["req_id"]])
        for name in claim["binaries"]:
            if name in drift["binaries"]:
                refusals.append(drift["binaries"][name])
        for test_id in claim["tests"]:
            if test_id in drift["tests"]:
                refusals.append(drift["tests"][test_id])
        refusals.extend(drift["global"])
        if not execution_ok:
            refusals.append(
                "execution identity is not single: the evidence "
                "pool cites commits "
                + ", ".join(c[:12] for c in sorted(commits))
                + "; results pooled from unrelated executions are "
                "not authorizable for this release")
        out.append({**claim, "authorized": not refusals,
                    "refusals": refusals})
    return out


def authorize_project(root: Path, graph, report, evidences: list,
                      baseline_dna: dict) -> dict:
    """Assemble the authorization payload for one project against a
    retained baseline DNA."""
    current_dna = build_release_dna(root, graph, report)
    drift = identity_drift(baseline_dna, current_dna)
    commits = execution_commits(root, graph)
    execution_ok = len(commits) <= 1

    # Requirement -> implementing binaries: the union of the current
    # image manifest's mapping and both DNAs' binary entries (a
    # binary dropped from one side must still scope its claims).
    req_binaries: dict = {}

    def _bind(binary: str, req_ids) -> None:
        for req_id in req_ids or []:
            req_binaries.setdefault(req_id, set()).add(binary)

    inv = load_image(root)
    for entry in inv.manifest.get("project_binaries", []):
        _bind(entry["binary"], entry.get("requirements", []))
    for dna in (baseline_dna, current_dna):
        for name, entry in dna.get("binaries", {}).items():
            _bind(name, entry.get("requirements", []))

    ev_by_id = {ev.req_id: ev for ev in evidences}
    claims: list = []
    for row in report.rows:
        if row.req.status != "approved":
            continue
        ev = ev_by_id.get(row.req.id)
        claims.append({
            "req_id": row.req.id,
            "gate_pass": bool(ev and ev.gate_pass),
            "gate_reasons": list(ev.block_reasons) if ev else
                ["no evidence resolution was produced"],
            "tests": list(row.tests),
            "binaries": sorted(req_binaries.get(row.req.id, set())),
        })
    verdicts = authorize_claims(claims, drift, execution_ok, commits,
                                report.complete)
    authorized = bool(verdicts) and all(v["authorized"]
                                        for v in verdicts)
    return {
        "decision": "AUTHORIZED" if authorized else "REFUSED",
        "baseline_release_id": release_id(baseline_dna),
        "current_release_id": release_id(current_dna),
        "report_complete": report.complete,
        "execution_commits": sorted(commits),
        "execution_single": execution_ok,
        "drift": {
            "requirements": drift["requirements"],
            "binaries": drift["binaries"],
            "tests": drift["tests"],
            "global": drift["global"],
        },
        "caveats": drift["caveats"],
        "claims": [{"id": v["req_id"], "authorized": v["authorized"],
                    "refusals": v["refusals"]} for v in verdicts],
    }
