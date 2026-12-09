"""Report rendering: console summary, verdict-first matrix.html,
matrix.csv and gaps.json -- all from the single Report object so the
outputs can never disagree with each other.

HTML follows v2 section E in skeleton form: verdict line and headline
counts first, then gap cards, the matrix last. Single self-contained
file, inline CSS, no JavaScript, renders offline. State is always shown
as symbol + word, never colour alone.
"""

from __future__ import annotations

import csv
import html
import io
import json
import re
from pathlib import Path

from .analyse import FAILING, NO_EVIDENCE, PARTIAL, STALE, VERIFIED
from .model import SEVERITY_ERROR

# The hard rule (v3 section 6), printed in every rendered report:
# repairs are re-executions or re-bindings of evidence, never edits
# to the thing being judged.
HARD_RULE = ("Untraced never modifies requirements, relaxes limits, or "
             "marks tests as passed to make a release green.")

_STALE_COMMIT_RE = re.compile(r"evidence commit ([0-9a-f]+)")
_RUN_ID_RE = re.compile(r"cite run (\S+?),")
_IMAGE_CODES = ("UNTRACED_ARTIFACT", "SHIPPED_NOT_OBSERVED",
                "DECLARED_NOT_SHIPPED")


def root_causes(report) -> list:
    """Group findings that share a cause into ROOT CAUSE blocks
    (v3 section 6): one cause, the affected requirements/artifacts,
    the finding codes, and ONE recommended legitimate repair.

    A group is reported when it touches at least two requirements or
    carries at least two finding codes; everything else stays an
    individual finding. Grouping keys: shared stale evidence artifact,
    shared stale commit, shared foreign run ID, shared image artifact.
    """
    groups: dict = {}

    def add(key, cause, repair, req_id, artifact, code):
        group = groups.setdefault(key, {
            "cause": cause, "repair": repair,
            "requirements": set(), "artifacts": set(),
            "finding_codes": set()})
        if req_id:
            group["requirements"].add(req_id)
        if artifact:
            group["artifacts"].add(artifact)
        group["finding_codes"].add(code)

    for finding in report.findings:
        if finding.code == "STALE_ARTIFACT_HASH" and finding.file:
            add(("artifact", finding.file),
                f"Evidence artifact {finding.file} changed after its "
                f"results were recorded",
                "Re-run the affected tests and re-ingest their "
                "evidence; never edit recorded results by hand.",
                finding.node_id, None, finding.code)
        elif finding.code == "STALE_COMMIT":
            m = _STALE_COMMIT_RE.search(finding.message)
            commit = m.group(1) if m else "unknown"
            add(("commit", commit),
                f"Evidence was produced at commit {commit}, which is "
                f"not the current HEAD",
                "Rebuild the identified release, re-run the affected "
                "scenarios at the current commit, and regenerate the "
                "pack.",
                finding.node_id, None, finding.code)
        elif finding.code == "RUN_ID_MISMATCH":
            m = _RUN_ID_RE.search(finding.message)
            run_id = m.group(1) if m else "unknown"
            add(("run", run_id),
                f"Results cite run {run_id}, which has no run "
                f"manifest on record",
                "Re-ingest the evidence through the ingest command so "
                "its run is recorded, or discard the unbindable "
                "records and re-run.",
                finding.node_id, None, finding.code)
        elif finding.code in _IMAGE_CODES and finding.node_id:
            add(("binary", finding.node_id),
                f"Image artifact {finding.node_id} is not reconciled "
                f"between the manifest and the shipped image",
                "Declare the binary in the image manifest with its "
                "source and requirements, or remove it from the "
                "image; then rebuild the image and regenerate the "
                "pack.",
                None, finding.node_id, finding.code)
    out = []
    for group in groups.values():
        if len(group["requirements"]) >= 2 or \
                len(group["finding_codes"]) >= 2:
            out.append({
                "cause": group["cause"], "repair": group["repair"],
                "requirements": sorted(group["requirements"]),
                "artifacts": sorted(group["artifacts"]),
                "finding_codes": sorted(group["finding_codes"])})
    out.sort(key=lambda g: g["cause"])
    return out

STATE_SYMBOL = {
    VERIFIED: "✓", PARTIAL: "◐", NO_EVIDENCE: "○", STALE: "◷", FAILING: "✖",
}

FIX_HINTS = {
    "ORPHAN_NO_TEST": "Add a test that verifies this requirement and record the link in the test registry and the requirement's verifies_via.",
    "ORPHAN_NO_CODE": "Link the implementing code with an @req annotation, or allocate the requirement to a design element that is implemented.",
    "ORPHAN_FULL": "Link implementing code with an @req annotation and add a verifying test.",
    FAILING: "Investigate the failing evidence, fix the implementation or the test, and re-run on target.",
    STALE: "Re-run the linked tests at the current commit and ingest the fresh evidence.",
    NO_EVIDENCE: "Run the linked tests and ingest their results.",
    PARTIAL: "Run the linked tests that have no recorded PASS and ingest their results.",
}


def fmt_metric(pair) -> str:
    n, total = pair
    if total == 0:
        return "0/0 (—)"
    return f"{n}/{total} ({100.0 * n / total:.1f}%)"


def gap_cards(report) -> list:
    """One card per gap: non-VERIFIED approved rows, plus ERROR findings
    not already represented by a row card (orphan findings are)."""
    cards = []
    for row in report.rows:
        if row.req.status == "approved" and row.state != VERIFIED:
            key = row.orphan or row.state
            if row.orphan == "ORPHAN_NO_TEST":
                sentence = f"{row.req.id} is implemented but has never been tested."
            elif row.orphan == "ORPHAN_NO_CODE":
                sentence = f"{row.req.id} has a verifying test but no code is linked to it."
            elif row.orphan == "ORPHAN_FULL":
                sentence = f"{row.req.id} has neither linked code nor a verifying test."
            elif row.state == FAILING:
                sentence = f"{row.req.id} has failing test evidence."
            elif row.state == STALE:
                sentence = f"{row.req.id}'s evidence no longer matches the current code."
            elif row.state == NO_EVIDENCE:
                sentence = f"{row.req.id} has no recorded test evidence."
            else:
                sentence = f"{row.req.id} is only partially verified."
            evidence = "; ".join(row.stale_reasons) or \
                f"state {row.state}; tests: {', '.join(row.tests) or 'none'}"
            cards.append({
                "id": row.req.id, "state": row.state, "sentence": sentence,
                "evidence": evidence, "fix": FIX_HINTS.get(key, "")})
    carded = {c["id"] for c in cards}
    for finding in report.findings:
        if finding.severity != SEVERITY_ERROR:
            continue
        if finding.code.startswith("ORPHAN"):
            continue
        if finding.node_id in carded:
            continue
        cards.append({
            "id": finding.code, "state": FAILING,
            "sentence": finding.message,
            "evidence": finding.file or "", "fix": ""})
    return cards


def console_summary(report) -> str:
    lines = []
    counts = report.states_count
    lines.append(
        "Requirements: " + " · ".join(
            f"{s} {counts[s]}" for s in
            (VERIFIED, PARTIAL, NO_EVIDENCE, STALE, FAILING)))
    for name in ("implementation", "verification", "test_linkage",
                 "pass_rate", "code_traceability"):
        lines.append(f"{name.replace('_', ' ').capitalize()}: "
                     f"{fmt_metric(report.metrics[name])}")
    lines.append("Assurance split (section 9):")
    for name in ("declared_traceability", "test_result_coverage",
                 "eligible_witness_coverage", "corroborated_coverage",
                 "target_verified_coverage", "unproven"):
        lines.append(f"  {name.replace('_', ' ')}: "
                     f"{fmt_metric(report.metrics[name])}")
    errors = sum(1 for f in report.findings if f.severity == SEVERITY_ERROR)
    warns = sum(1 for f in report.findings if f.severity == "WARN")
    lines.append(f"Findings: {errors} ERROR · {warns} WARN")
    failing = [row.req.id for row in report.rows if row.state == FAILING]
    if failing:
        lines.append(f"Worst: {failing[0]} is FAILING")
    elif errors:
        first = next(f for f in report.findings if f.severity == SEVERITY_ERROR)
        lines.append(f"Worst: {first.code} — {first.message}")
    lines.append("Verdict: " + ("COMPLETE" if report.complete
                                 else "INCOMPLETE"))
    return "\n".join(lines)


def _chip(state: str) -> str:
    return (f'<span class="chip st-{state}">'
            f'{STATE_SYMBOL[state]} {state}</span>')


def render_matrix_html(report, project_name: str) -> str:
    cards = gap_cards(report)
    approved = [r for r in report.rows if r.req.status == "approved"]
    verified_n = sum(1 for r in approved if r.state == VERIFIED)
    orphans = sum(1 for r in approved if r.orphan)
    failing = sum(1 for r in approved if r.state == FAILING)
    if report.complete:
        verdict = "PACK: COMPLETE"
        verdict_cls = "ok"
    else:
        verdict = f"PACK: INCOMPLETE — {len(cards)} GAPS"
        verdict_cls = "bad"
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        f"<title>Untraced — {html.escape(project_name)}</title>",
        "<style>",
        "body{font-family:system-ui,sans-serif;margin:2rem;color:#111}",
        ".verdict{font-size:2rem;font-weight:700;padding:1rem;border:3px solid}",
        ".verdict.ok{border-color:#137333;color:#137333}",
        ".verdict.bad{border-color:#b3261e;color:#b3261e}",
        ".counts{font-size:1.1rem;margin:1rem 0}",
        ".card{border:2px solid #b3261e;padding:.8rem 1rem;margin:.6rem 0}",
        ".card .fix{color:#444}",
        ".chip{font-weight:600;white-space:nowrap}",
        ".st-VERIFIED{color:#137333}.st-FAILING{color:#b3261e}",
        ".st-STALE{color:#b06000}.st-PARTIAL{color:#7a5900}",
        ".st-NO_EVIDENCE{color:#555}",
        "table{border-collapse:collapse;margin-top:1rem}",
        "th,td{border:1px solid #999;padding:.3rem .5rem;text-align:left;vertical-align:top}",
        ".bar{background:#ddd;height:1rem;min-width:12rem}",
        ".bar>i{display:block;background:#137333;height:100%}",
        "</style></head><body>",
        f'<div class="verdict {verdict_cls}">{html.escape(verdict)}</div>',
        f'<div class="counts">{verified_n}/{len(approved)} requirements '
        f"verified · {orphans} orphan · {failing} failing · "
        f"commit {(report.head_commit or 'UNKNOWN')[:12]}</div>",
        "<h2>Gaps</h2>",
    ]
    if not cards:
        parts.append("<p>No gaps.</p>")
    for card in cards:
        parts.append('<div class="card">')
        parts.append(
            f"<div>{_chip(card['state'])} "
            f"<strong>{html.escape(card['sentence'])}</strong></div>")
        if card["evidence"]:
            parts.append(
                f"<div>Evidence: {html.escape(card['evidence'])}</div>")
        if card["fix"]:
            parts.append(
                f'<div class="fix">Fix: {html.escape(card["fix"])}</div>')
        parts.append("</div>")
    causes = root_causes(report)
    if causes:
        parts.append("<h2>Root causes</h2>")
        for cause in causes:
            affected = ", ".join(cause["requirements"] +
                                 cause["artifacts"])
            parts.append('<div class="card">')
            parts.append(
                f"<div><strong>ROOT CAUSE</strong> — "
                f"{html.escape(cause['cause'])}</div>")
            parts.append(
                f"<div>Affected: {html.escape(affected)} · "
                f"Findings: {html.escape(', '.join(cause['finding_codes']))}"
                f"</div>")
            parts.append(
                f'<div class="fix">Recommended repair: '
                f"{html.escape(cause['repair'])}</div>")
            parts.append("</div>")
    parts.append(f"<p>{html.escape(HARD_RULE)}</p>")
    parts.append("<h2>Coverage</h2><table>")
    for name in ("implementation", "verification", "test_linkage",
                 "pass_rate", "code_traceability"):
        n, total = report.metrics[name]
        pct = (100.0 * n / total) if total else 0.0
        parts.append(
            f"<tr><th>{name.replace('_', ' ')}</th>"
            f"<td>{fmt_metric((n, total))}</td>"
            f'<td><div class="bar"><i style="width:{pct:.1f}%"></i></div>'
            f"</td></tr>")
    parts.append("</table>")
    parts.append("<h2>Assurance coverage (section 9 split)</h2><table>")
    for name, label in (
            ("declared_traceability", "Declared traceability coverage"),
            ("test_result_coverage", "Test-result coverage"),
            ("eligible_witness_coverage", "Eligible witness coverage"),
            ("corroborated_coverage", "Corroborated requirement coverage"),
            ("target_verified_coverage", "Target-verified coverage"),
            ("unproven", "Unproven requirements")):
        n, total = report.metrics[name]
        pct = (100.0 * n / total) if total else 0.0
        parts.append(
            f"<tr><th>{label}</th>"
            f"<td>{fmt_metric((n, total))}</td>"
            f'<td><div class="bar"><i style="width:{pct:.1f}%\"></i></div>'
            f"</td></tr>")
    parts.append("</table>")
    parts.append(
        "<p>Eligible witness = a witness contract naming an Observed "
        "channel. Corroborated = that contract satisfied on record with "
        "the requirement VERIFIED. Target-verified counts requirements "
        "verified by evidence recorded with target origin at ingest; "
        "the origin label is claimant-supplied until the Gate 2 "
        "trusted collection channel exists, so a nonzero value on "
        "fixture data is not target validation.</p>")
    parts.append("<h2>Traceability matrix</h2><table>")
    parts.append(
        "<tr><th>Req</th><th>Level</th><th>ASIL</th><th>Title</th>"
        "<th>Parent</th><th>Code units</th><th>Tests</th><th>Verdicts</th>"
        "<th>State</th><th>Stale?</th></tr>")
    for row in report.rows:
        req = row.req
        verdicts = ", ".join(
            f"{t}={v or '—'}" for t, v in sorted(row.verdicts.items())) or "—"
        parts.append(
            "<tr>"
            f"<td>{html.escape(req.id)}</td>"
            f"<td>{html.escape(req.level)}</td>"
            f"<td>{html.escape(req.asil or '—')}</td>"
            f"<td>{html.escape(req.title)}</td>"
            f"<td>{html.escape(req.parent or '—')}</td>"
            f"<td>{html.escape(', '.join(row.code_units) or '—')}</td>"
            f"<td>{html.escape(', '.join(row.tests) or '—')}</td>"
            f"<td>{html.escape(verdicts)}</td>"
            f"<td>{_chip(row.state)}</td>"
            f"<td>{'yes' if row.stale_reasons else 'no'}</td>"
            "</tr>")
    parts.append("</table></body></html>")
    return "\n".join(parts)


def matrix_csv(report) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["req", "level", "asil", "title", "parent",
                     "code_units", "tests", "verdicts", "state", "stale",
                     "method", "finding_codes"])
    for row in report.rows:
        req = row.req
        writer.writerow([
            req.id, req.level, req.asil or "", req.title, req.parent or "",
            ";".join(row.code_units), ";".join(row.tests),
            ";".join(f"{t}={v or ''}" for t, v in sorted(row.verdicts.items())),
            row.state, "yes" if row.stale_reasons else "no",
            row.method, ";".join(row.finding_codes)])
    return buf.getvalue()


def gaps_json(report) -> dict:
    return {
        "complete": report.complete,
        "head_commit": report.head_commit,
        "states": report.states_count,
        "metrics": {k: {"n": n, "total": t}
                    for k, (n, t) in report.metrics.items()},
        "requirements": [{
            "id": row.req.id, "state": row.state,
            "method": row.method,
            "finding_codes": list(row.finding_codes),
        } for row in report.rows],
        "root_causes": root_causes(report),
        "findings": [f.to_dict() for f in report.findings],
    }


def write_outputs(report, out_dir: Path, project_name: str) -> list:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    (out_dir / "matrix.html").write_text(
        render_matrix_html(report, project_name), encoding="utf-8")
    written.append(out_dir / "matrix.html")
    (out_dir / "matrix.csv").write_text(matrix_csv(report), encoding="utf-8")
    written.append(out_dir / "matrix.csv")
    (out_dir / "gaps.json").write_text(
        json.dumps(gaps_json(report), indent=2) + "\n", encoding="utf-8")
    written.append(out_dir / "gaps.json")
    return written


def exit_code_for(report, allow_stale: bool = False) -> int:
    """v1 exit codes: 1 if any ERROR finding or any FAILING requirement.
    --allow-stale removes stale-related findings from the trigger only;
    it never changes the printed states."""
    if any(row.state == FAILING for row in report.rows):
        return 1
    for finding in report.findings:
        if finding.severity != SEVERITY_ERROR:
            continue
        if allow_stale and finding.code.startswith("STALE"):
            continue
        return 1
    return 0
