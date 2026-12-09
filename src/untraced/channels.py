"""Observed-channel parsers: traceprinter text and slog2 captures.

These parsers produce OBSERVED evidence (v3 section 1.2) from captured
text in the frozen fixture formats. They run host-side; on the target
side the same text is what tracelogger/traceprinter and slog2info emit.
No real target capture exists yet -- the fixture formats are the
contract until the Dec 8 fixture diff against real output.

Trace semantics, stated once and binding on all wording:

- USREVENT lines are REPORTED evidence: the application inserted them.
  A kernel timestamp witnesses that the event was recorded, not that
  the application's claim was true.
- THREAD state transitions are OBSERVED: the kernel authored them.
  The THREPLY->THRUNNING interval of one thread is the reply-blocked
  portion of an exchange. It corroborates a Reported BEGIN/END window
  by containment; it is never an end-to-end latency measurement.
- A discontinuity (event-number jump: dropped tracelogger buffer)
  makes every marker pair whose window contains it UNRELIABLE: the
  pair may not be used as Observed corroboration.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

TRACE_LINE_RE = re.compile(
    r"^e:(?P<event>\d+)\s+t:(?P<ts>\d+)\s+.*?"
    r"(?P<class>USREVENT|THREAD|PROCESS)\s+:\s*(?P<kind>\S+)\s*(?P<rest>.*)$")
USER_EVENT_RE = re.compile(r'data="(?P<req>[A-Z][A-Z0-9-]*) (?P<which>BEGIN|END)"')
THREAD_RE = re.compile(r"pid=(?P<pid>\d+)\s+tid=(?P<tid>\d+)")
SLOG2_LINE_RE = re.compile(r"\[(?P<code>\d+)\]\s+\[SLOG2_\w+\]")
SLOG2_REQ_RE = re.compile(r"req=(?P<req>[A-Z][A-Z0-9-]*)")


@dataclass
class TraceCapture:
    """One parsed traceprinter capture."""

    observed_pairs: dict = field(default_factory=dict)
    # req_id -> {"begin_us": int, "end_us": int,
    #            "reply_blocked_us": int | None}
    unreliable_reqs: set = field(default_factory=set)
    discontinuities: list = field(default_factory=list)  # (after_event, next_event)
    process_creates: list = field(default_factory=list)  # binary names
    # v4 (2.0 candidate): blind-spot signals for the four-state
    # evidence layer. open_reqs: BEGIN observed but the capture ended
    # before its END (truncated window). uncontained_discontinuities:
    # event-number jumps that fall outside every closed pair window --
    # lost events whose content is unaccounted for, so absence of a
    # pair anywhere in this capture is not evidence of absence.
    open_reqs: set = field(default_factory=set)
    uncontained_discontinuities: list = field(default_factory=list)

    def channel_for(self, req_id: str) -> str:
        """'observed' / 'unreliable' / 'absent' for one requirement."""
        if req_id in self.unreliable_reqs:
            return "unreliable"
        if req_id in self.observed_pairs:
            return "observed"
        return "absent"


def _ts_us(raw: str) -> int:
    """Fixture timestamps are microsecond counters (the frozen corpus's
    SG-T-01 BEGIN/END delta is 42000 for a 42 ms window)."""
    return int(raw)


def parse_traceprinter_text(text: str) -> TraceCapture:
    capture = TraceCapture()
    events: list = []  # (index, event_no, ts_us, class, kind, rest)
    for line in text.splitlines():
        m = TRACE_LINE_RE.match(line.strip())
        if not m:
            continue
        events.append((len(events), int(m.group("event")),
                       _ts_us(m.group("ts")), m.group("class"),
                       m.group("kind"), m.group("rest")))
    # Discontinuities: event numbers must step by exactly 1.
    jump_after_index: set = set()
    for prev, cur in zip(events, events[1:]):
        if cur[1] != prev[1] + 1:
            capture.discontinuities.append((prev[1], cur[1]))
            jump_after_index.add(prev[0])
    open_pairs: dict = {}   # req_id -> (begin_index, begin_ts_us)
    thread_state: dict = {}  # (pid, tid) -> THREPLY ts_us
    blocked: list = []       # completed (start_us, end_us) intervals
    for idx, _no, ts, cls, kind, rest in events:
        if cls == "PROCESS" and kind == "CREATE":
            m = re.search(r"name=(\S+)", rest)
            if m:
                capture.process_creates.append(m.group(1))
        elif cls == "USREVENT":
            m = USER_EVENT_RE.search(rest)
            if not m:
                continue
            req_id, which = m.group("req"), m.group("which")
            if which == "BEGIN":
                open_pairs[req_id] = (idx, ts)
            elif req_id in open_pairs:
                begin_idx, begin_ts = open_pairs.pop(req_id)
                capture.observed_pairs[req_id] = {
                    "begin_us": begin_ts, "end_us": ts,
                    "reply_blocked_us": None,
                    "_begin_idx": begin_idx, "_end_idx": idx}
        elif cls == "THREAD":
            m = THREAD_RE.search(rest)
            if not m:
                continue
            key = (m.group("pid"), m.group("tid"))
            if kind == "THREPLY":
                thread_state[key] = ts
            elif kind == "THRUNNING" and key in thread_state:
                blocked.append((thread_state.pop(key), ts))
    # Attribute each reply-blocked interval to the marker pair whose
    # window contains it (containment corroboration). This is a
    # post-pass: the interval normally completes BEFORE the pair's
    # END event closes the window.
    for pair in capture.observed_pairs.values():
        for start, end in blocked:
            if pair["begin_us"] <= start and end <= pair["end_us"]:
                pair["reply_blocked_us"] = end - start
                break
    for req_id, pair in capture.observed_pairs.items():
        begin_idx, end_idx = pair.pop("_begin_idx"), pair.pop("_end_idx")
        if any(begin_idx <= j < end_idx for j in jump_after_index):
            capture.unreliable_reqs.add(req_id)
    # v4: pairs still open when the capture ends are truncated
    # windows. A discontinuity is "contained" when it lies strictly
    # inside one closed pair's event span -- the lost events are then
    # accounted for by that pair's unreliability, and only that pair
    # is impugned. Any other discontinuity leaves lost events
    # unaccounted for: absence anywhere else in the capture stops
    # being evidence of absence.
    capture.open_reqs = set(open_pairs)
    for prev, cur in capture.discontinuities:
        if not _jump_contained(events, prev, cur):
            capture.uncontained_discontinuities.append((prev, cur))
    return capture


def _jump_contained(events, prev_no: int, cur_no: int) -> bool:
    """True when the event-number jump prev_no -> cur_no lies strictly
    inside one closed USREVENT pair's event span (the lost events are
    then accounted for by that pair's unreliability, and only it)."""
    open_idx: dict = {}
    spans = []
    for idx, ev in enumerate(events):
        _i, no, _ts, cls, _kind, rest = ev
        if cls != "USREVENT":
            continue
        m = USER_EVENT_RE.search(rest)
        if not m:
            continue
        req, which = m.group("req"), m.group("which")
        if which == "BEGIN":
            open_idx[req] = idx
        elif req in open_idx:
            spans.append((open_idx.pop(req), idx))
    positions = {ev[1]: idx for idx, ev in enumerate(events)}
    if prev_no not in positions or cur_no not in positions:
        return False
    j = positions[prev_no]
    return any(b <= j < e for b, e in spans)


def parse_slog2_text(text: str) -> dict:
    """slog2 capture -> {req_id: set(int codes)} plus {"": all codes}.

    A line corroborates a requirement only when it carries both a
    numeric slog2 code and a req=<REQ-ID> tag from the emitting
    process -- the server's own record of its own action (Observed).
    """
    by_req: dict = {}
    for line in text.splitlines():
        m = SLOG2_LINE_RE.search(line)
        if not m:
            continue
        code = int(m.group("code"))
        by_req.setdefault("", set()).add(code)
        tag = SLOG2_REQ_RE.search(line)
        if tag:
            by_req.setdefault(tag.group("req"), set()).add(code)
    return by_req


def load_channel_data(root: Path):
    """Parse every capture under evidence/traces/ and evidence/slog2/.

    Returns (TraceCapture merged over files, slog2 dict). Missing
    directories yield empty captures -- absence is data, not an error:
    the witness check decides what absence means per contract.
    """
    trace = TraceCapture()
    traces_dir = root / "evidence" / "traces"
    if traces_dir.is_dir():
        for path in sorted(traces_dir.glob("*.txt")):
            one = parse_traceprinter_text(
                path.read_text(encoding="utf-8", errors="replace"))
            for req_id, pair in one.observed_pairs.items():
                trace.observed_pairs.setdefault(req_id, pair)
            trace.unreliable_reqs |= one.unreliable_reqs
            trace.discontinuities.extend(one.discontinuities)
            trace.process_creates.extend(one.process_creates)
            trace.open_reqs |= one.open_reqs
            trace.uncontained_discontinuities.extend(
                one.uncontained_discontinuities)
    slog: dict = {}
    slog_dir = root / "evidence" / "slog2"
    if slog_dir.is_dir():
        for path in sorted(slog_dir.glob("*.txt")):
            for req_id, codes in parse_slog2_text(
                    path.read_text(encoding="utf-8", errors="replace")).items():
                slog.setdefault(req_id, set()).update(codes)
    return trace, slog
