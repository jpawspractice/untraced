"""Shared record types for Untraced (no logic, no imports beyond stdlib)."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

SEVERITY_ERROR = "ERROR"
SEVERITY_WARN = "WARN"
SEVERITY_INFO = "INFO"


@dataclass
class Finding:
    code: str
    severity: str
    message: str
    node_id: Optional[str] = None
    file: Optional[str] = None
    line: Optional[int] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class TestResult:
    """One normalised test-result record (one per test per run)."""

    test_id: str
    verdict: str  # PASS / FAIL / ERROR / SKIP / TIMEOUT
    duration_ms: Optional[int] = None
    detail: str = ""
    evidence_file: str = ""  # repo-relative path of the source log
    evidence_sha256: str = ""
    run_id: str = ""
    commit: str = "UNKNOWN"
    ingested_at: str = ""
    req_id: Optional[str] = None
    measured_ms: Optional[int] = None
    limit_ms: Optional[int] = None
    contradiction: bool = False  # self-report disagreed with measured vs limit
    run_crash: bool = False  # producing run exited non-zero
    case: str = ""  # scenario/case name within the test, when the log has one
    # Where the producing run executed: "target" or "host". Drives the
    # per-requirement evidence-obligation enforcement (v3 section 2).
    # Records written before v3 carry the default, which is the QTC-log
    # (target) convention.
    evidence_origin: str = "target"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "TestResult":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})


@dataclass
class TestDef:
    id: str
    title: str = ""
    verifies: list = field(default_factory=list)
    source: Optional[str] = None
    kind: str = "target"
    cases: list = field(default_factory=list)  # declared scenario names
