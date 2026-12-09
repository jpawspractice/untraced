"""Release DNA: the canonical, hash-bound identity of a release
(v3 section 3), plus the verify outcome taxonomy (v3 section 4).

The DNA binds source, requirements, tests, the binaries extracted
from the shipped image, the image itself, the execution (runs), the
policy (tool + rules versions) and the evidence artifacts. The
Release ID is the SHA-256 of the canonical JSON of that DNA.

TRUST BOUNDARY (also printed by the CLI): a hash proves bytes are
unchanged relative to a trusted reference; it does not prove
authenticity. Authenticity requires an independently retained
Release ID. See obligations.TRUST_BOUNDARY.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import __version__
from .imagecheck import load_image
from .obligations import RULES_VERSION, TRUST_BOUNDARY
from .stale import git_dirty, git_head, sha256_file

# Verify outcomes (v3 section 4). Reported separately, never collapsed.
OUTCOME_INTEGRITY = "INTEGRITY_VALID"
OUTCOME_EVIDENCE = "EVIDENCE_VALID"
OUTCOME_RELEASE = "RELEASE_MATCHED"
OUTCOME_AUTHENTICITY = "AUTHENTICITY_UNESTABLISHED"

# Baseline-drift classification (v3 sections 3 and 5).
DRIFT_BINARY = "BINARY_HASH_MISMATCH"
DRIFT_BASELINE = "BASELINE_DRIFT"


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


def _run_manifests(root: Path) -> list:
    runs_dir = root / "evidence" / "runs"
    manifests: list = []
    if runs_dir.is_dir():
        for path in sorted(runs_dir.glob("*.json")):
            try:
                manifests.append(json.loads(
                    path.read_text(encoding="utf-8")))
            except ValueError:
                continue
    return manifests


def build_release_dna(root: Path, graph, report) -> dict:
    """Assemble the Release DNA for the project at root."""
    commit = git_head(root)
    source = {
        "commit": commit if commit else "UNAVAILABLE",
        "working_tree_dirty": git_dirty(root) if commit else None,
    }
    requirements = {row.req.id: row.req.content_hash
                    for row in report.rows}
    registry_path = root / "tests" / "tests.toml"
    tests = {
        "registry_sha256": (sha256_file(registry_path)
                            if registry_path.is_file() else None),
        "tests": [{
            "id": t.id, "verifies": sorted(t.verifies),
            "kind": t.kind, "cases": sorted(t.cases),
        } for t in (graph.tests[k] for k in sorted(graph.tests))],
    }
    inv = load_image(root)
    project = {entry["binary"]: entry
               for entry in inv.manifest.get("project_binaries", [])}
    binaries = {}
    for name in sorted(set(project) | set(inv.extracted)):
        binaries[name] = {
            # Identity of the bytes extracted from the shipped image.
            # None = not extracted; never a build-directory hash.
            "extracted_sha256": inv.extracted.get(name),
            "shipped_size": inv.shipped.get(name),
            "requirements": sorted(project.get(name, {}).get(
                "requirements", [])),
        }
    image = {
        "listing_sha256": inv.listing_sha256 or None,
        "members": sorted(inv.shipped),
    }
    manifests = _run_manifests(root)
    execution = {
        "run_ids": sorted(m.get("run_id") for m in manifests
                          if m.get("run_id")),
        "targets": sorted({m.get("target", "") for m in manifests}),
    }
    policy = {"tool_version": __version__, "rules_version": RULES_VERSION}
    # v5 (Zero-Trust candidate): the composite release identity also
    # binds the POLICY FILES the verdict depends on. In v4 these were
    # trusted project inputs hashed nowhere: a witness contract could
    # be weakened, or the image manifest's allowlist widened, after
    # verification without moving any identity. Binding them into the
    # DNA makes post-verification policy changes detectable against
    # a retained baseline (see authorize.py).
    policy_files = {}
    for label, rel in (
            ("witness_contracts", "tests/witness.toml"),
            ("image_manifest", "image/image-manifest.json"),
            ("project_config", "untraced.toml")):
        path = root / rel
        policy_files[f"{label}_sha256"] = (
            sha256_file(path) if path.is_file() else None)
    evidence: dict = {}
    results_path = root / "evidence" / "results.jsonl"
    if results_path.is_file():
        evidence["evidence/results.jsonl"] = sha256_file(results_path)
    for result in graph.results:
        if result.evidence_file and result.evidence_sha256:
            evidence[result.evidence_file] = result.evidence_sha256
    for path in sorted((root / "evidence" / "runs").glob("*.json")) \
            if (root / "evidence" / "runs").is_dir() else []:
        evidence[str(path.relative_to(root))] = sha256_file(path)
    return {
        "source": source,
        "requirements": requirements,
        "tests": tests,
        "binaries": binaries,
        "image": image,
        "execution": execution,
        "policy": policy,
        "policy_files": policy_files,
        "evidence": evidence,
    }


def release_id(dna: dict) -> str:
    """Release ID = SHA-256 of the canonical DNA JSON."""
    return hashlib.sha256(_canonical(dna)).hexdigest()


def compare_dna(baseline: dict, current: dict) -> list:
    """Classify drift between an approved baseline DNA and a candidate.

    Returns a list of {"class", "detail"} dicts. Execution and evidence
    sections never drift: a fresh run is a new execution identity, and
    re-recorded evidence is the expected consequence of re-running.
    """
    drift: list = []
    base_bin = baseline.get("binaries", {})
    cur_bin = current.get("binaries", {})
    for name in sorted(set(base_bin) | set(cur_bin)):
        b, c = base_bin.get(name), cur_bin.get(name)
        if b is None or c is None:
            drift.append({"class": DRIFT_BINARY,
                          "detail": f"binary {name} present in only one "
                                    f"of baseline / candidate"})
        elif b.get("extracted_sha256") != c.get("extracted_sha256"):
            drift.append({"class": DRIFT_BINARY,
                          "detail": f"binary {name}: extracted bytes "
                                    f"differ from the approved baseline"})
    for section in ("requirements", "tests", "policy", "source"):
        if baseline.get(section) != current.get(section):
            drift.append({"class": DRIFT_BASELINE,
                          "detail": f"{section} identity differs from "
                                    f"the approved baseline"})
    return drift


def verify_outcomes(root: Path, pack_dir: Path, graph, report,
                    trusted_release_id: str | None = None) -> dict:
    """The four verify outcomes, computed independently (v3 section 4).

    - INTEGRITY_VALID: pack-internal hashes all match; nothing missing
      or unlisted.
    - EVIDENCE_VALID: recomputation from source yields no ERROR
      findings (the evidence that exists passes every supported rule;
      completeness is the pack verdict's question, not this outcome's).
    - RELEASE_MATCHED: only evaluated when a trusted Release ID is
      supplied; it must equal both the recomputed ID and the pack's
      recorded ID.
    - AUTHENTICITY: always UNESTABLISHED in this version -- no
      independent authenticity mechanism exists, and the outcome says
      so instead of letting a matching hash imply one.
    """
    from .model import SEVERITY_ERROR
    from .pack import load_manifest, verify_pack

    findings, _green = verify_pack(root, pack_dir, graph, report)
    integrity_codes = {"PACK_ARTIFACT_MISSING", "PACK_HASH_MISMATCH",
                       "PACK_UNLISTED_FILE"}
    integrity_valid = not any(f.code in integrity_codes for f in findings)
    evidence_valid = not any(f.severity == SEVERITY_ERROR
                             for f in report.findings)
    dna = build_release_dna(root, graph, report)
    recomputed_id = release_id(dna)
    manifest = load_manifest(pack_dir)
    recorded_id = manifest.get("release_id")
    if trusted_release_id is None:
        matched = None
    else:
        matched = (trusted_release_id == recomputed_id
                   and recorded_id == recomputed_id)
    return {
        OUTCOME_INTEGRITY: integrity_valid,
        OUTCOME_EVIDENCE: evidence_valid,
        OUTCOME_RELEASE: matched,
        OUTCOME_AUTHENTICITY: True,  # authenticity is unestablished
        "release_id": recomputed_id,
        "recorded_release_id": recorded_id,
        "trusted_release_id": trusted_release_id,
        "trust_boundary": TRUST_BOUNDARY,
    }
