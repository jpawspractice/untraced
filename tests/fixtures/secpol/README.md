# secpol fixture — policy.txt sample

Synthetic QNX security-policy source in the documented text grammar (v1 §4e):
`type <name>;` declarations, `allow <type> <type> : <class> <permission>;` rules,
`allow_attach <type> <path>;` rules. The tool parses this source; it never parses
`secpol.bin` (v1 §4e) — the binary's presence in the image is checked via the
image fixtures (`secpol.bin` is in both dumpifs listings, and the `[+script]`
block runs `secpolpush`).

**Presence is not enforcement** (v1 §4e): this fixture supports evidence levels
1–2 only (policy present + parses, and — on a real build — `secpolcompile` exit
status). No enforcement claim is made from it.

| File | What it is | Expected finding |
|---|---|---|
| `policy.txt` | Policy for the SafeGate service: types for server, client, watchdog and test processes; the client and test types may `connect` to the server's channel; the watchdog may signal the server (restart path); the server owns its attach path `/dev/safegate`. No wildcard or over-broad allow rule. The expected rule set is frozen in `../ground-truth/ground-truth.json` (`secpol_expected_rules`). | **NONE** at levels 1–2: every expected rule present, no extra permissive rule, server type declared. Linkage: this is the policy evidence for the v2 §G host-side secpol requirement that replaced SG-S-01 (see the numbering note in the ground-truth file). |
