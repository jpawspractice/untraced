"""Fail-closed evidence pack: builder and verifier.

The pack (v1 design section 3, v2 section E) is a self-contained
directory a supplier can attach to a delivery and a recipient can check
independently:

    pack/
      manifest.json   -- every claim the pack makes, hash-bound
      index.html      -- verdict-first rendering (the report module's
                         matrix page: verdict line, gap cards, matrix)
      matrix.csv
      gaps.json
      artifacts/      -- verbatim copies of every cited artifact, at
                         their project-relative paths: requirement
                         sources, scanned code files, evidence files,
                         results.jsonl, run manifests, image listings

FAIL-CLOSED RULE: the pack's verdict is GREEN only when the analysis
behind it has zero ERROR findings, zero FAILING requirements, and every
approved requirement VERIFIED (that conjunction is exactly
Report.complete). Anything else renders and records RED -- the pack
still builds, because a RED pack is the deliverable that proves the
gate works; it just never calls itself complete.

`verify` recomputes, it does not trust:
  1. every artifact copy in the pack re-hashes to its manifest value;
  2. every cited source file in the project still hashes to the same
     value (the source changed after the pack was built -> the pack no
     longer describes the project);
  3. no unlisted file sits inside the pack;
  4. the analysis is recomputed from source (requirements, code scan,
     run manifests, results) and the per-requirement states, content
     hashes and code links must equal the manifest's;
  5. the cited commit is re-checked against the project's HEAD;
  6. GREEN is re-derived from the recomputed analysis, not read from
     the manifest.

Exit-code contract for the CLI's verify command: 0 = pack intact AND
GREEN; 1 = any verification failure OR the pack is RED; 2 = the pack
cannot be processed at all (missing/corrupt manifest -- PackError).
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from . import release as release_mod
from . import report as report_mod
from .model import Finding, SEVERITY_ERROR
from .obligations import TRUST_BOUNDARY
from .stale import git_head, sha256_file

PACK_FORMAT = "untraced-pack/1"
GENERATED_FILES = ("index.html", "matrix.csv", "gaps.json")


class PackError(Exception):
    """The pack cannot be processed (missing/corrupt manifest).
    The CLI maps it to exit 2."""


def _is_green(report) -> bool:
    """The fail-closed GREEN rule, stated once."""
    errors = sum(1 for f in report.findings if f.severity == SEVERITY_ERROR)
    failing = sum(1 for row in report.rows if row.state == "FAILING")
    return errors == 0 and failing == 0 and report.complete


def _code_units(graph) -> list:
    units: dict = {}
    for lnk in graph.code_links:
        unit = units.setdefault(lnk.code_unit_id, {
            "id": lnk.code_unit_id, "file": lnk.file,
            "req_ids": set(), "test_ids": set()})
        unit["req_ids"].update(lnk.req_ids)
        unit["test_ids"].update(lnk.test_ids)
    return [{"id": u["id"], "file": u["file"],
             "req_ids": sorted(u["req_ids"]),
             "test_ids": sorted(u["test_ids"])}
            for u in (units[k] for k in sorted(units))]


def _image_artifacts(root: Path) -> list:
    """Image-listing artifacts: everything under <root>/image/, plus
    dumpifs listings and .build files kept under evidence/."""
    found: list = []
    image_dir = root / "image"
    if image_dir.is_dir():
        found.extend(p for p in sorted(image_dir.rglob("*")) if p.is_file())
    evidence_dir = root / "evidence"
    if evidence_dir.is_dir():
        for p in sorted(evidence_dir.rglob("*")):
            if p.is_file() and (p.suffix == ".build"
                                or "dumpifs" in p.name):
                found.append(p)
    return found


def _collect_sources(root: Path, graph) -> list:
    """(project-relative path, kind) for every artifact the pack cites."""
    sources: dict = {}

    def add(rel: str, kind: str) -> None:
        if rel and rel not in sources:
            sources[rel] = kind

    for req in graph.requirements.values():
        add(req.source_file, "requirement")
    for lnk in graph.code_links:
        add(lnk.file, "code")
    for result in graph.results:
        add(result.evidence_file, "evidence")
    results_jsonl = root / "evidence" / "results.jsonl"
    if results_jsonl.is_file():
        add("evidence/results.jsonl", "evidence")
    runs_dir = root / "evidence" / "runs"
    if runs_dir.is_dir():
        for p in sorted(runs_dir.glob("*.json")):
            add(str(p.relative_to(root)), "run-manifest")
    for p in _image_artifacts(root):
        add(str(p.relative_to(root)), "image")
    return sorted(sources.items())


def build_pack(root: Path, graph, report, pack_dir: Path,
               project_name: str = "") -> dict:
    """Build the pack into pack_dir and return its manifest dict.

    The manifest is written last and is the one file in the pack not
    covered by its own hashes.
    """
    if pack_dir.exists():
        shutil.rmtree(pack_dir)
    artifacts_dir = pack_dir / "artifacts"
    artifacts_dir.mkdir(parents=True)

    artifacts: list = []
    for rel, kind in _collect_sources(root, graph):
        src = root / rel
        if not src.is_file():
            continue
        dst = artifacts_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        artifacts.append({
            "path": f"artifacts/{rel}", "source": rel, "kind": kind,
            "sha256": sha256_file(dst)})

    # Generated renderings, from the same Report object as the console
    # output, so the pack can never disagree with `check`.
    generated = {
        "index.html": report_mod.render_matrix_html(
            report, project_name or root.name),
        "matrix.csv": report_mod.matrix_csv(report),
        "gaps.json": json.dumps(report_mod.gaps_json(report), indent=2) + "\n",
    }
    for name, text in generated.items():
        (pack_dir / name).write_text(text, encoding="utf-8")
        artifacts.append({
            "path": name, "source": None, "kind": "generated",
            "sha256": sha256_file(pack_dir / name)})

    run_manifests: list = []
    runs_dir = root / "evidence" / "runs"
    if runs_dir.is_dir():
        for p in sorted(runs_dir.glob("*.json")):
            try:
                run_manifests.append(json.loads(
                    p.read_text(encoding="utf-8")))
            except ValueError:
                run_manifests.append({"path": str(p.relative_to(root))})

    errors = sum(1 for f in report.findings if f.severity == SEVERITY_ERROR)
    failing = sum(1 for row in report.rows if row.state == "FAILING")
    approved = [row for row in report.rows if row.req.status == "approved"]
    # Release DNA (v3 section 3): the pack records the identity of the
    # exact release it describes, so a recipient can RELEASE_MATCH it
    # against an independently retained ID. The trust boundary travels
    # with the pack.
    dna = release_mod.build_release_dna(root, graph, report)
    manifest = {
        "format": PACK_FORMAT,
        "tool_version": __version__,
        "project": project_name or root.name,
        "created_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "head_commit": report.head_commit,
        "verdict": "GREEN" if _is_green(report) else "RED",
        "green": _is_green(report),
        "counts": {
            "requirements": len(approved),
            "verified_requirements": sum(
                1 for row in approved if row.state == "VERIFIED"),
            "failing_requirements": failing,
            "error_findings": errors,
        },
        "states": report.states_count,
        "metrics": {k: {"n": n, "total": t}
                    for k, (n, t) in report.metrics.items()},
        "release_id": release_mod.release_id(dna),
        "release_dna": dna,
        "trust_boundary": TRUST_BOUNDARY,
        "root_causes": report_mod.root_causes(report),
        "requirements": [{
            "id": row.req.id,
            "state": row.state,
            "content_hash": row.req.content_hash,
            "source_file": row.req.source_file,
            "tests": list(row.tests),
            "verdicts": dict(row.verdicts),
            "method": row.method,
            "finding_codes": list(row.finding_codes),
        } for row in report.rows],
        "code_units": _code_units(graph),
        "runs": [m.get("run_id") for m in run_manifests],
        "run_manifests": run_manifests,
        "findings": [f.to_dict() for f in report.findings],
        "artifacts": artifacts,
    }
    (pack_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def load_manifest(pack_dir: Path) -> dict:
    path = pack_dir / "manifest.json"
    if not path.is_file():
        raise PackError(f"no pack manifest at {path}")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PackError(f"cannot read pack manifest {path}: {exc}")
    if manifest.get("format") != PACK_FORMAT:
        raise PackError(
            f"{path}: unknown pack format {manifest.get('format')!r}")
    return manifest


def verify_pack(root: Path, pack_dir: Path, graph=None, report=None):
    """Verify a pack against its manifest and against the source project.

    Returns (findings, green) where green is the RE-DERIVED verdict:
    True only if the recomputed analysis satisfies the fail-closed
    GREEN rule and the manifest agrees with it. Pass graph/report from
    a recomputed pipeline to enable the source-recompute checks; with
    neither, only the pack-internal hash checks run (the CLI always
    recomputes).
    """
    manifest = load_manifest(pack_dir)
    findings: list = []

    def err(code: str, message: str) -> None:
        findings.append(Finding(code=code, severity=SEVERITY_ERROR,
                                message=message))

    listed: dict = {}
    for entry in manifest.get("artifacts", []):
        listed[entry["path"]] = entry
        target = pack_dir / entry["path"]
        if not target.is_file():
            err("PACK_ARTIFACT_MISSING",
                f"pack artifact {entry['path']} is missing")
            continue
        if sha256_file(target) != entry["sha256"]:
            err("PACK_HASH_MISMATCH",
                f"pack artifact {entry['path']} no longer matches its "
                f"manifest SHA-256 (tampered or corrupted)")
        source = entry.get("source")
        if source:
            src_path = root / source
            if not src_path.is_file():
                err("PACK_SOURCE_MISSING",
                    f"source file {source} cited by the pack is missing")
            elif sha256_file(src_path) != entry["sha256"]:
                err("PACK_SOURCE_CHANGED",
                    f"source file {source} has changed since the pack "
                    f"was built; the pack no longer describes it")
    for path in sorted(p for p in pack_dir.rglob("*") if p.is_file()):
        rel = str(path.relative_to(pack_dir))
        if rel != "manifest.json" and rel not in listed:
            err("PACK_UNLISTED_FILE",
                f"file {rel} is inside the pack but not in its manifest")

    green = bool(manifest.get("green"))
    if report is not None and graph is not None:
        recomputed = {row.req.id: row for row in report.rows}
        recorded = {r["id"]: r for r in manifest.get("requirements", [])}
        if set(recomputed) != set(recorded):
            err("PACK_REQUIREMENT_SET_MISMATCH",
                "the pack's requirement set differs from the source "
                "project's")
        for rid, row in recomputed.items():
            rec = recorded.get(rid)
            if rec is None:
                continue
            if rec["state"] != row.state:
                err("PACK_STATE_MISMATCH",
                    f"requirement {rid}: pack records state "
                    f"{rec['state']}, recomputation from source gives "
                    f"{row.state}")
            if rec["content_hash"] != row.req.content_hash:
                err("PACK_CONTENT_MISMATCH",
                    f"requirement {rid}: content hash differs from the "
                    f"source requirement text")
        if _code_units(graph) != manifest.get("code_units", []):
            err("PACK_CODE_SCAN_MISMATCH",
                "the pack's code scan differs from a fresh scan of the "
                "source project")
        head = git_head(root)
        cited = manifest.get("head_commit")
        if cited and head and cited != head:
            err("PACK_COMMIT_MISMATCH",
                f"pack cites commit {cited[:12]} but the project HEAD "
                f"is {head[:12]}")
        green_now = _is_green(report)
        if green_now != green:
            err("PACK_VERDICT_MISMATCH",
                f"pack records verdict "
                f"{'GREEN' if green else 'RED'} but recomputation from "
                f"source gives {'GREEN' if green_now else 'RED'}")
        green = green_now and not findings
    return findings, green
