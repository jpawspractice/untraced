"""Evidence mutation testing (v2 section C.2, expanded by v3 section 5).

The suite builds a clean, fully traced corpus project, freezes the
expected finding class of every mutant BEFORE any run, applies each
mutant to an isolated copy, and reports detected/total per class.
A mutant is killed only when the CORRECT class is detected. Clean
controls (including a fresh re-ingested run -- a new run ID alone is
not staleness) and one equivalent mutant (a semantically null change)
must produce no blocking finding; a detection there is a false
positive and is reported as one. A mutant that is missed while its
pack still computes GREEN is an invalid-evidence false green -- the
worst outcome this tool can produce -- and is counted separately.

Every run produces a record; records are preserved, pass or fail.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .obligations import RULES_VERSION
from .release import build_release_dna, compare_dna

COMMIT = "c0ffee00" * 5

# Engine finding code -> frozen mutation class (v3 section 5).
CODE_TO_CLASS = {
    "ORPHAN_NO_TEST": "MISSING_TEST_LINK",
    "UNTRACED_ARTIFACT": "UNTRACED_BINARY",
    "STALE_ARTIFACT_HASH": "STALE_EVIDENCE",
    "STALE_COMMIT": "STALE_EVIDENCE",
    "SELF_REPORT_CONTRADICTION": "RESULT_CONTRADICTION",
    "WITNESS_MISMATCH": "WITNESS_MISMATCH",
    "EVIDENCE_UNRELIABLE": "EVIDENCE_UNRELIABLE",
    "MISSING_SCENARIO": "MISSING_SCENARIO",
    "RUN_ID_MISMATCH": "RUN_ID_MISMATCH",
}

FROZEN_CLASSES = [
    "MISSING_TEST_LINK", "UNTRACED_BINARY", "BINARY_HASH_MISMATCH",
    "STALE_EVIDENCE", "RESULT_CONTRADICTION", "WITNESS_MISMATCH",
    "EVIDENCE_UNRELIABLE", "MISSING_SCENARIO", "BASELINE_DRIFT",
    "RUN_ID_MISMATCH",
]

REQS = """## DEMO-F-01
```qtc-req
id: DEMO-F-01
level: software
title: Server accepts a reading and replies with an ack
status: approved
verifies_via: T-01
verification_method: target-functional
```
The server shall accept a reading and reply with an ack.

## DEMO-T-01
```qtc-req
id: DEMO-T-01
level: software
title: Round trip completes within the 50 ms deadline
status: approved
verifies_via: T-02
verification_method: target-timing
```
The client shall complete a request-reply round trip within 50 ms.

## DEMO-S-01
```qtc-req
id: DEMO-S-01
level: software
title: Evidence is bound to the build it was produced from
status: approved
verifies_via: T-03
verification_method: artifact
```
Every evidence file shall be bound to the exact commit and artifact
hashes it was produced from; a mismatch shall invalidate the pack.
"""

C_SRC = """/* @req DEMO-F-01 */
int accept_reading(void)
{
    return 1;
}

/* @req DEMO-T-01 */
int round_trip(void)
{
    return 42;
}

/* @req DEMO-S-01 */
int bind_evidence(void)
{
    return 1;
}
"""

TESTS_TOML = """[[test]]
id = "T-01"
title = "reading ack"
verifies = ["DEMO-F-01"]
kind = "target"
cases = ["ack"]

[[test]]
id = "T-02"
title = "round trip"
verifies = ["DEMO-T-01"]
kind = "target"
cases = ["roundtrip", "overshoot"]

[[test]]
id = "T-03"
title = "evidence binding"
verifies = ["DEMO-S-01"]
kind = "host"
cases = ["binding"]
"""

WITNESS_TOML = """[contract."DEMO-T-01"]
behaviour = "request-reply round trip against the demo server"
outcome = "measured round trip within the 50 ms limit"
evidence_quality = "kernel-trace BEGIN/END pair for the scenario window with the reply-blocked interval contained in it; the interval corroborates the window only and is never read as the end-to-end latency"
build_identity = "exact"
channels = ["reported", "observed:trace"]
"""

LOG = """demo_test: suite start (target qemu-x86_64-qnx800)
TRACE-REQ DEMO-F-01 TEST=T-01 CASE=ack RESULT=PASS MEASURED_MS=3 LIMIT_MS=50
TRACE-REQ DEMO-T-01 TEST=T-02 CASE=roundtrip RESULT=PASS MEASURED_MS=42 LIMIT_MS=50
TRACE-REQ DEMO-T-01 TEST=T-02 CASE=overshoot RESULT=PASS MEASURED_MS=48 LIMIT_MS=50
TRACE-REQ DEMO-S-01 TEST=T-03 CASE=binding RESULT=PASS MEASURED_MS=0 LIMIT_MS=0
SUMMARY tests=3 failures=0
"""

TRACE = """e:000101 t:00002000000000 c:0x00001a2b3c CPU:00 PROCESS         :CREATE             pid=5102 name=demo_server
e:000102 t:00002000001000 c:0x00001a2b40 CPU:00 PROCESS         :CREATE             pid=5104 name=demo_client
e:000103 t:00002000010000 c:0x00001a2c01 CPU:00 USREVENT        :USREVENT           code=0x0001 data="DEMO-T-01 BEGIN" pid=5104 tid=2
e:000104 t:00002000011000 c:0x00001a2b40 CPU:00 THREAD          :THREPLY            pid=5104 tid=2 rcvid=5102
e:000105 t:00002000050000 c:0x00001a31f0 CPU:00 THREAD          :THRUNNING          pid=5104 tid=2
e:000106 t:00002000052000 c:0x00001a3201 CPU:00 USREVENT        :USREVENT           code=0x0002 data="DEMO-T-01 END" pid=5104 tid=2
"""

BUILD = """[virtual=x86_64,bios] .bootstrap = {
    startup-x86_64
    procnto-smp-instr
}

[+script] .script = {
    demo_server &
}

[uid=0 gid=0 perms=0755] /proc/boot/demo_server = /host/build/demo/demo_server
[uid=0 gid=0 perms=0755] /proc/boot/demo_client = /host/build/demo/demo_client
[uid=0 gid=0 perms=0444] /proc/boot/secpol.bin = secpol.bin
"""

DUMPIFS = """   Offset     Size  Name
   ------     ----  ----
 0x000000  0x00800  startup-x86_64
 0x000800  0x3d400  procnto-smp-instr
 0x03dc00  0x5a200  libc.so.5
 0x0bf100  0x00210  secpol.bin
 0x0bf400  0x0a600  demo_server
 0x0c9a00  0x08e00  demo_client
"""

IMAGE_MANIFEST = {
    "project_binaries": [
        {"binary": "demo_server", "source": ["src/demo.c"],
         "requirements": ["DEMO-F-01", "DEMO-T-01"]},
        {"binary": "demo_client", "source": ["src/demo.c"],
         "requirements": ["DEMO-T-01"]},
    ],
    "stock_allowlist": ["startup-x86_64", "procnto-smp-instr",
                        "libc.so.5", "secpol.bin"],
    "started_in_script": ["demo_server"],
}


def build_corpus(root: Path) -> None:
    """Write the clean corpus project (unprepared: no evidence yet)."""
    (root / "requirements").mkdir(parents=True)
    (root / "requirements" / "demo.md").write_text(REQS, encoding="utf-8")
    (root / "src").mkdir()
    (root / "src" / "demo.c").write_text(C_SRC, encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "tests.toml").write_text(TESTS_TOML,
                                               encoding="utf-8")
    (root / "tests" / "witness.toml").write_text(WITNESS_TOML,
                                                 encoding="utf-8")
    (root / "evidence" / "traces").mkdir(parents=True)
    (root / "evidence" / "run.log").write_text(LOG, encoding="utf-8")
    (root / "evidence" / "traces" / "run-trace.txt").write_text(
        TRACE, encoding="utf-8")
    (root / "image" / "extracted").mkdir(parents=True)
    (root / "image" / "ifs.build").write_text(BUILD, encoding="utf-8")
    (root / "image" / "dumpifs.txt").write_text(DUMPIFS, encoding="utf-8")
    (root / "image" / "image-manifest.json").write_text(
        json.dumps(IMAGE_MANIFEST, indent=2) + "\n", encoding="utf-8")
    (root / "image" / "extracted" / "demo_server").write_bytes(
        b"DEMO-SERVER-BINARY-V1\n")
    (root / "image" / "extracted" / "demo_client").write_bytes(
        b"DEMO-CLIENT-BINARY-V1\n")


def _ingest(root: Path) -> None:
    from .__main__ import main
    rc = main(["--root", str(root), "ingest", "evidence/run.log",
               "--commit", COMMIT, "--target", "qemu-x86_64-qnx800",
               "--exit-code", "0"])
    if rc != 0:
        raise RuntimeError(f"corpus ingest failed with exit {rc}")


def _reset_evidence(root: Path) -> None:
    results = root / "evidence" / "results.jsonl"
    if results.exists():
        results.unlink()
    runs = root / "evidence" / "runs"
    if runs.is_dir():
        shutil.rmtree(runs)


def prepare_corpus(root: Path) -> dict:
    """Ingest the corpus evidence and freeze its baseline Release DNA."""
    from .__main__ import _pipeline
    from .config import load_config
    _ingest(root)
    graph, rep = _pipeline(root, load_config(root))
    dna = build_release_dna(root, graph, rep)
    (root / "baseline-release.json").write_text(
        json.dumps({"release_id": _release_id(dna), "dna": dna},
                   indent=2) + "\n", encoding="utf-8")
    return dna


def _release_id(dna: dict) -> str:
    from .release import release_id
    return release_id(dna)


def detect(root: Path, baseline_dna: dict):
    """Run every detector over one project copy.

    Returns (detected frozen classes, pack-is-green bool, report).
    """
    from .__main__ import _pipeline
    from .config import load_config
    from .model import SEVERITY_ERROR
    graph, rep = _pipeline(root, load_config(root))
    detected: set = set()
    for finding in rep.findings:
        cls = CODE_TO_CLASS.get(finding.code)
        if cls:
            detected.add(cls)
    dna = build_release_dna(root, graph, rep)
    for drift in compare_dna(baseline_dna, dna):
        detected.add(drift["class"])
    green = rep.complete and not any(
        f.severity == SEVERITY_ERROR for f in rep.findings)
    return detected, green, rep


# --- Mutant and control operations (each takes an isolated copy) ---

def _m_missing_test_link(root: Path) -> None:
    reqs = root / "requirements" / "demo.md"
    reqs.write_text(reqs.read_text(encoding="utf-8").replace(
        "verifies_via: T-01\n", ""), encoding="utf-8")
    reg = root / "tests" / "tests.toml"
    reg.write_text(reg.read_text(encoding="utf-8").replace(
        'verifies = ["DEMO-F-01"]', "verifies = []"), encoding="utf-8")


def _m_untraced_binary(root: Path) -> None:
    listing = root / "image" / "dumpifs.txt"
    with listing.open("a", encoding="utf-8") as fh:
        fh.write(" 0x0d2800  0x06400  rogue_tool\n")
    (root / "image" / "extracted" / "rogue_tool").write_bytes(
        b"ROGUE-TOOL-BINARY\n")


def _m_binary_hash_mismatch(root: Path) -> None:
    (root / "image" / "extracted" / "demo_server").write_bytes(
        b"DEMO-SERVER-BINARY-V2-SWAPPED\n")


def _m_stale_evidence(root: Path) -> None:
    with (root / "evidence" / "run.log").open("a", encoding="utf-8") as fh:
        fh.write("# edited after ingest\n")


def _m_result_contradiction(root: Path) -> None:
    _reset_evidence(root)
    log = root / "evidence" / "run.log"
    log.write_text(log.read_text(encoding="utf-8").replace(
        "CASE=roundtrip RESULT=PASS MEASURED_MS=42",
        "CASE=roundtrip RESULT=PASS MEASURED_MS=99"), encoding="utf-8")
    _ingest(root)


def _m_witness_mismatch(root: Path) -> None:
    (root / "evidence" / "traces" / "run-trace.txt").unlink()


def _m_evidence_unreliable(root: Path) -> None:
    trace = root / "evidence" / "traces" / "run-trace.txt"
    trace.write_text(trace.read_text(encoding="utf-8").replace(
        "e:000106", "e:000971"), encoding="utf-8")


def _m_missing_scenario(root: Path) -> None:
    _reset_evidence(root)
    log = root / "evidence" / "run.log"
    lines = [ln for ln in log.read_text(encoding="utf-8").splitlines()
             if "CASE=overshoot" not in ln]
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _ingest(root)


def _m_baseline_drift_real(root: Path) -> None:
    reqs = root / "requirements" / "demo.md"
    text = reqs.read_text(encoding="utf-8")
    text = text.replace(
        "The server shall accept a reading and reply with an ack.",
        "The server shall accept a reading and reply with an ack "
        "carrying the reading's sequence number.")
    reqs.write_text(text, encoding="utf-8")


def _m_run_id_mismatch(root: Path) -> None:
    results = root / "evidence" / "results.jsonl"
    lines = results.read_text(encoding="utf-8").splitlines()
    record = json.loads(lines[0])
    record["run_id"] = "run-19990101T000000Z-deadbee"
    lines[0] = json.dumps(record)
    results.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _c_fresh_run(root: Path) -> None:
    _ingest(root)


def _c_equivalent(root: Path) -> None:
    src = root / "src" / "demo.c"
    with src.open("a", encoding="utf-8") as fh:
        fh.write("\n/* Reviewed 2026-12-05; no semantic change. */\n")


MUTANTS = [
    ("mutant-missing-test-link", "MISSING_TEST_LINK", _m_missing_test_link),
    ("mutant-untraced-binary", "UNTRACED_BINARY", _m_untraced_binary),
    ("mutant-binary-hash-mismatch", "BINARY_HASH_MISMATCH",
     _m_binary_hash_mismatch),
    ("mutant-stale-evidence", "STALE_EVIDENCE", _m_stale_evidence),
    ("mutant-result-contradiction", "RESULT_CONTRADICTION",
     _m_result_contradiction),
    ("mutant-witness-mismatch", "WITNESS_MISMATCH", _m_witness_mismatch),
    ("mutant-evidence-unreliable", "EVIDENCE_UNRELIABLE",
     _m_evidence_unreliable),
    ("mutant-missing-scenario", "MISSING_SCENARIO", _m_missing_scenario),
    ("mutant-baseline-drift", "BASELINE_DRIFT", _m_baseline_drift_real),
    ("mutant-run-id-mismatch", "RUN_ID_MISMATCH", _m_run_id_mismatch),
]

CONTROLS = [
    ("control-pristine", "NONE", None),
    ("control-fresh-run", "NONE", _c_fresh_run),
    ("control-equivalent-comment", "NONE", _c_equivalent),
]


def run_mutation_suite() -> dict:
    """Build the corpus, freeze expectations, run every case on an
    isolated copy, and return the full record (preserved by callers,
    pass or fail)."""
    record = {
        "suite": "untraced-mutation/1",
        "tool_version": __version__,
        "rules_version": RULES_VERSION,
        "generated_at": datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "frozen_classes": FROZEN_CLASSES,
        "controls": [], "mutants": [],
    }
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "parent"
        build_corpus(base)
        baseline_dna = prepare_corpus(base)

        def run_case(name, expected, operation, kind):
            case_dir = Path(tmp) / name
            shutil.copytree(base, case_dir)
            if operation is not None:
                operation(case_dir)
            detected, green, _rep = detect(case_dir, baseline_dna)
            if kind == "mutant":
                killed = expected in detected
                outcome = "KILLED" if killed else "MISSED"
                false_green = (not killed) and green
            else:
                outcome = "CLEAN" if not detected and green \
                    else "FALSE_POSITIVE"
                false_green = False
            return {"name": name, "kind": kind, "expected": expected,
                    "detected": sorted(detected), "green": green,
                    "outcome": outcome, "false_green": false_green}

        for name, expected, operation in CONTROLS:
            record["controls"].append(
                run_case(name, expected, operation, "control"))
        for name, expected, operation in MUTANTS:
            record["mutants"].append(
                run_case(name, expected, operation, "mutant"))
    killed = sum(1 for m in record["mutants"] if m["outcome"] == "KILLED")
    clean = sum(1 for c in record["controls"]
                if c["outcome"] == "CLEAN")
    false_greens = sum(1 for m in record["mutants"] if m["false_green"])
    record["summary"] = {
        "mutants": len(record["mutants"]), "killed": killed,
        "controls": len(record["controls"]), "controls_clean": clean,
        "false_greens": false_greens,
    }
    record["passed"] = (killed == len(record["mutants"])
                        and clean == len(record["controls"])
                        and false_greens == 0)
    return record
