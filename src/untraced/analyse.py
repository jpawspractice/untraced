"""Analyses: requirement states, orphan classes, coverage metrics.

Normative definitions (v1 design section 3):

- Requirement state machine -- exactly one state per requirement,
  precedence FAILING > STALE > NO_EVIDENCE > PARTIAL > VERIFIED.
  A stale PASS counts as unverified, never verified.
- Orphan requirement (approved only): ORPHAN_NO_CODE (test, no code),
  ORPHAN_NO_TEST (code, no test), ORPHAN_FULL (neither).
- Untested code unit: carries a @req link but none of its requirements
  has a verifying test with a latest result. Units with no @req at all
  are UNTRACED_CODE (informational).
- Coverage is always reported as n/N, never a bare percentage.

v3 additions (see Untraced-Design-v3-Amendments.md):

- Evidence obligations: a requirement's verdict is derived ONLY from
  results whose origin its verification method accepts; excluded
  results raise EVIDENCE_METHOD_MISMATCH. A requirement carries a SET
  of finding codes (row.finding_codes), never one collapsed reason.
- Witness contracts: a requirement whose contract names an Observed
  channel that the run did not produce cannot be VERIFIED
  (WITNESS_MISMATCH / EVIDENCE_UNRELIABLE, obligations bit False).
- Scenario completeness: a declared test case with no recorded result
  in the test's latest run is MISSING_SCENARIO.
- Run binding: results citing a run ID with no run manifest on record
  are RUN_ID_MISMATCH.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .model import Finding, SEVERITY_ERROR, SEVERITY_INFO, SEVERITY_WARN
from .obligations import (
    CHANNEL_REPORTED, CHANNEL_SLOG2, CHANNEL_TRACE, METHOD_ORIGINS,
    method_for)
from .stale import result_staleness

VERDICT_NONE = "NONE"
VERDICT_PASS = "PASS"
VERDICT_PARTIAL = "PARTIAL"
VERDICT_FAIL = "FAIL"

FAILING = "FAILING"
STALE = "STALE"
NO_EVIDENCE = "NO_EVIDENCE"
PARTIAL = "PARTIAL"
VERIFIED = "VERIFIED"
STATES = (FAILING, STALE, NO_EVIDENCE, PARTIAL, VERIFIED)
# Rank for monotonicity: higher = worse.
STATE_RANK = {VERIFIED: 0, PARTIAL: 1, NO_EVIDENCE: 2, STALE: 3, FAILING: 4}

FAIL_VERDICTS = {"FAIL", "ERROR", "TIMEOUT"}


@dataclass(frozen=True)
class StateFacts:
    """The full, finite input space of the requirement-state function."""

    has_code: bool
    has_test: bool
    verdict: str  # VERDICT_NONE / PASS / PARTIAL / FAIL
    stale_commit: bool
    stale_hash: bool
    stale_reqtext: bool  # reserved bit (signal cut by v2 G; not computed)
    commit_known: bool
    dirty: bool  # recorded for reporting; never changes the state
    # v3: witness-contract obligations satisfied. Default True so the
    # original 512-combination space is a subspace with identical
    # behaviour; False caps a PASS at PARTIAL (never VERIFIED).
    obligations_ok: bool = True


def requirement_state(facts: StateFacts) -> str:
    """Pure state function. Precedence: FAILING > STALE > NO_EVIDENCE >
    PARTIAL > VERIFIED. The dirty flag never changes the state (the
    design records it as a warning on the pack header only)."""
    if facts.verdict == VERDICT_FAIL:
        return FAILING
    if (facts.stale_commit or facts.stale_hash or facts.stale_reqtext
            or not facts.commit_known):
        return STALE
    if not facts.has_test or facts.verdict == VERDICT_NONE:
        return NO_EVIDENCE
    if facts.verdict == VERDICT_PARTIAL or not facts.obligations_ok:
        return PARTIAL
    return VERIFIED


def derive_verdict(test_ids: list, latest: dict) -> str:
    """Collapse the latest results of a requirement's tests to one class."""
    if not test_ids:
        return VERDICT_NONE
    present = [latest[t] for t in test_ids if t in latest]
    if any(r.verdict in FAIL_VERDICTS for r in present):
        return VERDICT_FAIL
    if present and len(present) == len(test_ids) \
            and all(r.verdict == "PASS" for r in present):
        return VERDICT_PASS
    if any(r.verdict == "PASS" for r in present):
        return VERDICT_PARTIAL
    return VERDICT_NONE


@dataclass
class ReqRow:
    req: object
    code_units: list
    tests: list
    verdicts: dict  # test_id -> verdict or None
    state: str
    orphan: Optional[str]
    stale_reasons: list = field(default_factory=list)
    method: str = ""  # verification method enforced for this row (v3)
    # Every finding code attached to this requirement, simultaneously.
    # A requirement is never collapsed to a single reason (v3 section 2).
    finding_codes: list = field(default_factory=list)
    # Mission 95+ section 9: witness-contract posture of this row.
    # witness_observed_contract: the contract names at least one
    # Observed channel (anything beyond the claimant's own report).
    # witness_corroborated: such a contract, satisfied on record, with
    # the requirement VERIFIED.
    witness_observed_contract: bool = False
    witness_corroborated: bool = False


@dataclass
class Report:
    rows: list
    findings: list
    metrics: dict  # name -> (n, N)
    states_count: dict
    head_commit: Optional[str]
    complete: bool


def _known_run_ids(root: Path) -> set:
    """Run IDs with a manifest on record under evidence/runs/."""
    known: set = set()
    runs_dir = root / "evidence" / "runs"
    if runs_dir.is_dir():
        for path in sorted(runs_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if data.get("run_id"):
                known.add(data["run_id"])
    return known


def analyse(graph, root: Path, head: Optional[str],
            extra_findings: list, contracts: dict | None = None,
            trace=None, slog: dict | None = None) -> Report:
    findings: list = list(extra_findings)
    contracts = contracts or {}
    slog = slog or {}

    # Latest result per test: results.jsonl is append-only in run order,
    # so the last record for a test wins.
    latest: dict = {}
    for result in graph.results:
        latest[result.test_id] = result

    # Run binding (v3 section 5): a result citing a run with no manifest
    # on record cannot be bound to a known run. Checked only when
    # manifests exist at all -- projects that never wrote one (unit
    # fixtures, pre-manifest corpora) are out of scope for this check.
    known_runs = _known_run_ids(root)
    if known_runs:
        flagged: set = set()
        for result in graph.results:
            if result.run_id and result.run_id not in known_runs \
                    and result.run_id not in flagged:
                flagged.add(result.run_id)
                findings.append(Finding(
                    code="RUN_ID_MISMATCH", severity=SEVERITY_ERROR,
                    message=f"result records cite run {result.run_id}, "
                            f"which matches no run manifest on record; "
                            f"the evidence cannot be bound to a known "
                            f"run",
                    node_id=result.req_id or result.test_id))

    # Findings re-derived from the stored records themselves, so they
    # survive the ingest -> check round trip through results.jsonl.
    # ALL records are scanned, not only the latest per test: a test
    # with several scenario records can carry a contradiction on a
    # record that is not its latest (found by the v3 mutation suite,
    # mutant-result-contradiction, 2026-12-05).
    aborted_runs = set()
    seen_contradictions = set()
    for result in graph.results:
        if result.contradiction:
            key = (result.test_id, result.case, result.run_id)
            if key not in seen_contradictions:
                seen_contradictions.add(key)
                findings.append(Finding(
                    code="SELF_REPORT_CONTRADICTION",
                    severity=SEVERITY_ERROR,
                    message=f"test {result.test_id} claimed PASS but "
                            f"its measured value exceeded its limit "
                            f"({result.detail})",
                    node_id=result.req_id or result.test_id))
        if result.run_crash and result.run_id not in aborted_runs:
            aborted_runs.add(result.run_id)
            findings.append(Finding(
                code="RUN_ABORTED", severity=SEVERITY_ERROR,
                message=f"run {result.run_id} aborted (non-zero exit); "
                        f"its printed results are treated as ERRORs"))

    rows: list = []
    for req in sorted(graph.requirements.values(), key=lambda r: r.id):
        code_units = graph.code_units_for_req(req.id)
        test_ids = graph.tests_for_req(req.id)
        verdicts = {t: (latest[t].verdict if t in latest else None)
                    for t in test_ids}
        # Evidence obligations (v3 section 2): only results whose
        # origin the requirement's method accepts may move its verdict.
        method = method_for(req, graph.tests)
        acceptable = METHOD_ORIGINS[method]
        effective: dict = {}
        for t in test_ids:
            result = latest.get(t)
            if result is None:
                continue
            if result.evidence_origin not in acceptable:
                findings.append(Finding(
                    code="EVIDENCE_METHOD_MISMATCH",
                    severity=SEVERITY_WARN,
                    message=f"requirement {req.id}: the latest result "
                            f"of test {t} is {result.evidence_origin} "
                            f"evidence, which cannot verify a {method} "
                            f"requirement; it is excluded from the "
                            f"verdict",
                    node_id=req.id))
            else:
                effective[t] = result
        stale_reasons: list = []
        stale_commit = stale_hash = False
        commit_known = True
        for t in test_ids:
            result = effective.get(t)
            if result is None:
                continue
            if result.commit == "UNKNOWN":
                commit_known = False
            for code, severity, reason in result_staleness(result, root, head):
                stale_reasons.append(f"{t}: {reason}")
                findings.append(Finding(
                    code=code, severity=severity,
                    message=f"requirement {req.id}: {reason}",
                    node_id=req.id, file=result.evidence_file))
                if code == "STALE_COMMIT":
                    stale_commit = True
                elif code == "STALE_ARTIFACT_HASH":
                    stale_hash = True
                elif code == "STALE_NO_COMMIT":
                    commit_known = False
        # Scenario completeness (v3 section 5): every case a test
        # declares must have a recorded result in its latest run.
        for t in test_ids:
            test = graph.tests.get(t)
            result = latest.get(t)
            if test is None or result is None or not test.cases:
                continue
            recorded = {r.case for r in graph.results
                        if r.test_id == t and r.run_id == result.run_id
                        and r.case}
            missing = [c for c in test.cases if c not in recorded]
            if missing:
                findings.append(Finding(
                    code="MISSING_SCENARIO", severity=SEVERITY_ERROR,
                    message=f"test {t} declares scenario(s) "
                            f"{', '.join(missing)} but its latest run "
                            f"recorded no result for them",
                    node_id=req.id))
        # Witness contracts (v3 section 1.5): enforced only when the
        # requirement has a claim on record (a result exists). A
        # contract naming an Observed channel the run did not produce
        # caps the requirement below VERIFIED.
        witness_ok = True
        contract = contracts.get(req.id)
        if contract is not None and any(t in latest for t in test_ids):
            for channel in contract.channels:
                if channel == CHANNEL_REPORTED:
                    continue  # a result exists; that is the claim
                if channel == CHANNEL_TRACE:
                    status = trace.channel_for(req.id) if trace \
                        else "absent"
                    if status == "unreliable":
                        findings.append(Finding(
                            code="EVIDENCE_UNRELIABLE",
                            severity=SEVERITY_ERROR,
                            message=f"requirement {req.id}: the trace "
                                    f"window for its witness contract "
                                    f"contains a capture discontinuity; "
                                    f"missing observations are not "
                                    f"observed execution",
                            node_id=req.id))
                        witness_ok = False
                    elif status == "observed" and not (
                            trace.observed_pairs.get(req.id, {}).get(
                                "reply_blocked_us") is not None):
                        # Mission 95+ fix D-E1-1: a BEGIN/END pair
                        # alone is claimant-authored. The evidence
                        # layer (evstate) has always required a
                        # kernel-authored reply-blocked interval
                        # contained in the window before calling the
                        # pair independent corroboration; the report
                        # path accepted the bare pair, so the two
                        # paths disagreed and a pack could go GREEN
                        # on evidence the evidence layer blocks.
                        # Aligned here: same rule, same outcome.
                        findings.append(Finding(
                            code="WITNESS_MISMATCH",
                            severity=SEVERITY_ERROR,
                            message=f"requirement {req.id}: its "
                                    f"witness contract requires "
                                    f"kernel-trace corroboration, but "
                                    f"the capture's BEGIN/END pair "
                                    f"for it is claimant-authored "
                                    f"only: no kernel-authored "
                                    f"reply-blocked interval was "
                                    f"captured inside its window, so "
                                    f"the pair does not independently "
                                    f"corroborate the claim",
                            node_id=req.id))
                        witness_ok = False
                    elif status != "observed":
                        findings.append(Finding(
                            code="WITNESS_MISMATCH",
                            severity=SEVERITY_ERROR,
                            message=f"requirement {req.id}: its "
                                    f"witness contract requires "
                                    f"kernel-trace corroboration, but "
                                    f"no BEGIN/END pair for it was "
                                    f"observed in the run's capture; a "
                                    f"test marker alone does not "
                                    f"satisfy the contract",
                            node_id=req.id))
                        witness_ok = False
                elif channel == CHANNEL_SLOG2:
                    observed_codes = slog.get(req.id, set())
                    missing_codes = [c for c in contract.slog2_codes
                                      if c not in observed_codes]
                    if missing_codes:
                        findings.append(Finding(
                            code="WITNESS_MISMATCH",
                            severity=SEVERITY_ERROR,
                            message=f"requirement {req.id}: its "
                                    f"witness contract requires "
                                    f"server-side slog2 corroboration "
                                    f"(code(s) "
                                    f"{', '.join(str(c) for c in missing_codes)}), "
                                    f"which the run's slog2 capture "
                                    f"does not record",
                            node_id=req.id))
                        witness_ok = False
            if contract.build_identity == "exact" and (
                    stale_commit or not commit_known):
                # Evidence not bound to the judged build; the state is
                # already STALE, this only removes any doubt.
                witness_ok = False
        facts = StateFacts(
            has_code=bool(code_units), has_test=bool(test_ids),
            verdict=derive_verdict(test_ids, effective),
            stale_commit=stale_commit, stale_hash=stale_hash,
            stale_reqtext=False, commit_known=commit_known, dirty=False,
            obligations_ok=witness_ok)
        state = requirement_state(facts)
        orphan = None
        if req.status == "approved":
            if not code_units and not test_ids:
                orphan = "ORPHAN_FULL"
            elif not code_units:
                orphan = "ORPHAN_NO_CODE"
            elif not test_ids:
                orphan = "ORPHAN_NO_TEST"
            if orphan:
                findings.append(Finding(
                    code=orphan, severity=SEVERITY_ERROR,
                    message=f"requirement {req.id} is an orphan: "
                            f"{'no code link' if 'CODE' in orphan or orphan == 'ORPHAN_FULL' else ''}"
                            f"{' and ' if orphan == 'ORPHAN_FULL' else ''}"
                            f"{'no verifying test' if 'TEST' in orphan or orphan == 'ORPHAN_FULL' else ''}",
                    node_id=req.id, file=req.source_file, line=req.source_line))
        observed_contract = (
            contract is not None
            and any(ch != CHANNEL_REPORTED for ch in contract.channels))
        corroborated = bool(
            observed_contract and witness_ok and state == VERIFIED
            and any(t in latest for t in test_ids))
        rows.append(ReqRow(
            req=req, code_units=code_units, tests=test_ids,
            verdicts=verdicts, state=state, orphan=orphan,
            stale_reasons=stale_reasons, method=method,
            witness_observed_contract=observed_contract,
            witness_corroborated=corroborated))

    # Code-unit level findings.
    units: dict = {}
    for lnk in graph.code_links:
        units.setdefault(lnk.code_unit_id, set()).update(lnk.req_ids)
    for unit, req_ids in sorted(units.items()):
        if not req_ids:
            findings.append(Finding(
                code="UNTRACED_CODE", severity=SEVERITY_INFO,
                message=f"code unit {unit} carries no @req link",
                node_id=unit))
            continue
        tested = any(
            graph.tests_for_req(rid) and
            any(t in latest for t in graph.tests_for_req(rid))
            for rid in req_ids)
        if not tested:
            findings.append(Finding(
                code="UNTESTED_CODE_UNIT", severity=SEVERITY_WARN,
                message=f"code unit {unit} is linked to "
                        f"{', '.join(sorted(req_ids))} but none of them "
                        f"has a verifying test with a recorded result",
                node_id=unit))

    # Finding-code sets (v3 section 2): every code attached to a
    # requirement, simultaneously -- never collapsed to one reason.
    for row in rows:
        codes = {f.code for f in findings if f.node_id == row.req.id}
        if row.orphan:
            codes.add(row.orphan)
        row.finding_codes = sorted(codes)

    approved = [row for row in rows if row.req.status == "approved"]
    total = len(approved)
    metrics = {
        "implementation": (
            sum(1 for row in approved if row.code_units), total),
        "verification": (
            sum(1 for row in approved if row.state == VERIFIED), total),
        "test_linkage": (
            sum(1 for row in approved if row.tests), total),
    }
    latest_results = list(latest.values())
    scored = [r for r in latest_results if r.verdict != "SKIP"]
    metrics["pass_rate"] = (
        sum(1 for r in scored if r.verdict == "PASS"), len(scored))
    metrics["code_traceability"] = (
        sum(1 for req_ids in units.values() if req_ids), len(units))

    # Mission 95+ section 9: the assurance split. One blended coverage
    # number hides exactly the distinctions this tool exists to make,
    # so each line is reported separately, always as (n, N) over the
    # approved requirements -- unproven requirements are never removed
    # from a denominator to inflate a line.
    metrics["declared_traceability"] = (
        sum(1 for row in approved if row.code_units and row.tests),
        total)
    metrics["test_result_coverage"] = (
        sum(1 for row in approved
            if any(v is not None for v in row.verdicts.values())),
        total)
    metrics["eligible_witness_coverage"] = (
        sum(1 for row in approved if row.witness_observed_contract),
        total)
    metrics["corroborated_coverage"] = (
        sum(1 for row in approved if row.witness_corroborated), total)

    def _target_verified(row) -> bool:
        if row.state != VERIFIED:
            return False
        origins = [latest[t].evidence_origin for t in row.tests
                   if t in latest]
        return bool(origins) and all(o == "target" for o in origins)

    metrics["target_verified_coverage"] = (
        sum(1 for row in approved if _target_verified(row)), total)
    metrics["unproven"] = (
        sum(1 for row in approved if row.state != VERIFIED), total)

    states_count = {s: 0 for s in STATES}
    for row in rows:
        states_count[row.state] += 1
    complete = (
        all(row.state == VERIFIED for row in approved)
        and not any(f.severity == SEVERITY_ERROR for f in findings))
    return Report(rows=rows, findings=findings, metrics=metrics,
                  states_count=states_count, head_commit=head,
                  complete=complete)
