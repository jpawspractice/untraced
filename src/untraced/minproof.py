"""Minimum-proof optimizer (v4 / UNTRACED 2.0 candidate, prototype).

For a blocked release, answer the only useful question: what is the
smallest practical set of additional actions that resolves the
outstanding evidence gaps?

Method, stated plainly so its limits are visible:
- GAP requirements that existing tests can close are a weighted set
  cover: choose tests covering every closable gap at minimum total
  cost. Set cover is NP-hard; this prototype uses the classic greedy
  approximation (repeatedly take the test with the best
  newly-covered-gaps per unit cost), which guarantees a total cost
  within ln(n)+1 of optimal for unit weights and is the standard
  principled heuristic -- it is an approximation, and the output
  says so. Ties break toward more new coverage, then lower cost,
  then test id, so the plan is deterministic.
- Test cost defaults to the number of declared scenarios (cases) in
  the registry, minimum 1: a test with more scenarios costs more
  target time. Callers may pass explicit per-test costs via the
  `costs` argument.
- UNKNOWN requirements cannot be closed by running more tests: the
  collection itself failed. They get RECOLLECT prerequisites
  (re-capture the evidence with integrity intact), listed before
  the ranked plan and never ranked among tests.
- INVALID requirements cannot be closed by new tests either: the
  existing evidence must be re-produced and re-ingested (RERUN).
- GAP requirements with no registered test are unclosable by the
  current registry and are reported as NEW_TEST_REQUIRED -- never
  silently dropped from the plan.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .evstate import ES_GAP, ES_INVALID, ES_UNKNOWN


@dataclass
class PlanAction:
    kind: str  # RUN_TEST | RECOLLECT | RERUN | NEW_TEST_REQUIRED
    target: str
    closes: list = field(default_factory=list)
    cost: int = 0
    reason: str = ""

    def to_dict(self) -> dict:
        return {"kind": self.kind, "target": self.target,
                "closes": list(self.closes), "cost": self.cost,
                "reason": self.reason}


def _test_cost(test, costs: dict) -> int:
    if test.id in costs:
        return max(1, int(costs[test.id]))
    return max(1, len(test.cases) if test.cases else 1)


def plan_minimum_proof(req_evidences: list, graph,
                       costs: dict | None = None) -> dict:
    """Build the minimum-proof plan from four-state resolutions."""
    costs = costs or {}
    prerequisites: list = []
    unclosable: list = []
    gap_reqs: set = set()
    for ev in req_evidences:
        if ev.evidence_state == ES_UNKNOWN:
            prerequisites.append(PlanAction(
                kind="RECOLLECT", target=ev.req_id,
                closes=[ev.req_id],
                reason="collection integrity is insufficient "
                       "(UNKNOWN); re-capture the evidence with an "
                       "intact collection scope before any test "
                       "result can decide this requirement"))
        elif ev.evidence_state == ES_INVALID:
            prerequisites.append(PlanAction(
                kind="RERUN", target=ev.req_id,
                closes=[ev.req_id],
                reason="the existing evidence is stale, "
                       "inconsistent or corrupted (INVALID); "
                       "re-produce and re-ingest it -- new tests "
                       "cannot repair untrustworthy evidence"))
        elif ev.evidence_state == ES_GAP:
            gap_reqs.add(ev.req_id)

    # Which tests can close which gaps?
    cover: dict = {}
    for test_id, test in sorted(graph.tests.items()):
        closes = sorted(set(test.verifies) & gap_reqs)
        if closes:
            cover[test_id] = (test, closes)
    closable = set()
    for _t, closes in cover.values():
        closable |= set(closes)
    for req_id in sorted(gap_reqs - closable):
        unclosable.append(PlanAction(
            kind="NEW_TEST_REQUIRED", target=req_id,
            closes=[req_id],
            reason="no registered test verifies this requirement; "
                   "the gap cannot be closed by running existing "
                   "tests"))

    # Greedy weighted set cover over the closable gaps.
    ranked: list = []
    remaining = set(closable)
    while remaining:
        best = None
        for test_id, (test, closes) in cover.items():
            new = sorted(set(closes) & remaining)
            if not new:
                continue
            cost = _test_cost(test, costs)
            key = (len(new) / cost, len(new), -cost)
            if best is None or key > best[0] or (
                    key == best[0] and test_id < best[1]):
                best = (key, test_id, test, new, cost)
        if best is None:
            break
        _key, test_id, test, new, cost = best
        ranked.append(PlanAction(
            kind="RUN_TEST", target=test_id, closes=new, cost=cost,
            reason=f"covers {len(new)} outstanding gap(s) at cost "
                   f"{cost} (best gaps-per-cost among remaining "
                   f"tests)"))
        remaining -= set(new)

    return {
        "prerequisites": [a.to_dict() for a in prerequisites],
        "ranked": [a.to_dict() for a in ranked],
        "unclosable": [a.to_dict() for a in unclosable],
        "covers_all_closable_gaps": not remaining,
        "method": "greedy weighted set cover (ln(n)+1 approximation) "
                  "over GAP requirements closable by registered "
                  "tests; UNKNOWN -> recollect, INVALID -> rerun, "
                  "testless GAP -> new test required",
    }
