# Untraced — Nothing Ships Untraced on QNX

Untraced finds the requirements your QNX project never tested and the binaries in your shipped image that nothing traces — and refuses to issue a clean safety-case evidence pack until both are zero.

Untraced is a host-side developer tool (Python 3 standard library only, no
dependencies) for QNX 8.0 projects. It assembles a bidirectional traceability
matrix — requirements → design → code → tests → recorded results on an
identified build → shipped QNX image — from a project's own artifacts, and
generates a fail-closed safety-case evidence pack whose primary output is the
gap register: orphan requirements, untested code, untraced binaries in the
image, and evidence that has gone stale since the code changed. A requirement
is shown as verified only from evidence captured from a real run; verdicts
are recomputed from measured values, never typed in.

**Status:** version 0.5.0 (v6, Dec 9, 2026) — assurance-coverage split
reporting added, and the report path's witness-independence rule aligned
with the evidence layer (see below). Test suite: 103 of 103 passing,
measured on the host side. The on-target QNX run is the pending validation
step; the demo is a host-side demonstration.

## Reproduce

From a clean clone, on a stock Python 3 (3.12 used for the figures below):

```
PYTHONPATH=src python3 -m unittest discover -s tests
#   -> Ran 103 tests ... OK
PYTHONPATH=src python3 -m untraced --root sample/safegate check
#   -> NO_EVIDENCE 10/10 by design (the sample ships no ingested evidence)
PYTHONPATH=src python3 -m untraced mutate
#   -> 10/10 mutants killed with the correct finding class,
#      3/3 clean controls clean, 0 false greens
```

Measured Dec 9, 2026: a clean `git clone` of this repository passes the
full suite in ~6 s; total machine time for clone + suite + sample check
was ~11 s.

## Evidence model (v5, carried forward)

Every piece of evidence is held in one of four states: **VERIFIED**,
**GAP**, **UNKNOWN**, or **INVALID**. Evidence is classified as **Declared**
(requirements, links, manifests), **Reported** (application claims and
markers — including kernel-recorded user events: the kernel witnesses that
an event was recorded, not that the claim was true), or **Observed**
(kernel behaviour and captured results the claiming application does not
author: thread-state transitions, process creates, a server's own slog2
records, recomputed verdicts, artifact hashes). Requirements declare a
verification method and may carry a witness contract naming the Observed
channels that must corroborate them; a thread's THREPLY→THRUNNING interval
is used only as a containment check on the reply-blocked portion of an
exchange, never as an end-to-end latency. Truncated or incomplete trace
evidence is reported as UNKNOWN, never as a clean gap.

**Witness independence, enforced on every path (v6).** A claimant-authored
BEGIN/END trace pair is not independent corroboration: an Observed-trace
witness contract is satisfied only when a kernel-authored reply-blocked
interval was captured inside the pair's window. An earlier version of the
report path accepted the bare pair while the evidence layer blocked it —
a separately generated blind corpus (below) caught the disagreement as a
false-green pack, and the report path now applies the same rule.

**Zero-trust authorization gate (`untraced authorize`).** Assembling
evidence is not the same as trusting it. Before a release's evidence pack
is accepted, the gate re-derives the release's Evidence DNA — binary
hashes, the witness policy, the image manifest, and the project
configuration — and compares it against the DNA the evidence was issued
under. A binary substituted under the same name, a witness policy weakened
after verification, results pooled across different builds, or a witness
supplied by the claimant itself each cause a REFUSAL that names the exact
mismatch. Only a release whose evidence still matches its DNA is
AUTHORIZED.

Every release is identified by a Release ID over its Release DNA; a hash
proves bytes unchanged relative to a trusted reference, **not**
authenticity — authenticity requires an independently retained Release ID,
and `verify` reports INTEGRITY_VALID, EVIDENCE_VALID, RELEASE_MATCHED and
AUTHENTICITY_UNESTABLISHED as separate outcomes.

## Assurance coverage — the six-line split

A single coverage percentage hides exactly the distinctions this tool
exists to make, so every report carries six lines, each with its
numerator and denominator over the approved requirements: declared
traceability coverage, test-result coverage, eligible-witness coverage
(a witness contract naming an Observed channel), corroborated requirement
coverage (that contract satisfied on record, requirement VERIFIED),
target-verified coverage, and the unproven-requirements count. Unproven
requirements are never removed from a denominator. Target-verified
counts requirements verified by evidence recorded with target origin at
ingest; the origin label is claimant-supplied until the Gate 2 trusted
collection channel exists, so a nonzero value on fixture data is not
target validation.

## Measured results (host-side, Dec 9, 2026)

- **Blind challenge corpus** (separately implemented generator +
  independent oracle, fixed seeds, ground truth frozen and hashed
  before the detector ran; a synthetic fallback — not human-independent
  validation): 30 cases. v6: 17/17 defective cases killed with the
  expected finding class, 11/11 clean cases clean, 2/2 malformed
  inputs correctly rejected, 0 false gaps, 0 false greens. The
  previous version missed one case — the claimant-only witness pair
  above — and issued a GREEN pack for it; v6 blocks it
  (WITNESS_MISMATCH, pack RED).
- **Synthetic scale harness** (deterministic, many-to-many structure,
  5% planted gaps): at 10 / 100 / 1,000 / 10,000 requirements, every
  planted gap was detected (1/1, 5/5, 50/50, 500/500), with 0 missed
  and 0 false gaps at every size, and byte-identical gap output
  across repeated runs. Check runtime: 0.19 s / 0.18 s / 0.65 s /
  53.1 s; peak memory at 10,000 requirements 63 MB; evidence pack at
  that size 22.7 MB. The 1,000 → 10,000 step is superlinear; no
  complexity claim is made beyond these four measured points.
  Synthetic scale testing establishes computational behaviour under
  larger controlled workloads, not enterprise deployment readiness.
- The existing results demonstrate correctness against a frozen,
  internally constructed test corpus. External generalization remains
  unestablished. Corroborated coverage currently reflects the
  controlled host fixture corpus; target-runtime corroboration is
  separately reported and is not yet established.

## The demo subject

`sample/safegate/` is SafeGate, a small watchdog-supervised sensor gateway in
native QNX C (server / client / watchdog, native IPC only) that exists to be
traced: 10 requirements, each traced to code and a real test, with two
deliberately planted gaps (an orphan requirement and an untraced binary in
the image) that the tool must catch.

## Wording limits (binding on everything in this repository)

Untraced assembles traceability evidence of the structure described in
published summaries of ISO 26262-8 Clause 6 and IEC 62304 Clauses 5.1.1 /
5.7.4 / 7.3.3, and helps a team prepare traceability evidence for review by
their own assessor. It is a prototype built on QNX SDP 8.0 (QNX Everywhere
non-commercial licence) running under QEMU x86_64; QNX SDP 8.0 is not the
certified QNX OS for Safety product, and this tool inherits no certification
from it. Timing figures are measured on QNX 8.0 under QEMU and are not
hardware real-time proof. Untraced checks traceability completeness and
the integrity and eligibility of verification evidence. It supports
assurance review; it does not establish system safety or replace hazard
analysis, engineering judgment or certification. Untraced currently
verifies security-policy artifacts; runtime enforcement has not yet been
demonstrated. Untraced verifies the specified trace-interval predicate;
it does not currently establish end-to-end latency or deterministic
real-time guarantees.

The words "compliant", "certified", "certification-ready", "audit-proof",
"submission-ready evidence", "qualified tool", and "runs on certified QNX"
must never be used for this tool, its output, or any project it is run on.

> **Untraced assembles traceability evidence; it does not certify compliance with any standard.**

## Licence

Apache-2.0 — see `LICENSE`. No proprietary QNX SDP binaries, headers, SDK
files or QNX system images are distributed with this repository.
