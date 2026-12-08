Untraced finds the requirements your QNX project never tested and the binaries in your image that nothing traces — and refuses to issue a clean safety-case pack until both are zero.

# Untraced — Nothing Ships Untraced on QNX

**Category:** Developer Tooling & Host Tools · **Competition:** QNX Global Hackathon
**Deadline:** December 15, 2026, 1:00 PM CT · **Operational filing date:** December 14, 2026
**Platform:** QNX SDP 8.0 (QNX Everywhere non-commercial licence), QEMU x86_64 · Host tool: Python 3 standard library only, zero dependencies · Licence: Apache-2.0

[MEASURED NUMBERS — fill after experiments]
> Proof sentence goes here, built only from measured experiment results: gaps planted vs gaps found (E01), false positives on the clean project (E02), staleness exactness (E03), byte-identical reproducibility (E04), target-vs-host evidence classification (E05), baseline-diff exactness (E06), the mutation score (kill rate and clean-run false-flag rate, reported together), execution-derived link recovery counts (exact counts, not percentages — a feasibility pilot at n=10, not a general accuracy claim), and the manual-matrix build time vs tool regeneration time. No number appears anywhere in this submission that was not produced by a recorded run.

**Try it:** two commands from a clean clone reproduce the demo pack. [NOT YET EARNED — exact commands and clone URL are filled in once the repository is public and the clean-checkout reproducibility run (Dec 12) has passed.]

> **Standing disclaimer:** Untraced assembles traceability evidence. It does not certify compliance with any standard.

## It cannot print a clean pack over a broken trace

Untraced builds a bidirectional traceability matrix — requirements → code → tests → recorded results on an identified build → the shipped QNX image — and generates a safety-case evidence pack from it. The pack is **fail-closed**: while any requirement is orphaned, failing, or backed by stale evidence, the pack renders as INCOMPLETE, with the gaps printed first, on page one. There is no manual status field anywhere in the tool. A requirement is VERIFIED only from evidence captured from a real run, and every verdict is recomputed from the parsed measured values — a test that prints PASS while its measured value exceeds its limit is reported as a contradiction finding, not a pass.

The pack opens with a verdict page, not a spreadsheet: one state line (`PACK: INCOMPLETE — 2 GAPS`), the headline counts, and the image hash and source commit the pack describes. Findings render as gap cards — a plain-English sentence, why an assessor cares, the evidence (file, line, artifact, hash), and the fix. The matrix itself is included as an appendix, in HTML and CSV, for the engineers who want it.

*[Screenshot: the RED verdict page with the untraced-binary gap card visible — the hero image.]*

## It finds the binary that nothing traces

Untraced cross-checks what you *intended* to ship against what you *actually* shipped: the mkqnximage `.build` files (including the `[+script]` startup lines) against the `dumpifs` listing of the built IFS image, joined through a manifest that declares binary → source → requirements. A project binary present in the image with no requirement, no owner, and no test is a headline gap finding. (The check is scoped to project binaries; stock SDP files are classified through an explicit allowlist generated from the unmodified base image, and the report states that scoping openly. Version 1 covers the IFS image only, and says so.)

In the demo, one line added to a `.build` file puts an extra binary into the image — and every test in the project still passes. Untraced turns the pack RED and names the binary.

*[Screenshot: the untraced-artifact gap card, next to the `.build` diff that planted it.]*

## Three kinds of evidence — and only one the test cannot author

Declared traceability can lie by accident: a test can claim to verify a requirement and pass without ever exercising it. So Untraced classifies every piece of evidence it handles into three categories. **Declared**: requirements, links, manifests — what the project says should be true. **Reported**: application claims and markers — test self-reports, and kernel-recorded `TraceEvent` user events. User events are inserted by the application itself; a kernel timestamp witnesses that the event was recorded, at that time, in that stream — it does **not** witness that the application's claim was true, and Untraced never treats it as doing so. **Observed**: what the claiming application does not author — kernel thread-state transitions (THREPLY, THRUNNING, THREADY), process-create events, a server process's own slog2 records of its own actions, recomputed verdicts, and artifact hashes.

Each requirement carries a **witness contract**: the behaviour its test must actually produce, the expected outcome, and the Observed channels that must corroborate the claim. Where the categories disagree, Untraced reports it: `WITNESS_MISMATCH` (a passing test whose required corroboration never appears in the run's capture), `EVIDENCE_UNRELIABLE` (the corroborating window falls inside a dropped-buffer discontinuity — missing observations are never silently treated as observed execution), and self-report contradictions. The headline metric is therefore **corroborated verification coverage** — requirements whose verification an independent channel backed, not merely asserted. One interval discipline is stated wherever it is used: a thread's THREPLY→THRUNNING interval is the reply-blocked portion of an exchange, used only as a containment check against the Reported marker window — it is never read as the end-to-end latency. All timing figures are measured on QNX 8.0 under QEMU and are labelled that way; they are not hardware real-time proof.

[PLANNED — target side: the engine enforces witness contracts today against channel-labelled evidence and the host fixture captures. Target-side channel production (a real tracelogger/slog2 capture from the QEMU target) is Gate 2 work and no target capture exists yet.]

*[Screenshot: a requirement ID inside a kernel-trace excerpt, with the measured interval beside its budget.]*

## Shipped is not the same as started

For every project binary, Untraced joins three views: **declared** (the manifest), **shipped** (the dumpifs inventory and startup script of the built image), and **observed** (process-create events — kernel-authored, not application claims — in a traceprinter capture of a scripted boot-and-exercise run). A binary that is in the image but was not observed running during the exercise window is reported as `SHIPPED_NOT_OBSERVED` — an unintended-function *candidate* and a prompt for justification, never a verdict. A project process observed running that the manifest does not account for is `STARTED_NOT_DECLARED`.

*[Screenshot: one binary's three-state provenance line — declared / shipped / started.]*

## It ships its own measured detector accuracy

A traceability checker that can silently miss a gap is itself a safety problem — the tool-confidence question described in published summaries of ISO 26262-8 Clause 11. Untraced answers it with data instead of a prose self-assessment (a draft TCL self-classification is included in the repository, and classification remains the user's responsibility in their own safety lifecycle).

`untraced mutate` generates systematic mutants of a clean, fully traced project copy — a deleted `verifies:` link, an untraced binary added to the image, a swapped shipped binary, evidence edited after recording, a self-contradicting result, a passing marker with its required kernel corroboration removed, a corrupted trace window, a missing test scenario, a drifted requirement baseline, results citing an unknown run — and runs the checker against each one. A mutant counts as killed only when it is flagged with the *correct finding class*, and every mutant is paired with clean controls (a pristine copy, a pristine copy with a fresh re-ingested run, and an equivalent semantically-null change), so the reported score is a kill rate **and** a clean-run false-flag rate, together. The mutation score is printed inside the evidence pack itself.

[MEASURED — host fixture corpus, recorded 2026-12-05 in the repository's mutation-suite record: **10 of 10** predefined mutants killed with the correct finding class, **3 of 3** clean controls clean, **0** invalid-evidence false greens. This is a host-corpus result; the same suite against target-produced evidence is PLANNED with the Gate 2 target run.]

The same discipline is applied to the tool's own logic: the requirement-state function is verified exhaustively over its entire input space (any staleness signal ⇒ never VERIFIED; flipping any input worse never improves a state; exactly one state for every input), its parsers are fuzzed against the invariant that a parser returns a typed record or a named error — never a silent accept — and its coverage results are recomputed by an independent SQL oracle that must agree with the graph engine or the run fails.

[NOT YET EARNED — case counts for the state-machine verification and the fuzz corpus are filled in from the recorded runs.]

## It recovers trace links from what the tests actually triggered

Untraced proposes `verifies:` links from execution, not from document wording: run the suite with markers on, record which requirement markers each test emitted (Reported) and which server-side and kernel events it actually triggered (Observed), and rank proposed links by how exclusively a test triggered them. A human accepts or rejects each proposal. Text similarity survives only as a labelled secondary hint for pairs with no execution data.

[NOT YET EARNED — recovery is reported as exact counts against the ground truth frozen in the repository before the inference code was run, and is described as a feasibility pilot on the demo project. If recovery lands below the design threshold, this section ships labelled as an experimental feature and makes no accuracy claim.]

## No green pack, no release

Untraced is a release gate for any QNX team, not only safety-regulated ones. Its `check` command exits 0 only when there are no error findings and no failing requirement; the repository ships a copy-paste GitHub Actions workflow that fails a release on any other result. The same pack serves as a **supplier deliverable**: it is self-contained (claims, evidence copies, and a manifest of SHA-256 hashes), and the `verify` command lets the *recipient* — a customer's auditor, an incident reviewer asking "show me the test evidence for the exact image you shipped" — re-hash every artifact and re-check every cited commit independently. `explain <ID>` prints any single requirement's full chain — code, tests, latest results, artifact hashes — on demand.

*[Screenshot: the GREEN verdict page, and the before/after pack diff across a fix.]*

## It was also run against code it does not own

[NOT YET EARNED — this section is written only if experiment E07 lands: Untraced scan + ingest over an unmodified real codebase from qnx-ports (jansson; cJSON fallback), with requirements derived from its documented API and links supplied through a sidecar map, its own suite run on the host and ingested. Under Untraced's own rules, host evidence is not target evidence, so that matrix is expected to report mostly NO_EVIDENCE / PARTIAL with zero VERIFIED — published as-is. If E07 is cut under its time-box, this section is deleted, not softened.]

## The demo project: SafeGate

SafeGate is a small watchdog-supervised sensor gateway in native QNX C — three processes, native IPC only — built to be traced. It carries **10 requirements** spanning functional, timing, fault, and security classes, each traced to code and a real test, executed by a single target test binary with scenario subcommands (the two security checks, SG-S-02 and SG-S-03, run host-side):

- **SG-F-01** — The server accepts a sensor reading and replies with an acknowledgement carrying its sequence number.
- **SG-F-02** — The server rejects a malformed message with `MsgError(EINVAL)` and remains responsive.
- **SG-F-03** — The client detects a stale sensor (>2 s) and raises STALE instead of forwarding the last value as fresh.
- **SG-F-04** — The gateway logs every rejection, timeout, and restart to slog2 with its requirement ID in the tag.
- **SG-T-01** — A normal request–reply round trip completes within a 50 ms deadline (CLOCK_MONOTONIC; measured in QEMU).
- **SG-T-02** — Every `MsgSend()` is bounded by `TimerTimeout()` armed with both SEND and REPLY flags as the immediately preceding kernel call, returns ETIMEDOUT rather than blocking indefinitely, and the server treats a late `MsgReply()` failing with ESRCH as the expected signature of a timed-out client, not a server fault. SG-T-02's witness contract requires both sides of the scenario — the client's ETIMEDOUT behaviour and the server's own slog2 timeout record, with a kernel-trace pair for the window; inside that controlled scenario the ESRCH line is corroboration, and since ESRCH has other causes it is never treated as proof of a timeout on its own.
- **SG-X-01** — On server termination, in-flight clients receive an error (never hang); the watchdog detects the missed heartbeat within 500 ms and restarts the server so new requests succeed.
- **SG-X-03** — A delayed or unavailable service never causes the client to report a fabricated successful reading.
- **SG-S-02** — Every evidence file is bound to the exact source commit and binary hashes it was produced from; a mismatch invalidates the pack.
- **SG-S-03** — The project's secpol policy is present, compiles with `secpolcompile`, and its compiled form `secpol.bin` is present in the shipped image.

SafeGate's security-policy requirement (SG-S-03) is checked host-side: the secpol policy is present, parses, compiles, and its compiled form is present in the shipped image. That is evidence at the presence/parse/compile level only — **policy enforcement is not claimed**.

Two gaps are planted in the demo by one-line changes, and both are invisible to the test suite — every test still passes. Deleting the `verifies: [SG-X-03]` tag from its test's manifest entry orphans a requirement. Adding one binary to the `.build` file ships an untraced artifact. Untraced catches both, by name, and the pack returns to GREEN only when both are reverted.

## Best Use of QNX-Specific Technologies

The bonus criterion names "the unique capabilities of the QNX platform, including but not limited to native message passing, resource managers, microkernel architecture, startup and boot customization, real-time services, and security policies." Untraced's position on each, item by item:

| Criterion item | Untraced / SafeGate feature | Status |
|---|---|---|
| Native message passing | SafeGate is built entirely on native QNX message passing — `ChannelCreate()` / `ConnectAttach()` / `MsgSend()` / `MsgReceive()` / `MsgReply()` across its server, client, and watchdog processes — and Untraced's evidence model is built around the semantics of that IPC (send-blocked and reply-blocked states, timeout outcomes, late-reply ESRCH). The demo server is created with `ChannelCreate(0)`: against a channel created with `_NTO_CHF_UNBLOCK`, a kernel timeout does not unblock a reply-blocked client — the server is asked to reply or error instead — and Untraced documents that behaviour rather than claiming a timeout guarantee it cannot make. | Demonstrated |
| Resource managers | SafeGate communicates over native channels directly and does not present a resource-manager interface, and Untraced does not build or analyse one. | **Not claimed** |
| Microkernel architecture | The corroboration model is built on the instrumented microkernel's own event stream: tracelogger captures read back as traceprinter text (the binary trace format is never parsed). Two kinds of lines are kept strictly separate: `TraceEvent` user events are application-inserted claims (Reported — the kernel witnesses that they were recorded, not that they are true), while the kernel's own thread state transitions (THREPLY→THRUNNING, the reply-blocked interval only — never read as end-to-end latency) and process-create events are Observed and corroborate or contradict the claims. Dropped-buffer discontinuities mark an interval UNRELIABLE instead of silently measuring it. | Engine built and enforced against host fixture captures; target capture PLANNED (Gate 2) |
| Startup and boot customization | Untraced parses the mkqnximage build files — including the `[+script]` startup blocks that decide which binaries launch at boot, with what arguments — and reconciles them against the `dumpifs` inventory of the built image and the processes observed in a boot capture. Untraced binaries, traced-but-absent binaries, and built-but-never-started binaries are three distinct findings. | Demonstrated |
| Real-time services | `TimerTimeout()` used with its documented discipline (both `_NTO_TIMEOUT_SEND \| _NTO_TIMEOUT_REPLY`, armed as the immediately preceding kernel call before `MsgSend()`, re-armed per request), `CLOCK_MONOTONIC` deadline measurement, and a watchdog heartbeat with a measured detection budget. All timing values are measured on QNX 8.0 under QEMU and are reported as such — never as hardware real-time proof. | Demonstrated, QEMU-measured |
| Security policies | The secpol policy source is parsed into its declared types and allow rules and diffed against the rule set each security requirement expects (missing rules and extra permissive rules are distinct findings); `secpolcompile`'s exit status is recorded as machine-checked evidence; the compiled policy's presence in the shipped image is verified through the image inventory. This is presence, parse, and compile evidence. A negative enforcement test (a process actually being denied) is **not claimed**. | Demonstrated at presence/parse/compile level; enforcement **not claimed** |

## Why this problem, in a market QNX serves

Automotive, medical, and industrial teams shipping on QNX are routinely asked to show evidence — to their own assessor, to a customer's auditor, to a release board, to an incident review. The traceability structure that evidence takes is described in published summaries of ISO 26262-8 Clause 6 and IEC 62304 Clauses 5.1.1, 5.7.4, and 7.3.3: unique requirement IDs, bidirectional links to design, code, tests, and recorded results on an identified build. Assembling and re-assembling that structure by hand, after every change, is slow and error-prone — and a hand-built matrix cannot tell you that the binary in your image has no requirement behind it, or that the test you are citing never exercised the requirement it claims.

[MEASURED NUMBERS — fill after experiments: the honest before/after belongs here — the time taken to build the demo project's trace matrix by hand vs the time Untraced takes to regenerate it after a change, both measured and labelled as demo-fixture figures.]

Untraced implements that traceability structure as a tool. Its safety-case output is a **draft safety-case argument — for human review** — generated in GSN style (following the GSN Community Standard v3 element set), in which every gap automatically renders as an undeveloped goal: the argument visibly cannot look complete when it isn't. It helps a team *prepare* traceability evidence for review by their own assessor. No comparable standalone tool was found in this hackathon's field; that is a search result, not a claim of being first.

## How it is built

- **Host tool:** Python 3, standard library only — no installs, runs on a stock Python on Ubuntu 22.04/24.04. Requirements are authored in Markdown with a constrained header block (anything outside the supported subset is a hard parse error naming file and line, never a silent mis-parse); machine-generated formats are JSON only.
- **Target side:** SafeGate in C, cross-compiled with `qcc` for x86_64, run on QNX SDP 8.0 in the QEMU Quick Start image on the instrumented kernel (`procnto-smp-instr`). Evidence reaches the host as strict marker lines in test output captured over SSH, slog2 dumps taken immediately after each run, traceprinter text, build files, and image listings — every artifact SHA-256-hashed into a run manifest that records the source commit, the target, and the tool version.
- **Honesty rules built into the engine:** age alone is never staleness (an old PASS at the same commit with matching hashes is valid evidence); evidence ingested without a known commit caps its requirements at STALE, never silently VERIFIED; every requirement declares a verification method, and only method-acceptable evidence can verify it — a target requirement cannot be verified by a host run, and a host/artifact/policy requirement is verified by exactly the host evidence its method names (never by relabelling host evidence as target evidence). A requirement carries a *set* of finding codes, never one collapsed reason. `verify` reports four outcomes separately — INTEGRITY_VALID, EVIDENCE_VALID, RELEASE_MATCHED, and AUTHENTICITY_UNESTABLISHED — because a matching hash proves bytes unchanged relative to a trusted reference, not authenticity; authenticity requires an independently retained Release ID, and the tool prints that boundary wherever a Release ID appears.
- **Development:** solo developer with AI assistance, $0 additional spend. [AI-assistance and ownership disclosures to be completed exactly as the final submission requires.]

## Limitations, stated plainly

- Untraced verifies *traceability and evidence integrity*. It cannot show that a requirement is correct or complete, and it does not prove a system is safe.
- It is a prototype built on QNX SDP 8.0 under the QNX Everywhere **non-commercial** licence, running under QEMU. QNX SDP 8.0 is not QNX OS for Safety, and nothing in this project inherits any certification from it. Commercial development or deployment would require the appropriate QNX rights.
- Trace evidence covers the IFS image only; slog2 evidence depends on dumping the circular buffers before they wrap; the corroboration checks apply to project binaries and to tests written to Untraced's marker protocol.
- The codelab — "From Requirements to a Safety-Case Pack on QNX 8.0" — accompanies this submission as the tutorial entry: it teaches machine-traceable requirements, correct TimerTimeout discipline (including the `_NTO_CHF_UNBLOCK` caveat), trace-corroborated verification (and the difference between a claim the kernel recorded and behaviour the kernel itself shows), and mutation-testing your own evidence checker, using SafeGate as the worked example.

**Requirements in. Safety-case pack out. Nothing untraced ships.**
