"""Untraced CLI: scan / ingest / check / report / pack / verify /
release-id / evidence / authorize / mutate.

Exit codes (v1 design): 0 clean · 1 ERROR findings or any FAILING
requirement · 2 tool/usage error (unparseable input, missing files).
--allow-stale (check/report) removes stale-related findings from the
exit-1 trigger only; it never changes the printed states.
verify: 0 = pack intact AND GREEN · 1 = verification failure or the
pack is RED · 2 = the pack cannot be processed.

Run as:  PYTHONPATH=src python3 -m untraced [--root DIR] <command>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import report as report_mod
from .analyse import analyse
from .channels import load_channel_data
from .codescan import scan_sources
from .config import load_config
from .graph import build_graph
from .imagecheck import check_image
from .ingest import IngestError, ingest_files, load_results
from .ingest_junit import ingest_junit_files
from .obligations import TRUST_BOUNDARY, load_witness_contracts
from .pack import PackError, build_pack, verify_pack
from .release import (
    OUTCOME_AUTHENTICITY, OUTCOME_EVIDENCE, OUTCOME_INTEGRITY,
    OUTCOME_RELEASE, build_release_dna, release_id, verify_outcomes)
from .reqparse import ReqParseError, parse_requirements
from .stale import git_head
from .testreg import load_test_registry


def _pipeline(root: Path, config: dict):
    reqs, parse_findings = parse_requirements(
        root / config["requirements_dir"], root)
    code_links = scan_sources(config["source_roots"], root)
    tests, reg_findings = load_test_registry(root / config["tests_dir"])
    contracts, contract_findings = load_witness_contracts(
        root / config["tests_dir"])
    results = load_results(root)
    graph, findings = build_graph(
        reqs, code_links, tests, results,
        parse_findings + reg_findings + contract_findings)
    findings = findings + check_image(root)
    trace, slog = load_channel_data(root)
    head = git_head(root)
    rep = analyse(graph, root, head, findings, contracts=contracts,
                  trace=trace, slog=slog)
    return graph, rep


def cmd_scan(args) -> int:
    root = Path(args.root).resolve()
    config = load_config(root)
    reqs, parse_findings = parse_requirements(
        root / config["requirements_dir"], root)
    code_links = scan_sources(config["source_roots"], root)
    tests, reg_findings = load_test_registry(root / config["tests_dir"])
    graph, findings = build_graph(reqs, code_links, tests, [], 
                                  parse_findings + reg_findings)
    units = {lnk.code_unit_id for lnk in code_links}
    print(f"Requirements: {len(reqs)}")
    print(f"Code links: {len(code_links)} across {len(units)} code units")
    print(f"Tests registered: {len(tests)}")
    for finding in findings:
        print(f"{finding.severity} {finding.code}: {finding.message}")
    out_dir = root / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "graph.json").write_text(
        json.dumps(graph.to_dict(), indent=2) + "\n", encoding="utf-8")
    print(f"Graph written to {out_dir / 'graph.json'}")
    return 0


def cmd_ingest(args) -> int:
    root = Path(args.root).resolve()
    files = []
    for arg in args.files:
        candidate = Path(arg)
        if not candidate.is_absolute():
            candidate = (root / arg) if (root / arg).exists() else Path(arg)
        files.append(candidate)
    if args.format == "junit":
        if args.exit_code is not None:
            print("error: --exit-code applies to qtclog runs only",
                  file=sys.stderr)
            return 2
        manifest, findings = ingest_junit_files(
            root, files, commit=args.commit, target=args.target)
    else:
        manifest, findings = ingest_files(
            root, files, commit=args.commit, target=args.target,
            exit_code=args.exit_code)
    print(f"Run {manifest['run_id']} ingested "
          f"({sum(s['records'] for s in manifest['source_files'])} results, "
          f"commit {manifest['commit'][:12]})")
    for finding in findings:
        print(f"{finding.severity} {finding.code}: {finding.message}")
    return 1 if any(f.severity == "ERROR" for f in findings) else 0


def cmd_check(args) -> int:
    root = Path(args.root).resolve()
    config = load_config(root)
    _, rep = _pipeline(root, config)
    print(report_mod.console_summary(rep))
    return report_mod.exit_code_for(rep, allow_stale=args.allow_stale)


def cmd_report(args) -> int:
    root = Path(args.root).resolve()
    config = load_config(root)
    _, rep = _pipeline(root, config)
    out_dir = Path(args.out) if args.out else root / "out"
    if not out_dir.is_absolute():
        out_dir = root / out_dir
    written = report_mod.write_outputs(rep, out_dir, config["project_name"])
    print(report_mod.console_summary(rep))
    for path in written:
        print(f"Wrote {path}")
    return report_mod.exit_code_for(rep, allow_stale=args.allow_stale)


def cmd_pack(args) -> int:
    root = Path(args.root).resolve()
    config = load_config(root)
    graph, rep = _pipeline(root, config)
    pack_dir = Path(args.out) if args.out else root / "pack"
    if not pack_dir.is_absolute():
        pack_dir = root / pack_dir
    manifest = build_pack(root, graph, rep, pack_dir,
                          config["project_name"])
    counts = manifest["counts"]
    print(f"Pack verdict: {manifest['verdict']} "
          f"({counts['verified_requirements']}/{counts['requirements']} "
          f"requirements verified, {counts['failing_requirements']} "
          f"failing, {counts['error_findings']} ERROR findings)")
    print(f"Pack written to {pack_dir}")
    return report_mod.exit_code_for(rep, allow_stale=args.allow_stale)


def cmd_verify(args) -> int:
    root = Path(args.root).resolve()
    config = load_config(root)
    pack_dir = Path(args.pack_dir) if args.pack_dir else root / "pack"
    if not pack_dir.is_absolute():
        pack_dir = root / pack_dir
    graph, rep = _pipeline(root, config)
    findings, green = verify_pack(root, pack_dir, graph, rep)
    for finding in findings:
        print(f"{finding.severity} {finding.code}: {finding.message}")
    # The four outcomes, reported separately and never collapsed into
    # the verdict (v3 section 4).
    outcomes = verify_outcomes(root, pack_dir, graph, rep,
                               trusted_release_id=args.release_id)
    print(f"{OUTCOME_INTEGRITY}: "
          f"{'yes' if outcomes[OUTCOME_INTEGRITY] else 'NO'}")
    print(f"{OUTCOME_EVIDENCE}: "
          f"{'yes' if outcomes[OUTCOME_EVIDENCE] else 'NO'}")
    matched = outcomes[OUTCOME_RELEASE]
    print(f"{OUTCOME_RELEASE}: " + (
        "not evaluated (no trusted Release ID supplied)"
        if matched is None else "yes" if matched else "NO"))
    print(f"{OUTCOME_AUTHENTICITY}: no independent authenticity "
          f"mechanism exists in this version")
    print(f"Release ID: {outcomes['release_id']}")
    print(f"Trust boundary: {TRUST_BOUNDARY}")
    print("Pack verdict: " + ("GREEN — pack intact and complete"
                               if green and not findings else
                               "RED — pack does not verify as complete"))
    return 0 if green and not findings else 1


def cmd_evidence(args) -> int:
    """v4: four-state evidence resolution + minimum-proof plan."""
    from .evstate import release_decision, resolve_evidence
    from .minproof import plan_minimum_proof

    root = Path(args.root).resolve()
    config = load_config(root)
    graph, rep = _pipeline(root, config)
    contracts, _cf = load_witness_contracts(root / config["tests_dir"])
    trace, slog = load_channel_data(root)
    evidences = resolve_evidence(rep, graph, contracts, trace, slog,
                                 root)
    decision = release_decision(rep, evidences)
    plan = plan_minimum_proof(evidences, graph)
    for ev in evidences:
        print(f"{ev.req_id}: champion={ev.champion_state} "
              f"evidence={ev.evidence_state} "
              f"gate={'PASS' if ev.gate_pass else 'BLOCK'}")
        for item in ev.items:
            print(f"  [{item.kind}] {item.state}: "
                  + "; ".join(item.reasons))
    print(f"Release decision: {decision['decision']}")
    for blocker in decision["blockers"]:
        print(f"  BLOCKER: {blocker}")
    if plan["ranked"] or plan["prerequisites"] or plan["unclosable"]:
        print("Minimum-proof plan:")
        for action in plan["prerequisites"]:
            print(f"  [{action['kind']}] {action['target']}: "
                  f"{action['reason']}")
        for rank, action in enumerate(plan["ranked"], start=1):
            print(f"  #{rank} [RUN_TEST] {action['target']} "
                  f"(cost {action['cost']}) closes: "
                  + ", ".join(action["closes"]))
        for action in plan["unclosable"]:
            print(f"  [NEW_TEST_REQUIRED] {action['target']}: "
                  f"{action['reason']}")
    out_dir = root / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "decision": decision,
        "requirements": [ev.to_dict() for ev in evidences],
        "minimum_proof_plan": plan,
    }
    (out_dir / "evidence-states.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_dir / 'evidence-states.json'}")
    return 0 if decision["decision"] == "PASS" else 1


def cmd_release_id(args) -> int:
    root = Path(args.root).resolve()
    config = load_config(root)
    graph, rep = _pipeline(root, config)
    dna = build_release_dna(root, graph, rep)
    if args.out:
        out_path = Path(args.out)
        if not out_path.is_absolute():
            out_path = Path.cwd() / out_path
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(dna, indent=2) + "\n",
                            encoding="utf-8")
        print(f"Release DNA written to {out_path}")
    print(json.dumps(dna, indent=2))
    print(f"Release ID: {release_id(dna)}")
    print(f"Trust boundary: {TRUST_BOUNDARY}")
    return 0


def cmd_authorize(args) -> int:
    """v5: claim authorization against a retained baseline release
    identity (Zero-Trust eligibility gate)."""
    from .authorize import authorize_project, load_baseline_dna
    from .evstate import resolve_evidence

    root = Path(args.root).resolve()
    config = load_config(root)
    graph, rep = _pipeline(root, config)
    contracts, _cf = load_witness_contracts(root / config["tests_dir"])
    trace, slog = load_channel_data(root)
    evidences = resolve_evidence(rep, graph, contracts, trace, slog,
                                 root)
    if args.baseline_root:
        broot = Path(args.baseline_root).resolve()
        bconfig = load_config(broot)
        bgraph, brep = _pipeline(broot, bconfig)
        baseline_dna = build_release_dna(broot, bgraph, brep)
    else:
        baseline_dna = load_baseline_dna(Path(args.baseline))
    payload = authorize_project(root, graph, rep, evidences,
                                baseline_dna)
    print(f"Baseline Release ID: {payload['baseline_release_id']}")
    print(f"Current Release ID:  {payload['current_release_id']}")
    for claim in payload["claims"]:
        print(f"{claim['id']}: "
              f"{'AUTHORIZED' if claim['authorized'] else 'REFUSED'}")
        for refusal in claim["refusals"]:
            print(f"  REFUSAL: {refusal}")
    for caveat in payload["caveats"]:
        print(f"Caveat: {caveat}")
    print(f"Authorization decision: {payload['decision']}")
    print(f"Trust boundary: {TRUST_BOUNDARY}")
    out_dir = root / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "authorization.json").write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_dir / 'authorization.json'}")
    return 0 if payload["decision"] == "AUTHORIZED" else 1


def cmd_mutate(args) -> int:
    from .mutate import run_mutation_suite
    record = run_mutation_suite()
    for entry in record["controls"] + record["mutants"]:
        print(f"{entry['name']}: expected {entry['expected']} -> "
              f"{entry['outcome']}"
              + (f" (detected: {', '.join(entry['detected'])})"
                 if entry["detected"] else ""))
    summary = record["summary"]
    print(f"Mutation score: {summary['killed']}/{summary['mutants']} "
          f"mutants killed; clean controls "
          f"{summary['controls_clean']}/{summary['controls']} clean; "
          f"false greens: {summary['false_greens']}")
    record_path = Path(args.record) if args.record else \
        Path(args.root) / "out" / "mutation-results.json"
    if not record_path.is_absolute():
        record_path = Path.cwd() / record_path
    record_path.parent.mkdir(parents=True, exist_ok=True)
    record_path.write_text(json.dumps(record, indent=2) + "\n",
                           encoding="utf-8")
    print(f"Record written to {record_path} (preserved, pass or fail)")
    return 0 if record["passed"] else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="untraced", description=__doc__)
    parser.add_argument("--root", default=".",
                        help="project root (default: current directory)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("scan", help="parse + scan; print counts; write out/graph.json")

    p_ingest = sub.add_parser(
        "ingest", help="ingest evidence files (QTC-log or JUnit XML)")
    p_ingest.add_argument("files", nargs="+")
    p_ingest.add_argument("--format", default="qtclog",
                          choices=["qtclog", "junit"],
                          help="evidence format (default: qtclog)")
    p_ingest.add_argument("--commit", default=None,
                          help="source commit the evidence was produced at")
    p_ingest.add_argument("--target", default=None,
                          help="target string, e.g. qemu-x86_64-qnx800")
    p_ingest.add_argument("--exit-code", type=int, default=None,
                          help="exit code of the producing test run")

    p_check = sub.add_parser("check", help="full analysis; console summary")
    p_check.add_argument("--allow-stale", action="store_true")

    p_report = sub.add_parser("report", help="check + write matrix/gaps outputs")
    p_report.add_argument("--out", default=None,
                          help="output directory (default: <root>/out)")
    p_report.add_argument("--allow-stale", action="store_true")

    p_pack = sub.add_parser(
        "pack", help="build the fail-closed evidence pack")
    p_pack.add_argument("--out", default=None,
                        help="pack directory (default: <root>/pack)")
    p_pack.add_argument("--allow-stale", action="store_true")

    p_verify = sub.add_parser(
        "verify", help="recompute a pack from source and compare")
    p_verify.add_argument("--pack-dir", default=None,
                          help="pack directory (default: <root>/pack)")
    p_verify.add_argument(
        "--release-id", default=None,
        help="trusted Release ID, independently retained, to check "
             "RELEASE_MATCHED against")

    p_release_id = sub.add_parser(
        "release-id", help="print the project's Release DNA and its "
                           "Release ID")
    p_release_id.add_argument(
        "--out", default=None,
        help="also write the bare Release DNA JSON to this file "
             "(a retained baseline for `authorize`)")

    p_authorize = sub.add_parser(
        "authorize", help="v5: authorize this project's claims "
                          "against a retained baseline Release DNA")
    group = p_authorize.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--baseline", default=None,
        help="baseline Release DNA JSON file (from release-id --out)")
    group.add_argument(
        "--baseline-root", default=None,
        help="baseline project root; its Release DNA is recomputed")

    sub.add_parser(
        "evidence", help="v4: four-state evidence resolution "
                         "(VERIFIED/GAP/UNKNOWN/INVALID) and the "
                         "minimum-proof plan for a blocked release")

    p_mutate = sub.add_parser(
        "mutate", help="run the evidence mutation suite against a "
                       "clean corpus project (v3 section 5)")
    p_mutate.add_argument("--record", default=None,
                          help="record file (default: "
                               "<root>/out/mutation-results.json)")

    args = parser.parse_args(argv)
    handler = {"scan": cmd_scan, "ingest": cmd_ingest,
               "check": cmd_check, "report": cmd_report,
               "pack": cmd_pack, "verify": cmd_verify,
               "release-id": cmd_release_id, "evidence": cmd_evidence,
               "authorize": cmd_authorize,
               "mutate": cmd_mutate}[args.command]
    try:
        return handler(args)
    except (ReqParseError, IngestError, PackError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
