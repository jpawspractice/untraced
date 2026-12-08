"""Constrained Markdown requirement parser.

Format (frozen, v1 design section 3): one Markdown file may hold several
requirement sections. Each section is:

    ## SG-F-01
    ```qtc-req
    id: SG-F-01
    level: software
    title: Server accepts a reading and replies with an ack
    status: approved
    verifies_via: T-01, T-02
    ```
    Normative body text...

The header block is a deliberately restricted subset: flat `key: value`
lines and one-level `- item` lists only. Python's standard library has no
YAML parser, and shipping a general one is out of scope. Anything outside
the subset is a HARD parse error naming file and line -- never a silent
mis-parse.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .model import Finding, SEVERITY_ERROR
from .obligations import METHODS

LEVELS = ("system", "software", "unit")
LEVEL_ORDER = {"system": 0, "software": 1, "unit": 2}
STATUSES = ("draft", "approved", "deprecated")
ALLOWED_KEYS = {
    "id", "level", "title", "status", "asil", "parent",
    "verifies_via", "allocated_to", "verification_method",
}
LIST_KEYS = {"verifies_via"}
REQUIRED_KEYS = {"id", "level", "title", "status"}
FENCE_LANGS = {"qtc-req", "untraced-req"}
ID_RE = re.compile(r"^[A-Z][A-Z0-9]*-[A-Z0-9][A-Z0-9-]*$")


class ReqParseError(Exception):
    """Hard parse failure. Carries file + line; the CLI maps it to exit 2."""

    def __init__(self, file: str, line: int, message: str):
        super().__init__(f"{file}:{line}: {message}")
        self.file = file
        self.line = line
        self.message = message


@dataclass
class Requirement:
    id: str
    level: str
    title: str
    text: str
    status: str
    asil: Optional[str] = None
    parent: Optional[str] = None
    verifies_via: list = field(default_factory=list)
    allocated_to: Optional[str] = None
    source_file: str = ""
    source_line: int = 0
    content_hash: str = ""
    # v3 section 2: declared verification method (evidence obligation).
    # None = derive from the verifying tests' kinds at analysis time.
    verification_method: Optional[str] = None


def _content_hash(header_pairs: list, body: str) -> str:
    canon = []
    for key in sorted(dict(header_pairs)):
        val = dict(header_pairs)[key]
        if isinstance(val, list):
            val = ", ".join(val)
        canon.append(f"{key}: {val}")
    normalised = "\n".join(canon) + "\n\n" + body.strip()
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()


def _parse_header(lines: list, start_idx: int, path: str, rel: str):
    """Parse the fenced header block starting at lines[start_idx] (the fence).

    Returns (header dict, index of the line after the closing fence).
    Raises ReqParseError on anything outside the subset.
    """
    header: dict = {}
    pairs: list = []
    i = start_idx + 1
    current_list_key: Optional[str] = None
    while i < len(lines):
        raw = lines[i]
        lineno = i + 1
        if raw.strip() == "```":
            return header, pairs, i + 1
        if raw.strip() == "":
            i += 1
            continue
        if raw[:1] in (" ", "\t"):
            raise ReqParseError(
                rel, lineno,
                "indented lines are outside the header subset (no nesting)")
        if raw.startswith("- "):
            if current_list_key is None:
                raise ReqParseError(
                    rel, lineno, "list item without a preceding list key")
            item = raw[2:].strip()
            if not item or ":" in item:
                raise ReqParseError(
                    rel, lineno, f"malformed list item: {raw!r}")
            header[current_list_key].append(item)
            i += 1
            continue
        m = re.match(r"^([a-z_]+):\s*(.*)$", raw)
        if not m:
            raise ReqParseError(
                rel, lineno, f"outside the header subset: {raw!r}")
        key, value = m.group(1), m.group(2).strip()
        if key not in ALLOWED_KEYS:
            raise ReqParseError(rel, lineno, f"unknown header key: {key!r}")
        if key in header:
            raise ReqParseError(rel, lineno, f"duplicate header key: {key!r}")
        if key in LIST_KEYS:
            if value == "":
                header[key] = []
                current_list_key = key
            else:
                header[key] = [v.strip() for v in value.split(",") if v.strip()]
                current_list_key = None
        else:
            if value == "":
                raise ReqParseError(
                    rel, lineno, f"empty value for scalar key: {key!r}")
            header[key] = value
            current_list_key = None
        pairs.append((key, header[key]))
        i += 1
    raise ReqParseError(rel, start_idx + 1, "unterminated header fence")


def _validate_header(header: dict, heading_id: str, rel: str, line: int) -> None:
    for key in sorted(REQUIRED_KEYS):
        if key not in header:
            raise ReqParseError(rel, line, f"missing required header key: {key!r}")
    if header["id"] != heading_id:
        raise ReqParseError(
            rel, line,
            f"header id {header['id']!r} does not match heading {heading_id!r}")
    if not ID_RE.match(header["id"]):
        raise ReqParseError(rel, line, f"malformed requirement id: {header['id']!r}")
    if header["level"] not in LEVELS:
        raise ReqParseError(
            rel, line, f"level must be one of {LEVELS}, got {header['level']!r}")
    if header["status"] not in STATUSES:
        raise ReqParseError(
            rel, line, f"status must be one of {STATUSES}, got {header['status']!r}")
    method = header.get("verification_method")
    if method is not None and method not in METHODS:
        raise ReqParseError(
            rel, line,
            f"verification_method must be one of {sorted(METHODS)}, "
            f"got {method!r}")


def parse_requirement_file(path: Path, root: Path) -> list:
    """Parse one Markdown file into Requirement records.

    Raises ReqParseError on any subset violation.
    """
    rel = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
    lines = path.read_text(encoding="utf-8").splitlines()
    reqs: list = []
    i = 0
    while i < len(lines):
        raw = lines[i]
        m = re.match(r"^##\s+(\S+)\s*$", raw)
        if not m:
            if raw.strip() and reqs == [] and not raw.startswith("# "):
                # Prose before the first section is outside the format.
                if raw.strip().startswith("##"):
                    raise ReqParseError(rel, i + 1, f"malformed heading: {raw!r}")
            i += 1
            continue
        heading_id = m.group(1)
        heading_line = i + 1
        # Skip blank lines, then the fence must follow.
        j = i + 1
        while j < len(lines) and lines[j].strip() == "":
            j += 1
        if j >= len(lines) or not lines[j].startswith("```"):
            raise ReqParseError(
                rel, heading_line,
                f"requirement {heading_id}: header fence must follow the heading")
        lang = lines[j].strip()[3:].strip()
        if lang not in FENCE_LANGS:
            raise ReqParseError(
                rel, j + 1,
                f"requirement {heading_id}: fence language must be one of "
                f"{sorted(FENCE_LANGS)}, got {lang!r}")
        header, pairs, after = _parse_header(lines, j, path, rel)
        _validate_header(header, heading_id, rel, heading_line)
        # Body: everything until the next section heading or EOF.
        body_lines = []
        k = after
        while k < len(lines) and not re.match(r"^##\s+\S+\s*$", lines[k]):
            body_lines.append(lines[k])
            k += 1
        body = "\n".join(body_lines).strip()
        if not body:
            raise ReqParseError(
                rel, heading_line, f"requirement {heading_id}: empty body text")
        reqs.append(Requirement(
            id=header["id"],
            level=header["level"],
            title=header["title"],
            text=body,
            status=header["status"],
            asil=header.get("asil"),
            parent=header.get("parent"),
            verifies_via=list(header.get("verifies_via", [])),
            allocated_to=header.get("allocated_to"),
            verification_method=header.get("verification_method"),
            source_file=rel,
            source_line=heading_line,
            content_hash=_content_hash(pairs, body),
        ))
        i = k
    return reqs


def parse_requirements(req_dir: Path, root: Path):
    """Parse every requirements/**/*.md under req_dir.

    Returns (requirements, findings). Duplicate IDs keep the first record
    and produce a DUPLICATE_ID ERROR finding. ReqParseError propagates.
    """
    reqs: list = []
    findings: list = []
    if not req_dir.is_dir():
        return reqs, findings
    seen: dict = {}
    for path in sorted(req_dir.rglob("*.md")):
        for req in parse_requirement_file(path, root):
            if req.id in seen:
                findings.append(Finding(
                    code="DUPLICATE_ID", severity=SEVERITY_ERROR,
                    message=f"requirement id {req.id} defined again at "
                            f"{req.source_file}:{req.source_line} "
                            f"(first defined at {seen[req.id]})",
                    node_id=req.id, file=req.source_file, line=req.source_line))
                continue
            seen[req.id] = f"{req.source_file}:{req.source_line}"
            reqs.append(req)
    return reqs, findings
