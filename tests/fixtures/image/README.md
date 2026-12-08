# image fixtures — .build file + dumpifs listing

The image-binding slice (v1 §4d): **intent** (the mkifs/mkqnximage build file,
including its `[+script]` startup block — which binaries ship and which are
actually launched at boot) cross-checked against **actuality** (the `dumpifs`
listing of the built IFS). The manifest sidecar declares project binary → source
→ requirements; the frozen version of that manifest is in
`../ground-truth/ground-truth.json`.

**Scoping (binding, v1 §4d):** "untraced binary = gap" applies to **project
binaries only** (`safegate_server`, `safegate_client`, `safegate_watchdog`,
`safegate_test`). Stock SDP entries (procnto-smp-instr, libc, the loader, sshd,
…) are classified via an explicit allowlist generated from the unmodified base
image — they are listed in the ground-truth file under `stock_allowlist` and
must produce **no** findings. v1 covers the IFS only.

| File | What it is | Expected finding |
|---|---|---|
| `ifs-clean.build` | Build file for the clean image: the four project binaries with explicit host paths, `secpol.bin`, and a `[+script]` block that starts the watchdog, then the server. | (with `dumpifs-clean.txt`) **NONE.** Every project binary in the image is declared, traced, and started. |
| `dumpifs-clean.txt` | `dumpifs` Offset/Size/Name listing of the clean image, matching `ifs-clean.build`. | **NONE** (see above). |
| `ifs-gap2.build` | GAP-2 variant: one added line ships `legacy_diag` in the image. It is in **no** manifest, requirement or test, and has **no** `[+script]` startup line. | (with `dumpifs-gap2.txt`) **UNTRACED_ARTIFACT** — `legacy_diag`: present in boot image, no requirement, no owner, no test. Pack status RED (v1 §5, GAP-2). This is the headline demo finding. |
| `dumpifs-gap2.txt` | `dumpifs` listing of the GAP-2 image: identical to clean plus the `legacy_diag` entry. | **UNTRACED_ARTIFACT** for `legacy_diag` (see above); also a candidate for v2 §C.3 `SHIPPED_NOT_OBSERVED` (in the image, never started, never observed running). No other findings. |

The two variants are deliberately a one-line diff apart, mirroring the one-line
on-camera plant in the demo.

**v3 additions (2026-12-05):** `image-manifest.json` carries the manifest
sidecar in the engine's `image/image-manifest.json` layout (same content as
the ground-truth copy), and `extracted/` holds the member bytes the Release
DNA hashes as binary identity — synthetic placeholder bytes standing in for
`dumpifs`-extracted members (no real QNX binaries exist in this corpus).
Binary identity is always the hash of the extracted bytes, never of a
build-directory copy.
