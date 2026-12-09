"""Four-state evidence resolution (v4 / UNTRACED 2.0 candidate).

Every required evidence ITEM of a requirement resolves to exactly one
of four states:

- VERIFIED -- the item is present, fresh, integrity-valid and
  decisive (a recorded PASS, an observed corroboration).
- GAP -- the item is missing inside a VALID collection scope: the
  collection mechanism demonstrably worked, so the absence is
  evidence of absence (the test did not produce the observation).
- UNKNOWN -- the collection scope or integrity is insufficient to
  decide: trace buffers were dropped outside any closed window, the
  capture was truncated mid-window, or no capture was ever
  established. Absence here is NOT evidence of absence.
- INVALID -- the item exists but is stale, inconsistent or corrupted
  (artifact hash mismatch, self-report contradiction, unbindable
  run): it must not be trusted in either direction.

A requirement's evidence state is the worst of its items
(precedence INVALID > UNKNOWN > GAP > VERIFIED); every item keeps
its own reasons -- states are never collapsed to a single cause.
Only VERIFIED satisfies a release evidence gate, and a requirement
additionally needs the champion state VERIFIED to pass: a FAILING
requirement whose evidence items are all VERIFIED is blocked on its
verdict, not on its evidence, and the output says which.

This layer is additive: it consumes the champion Report unchanged
and never alters the champion state machine (RULES_VERSION stays
untraced-rules/2).

v5 (Zero-Trust candidate) adds one rule inside this layer: witness
independence. An Observed trace item resolves VERIFIED only when
the claimant-authored BEGIN/END pair is corroborated by a
kernel-authored reply-blocked interval inside its window; a bare
pair resolves UNKNOWN. The champion state machine's own witness
check (analyse.py) is unchanged -- the stricter rule lives here,
in the evidence/authorization layer, so a claim can be produced by
the analyzer yet refused authorization.

Honesty limits of the fixture formats, stated once:
- The trace format exposes integrity through event-number
  discontinuities and unterminated BEGIN/END pairs; those are the
  signals used. A capture that loses a whole trailing segment with
  no open pair and no numbering jump is indistinguishable from a
  complete capture in this format, and is treated as complete.
- The slog2 format carries no sequence or integrity signal at all,
  so a present slog2 capture's completeness cannot be verified;
  a missing code in a present capture is a GAP, a missing capture
  is UNKNOWN.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .analyse import FAILING, STALE, VERIFIED as CH_VERIFIED
from .obligations import CHANNEL_REPORTED, CHANNEL_SLOG2, CHANNEL_TRACE

ES_VERIFIED = "VERIFIED"
ES_GAP = "GAP"
ES_UNKNOWN = "UNKNOWN"
ES_INVALID = "INVALID"
ES_STATES = (ES_VERIFIED, ES_GAP, ES_UNKNOWN, ES_INVALID)
_ES_RANK = {ES_VERIFIED: 0, ES_GAP: 1, ES_UNKNOWN: 2, ES_INVALID: 3}

# Champion finding codes that make an evidence item untrustworthy.
_INVALID_CODES = {"STALE_ARTIFACT_HASH", "SELF_REPORT_CONTRADICTION",
                  "RUN_ID_MISMATCH"}


@dataclass
class EvidenceItem:
    req_id: str
    kind: str  # "result" | "trace" | "slog2"
    state: str
    reasons: list = field(default_factory=list)


@dataclass
class ReqEvidence:
    req_id: str
    champion_state: str
    evidence_state: str
    items: list = field(default_factory=list)
    gate_pass: bool = False
    block_reasons: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.req_id,
            "champion_state": self.champion_state,
            "evidence_state": self.evidence_state,
            "gate_pass": self.gate_pass,
            "block_reasons": list(self.block_reasons),
            "items": [{"kind": it.kind, "state": it.state,
                       "reasons": list(it.reasons)}
                      for it in self.items],
        }


def _worst(states) -> str:
    return max(states, key=lambda s: _ES_RANK[s]) if states else ES_GAP


def _result_item(row) -> EvidenceItem:
    """Resolve the reported-result item for one requirement row."""
    req_id = row.req.id
    codes = set(row.finding_codes)
    reasons: list = []
    invalid = codes & _INVALID_CODES
    if row.state == STALE:
        invalid = invalid or {"STALE"}
    if invalid:
        reasons.append(
            "evidence is stale, inconsistent or corrupted ("
            + ", ".join(sorted(invalid)) + "); it cannot be trusted "
            "in either direction")
        return EvidenceItem(req_id, "result", ES_INVALID, reasons)
    if not row.tests:
        reasons.append("no verifying test is registered for this "
                       "requirement; the gap is in the project's "
                       "declared coverage, inside a valid collection "
                       "scope")
        return EvidenceItem(req_id, "result", ES_GAP, reasons)
    # Decide from the row's own verdicts, not the collapsed champion
    # state: a PARTIAL caused by a witness cap belongs to the trace /
    # slog2 items, not to this one.
    verdicts = [row.verdicts.get(t) for t in row.tests]
    if any(v in ("FAIL", "ERROR", "TIMEOUT") for v in verdicts):
        reasons.append("the recorded evidence is complete, fresh and "
                       "decisive -- and it records a failure; the "
                       "requirement is blocked on its verdict, not on "
                       "its evidence")
        return EvidenceItem(req_id, "result", ES_VERIFIED, reasons)
    if "EVIDENCE_METHOD_MISMATCH" in codes:
        reasons.append("the only results on record are of an origin "
                       "this requirement's verification method cannot "
                       "accept; no acceptable evidence exists inside a "
                       "valid collection scope")
        return EvidenceItem(req_id, "result", ES_GAP, reasons)
    if "MISSING_SCENARIO" in codes:
        reasons.append("declared scenario(s) have no recorded result "
                       "in the test's latest run; the collection "
                       "scope is valid, so the missing scenarios are "
                       "a true gap")
        return EvidenceItem(req_id, "result", ES_GAP, reasons)
    if not all(v == "PASS" for v in verdicts):
        missing = [t for t in row.tests if row.verdicts.get(t) is None]
        if missing:
            reasons.append("no result is recorded for test(s) "
                           + ", ".join(missing)
                           + " inside a valid collection scope")
        else:
            reasons.append("the recorded results are not all PASS "
                           "(skip or partial execution) inside a "
                           "valid collection scope")
        return EvidenceItem(req_id, "result", ES_GAP, reasons)
    reasons.append("latest acceptable results are recorded, fresh "
                   "and passing")
    return EvidenceItem(req_id, "result", ES_VERIFIED, reasons)


def _trace_item(req_id: str, trace, trace_present: bool) -> EvidenceItem:
    reasons: list = []
    if req_id in trace.unreliable_reqs:
        reasons.append("the capture contains an event-number "
                       "discontinuity (dropped tracelogger buffer) "
                       "inside this requirement's observation "
                       "window; observations inside the window are "
                       "not trustworthy, in either direction")
        return EvidenceItem(req_id, "trace", ES_UNKNOWN, reasons)
    if req_id in trace.open_reqs:
        reasons.append("the capture ends with this requirement's "
                       "BEGIN still open: the capture was truncated "
                       "inside its observation window, so the missing "
                       "END is not evidence the behaviour did not "
                       "complete")
        return EvidenceItem(req_id, "trace", ES_UNKNOWN, reasons)
    if req_id in trace.observed_pairs:
        # v5 witness independence: a BEGIN/END pair is made of
        # USREVENT markers the application inserted itself
        # (REPORTED evidence, obligations.py). It corroborates the
        # claim only when the kernel's own record -- a reply-blocked
        # thread-state interval contained in the window -- confirms
        # the exchange actually happened. A pair with no kernel-
        # authored corroboration is the claimant grading its own
        # homework: the observation is not independent, so the item
        # is UNKNOWN (insufficient to decide), never VERIFIED.
        if trace.observed_pairs[req_id].get("reply_blocked_us") is None:
            reasons.append("a BEGIN/END pair was recorded, but the "
                           "pair is application-authored markers and "
                           "no kernel-authored thread-state "
                           "corroboration (a reply-blocked interval) "
                           "was captured inside its window; the "
                           "observation is not independent of the "
                           "claimant, so it cannot satisfy an "
                           "Observed-witness requirement")
            return EvidenceItem(req_id, "trace", ES_UNKNOWN, reasons)
        reasons.append("a BEGIN/END pair was observed, its window "
                       "is free of discontinuities, and a "
                       "kernel-authored reply-blocked interval "
                       "corroborates the exchange")
        return EvidenceItem(req_id, "trace", ES_VERIFIED, reasons)
    if not trace_present:
        reasons.append("no trace capture exists on record; the "
                       "collection scope was never established, so "
                       "the absence of an observation decides nothing")
        return EvidenceItem(req_id, "trace", ES_UNKNOWN, reasons)
    if trace.uncontained_discontinuities:
        jumps = ", ".join(f"{a}->{b}"
                          for a, b in trace.uncontained_discontinuities)
        reasons.append(f"the capture lost events at {jumps}, outside "
                       f"every closed observation window; the lost "
                       f"events are unaccounted for, so this "
                       f"requirement's missing pair may have been "
                       f"among them -- absence is not evidence of "
                       f"absence")
        return EvidenceItem(req_id, "trace", ES_UNKNOWN, reasons)
    reasons.append("the capture is complete and reliable (no "
                   "unaccounted discontinuities) and contains no "
                   "BEGIN/END pair for this requirement: the "
                   "observation is genuinely absent")
    return EvidenceItem(req_id, "trace", ES_GAP, reasons)


def _slog2_item(req_id: str, contract, slog: dict,
                slog_present: bool) -> EvidenceItem:
    reasons: list = []
    observed = slog.get(req_id, set())
    missing = [c for c in contract.slog2_codes if c not in observed]
    if not missing:
        reasons.append("every slog2 code the witness contract "
                       "requires was recorded by the emitting process")
        return EvidenceItem(req_id, "slog2", ES_VERIFIED, reasons)
    if not slog_present:
        reasons.append("no slog2 capture exists on record; the "
                       "collection scope was never established, so "
                       "the missing codes decide nothing")
        return EvidenceItem(req_id, "slog2", ES_UNKNOWN, reasons)
    reasons.append("a slog2 capture exists and does not record "
                   "code(s) " + ", ".join(str(c) for c in missing)
                   + "; the format carries no integrity signal, so "
                   "this is a gap on the capture's face value")
    return EvidenceItem(req_id, "slog2", ES_GAP, reasons)


def resolve_evidence(report, graph, contracts: dict, trace, slog: dict,
                     root: Path) -> list:
    """Resolve every requirement row of a champion Report into
    four-state evidence items plus a requirement roll-up."""
    contracts = contracts or {}
    traces_dir = root / "evidence" / "traces"
    trace_present = traces_dir.is_dir() and any(traces_dir.glob("*.txt"))
    slog_dir = root / "evidence" / "slog2"
    slog_present = slog_dir.is_dir() and any(slog_dir.glob("*.txt"))

    out: list = []
    for row in report.rows:
        req_id = row.req.id
        items = [_result_item(row)]
        contract = contracts.get(req_id)
        if contract is not None:
            for channel in contract.channels:
                if channel == CHANNEL_TRACE:
                    items.append(_trace_item(req_id, trace,
                                             trace_present))
                elif channel == CHANNEL_SLOG2:
                    items.append(_slog2_item(req_id, contract, slog,
                                             slog_present))
                # CHANNEL_REPORTED is the result item itself.
        state = _worst([it.state for it in items])
        gate_pass = (state == ES_VERIFIED
                     and row.state == CH_VERIFIED)
        block: list = []
        if row.state == FAILING:
            block.append("verdict: the recorded evidence shows a "
                         "failure (FAILING)")
        if state != ES_VERIFIED:
            block.append(f"evidence: {state.lower()} -- "
                         + "; ".join(r for it in items
                                     if it.state == state
                                     for r in it.reasons))
        out.append(ReqEvidence(
            req_id=req_id, champion_state=row.state,
            evidence_state=state, items=items, gate_pass=gate_pass,
            block_reasons=block))
    return out


def release_decision(report, req_evidences: list) -> dict:
    """Project-level decision: PASS only when the champion report is
    complete AND every approved requirement's evidence resolves
    VERIFIED. Otherwise BLOCK with the named reasons."""
    approved_ids = {row.req.id for row in report.rows
                    if row.req.status == "approved"}
    blockers: list = []
    if not report.complete:
        blockers.append("champion report is not complete (an approved "
                        "requirement is not VERIFIED, or an ERROR "
                        "finding stands)")
    for ev in req_evidences:
        if ev.req_id in approved_ids and not ev.gate_pass:
            blockers.append(f"{ev.req_id}: " + "; ".join(ev.block_reasons))
    return {"decision": "PASS" if not blockers else "BLOCK",
            "blockers": blockers}
