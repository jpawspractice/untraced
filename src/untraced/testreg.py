"""Test registry and test-ID map loaders (stdlib tomllib only)."""

from __future__ import annotations

import tomllib
from pathlib import Path

from .model import Finding, TestDef, SEVERITY_ERROR


def load_test_registry(tests_dir: Path):
    """Load tests/tests.toml [[test]] tables.

    Returns (dict id -> TestDef, findings). A missing file is not an
    error: the registry is simply empty.
    """
    tests: dict = {}
    findings: list = []
    path = tests_dir / "tests.toml"
    if not path.is_file():
        return tests, findings
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    for entry in data.get("test", []):
        tid = entry.get("id")
        if not tid:
            findings.append(Finding(
                code="BAD_TEST_REGISTRY", severity=SEVERITY_ERROR,
                message="tests.toml [[test]] entry without an id",
                file=str(path)))
            continue
        if tid in tests:
            findings.append(Finding(
                code="DUPLICATE_ID", severity=SEVERITY_ERROR,
                message=f"test id {tid} defined twice in tests.toml",
                node_id=tid, file=str(path)))
            continue
        tests[tid] = TestDef(
            id=tid,
            title=entry.get("title", ""),
            verifies=list(entry.get("verifies", [])),
            source=entry.get("source"),
            kind=entry.get("kind", "target"),
            cases=list(entry.get("cases", [])),
        )
    return tests, findings


def load_test_map(evidence_dir: Path) -> dict:
    """Load evidence/test-map.toml [map]: external name -> canonical test ID."""
    path = evidence_dir / "test-map.toml"
    if not path.is_file():
        return {}
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    return {str(k): str(v) for k, v in data.get("map", {}).items()}
