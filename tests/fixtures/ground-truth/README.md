# ground-truth — hand-labelled expectations (frozen)

`ground-truth.json` is the frozen, hand-labelled truth for this corpus, written
**before** the engine exists (v2 §G) and before the execution-derived inference
code is run (v2 §C.4). The engine is scored against it; it is never tuned to
match engine output after the fact.

It contains:

- **The frozen SafeGate link ground truth** — the 10 requirements frozen
  2026-12-05 (the 9 enumerated in v2 §G plus SG-S-03, the host-side secpol
  requirement), each with its code units, its test (TEST-01…TEST-10) and
  case names, and its declared requirement→test links. Merges from v2 §G
  are recorded per requirement (SG-X-02 → SG-T-02; SG-T-03 → SG-X-01).
- **Observed triggers per test** — which requirement markers / slog codes /
  kernel events each test actually triggers in the clean run. This is the
  scoring basis for the execution-derived link-inference experiment: report
  exact counts of declared links recovered from execution alone, never decimal
  percentages at n=10 (v2 §C.4).
- **Per-fixture expected findings** — for every fixture in this corpus, the
  finding classes (and affected requirements) a correct engine must produce,
  including the fixtures whose expected finding is *none*.
- The slog2 event-code map, the JUnit test-ID map, the secpol expected rule
  set, and the image manifest (project binaries + stock allowlist).

**COUNT FREEZE (2026-12-05):** the SafeGate requirement set is frozen at
**10 requirements / 10 tests**. v2 §G replaced SG-S-01 (the v1 EPERM attach
test) with a host-side secpol requirement but enumerated only 9 — a count
defect. It is resolved in favour of the requirement's own ID: the secpol
requirement is **SG-S-03** (verifies_via TEST-10), a first-class entry in
`ground-truth.json`, and the retired SG-S-01 ID stays retired (the former
`secpol_requirement` block parked under that slot is removed). GAP-1 (the
planted orphan gap) deletes the verifies entry for SG-X-03 from **T-08** in
the merged registry — not T-09 (T-09 verifies SG-S-02).
