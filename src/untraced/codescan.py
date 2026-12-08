"""Source annotation scanner.

Finds `@req`, `@test` and `@design` tags inside source comments and links
each annotation to a code unit. An annotation applies to the next function
definition below it within 40 lines; if none is found in that window it
applies to the whole file (file-scope fallback). Code-unit IDs are derived,
never authored: CU:<repo-relative path>:<function-or-__file__>.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

WINDOW = 40
TAG_RE = re.compile(r"@(req|test|design)\s+([A-Za-z0-9][A-Za-z0-9_-]*)")
FUNC_RE = re.compile(
    r"^[A-Za-z_][\w\s\*]*?\b([A-Za-z_]\w*)\s*\([^{}]*\)\s*\{?\s*$")
NON_FUNCTIONS = {"if", "for", "while", "switch", "return", "sizeof", "else", "do"}
DEFAULT_EXTENSIONS = (".c", ".h", ".cpp", ".hpp", ".cc")


@dataclass
class CodeLink:
    code_unit_id: str
    file: str
    function: str | None  # None = file scope
    line: int  # annotation line (1-based)
    req_ids: list = field(default_factory=list)
    design_ids: list = field(default_factory=list)
    test_ids: list = field(default_factory=list)


def _find_function(lines: list, start: int) -> str | None:
    """First plausible function definition within WINDOW lines after start."""
    for j in range(start + 1, min(len(lines), start + 1 + WINDOW)):
        line = lines[j]
        if line.rstrip().endswith(";"):
            continue
        if line.lstrip().startswith(("#", "//", "/*", "*")):
            continue
        m = FUNC_RE.match(line)
        if m and m.group(1) not in NON_FUNCTIONS:
            return m.group(1)
    return None


def scan_source_text(text: str, rel: str) -> list:
    lines = text.splitlines()
    links: list = []
    for idx, line in enumerate(lines):
        tags = TAG_RE.findall(line)
        if not tags:
            continue
        req_ids = sorted({v for k, v in tags if k == "req"})
        design_ids = sorted({v for k, v in tags if k == "design"})
        test_ids = sorted({v for k, v in tags if k == "test"})
        function = _find_function(lines, idx)
        unit = f"CU:{rel}:{function or '__file__'}"
        links.append(CodeLink(
            code_unit_id=unit, file=rel, function=function, line=idx + 1,
            req_ids=req_ids, design_ids=design_ids, test_ids=test_ids))
    return links


def scan_sources(source_roots: list, root: Path,
                 extensions=DEFAULT_EXTENSIONS) -> list:
    """Scan every source file under the given roots (repo-relative paths)."""
    links: list = []
    for src_root in source_roots:
        base = root / src_root
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.suffix in extensions:
                rel = str(path.relative_to(root))
                text = path.read_text(encoding="utf-8", errors="replace")
                links.extend(scan_source_text(text, rel))
    return links
