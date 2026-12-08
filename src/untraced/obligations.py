"""Evidence obligations: categories, verification methods, witness
contracts (v3 sections 1-2).

THREE EVIDENCE CATEGORIES. Every artifact Untraced handles is one of:

- DECLARED  -- requirements, test links, manifests: what the project
  says should be true. Authored, never executed.
- REPORTED  -- application claims and markers: test self-reports AND
  kernel-recorded user events (TraceEvent). The kernel's recording
  makes a Reported claim precisely timestamped and tamper-evident in
  transit; it does NOT make the claim true -- the application inserts
  user events itself, so a test can record a BEGIN/END pair without
  performing the behaviour the pair names.
- OBSERVED   -- kernel behaviour and captured results the claiming
  application does not author: thread state transitions (THREPLY /
  THRUNNING / THREADY), process creates, a server process's own slog2
  records, recomputed verdicts, artifact hashes.

VERIFICATION METHODS. Each requirement declares (or is assigned) a
method; the method fixes which evidence origins may verify it. This
replaces the v1 E05 adapter-label rule and fixes the flaw under which
host-evidenced requirements (SG-S-02, SG-S-03) could never be VERIFIED.

WITNESS CONTRACTS. Project data in tests/witness.toml: the behaviour a
test must actually produce, the expected outcome, the evidence quality
required, the build identity, and the channels that must corroborate
the claim. A marker alone never satisfies a contract that names an
Observed channel.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CATEGORY_DECLARED = "DECLARED"
CATEGORY_REPORTED = "REPORTED"
CATEGORY_OBSERVED = "OBSERVED"
CATEGORIES = (CATEGORY_DECLARED, CATEGORY_REPORTED, CATEGORY_OBSERVED)

# Evidence channels a witness contract can require.
CHANNEL_REPORTED = "reported"
CHANNEL_TRACE = "observed:trace"
CHANNEL_SLOG2 = "observed:slog2"
CHANNELS = (CHANNEL_REPORTED, CHANNEL_TRACE, CHANNEL_SLOG2)

METHOD_TARGET_FUNCTIONAL = "target-functional"
METHOD_TARGET_TIMING = "target-timing"
METHOD_TARGET_FAULT = "target-fault"
METHOD_ARTIFACT = "artifact"
METHOD_POLICY = "policy-compilation"
METHOD_HOST_TOOL = "host-tool"

METHODS = {
    METHOD_TARGET_FUNCTIONAL, METHOD_TARGET_TIMING, METHOD_TARGET_FAULT,
    METHOD_ARTIFACT, METHOD_POLICY, METHOD_HOST_TOOL,
}

# Method -> acceptable evidence origins (TestResult.evidence_origin).
METHOD_ORIGINS = {
    METHOD_TARGET_FUNCTIONAL: {"target"},
    METHOD_TARGET_TIMING: {"target"},
    METHOD_TARGET_FAULT: {"target"},
    METHOD_ARTIFACT: {"host", "target"},
    METHOD_POLICY: {"host", "target"},
    METHOD_HOST_TOOL: {"host"},
}

# Policy identity: bumped whenever the verdict rules change (v3 section 3).
RULES_VERSION = "untraced-rules/2"

TRUST_BOUNDARY = (
    "A hash proves that bytes are unchanged relative to a trusted "
    "reference; it does not prove authenticity. Authenticity requires "
    "an independently retained Release ID. Anyone who can replace both "
    "the evidence and its manifest can recompute every hash.")


def derive_method(req, tests: dict) -> str:
    """Method for a requirement that does not declare one: host-tool
    when every verifying test is a host test, else target-functional."""
    test_ids = req.verifies_via or []
    kinds = [tests[t].kind for t in test_ids if t in tests]
    if kinds and all(k == "host" for k in kinds):
        return METHOD_HOST_TOOL
    return METHOD_TARGET_FUNCTIONAL


def method_for(req, tests: dict) -> str:
    return req.verification_method or derive_method(req, tests)


@dataclass
class WitnessContract:
    req_id: str
    behaviour: str = ""
    outcome: str = ""
    evidence_quality: str = ""
    build_identity: str = "exact"  # "exact" = bound to the judged build
    channels: list = field(default_factory=lambda: [CHANNEL_REPORTED])
    slog2_codes: list = field(default_factory=list)  # expected codes

    def to_dict(self) -> dict:
        return {
            "req_id": self.req_id, "behaviour": self.behaviour,
            "outcome": self.outcome,
            "evidence_quality": self.evidence_quality,
            "build_identity": self.build_identity,
            "channels": list(self.channels),
            "slog2_codes": list(self.slog2_codes),
        }


def load_witness_contracts(tests_dir: Path):
    """Load tests/witness.toml [contract."<REQ-ID>"] tables.

    Returns (dict req_id -> WitnessContract, findings). A missing file
    is not an error: the project simply has no contracts.
    """
    from .model import Finding, SEVERITY_ERROR

    contracts: dict = {}
    findings: list = []
    path = tests_dir / "witness.toml"
    if not path.is_file():
        return contracts, findings
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    for req_id, entry in sorted(data.get("contract", {}).items()):
        channels = list(entry.get("channels", [CHANNEL_REPORTED]))
        for channel in channels:
            if channel not in CHANNELS:
                findings.append(Finding(
                    code="BAD_WITNESS_CONTRACT", severity=SEVERITY_ERROR,
                    message=f"witness contract for {req_id} names unknown "
                            f"channel {channel!r} (expected one of "
                            f"{', '.join(CHANNELS)})",
                    node_id=req_id, file=str(path)))
        contracts[req_id] = WitnessContract(
            req_id=req_id,
            behaviour=entry.get("behaviour", ""),
            outcome=entry.get("outcome", ""),
            evidence_quality=entry.get("evidence_quality", ""),
            build_identity=entry.get("build_identity", "exact"),
            channels=channels,
            slog2_codes=[int(c) for c in entry.get("slog2_codes", [])],
        )
    return contracts, findings
