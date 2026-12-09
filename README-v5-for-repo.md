# Untraced — Nothing Ships Untraced on QNX

Untraced finds the requirements your QNX project never tested and the binaries in your shipped image that nothing traces — and refuses to issue a clean safety-case evidence pack until both are zero.

Untraced is a host-side developer tool (Python 3 standard library only, no
dependencies) for QNX 8.0 projects. It assembles a bidirectional traceability
matrix — requirements → design → code → tests → recorded results on an
identified build → shipped QNX image — from a project's own artifacts, and
generates a fail-closed safety-case evidence pack whose primary output is the
gap register: orphan requirements, untested code, untraced binaries in the
image, and evidence that has gone stale since the code changed. A requirement
is shown as verified only from a real QNX target run captured by the tool;
verdicts are recomputed from measured values, never typed in.

**Status:** version 0.4.0 (v5, Dec 8, 2026) — zero-trust evidence
authorization added. Test suite: 99 of 99 passing, measured on the host
side. The on-target QNX run is the pending validation step; the demo is a
host-side demonstration.

## Evidence model (v5)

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
hardware real-time proof.

The words "compliant", "certified", "certification-ready", "audit-proof",
"submission-ready evidence", "qualified tool", and "runs on certified QNX"
must never be used for this tool, its output, or any project it is run on.

> **Untraced assembles traceability evidence; it does not certify compliance with any standard.**

## Licence

Apache-2.0 — see `LICENSE`. No proprietary QNX SDP binaries, headers, SDK
files or QNX system images are distributed with this repository.
