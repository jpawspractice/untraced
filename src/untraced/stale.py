"""Staleness checks: commit drift and artifact-hash integrity.

Two of the design's three signals are implemented in this slice
(commit drift, artifact hash). The third (requirement-text drift via a
requirements-tree hash) was cut by v2 section G and is NOT implemented;
the state machine still accepts the bit as a reserved input.

Age alone is never staleness: a PASS at the same commit with matching
hashes is valid evidence however old it is.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Optional

from .model import SEVERITY_ERROR, SEVERITY_WARN


def git_head(root: Path) -> Optional[str]:
    """Full HEAD commit of the repo at root, or None if unavailable."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root,
            capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip() or None


def git_dirty(root: Path) -> bool:
    """True if the working tree at root has uncommitted changes."""
    try:
        out = subprocess.run(
            ["git", "status", "--porcelain"], cwd=root,
            capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    if out.returncode != 0:
        return False
    return bool(out.stdout.strip())


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def result_staleness(result, root: Path, head: Optional[str]) -> list:
    """Staleness signals for one result record.

    Returns a list of (code, severity, reason) tuples -- empty if fresh.
    """
    signals: list = []
    if result.commit == "UNKNOWN":
        signals.append((
            "STALE_NO_COMMIT", SEVERITY_WARN,
            "evidence was ingested without a known source commit"))
    elif head is not None and result.commit != head:
        signals.append((
            "STALE_COMMIT", SEVERITY_WARN,
            f"evidence commit {result.commit[:12]} != HEAD {head[:12]}"))
    # If HEAD cannot be read at check time, drift is simply not determined;
    # no signal is raised (documented behaviour).
    evidence_path = root / result.evidence_file if result.evidence_file else None
    if evidence_path is None or not evidence_path.is_file():
        signals.append((
            "STALE_ARTIFACT_HASH", SEVERITY_ERROR,
            f"evidence file {result.evidence_file!r} is missing at check time"))
    elif result.evidence_sha256 and sha256_file(evidence_path) != result.evidence_sha256:
        signals.append((
            "STALE_ARTIFACT_HASH", SEVERITY_ERROR,
            f"evidence file {result.evidence_file} no longer matches the "
            f"SHA-256 recorded at ingest"))
    return signals
