"""QTC-log ingest adapter (this slice: QTC-log format only).

Frozen marker grammar (fixture corpus README):

    TRACE-REQ <REQ-ID> TEST=<TEST-ID> CASE=<case-name> RESULT=<verdict>
              MEASURED_MS=<n> LIMIT_MS=<n>

A second accepted form is the QTC-RESULT key=value line:

    QTC-RESULT test=<TEST-ID> verdict=<verdict> [req=<REQ-ID>]
               [measured_ms=<n>] [limit_ms=<n>] [duration_ms=<n>]
               [detail="..."]

Non-marker lines are noise and are ignored. A line that starts with a
marker prefix but does not parse produces a MALFORMED_MARKER warning --
never a silent skip.

Verdicts are RECOMPUTED, never trusted: a claimed PASS whose measured
value exceeds its limit becomes a FAIL with contradiction=True (the
SELF_REPORT_CONTRADICTION finding is derived from that flag in analyse).
A run that exited non-zero is a failed run: every result it printed is
an ERROR with run_crash=True (RUN_ABORTED) -- a crashed test that printed
PASS lines before dying is a FAIL, per the design.

JUnit / Unity / CTest adapters are later slices and are not implemented.
"""

from __future__ import annotations

import json
import platform
import re
import shlex
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .model import Finding, TestResult, SEVERITY_ERROR, SEVERITY_WARN
from .stale import git_dirty, git_head, sha256_file
from .testreg import load_test_map

VERDICTS = {"PASS", "FAIL", "ERROR", "SKIP", "TIMEOUT"}
SUMMARY_RE = re.compile(r"^SUMMARY\s+tests=(\d+)\s+failures=(\d+)\s*$")


class IngestError(Exception):
    """Raised for unreadable/corrupt evidence inputs (CLI exit 2)."""


def _int_or_none(value):
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_qtclog_text(text: str, rel: str):
    """Parse one QTC log. Returns (raw record dicts, findings)."""
    records: list = []
    findings: list = []
    summary = None
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        m = SUMMARY_RE.match(line)
        if m:
            summary = (int(m.group(1)), int(m.group(2)))
            continue
        if line.startswith("TRACE-REQ"):
            try:
                tokens = shlex.split(line)
            except ValueError:
                tokens = []
            if len(tokens) < 2 or not tokens[1] or "=" in tokens[1]:
                findings.append(Finding(
                    code="MALFORMED_MARKER", severity=SEVERITY_WARN,
                    message=f"unparseable TRACE-REQ line: {raw_line!r}",
                    file=rel, line=lineno))
                continue
            req_id = tokens[1]
            kv = {}
            bad = False
            for tok in tokens[2:]:
                if "=" not in tok:
                    bad = True
                    break
                k, v = tok.split("=", 1)
                kv[k.upper()] = v
            if bad or "RESULT" not in kv:
                findings.append(Finding(
                    code="MALFORMED_MARKER", severity=SEVERITY_WARN,
                    message=f"TRACE-REQ line missing RESULT or has a bare "
                            f"token: {raw_line!r}",
                    file=rel, line=lineno))
                continue
            claimed = kv["RESULT"].upper()
            measured = _int_or_none(kv.get("MEASURED_MS"))
            limit = _int_or_none(kv.get("LIMIT_MS"))
            test_id = kv.get("TEST") or (f"CASE:{kv['CASE']}" if "CASE" in kv else None)
            if test_id is None or claimed not in VERDICTS:
                findings.append(Finding(
                    code="MALFORMED_MARKER", severity=SEVERITY_WARN,
                    message=f"TRACE-REQ line missing TEST or has an unknown "
                            f"RESULT: {raw_line!r}",
                    file=rel, line=lineno))
                continue
            records.append({
                "test_id": test_id, "req_id": req_id, "claimed": claimed,
                "measured_ms": measured, "limit_ms": limit,
                "duration_ms": _int_or_none(kv.get("DURATION_MS")) or measured,
                "detail": "", "line": lineno,
                "case": kv.get("CASE", ""),
            })
        elif line.startswith("QTC-RESULT"):
            try:
                tokens = shlex.split(line)
            except ValueError:
                tokens = []
            kv = {}
            for tok in tokens[1:]:
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    kv[k.lower()] = v
            claimed = (kv.get("verdict") or "").upper()
            test_id = kv.get("test")
            if not test_id or claimed not in VERDICTS:
                findings.append(Finding(
                    code="MALFORMED_MARKER", severity=SEVERITY_WARN,
                    message=f"unparseable QTC-RESULT line: {raw_line!r}",
                    file=rel, line=lineno))
                continue
            measured = _int_or_none(kv.get("measured_ms"))
            limit = _int_or_none(kv.get("limit_ms"))
            records.append({
                "test_id": test_id, "req_id": kv.get("req"),
                "claimed": claimed, "measured_ms": measured, "limit_ms": limit,
                "duration_ms": _int_or_none(kv.get("duration_ms")) or measured,
                "detail": kv.get("detail", ""), "line": lineno,
                "case": kv.get("case", ""),
            })
        # Anything else is log noise and is ignored by design.
    # Recompute verdicts from measured vs limit.
    for rec in records:
        rec["verdict"] = rec["claimed"]
        rec["contradiction"] = False
        if (rec["claimed"] == "PASS" and rec["measured_ms"] is not None
                and rec["limit_ms"] is not None
                and rec["measured_ms"] > rec["limit_ms"]):
            rec["verdict"] = "FAIL"
            rec["contradiction"] = True
            rec["detail"] = (
                f"self-report contradiction: claimed PASS with measured "
                f"{rec['measured_ms']} ms > limit {rec['limit_ms']} ms")
    if summary is not None:
        distinct_tests = {r["test_id"] for r in records}
        # The SUMMARY line describes what the suite *reported*, so it is
        # cross-checked against the claimed verdicts, not the recomputed
        # ones (a contradiction is reported separately, not as a
        # summary mismatch).
        fail_count = sum(1 for r in records
                         if r["claimed"] in ("FAIL", "ERROR", "TIMEOUT"))
        if len(distinct_tests) != summary[0] or fail_count != summary[1]:
            findings.append(Finding(
                code="LOG_SUMMARY_MISMATCH", severity=SEVERITY_WARN,
                message=f"SUMMARY claims tests={summary[0]} "
                        f"failures={summary[1]} but the log parses to "
                        f"{len(distinct_tests)} tests and {fail_count} "
                        f"failures (possible truncated log)",
                file=rel))
    return records, findings


def ingest_files(root: Path, files: list, commit: str | None = None,
                 target: str | None = None, exit_code: int | None = None):
    """Ingest QTC-log files into evidence/runs/<run_id>.json + results.jsonl.

    Returns (manifest dict, findings). Raises IngestError on unreadable input.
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
        rel = str(fpath.relative_to(root)) if fpath.is_relative_to(root) else str(fpath)
        digest = sha256_file(fpath)
        try:
            text = fpath.read_text(encoding="utf-8", errors="strict")
        except (OSError, UnicodeDecodeError) as exc:
            raise IngestError(f"cannot read evidence file {fpath}: {exc}")
        raw_records, file_findings = parse_qtclog_text(text, rel)
        findings.extend(file_findings)
        count = 0
        for rec in raw_records:
            canonical = test_map.get(rec["test_id"], rec["test_id"])
            result = TestResult(
                test_id=canonical, verdict=rec["verdict"],
                duration_ms=rec["duration_ms"], detail=rec["detail"],
                evidence_file=rel, evidence_sha256=digest, run_id=run_id,
                commit=resolved_commit, ingested_at=ingested_at,
                req_id=rec["req_id"], measured_ms=rec["measured_ms"],
                limit_ms=rec["limit_ms"], contradiction=rec["contradiction"],
                case=rec.get("case", ""), evidence_origin="target")
            all_results.append(result)
            count += 1
        source_files.append({
            "path": rel, "sha256": digest, "format": "qtclog",
            "records": count})

    if exit_code is not None and exit_code != 0:
        findings.append(Finding(
            code="RUN_ABORTED", severity=SEVERITY_ERROR,
            message=f"run {run_id} exited with code {exit_code}; every "
                    f"result it printed is treated as an ERROR"))
        for result in all_results:
            result.verdict = "ERROR"
            result.run_crash = True
            result.detail = (result.detail + " " if result.detail else "") + \
                f"(run aborted: exit code {exit_code})"

    manifest = {
        "run_id": run_id,
        "commit": resolved_commit,
        "commit_dirty": dirty,
        "ingested_at": ingested_at,
        "host": f"{platform.node()} / {platform.platform()}",
        "target": target or "",
        "tool_version": __version__,
        "source_files": source_files,
    }
    with (runs_dir / f"{run_id}.json").open("w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
        fh.write("\n")
    with (evidence_dir / "results.jsonl").open("a", encoding="utf-8") as fh:
        for result in all_results:
            fh.write(json.dumps(result.to_dict()) + "\n")
    return manifest, findings


def load_results(root: Path) -> list:
    """Load every record from evidence/results.jsonl, in file order."""
    path = root / "evidence" / "results.jsonl"
    results: list = []
    if not path.is_file():
        return results
    for lineno, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            results.append(TestResult.from_dict(json.loads(line)))
        except (ValueError, TypeError) as exc:
            raise IngestError(f"corrupt results.jsonl line {lineno}: {exc}")
    return results
