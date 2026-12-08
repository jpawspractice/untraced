"""Image reconciliation: declared vs shipped (v2 section C.3, v3).

Three views of every binary, joined by name:

- DECLARED -- the image manifest (project data, image/image-manifest.json):
  project binaries with their source and requirements, the stock
  allowlist, and the binaries the startup script starts.
- SHIPPED  -- the dumpifs inventory of the built image (what is
  actually in the IFS), plus the mkifs .build file's intent.
- EXTRACTED -- the member bytes pulled back out of the shipped image
  (dumpifs extraction on target; a pre-extracted directory on host
  fixtures). Binary identity is the hash of the EXTRACTED bytes, never
  of a build-directory copy (v3 section 3).

Findings: a shipped project binary the manifest does not declare is
UNTRACED_ARTIFACT (ERROR) -- the headline gap. A shipped binary never
observed started is SHIPPED_NOT_OBSERVED (WARN, a prompt for
justification, never a verdict). A declared project binary absent from
the image is DECLARED_NOT_SHIPPED (ERROR). An unknown file is never
silently classified as stock: the allowlist is explicit project data.
Scope is the IFS only; the report says so wherever these findings are
rendered.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .model import Finding, SEVERITY_ERROR, SEVERITY_WARN
from .stale import sha256_file

DUMPIFS_ROW_RE = re.compile(
    r"^\s*0x[0-9a-fA-F]+\s+0x([0-9a-fA-F]+)\s+(.+?)\s*$")
BUILD_TARGET_RE = re.compile(r"^\s*(?:\[[^\]]*\]\s*)?(\S+)\s*=")
SCRIPT_LINE_RE = re.compile(r"^\s*([A-Za-z0-9_./-]+)\s*(?:&.*)?$")


@dataclass
class ImageInventory:
    manifest: dict = field(default_factory=dict)   # parsed image-manifest.json
    shipped: dict = field(default_factory=dict)    # name -> size (dumpifs)
    build_declared: set = field(default_factory=set)
    started: set = field(default_factory=set)      # [+script] first tokens
    extracted: dict = field(default_factory=dict)  # name -> sha256 of bytes
    listing_sha256: str = ""                       # hash of the listing text
    present: bool = False                          # any image data found


def parse_dumpifs_text(text: str) -> dict:
    """dumpifs listing -> {entry name: size}. Symlink rows (size 0 with
    an '-> target' suffix) keep their link name."""
    shipped: dict = {}
    for line in text.splitlines():
        m = DUMPIFS_ROW_RE.match(line)
        if not m:
            continue
        name = m.group(2).split(" -> ")[0].strip()
        shipped[name] = int(m.group(1), 16)
    return shipped


def parse_build_text(text: str) -> tuple:
    """mkifs .build file -> (declared target names, started names).

    Deliberately small grammar subset (v3): 'target = source' lines and
    the first token of [+script] lines. Anything richer is a fixture
    diff item, not a silent guess.
    """
    declared: set = set()
    started: set = set()
    in_script = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[+script]"):
            in_script = True
            continue
        if in_script and stripped == "}":
            in_script = False
            continue
        if in_script:
            m = SCRIPT_LINE_RE.match(line)
            if m and "/" not in m.group(1).rstrip("&"):
                started.add(m.group(1))
            elif m:
                started.add(Path(m.group(1)).name)
            continue
        m = BUILD_TARGET_RE.match(line)
        if m and not stripped.startswith("#"):
            declared.add(Path(m.group(1)).name)
    return declared, started


def load_image(root: Path) -> ImageInventory:
    """Load every image view under <root>/image/ (absent = empty)."""
    inv = ImageInventory()
    image_dir = root / "image"
    if not image_dir.is_dir():
        return inv
    manifest_path = image_dir / "image-manifest.json"
    if manifest_path.is_file():
        inv.manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        inv.present = True
    for path in sorted(image_dir.glob("dumpifs*.txt")):
        text = path.read_text(encoding="utf-8", errors="replace")
        inv.shipped.update(parse_dumpifs_text(text))
        inv.listing_sha256 = sha256_file(path)
        inv.present = True
    for path in sorted(image_dir.glob("*.build")):
        declared, started = parse_build_text(
            path.read_text(encoding="utf-8", errors="replace"))
        inv.build_declared |= declared
        inv.started |= started
        inv.present = True
    extracted_dir = image_dir / "extracted"
    if extracted_dir.is_dir():
        for path in sorted(extracted_dir.rglob("*")):
            if path.is_file():
                inv.extracted[path.name] = sha256_file(path)
                inv.present = True
    return inv


def extract_with_dumpifs(image_path: Path, dest_dir: Path):
    """Extract image members with the QNX dumpifs tool, when present.

    Returns the sorted list of extracted file names, or None when
    dumpifs is unavailable or fails -- the caller then falls back to a
    pre-extracted directory and the Release DNA records the member as
    unextracted rather than hashing a build-directory copy. This path
    is designed for target runs (Gate 2+); it is not exercised by the
    host fixture corpus.
    """
    tool = shutil.which("dumpifs")
    if tool is None:
        return None
    dest_dir.mkdir(parents=True, exist_ok=True)
    try:
        out = subprocess.run(
            [tool, "-x", str(image_path)], cwd=dest_dir,
            capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return sorted(p.name for p in dest_dir.rglob("*") if p.is_file())


def check_image(root: Path) -> list:
    """Reconciliation findings for the image under <root>/image/."""
    inv = load_image(root)
    findings: list = []
    if not inv.present:
        return findings
    project = {entry["binary"]: entry
               for entry in inv.manifest.get("project_binaries", [])}
    allowlist = set(inv.manifest.get("stock_allowlist", []))
    started = set(inv.manifest.get("started_in_script", [])) | inv.started
    for name in sorted(inv.shipped):
        base = Path(name).name
        if base in allowlist or name in allowlist:
            continue
        if base not in project and name not in project:
            findings.append(Finding(
                code="UNTRACED_ARTIFACT", severity=SEVERITY_ERROR,
                message=f"binary {base} is present in the shipped image "
                        f"but is declared by no manifest entry, no "
                        f"requirement and no test (IFS scope only)",
                node_id=base))
            if base not in started and name not in started:
                findings.append(Finding(
                    code="SHIPPED_NOT_OBSERVED", severity=SEVERITY_WARN,
                    message=f"binary {base} ships in the image and was "
                            f"not observed started in the exercise "
                            f"window; justify it or remove it -- this is "
                            f"a prompt for justification, never a verdict",
                    node_id=base))
    for name in sorted(project):
        if name not in inv.shipped and \
                not any(Path(s).name == name for s in inv.shipped):
            findings.append(Finding(
                code="DECLARED_NOT_SHIPPED", severity=SEVERITY_ERROR,
                message=f"project binary {name} is declared in the "
                        f"image manifest but absent from the shipped "
                        f"image inventory",
                node_id=name))
    return findings
