"""Project configuration: fixed directory conventions, overridable by an
optional untraced.toml at the project root (stdlib tomllib).

Conventions: requirements/ · src/ (source roots) · tests/tests.toml ·
evidence/ (fixed; ingest and results live there by design).
"""

from __future__ import annotations

import tomllib
from pathlib import Path

DEFAULTS = {
    "project_name": "",
    "source_roots": ["src"],
    "requirements_dir": "requirements",
    "tests_dir": "tests",
}


def load_config(root: Path) -> dict:
    config = dict(DEFAULTS)
    path = root / "untraced.toml"
    if path.is_file():
        with path.open("rb") as fh:
            data = tomllib.load(fh)
        for key in DEFAULTS:
            if key in data:
                config[key] = data[key]
    if not config["project_name"]:
        config["project_name"] = root.name
    return config
