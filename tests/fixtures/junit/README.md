# junit fixture — JUnit XML sample (host run)

| File | What it is | Expected finding |
|---|---|---|
| `safegate-junit.xml` | JUnit XML from a **host-side** run of the SafeGate suite subset (6 of 10 tests), in standard JUnit schema. Each `<testcase>` carries a `qtc:id` attribute with the canonical test ID (the v1 §3 adapter reads `qtc:id` first, else the test-ID map in `../ground-truth/ground-truth.json`). Contains 4 passes, 1 failure, 1 skip. | **FAILING** for SG-F-03 in this run (`test_stale_detection` fails: "STALE not raised within 2500 ms"). **NO_EVIDENCE-equivalent (SKIP)** for SG-S-02 in this run (`test_evidence_binding` skipped). The 4 passes are host evidence only — per v1 E05 they must be classified *unverified-for-target*, never VERIFIED. Tests absent from this file (TEST-04, TEST-07, TEST-08) have no result in this run. |

This fixture exercises the JUnit adapter only; it is not the target run and must
never be merged with the qtc-log target run's verdicts.
