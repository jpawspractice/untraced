"""Evidence DNA invalidation (v4 / UNTRACED 2.0 candidate).

The champion's Release DNA (release.py) binds a release's identity;
compare_dna classifies drift. What it does not answer is the
operational question: *the build changed -- exactly which evidence
is still trustworthy?*

This module snapshots a project's evidence bindings and, given a
baseline and a current snapshot, computes the exact invalidation
set: when a binary's extracted bytes change, the evidence that falls
is precisely the evidence produced about the requirements that
binary implements -- not everything, and not nothing.

Bindings (all derived from project data the champion already reads):
- binary:<name>            bound to the extracted-bytes SHA-256.
- result:<test_id>         the latest result of a test, bound to:
  the requirement content hashes of the requirements it verifies,
  the test's registry definition, the SHA-256 of its evidence
  artifact, the run manifest of its run, and every binary whose
  declared requirements intersect the test's requirements.

Invalidation rules (a changed binding invalidates exactly the items
bound to it):
- binary bytes changed / added / removed -> the binary item and
  every result item bound to that binary.
- requirement text (content hash) changed -> the result items of
  the tests that verify it.
- test registry definition changed -> that test's result item.
- evidence artifact bytes changed / missing -> the result items
  that cite it.
- run manifest changed / missing -> the result items of that run.
An item present in only one snapshot is invalidated with that
reason. Everything else is reported still-valid, by name -- the
caller can see exactly what survived, not just what fell.
"""

from __future__ import annotations

from pathlib import Path

from .imagecheck import load_image
from .stale import sha256_file


def snapshot_bindings(root: Path, graph, report) -> dict:
    """Capture the evidence bindings of the project at root."""
    inv = load_image(root)
    manifest = inv.manifest
    binary_reqs: dict = {}
    for entry in manifest.get("project_binaries", []):
        binary_reqs[entry["binary"]] = sorted(
            entry.get("requirements", []))
    binaries: dict = {}
    for name in sorted(set(inv.extracted) | set(binary_reqs)):
        binaries[name] = inv.extracted.get(name)

    req_hashes = {row.req.id: row.req.content_hash
                  for row in report.rows}
    tests: dict = {}
    for test_id in sorted(graph.tests):
        test = graph.tests[test_id]
        tests[test_id] = {"verifies": sorted(test.verifies),
                          "kind": test.kind,
                          "cases": sorted(test.cases)}

    # Latest result per test (results.jsonl order: last wins, as in
    # analyse).
    latest: dict = {}
    for result in graph.results:
        latest[result.test_id] = result

    evidence_files: dict = {}

    def _bind_file(rel: str):
        if not rel or rel in evidence_files:
            return
        path = root / rel
        evidence_files[rel] = sha256_file(path) if path.is_file() else None

    items: dict = {}
    for name, digest in binaries.items():
        items[f"binary:{name}"] = {"binary_sha256": digest}
    for test_id, result in sorted(latest.items()):
        reqs = tests.get(test_id, {}).get("verifies", [])
        if result.req_id and result.req_id not in reqs:
            reqs = sorted(set(reqs) | {result.req_id})
        _bind_file(result.evidence_file)
        manifest_rel = f"evidence/runs/{result.run_id}.json" \
            if result.run_id else ""
        if manifest_rel:
            _bind_file(manifest_rel)
        bound_binaries = sorted(
            name for name, breqs in binary_reqs.items()
            if set(breqs) & set(reqs))
        items[f"result:{test_id}"] = {
            "requirements": {r: req_hashes.get(r) for r in reqs},
            "test_def": tests.get(test_id),
            "evidence_file": result.evidence_file,
            "evidence_sha256": evidence_files.get(result.evidence_file),
            "run_manifest": manifest_rel or None,
            "run_manifest_sha256": evidence_files.get(manifest_rel)
            if manifest_rel else None,
            "binaries": {name: binaries.get(name)
                         for name in bound_binaries},
        }
    return {"binaries": binaries, "binary_reqs": binary_reqs,
            "requirements": req_hashes, "tests": tests,
            "evidence_files": evidence_files, "items": items}


def invalidated_by(baseline: dict, current: dict) -> dict:
    """Exact invalidation set between two binding snapshots.

    Returns {"invalidated": {item: [reasons]}, "still_valid": [items]}.
    """
    base_items = baseline["items"]
    cur_items = current["items"]
    invalidated: dict = {}

    def drop(item: str, reason: str):
        invalidated.setdefault(item, []).append(reason)

    for item in sorted(set(base_items) | set(cur_items)):
        if item not in base_items:
            drop(item, "item exists only in the current snapshot; "
                       "no baseline evidence binds it")
            continue
        if item not in cur_items:
            drop(item, "item exists only in the baseline snapshot; "
                       "it no longer exists to be trusted")
            continue
        b, c = base_items[item], cur_items[item]
        if item.startswith("binary:"):
            if b["binary_sha256"] != c["binary_sha256"]:
                drop(item, "the binary's extracted bytes changed; "
                           "evidence bound to the old bytes is "
                           "invalidated")
            continue
        # result:<test_id>
        for req_id, digest in b["requirements"].items():
            if c["requirements"].get(req_id) != digest:
                drop(item, f"requirement {req_id} changed (content "
                           f"hash); evidence about its old text is "
                           f"invalidated")
        if b["test_def"] != c["test_def"]:
            drop(item, "the test's registry definition changed; "
                       "results recorded under the old definition "
                       "are invalidated")
        if b["evidence_sha256"] != c["evidence_sha256"]:
            drop(item, f"evidence artifact {b['evidence_file']} "
                       f"changed or is missing; results citing it "
                       f"are invalidated")
        if b["run_manifest_sha256"] != c["run_manifest_sha256"]:
            drop(item, "the run manifest changed or is missing; "
                       "results of that run are invalidated")
        for name, digest in b["binaries"].items():
            if c["binaries"].get(name) != digest:
                drop(item, f"binary {name} changed; this result is "
                           f"evidence about requirements that binary "
                           f"implements, so it is invalidated")
    still_valid = sorted((set(base_items) & set(cur_items))
                         - set(invalidated))
    return {"invalidated": invalidated, "still_valid": still_valid}
