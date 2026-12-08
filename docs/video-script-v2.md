# Video Script v2 — Untraced

**Total: 2:50** (judges are not required to watch beyond 3:00 — the payoff is in the first 10 seconds, not at 1:15).
**Structure (v2 §E.6):** payoff first — RED catch full screen → one-sentence rewind → GREEN → break → fix → GREEN (10 requirements) → close.
**Global production rules:**
- Captions burned in throughout, every segment, no exceptions.
- Every shot zooms to a **verdict page or a gap card**. No scrolling terminal footage anywhere; terminal output appears only as short, framed excerpts (build lines, one timeout log line, one trace excerpt).
- One visual language for state, identical to the pack and the Devpost page: VERIFIED = green + check + the word · GAP = red + octagon + the word · STALE = amber + clock + the word. Shape + label + colour, never colour alone. No other red or green appears in any shot.
- RED/GREEN verdicts come from real runs of the frozen build. No mock screens, no re-typed output.
- Every timing figure on screen is captioned "measured in QEMU".
- Poster frame: the 0:00 RED verdict shot, titled "IT SHIPPED WITH AN UNTRACED BINARY."

---

## 0:00–0:10 — The catch (RED, full screen)

| | |
|---|---|
| **Visual** | Full-screen RED verdict page from a real run: `PACK: INCOMPLETE — 2 GAPS`, headline counts beneath it, and the untraced-artifact gap card visible: `UNTRACED ARTIFACT legacy_diag — present in boot image, no requirement, no owner, no test.` Nothing else on screen. |
| **Caption / VO** | "It shipped with a binary nothing traced. All 10 tests passed." |
| **Zoom note** | Static shot, no zoom needed — the verdict banner fills the frame. Hold the full 10 seconds; do not cut away early. |

## 0:10–0:30 — The rewind (one sentence)

| | |
|---|---|
| **Visual** | Pull back to the SafeGate system view: three processes (server, client, watchdog) on the QEMU target, one live request–reply round trip completing. Project name and one-liner appear as the end-card treatment will repeat them: **Untraced — Nothing Ships Untraced on QNX.** |
| **Caption / VO** | "Untraced is a traceability tool for QNX projects: it proves every requirement is implemented, tested on target, and still backed by evidence that matches the image you ship — or it refuses to issue a clean safety-case pack." |
| **Zoom note** | One slow push-in on the round trip completing; the name treatment holds for the last 3 seconds of the segment. |

## 0:30–0:55 — Prove the environment

| | |
|---|---|
| **Visual** | Framed excerpts only: the QEMU boot of the QNX 8.0 target on the instrumented kernel; the `qcc` build output for SafeGate; one live IPC round trip; one timeout firing — the client's ETIMEDOUT result and the server's late-reply ESRCH log line side by side. |
| **Caption / VO** | "Three native QNX processes. Real message passing, real kernel timeouts — TimerTimeout armed the instant before the send, the way the documentation requires." Timing figures captioned "measured in QEMU". |
| **Zoom note** | Zoom to the ETIMEDOUT line, then cut to the ESRCH line. No terminal scrolling; each excerpt is a still frame with a highlight box. |

## 0:55–1:20 — GREEN (the good project)

| | |
|---|---|
| **Visual** | Run Untraced on the clean SafeGate. The GREEN verdict page: `PACK: COMPLETE`, counts `10/10 requirements verified · 0 orphans · 0 untraced artifacts`, the image hash and commit it describes. Then the coverage strip (10 segments, by class, all VERIFIED) and one beat on the corroboration evidence: the traceprinter excerpt — the requirement's marker pair (the test's claim, recorded by the kernel) with the kernel's own reply-blocked interval contained in its window, beside its 50 ms budget — captioned "measured in QEMU". |
| **Caption / VO** | "Ten requirements. Ten tests. Every claim in this pack links to code, to a result, and to a hashed artifact — and the timing claim was corroborated by the kernel's own thread-state record, not just reported by the test." |
| **Zoom note** | Verdict page full screen first; zoom into the coverage strip segment by segment only as the VO names the counts; final zoom lands on the trace excerpt's measured interval. |

## 1:20–1:50 — Break it live (RED)

| | |
|---|---|
| **Visual** | On camera, two one-line changes, each shown as a single-line diff: (1) delete the `verifies: [SG-X-03]` tag from its test's manifest entry; (2) add `legacy_diag` to the `.build` file. Rebuild the image. Quick insert: the full test suite running — all 10 tests PASS. Re-run Untraced → the RED verdict page, both gap cards named: `ORPHAN REQUIREMENT SG-X-03 — implemented, never tested` and `UNTRACED ARTIFACT legacy_diag`. |
| **Caption / VO** | "Two one-line changes. Every test still passes — watch. Neither change is invisible to the trace. An implemented requirement nobody tests, and a binary in the image that nothing traces. The pack fails closed." |
| **Zoom note** | Each diff is a full-frame still with the changed line highlighted. The all-PASS suite result gets exactly one beat (2–3 s) — long enough to read, no longer. Final zoom: the two gap cards, one at a time, in the order the VO names them. |

## 1:50–2:20 — Fix it (GREEN again)

| | |
|---|---|
| **Visual** | Revert both lines (same one-line diffs, reversed). Re-run Untraced → GREEN verdict page. Then the pack diff across the three runs: coverage strip in its RED state beside its GREEN state, only the changed requirements highlighted — the change-impact story in one frame. If the recorded mutation run is used, a single closing frame of this segment shows the pack's own printed mutation score (kill rate and false-flag rate together). [Use only if the recorded `mutate` run exists; otherwise the segment ends on the pack diff.] |
| **Caption / VO** | "Revert the two lines, and the pack is green again — and the diff shows exactly which requirements the changes touched. Change the code, and the evidence it invalidates goes stale by name. Not by age — by hash." |
| **Zoom note** | Zoom to the pack-diff frame and hold; it is the segment's proof shot. Do not introduce any new screen in this segment. |

## 2:20–2:50 — Close (impact + reproducibility + end card)

| | |
|---|---|
| **Visual** | Who it is for, in three quick framed beats: a release gate failing a build (`check` exit 1 in CI — "no green pack, no release"); the self-contained pack with its `verify` instructions, as a supplier would attach it to a delivery; the repository and the codelab ("From Requirements to a Safety-Case Pack on QNX 8.0"). **2:47–2:50 — end card, held the full 3 seconds:** project name + one-liner + repo. |
| **Caption / VO** | "For any QNX team that has to show evidence to someone — an assessor, a customer, a release board. The repository is public, the codelab reproduces everything you just saw, and the tool runs on a stock Python install. Requirements in. Safety-case pack out. Nothing untraced ships." |
| **Zoom note** | Each beat is a still, framed screenshot — no live typing. The end card is static: name, one-liner, repo address. Nothing moves in the last 3 seconds. |

---

**Companion asset (from the same footage, no extra filming):** a 20–30 s silent looping GIF — plant → RED → revert → GREEN — cut from the 1:20–2:20 material, for the Devpost page's first embedded media after the video.
**Filming gate:** this script is shot on Dec 13 against the frozen commit only. Any beat whose real run does not produce the scripted verdict is re-planned around what the run actually produced — the script never dictates a result the tool did not produce.
