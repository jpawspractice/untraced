# Untraced — synthetic fixture corpus

**What this is:** format-faithful synthetic fixtures fabricated from the documented
QNX formats in TraceCase Design v1 §3/§4, frozen per Untraced Design v2 §G. The host
engine is built and tested against this corpus *before* the QNX SDP exists. When QEMU
first produces real output, the work is a fixture diff (real vs synthetic), not new
development.

**Nothing in this corpus is a real QNX run.** Every value is invented but internally
consistent: the same run appears across the qtc-log, slog2 and traceprinter fixtures
with the same measurements (e.g. SG-T-01 is 42 ms in the QTC log and a 42,000 µs
BEGIN→END delta in the trace). The synthetic run is
`run-20261205T153000Z-a1b2c3d`, commit `a1b2c3d` (fictitious).

## Format freeze (this corpus is the freeze)

- **Marker grammar** (v1 §3, with one frozen extension — the `TEST=` token):
  `TRACE-REQ <REQ-ID> TEST=<TEST-ID> CASE=<case-name> RESULT=<PASS|FAIL> MEASURED_MS=<n> LIMIT_MS=<n>`
  `LIMIT_MS` is the case's assertion bound. A `RESULT=PASS` line with
  `MEASURED_MS > LIMIT_MS` is a self-report contradiction, never a pass.
  Non-marker lines in a log are noise and must be ignored by the parser.
- **SafeGate set:** 10 requirements / 10 tests, frozen 2026-12-05 — the 9
  enumerated in v2 §G (SG-F-01…F-04, SG-T-01, SG-T-02, SG-X-01, SG-X-03,
  SG-S-02) plus SG-S-03, the host-side secpol requirement (verifies_via
  T-10). Frozen links live in `ground-truth/ground-truth.json`.

## Layout

| Directory | Contents |
|---|---|
| `qtc-log/` | QTC marker-line target logs: clean run, contradiction run, crash run |
| `junit/` | JUnit XML sample (host run) with pass/fail/skip cases |
| `slog2/` | `slog2info -f -S -t -b` output: complete window + a window missing an expected event class |
| `traceprinter/` | traceprinter text in the v1 fixed `-p` format: clean corroboration + a dropped-buffer discontinuity |
| `image/` | mkifs-style `.build` file + `dumpifs` listing, clean and GAP-2 (untraced `legacy_diag`) variants |
| `secpol/` | `policy.txt` sample for the SafeGate service types |
| `ground-truth/` | Hand-labelled expected findings per fixture + the frozen SafeGate link ground truth |

Every subdirectory has its own README stating, per fixture, what it is and what
finding it must produce. `ground-truth/ground-truth.json` is the machine-readable
version of the same labels.
