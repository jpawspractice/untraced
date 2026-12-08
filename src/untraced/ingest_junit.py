"""JUnit XML ingest adapter.

Parses standard JUnit XML (a <testsuites> root or a single <testsuite>)
into the same normalised TestResult records the QTC-log adapter emits,
so JUnit evidence flows through results.jsonl, the graph and the state
machine identically.

Test-ID resolution, in order (v1 design section 3):
  1. the testcase's `qtc:id` attribute (the frozen SafeGate convention);
  2. the evidence/test-map.toml map, keyed by "<classname>.<name>" and
     then by bare "<name>";
  3. the external "<classname>.<name>" itself -- ingested, never
     silently dropped, with an UNMAPPED_TEST warning.

Verdicts: <failure> -> FAIL, <error> -> ERROR, <skipped> -> SKIP
(SKIP is missing evidence in the state machine, never a pass), otherwise
PASS. Durations come from the testcase `time` attribute (seconds,
converted to integer milliseconds).

HOST EVIDENCE RULE (v1 E05): JUnit runs in this project are host runs.
Every record is labelled UNVERIFIED_FOR_TARGET -- in its detail text and
in the run manifest's evidence_class field -- because host evidence is
not target evidence and must never be presented as it. The label is
carried on the record itself so it survives the results.jsonl round
trip.

The fixture corpus writes the ID attribute as `qtc:id` without declaring
the qtc namespace, which strict XML parsers reject as an unbound prefix.
On that specific parse failure the adapter retries with the attribute
spelled `qtc_id`; a document that still does not parse raises
IngestError (CLI exit 2) -- never a silent partial ingest.
"""

from __future__ import annotations

import json
import platform
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .ingest import IngestError
from .model import Finding, TestResult, SEVERITY_WARN
from .stale import git_dirty, git_head, sha256_file
from .testreg import load_test_map

EVIDENCE_CLASS = "UNVERIFIED_FOR_TARGET"
_HOST_LABEL = ("UNVERIFIED_FOR_TARGET: host-run JUnit result; host "
               "evidence is not target evidence")


def _qtc_id(testcase) -> str | None:
    """The frozen qtc:id attribute, under any spelling ET surfaces."""
    for key, value in testcase.attrib.items():
        if key in ("qtc:id", "qtc_id") or key.endswith("}id"):
            return value
    return None


def _parse_xml(text: str, rel: str):
    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        if "unbound prefix" in str(exc) and "qtc:id" in text:
            try:
                return ET.fromstring(text.replace("qtc:id", "qtc_id"))
            except ET.ParseError:
                pass
        raise IngestError(f"cannot parse JUnit XML {rel}: {exc}")


def parse_junit_text(text: str, rel: str, test_map: dict | None = None):
    """Parse one JUnit XML document.

    Returns (raw record dicts, findings). Each record carries the
    UNVERIFIED_FOR_TARGET label in its detail.
    """
    test_map = test_map or {}
    root = _parse_xml(text, rel)
    if root.tag == "testsuite":
        suites = [root]
    elif root.tag == "testsuites":
        suites = list(root.iter("testsuite"))
    else:
        raise IngestError(
            f"{rel}: root element <{root.tag}> is not JUnit "
            f"(<testsuites> or <testsuite> expected)")
    records: list = []
    findings: list = []
    for suite in suites:
        for case in suite.iter("testcase"):
            name = case.get("name") or ""
            classname = case.get("classname") or ""
            external = f"{classname}.{name}" if classname else name
            test_id = _qtc_id(case)
            if test_id is None:
                test_id = test_map.get(external) or test_map.get(name)
            if test_id is None:
                test_id = external
                findings.append(Finding(
                    code="UNMAPPED_TEST", severity=SEVERITY_WARN,
                    message=f"JUnit result for {external!r} has no qtc:id "
                            f"and no test-map entry; ingested under its "
                            f"external name, not linked by the registry",
                    file=rel))
            failure = case.find("failure")
            error = case.find("error")
            skipped = case.find("skipped")
            if failure is not None:
                verdict = "FAIL"
                detail = (failure.get("message") or
                          (failure.text or "").strip())
            elif error is not None:
                verdict = "ERROR"
                detail = (error.get("message") or
                          (error.text or "").strip())
            elif skipped is not None:
                verdict = "SKIP"
                detail = skipped.get("message") or "skipped"
            else:
                verdict = "PASS"
                detail = ""
            duration_ms = None
            raw_time = case.get("time")
            if raw_time is not None:
                try:
                    duration_ms = int(round(float(raw_time) * 1000))
                except ValueError:
                    duration_ms = None
            detail = f"{_HOST_LABEL}" + (f" -- {detail}" if detail else "")
            records.append({
                "test_id": test_id, "req_id": None, "verdict": verdict,
                "claimed": verdict, "measured_ms": None, "limit_ms": None,
                "duration_ms": duration_ms, "detail": detail,
                "contradiction": False,
            })
    return records, findings


def ingest_junit_files(root: Path, files: list, commit: str | None = None,
                       target: str | None = None):
    """Ingest JUnit XML files into evidence/runs/<run_id>.json +
    results.jsonl. Returns (manifest dict, findings).

    Mirrors ingest.ingest_files; every result is host evidence and is
    labelled UNVERIFIED_FOR_TARGET (see module docstring).
    """
    evidence_dir = root / "evidence"
    runs_dir = evidence_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    resolved_commit = commit or git_head(root) or "UNKNOWN"
    dirty = git_dirty(root)
    ingested_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"run-{stamp}-{resolved_commit[:7]}"
    test_map = load_test_map(evidence_dir)

    findings: list = []
    all_results: list = []
    source_files: list = []
    for fpath in files:
        if not fpath.is_file():
            raise IngestError(f"evidence file not found: {fpath}")
        rel = str(fpath.relative_to(root)) if fpath.is_relative_to(root) \
            else str(fpath)
        digest = sha256_file(fpath)
        try:
            text = fpath.read_text(encoding="utf-8", errors="strict")
        except (OSError, UnicodeDecodeError) as exc:
            raise IngestError(f"cannot read evidence file {fpath}: {exc}")
        raw_records, file_findings = parse_junit_text(text, rel, test_map)
        findings.extend(file_findings)
        count = 0
        for rec in raw_records:
            all_results.append(TestResult(
                test_id=rec["test_id"], verdict=rec["verdict"],
                duration_ms=rec["duration_ms"], detail=rec["detail"],
                evidence_file=rel, evidence_sha256=digest, run_id=run_id,
                commit=resolved_commit, ingested_at=ingested_at,
                req_id=None, measured_ms=None, limit_ms=None,
                contradiction=False, evidence_origin="host"))
            count += 1
        source_files.append({
            "path": rel, "sha256": digest, "format": "junit",
            "records": count})

    manifest = {
        "run_id": run_id,
        "commit": resolved_commit,
        "commit_dirty": dirty,
        "ingested_at": ingested_at,
        "host": f"{platform.node()} / {platform.platform()}",
        "target": target or "host (not target evidence)",
        "tool_version": __version__,
        "evidence_class": EVIDENCE_CLASS,
        "source_files": source_files,
    }
    with (runs_dir / f"{run_id}.json").open("w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
        fh.write("\n")
    with (evidence_dir / "results.jsonl").open("a", encoding="utf-8") as fh:
        for result in all_results:
            fh.write(json.dumps(result.to_dict()) + "\n")
    return manifest, findings
