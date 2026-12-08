# qtc-log fixtures — QTC marker-line target logs

Synthetic stdout of the single SafeGate target test binary (`safegate_test`, one
binary with scenario subcommands, per v2 §G), captured over SSH from the QEMU target.
Grammar is frozen in the corpus README. Non-marker lines are realistic noise the
parser must skip. Exit codes are not in the logs; they are recorded in
`../ground-truth/ground-truth.json`.

| File | What it is | Expected finding |
|---|---|---|
| `clean-run.log` | Full suite run: 9 tests, 11 marker lines (TEST-06 and TEST-07 emit a second marker each for their merged v2 behaviours), all PASS with measured ≤ limit, closing SUMMARY line. Run exit code 0. | **NONE.** Every requirement VERIFIED from this run (with the trace + slog2 corroboration fixtures). Baseline for E02 (0 false positives). |
| `contradiction-run.log` | Same suite, but TEST-05 prints `RESULT=PASS` for SG-T-01 with `MEASURED_MS=63 LIMIT_MS=50`. | **SELF_REPORT_CONTRADICTION** on SG-T-01 (v1 §3/§4: verdict is recomputed from measured vs limit; the printed PASS must not be believed). SG-T-01 must not be VERIFIED from this run. All other requirements unaffected. |
| `crash-run.log` | Suite aborts mid-run: TEST-01…TEST-05 print PASS markers, then the binary faults during TEST-06 (`safegate_test terminated (SIGSEGV)`), no SUMMARY line. Run exit code non-zero. | **RUN_ABORTED** — the run as a whole is a FAIL (v1 §4a: a crashed test that printed PASS lines before dying is a FAIL). TEST-06…TEST-09 produced no results: SG-T-02, SG-X-01, SG-X-03, SG-S-02 are **NO_EVIDENCE** from this run. The five printed PASS lines must not promote the run to a pass. |
