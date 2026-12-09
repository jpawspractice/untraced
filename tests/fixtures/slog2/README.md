# slog2 fixtures — slog2info output

Synthetic output in the documented `slog2info -f -S -t -b safegate` form (v1 §4b):
epoch timestamps (`-f`), severity names (`-S`), thread IDs (`-t`), restricted to the
project's own buffer set (`-b`). Column order per the QNX documentation as recorded
in v1 §4b: `[timestamp] [buffer-set name = process name.PID] [buffer name]
[user-defined code] [severity] [tid] message`.

**Event-code map** (frozen; also in `../ground-truth/ground-truth.json`):
`100` = reading accepted (info) · `101` = malformed message rejected ·
`102` = reply timeout (ETIMEDOUT) · `103` = watchdog restart.
SG-F-04 requires every rejection, timeout and restart to be logged with its
requirement ID in the message (`req=SG-…`). Both files cover the same synthetic
run window as `../qtc-log/clean-run.log`. Buffers are circular: these files model
the dump taken immediately after the run, before wrap.

| File | What it is | Expected finding |
|---|---|---|
| `safegate-slog2-complete.txt` | Complete window: all three SG-F-04 event classes present (101 rejection, 102 timeout, 103 restart), each with its `req=` tag, from the expected processes. | **NONE.** SG-F-04 corroborated; the 102 line also corroborates TEST-06's timeout claim from the server side (v2 §C.1 second channel). |
| `safegate-slog2-missing-rejection.txt` | Same window, but the code-101 rejection line is **absent** — while the QTC clean run shows TEST-02 (malformed-reject) ran and passed in this window. The 102 and 103 lines are present. | **MISSING_RUNTIME_EVIDENCE** for SG-F-04's rejection event class (negative evidence: absence of the expected line in the window is itself a finding, v1 §4b). SG-F-02 loses its slog2 corroboration in this window. No finding for the timeout or restart classes. |
