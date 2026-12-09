# traceprinter fixtures — kernel-trace text

Synthetic **traceprinter text output only** (binary `.kev` parsing is cut — v1 §4).
Format is the v1 §4c fixed `-p` string:
`e:%06e t:%014t c:0x%010c CPU:%02C %-16Z:%-18z` followed by event parameters.
So each line is: event number, microsecond timestamp, cycle count, CPU, class
(THREAD / PROCESS / USREVENT), event name, then parameters. Timestamps are
boot-relative microseconds; only within-trace deltas are meaningful (v1 §4c).

The program under test inserts USREVENT markers carrying the requirement ID
(`SG-T-01 BEGIN` / `SG-T-01 END`) via `TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, …)`
at the start and end of the measured operation — the kernel timestamps them, so a
test cannot fabricate its own measured interval (v2 §C.1: the kernel is the
second witness). Both files are from the instrumented kernel
(`procnto-smp-instr`) on the QEMU quickstart image, same synthetic run as the
qtc-log clean run.

| File | What it is | Expected finding |
|---|---|---|
| `trace-sg-t01-clean.txt` | Clean capture. SG-T-01: BEGIN at t=…34560000, client thread THREPLY inside the window, END at t=…34602000 → **Δ = 42,000 µs = 42 ms ≤ 50 ms budget**, agreeing with TEST-05's self-reported `MEASURED_MS=42`. SG-T-02: BEGIN/END pair with a 52,000 µs REPLY-blocked interval, agreeing with TEST-06. | **NONE.** SG-T-01 and SG-T-02 are corroborated by a second, independent channel (kernel trace vs self-report, v2 §D.4 two-channel rule). |
| `trace-discontinuity.txt` | SG-T-02's window is broken by a dropped tracelogger buffer: event numbers jump 000208 → 000971 and the timestamp leaps ~4.5 s with a discontinuous cycle count between the BEGIN marker and the END marker. | **TRACE_DISCONTINUITY** — the SG-T-02 interval in this capture is **UNRELIABLE** and must not be used as timing evidence (v1 §4c / v2 §D.4: gappy traces are marked unreliable, never silently measured). The marker-line evidence for SG-T-02 still stands; only the trace channel is invalidated. |
