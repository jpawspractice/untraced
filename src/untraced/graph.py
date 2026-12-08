"""Trace graph construction and bidirectional link checking.

Node types in this slice: Requirement, CodeUnit, Test, TestResult.
(DesignElement is parsed in headers but the design tier is not wired in
the skeleton -- v2 section G runs the tool in 4-tier mode.)

Checks: dangling references (ERROR), duplicate/colliding IDs (ERROR),
level-order violations and REFINES cycles (ERROR), one-sided
requirement<->test links (WARN -- the union is used for coverage and the
asymmetry is reported), unmapped test results (WARN).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import Finding, SEVERITY_ERROR, SEVERITY_WARN
from .reqparse import LEVEL_ORDER


@dataclass
class Edge:
    src: str
    dst: str
    kind: str  # REFINES / VERIFIES / IMPLEMENTED_BY
    provenance: str  # registry / requirement / annotation / log

    def to_dict(self) -> dict:
        return {"src": self.src, "dst": self.dst, "kind": self.kind,
                "provenance": self.provenance}


@dataclass
class Graph:
    requirements: dict = field(default_factory=dict)  # id -> Requirement
    code_links: list = field(default_factory=list)    # CodeLink
    tests: dict = field(default_factory=dict)         # id -> TestDef
    results: list = field(default_factory=list)       # TestResult
    edges: list = field(default_factory=list)         # Edge

    def code_units_for_req(self, req_id: str) -> list:
        return sorted({lnk.code_unit_id for lnk in self.code_links
                       if req_id in lnk.req_ids})

    def tests_for_req(self, req_id: str) -> list:
        ids = set()
        req = self.requirements.get(req_id)
        if req is not None:
            ids.update(req.verifies_via)
        for test in self.tests.values():
            if req_id in test.verifies:
                ids.add(test.id)
        for lnk in self.code_links:
            if req_id in lnk.req_ids:
                ids.update(lnk.test_ids)
        return sorted(ids)

    def reqs_for_test(self, test_id: str) -> list:
        ids = set()
        test = self.tests.get(test_id)
        if test is not None:
            ids.update(test.verifies)
        for req in self.requirements.values():
            if test_id in req.verifies_via:
                ids.add(req.id)
        return sorted(ids)

    def results_for_test(self, test_id: str) -> list:
        return [r for r in self.results if r.test_id == test_id]

    def to_dict(self) -> dict:
        nodes = (
            [{"id": rid, "type": "Requirement"} for rid in sorted(self.requirements)]
            + [{"id": uid, "type": "CodeUnit"} for uid in sorted(
                {lnk.code_unit_id for lnk in self.code_links})]
            + [{"id": tid, "type": "Test"} for tid in sorted(self.tests)]
        )
        return {"nodes": nodes, "edges": [e.to_dict() for e in self.edges]}


def _check_refines_cycles(graph: Graph, findings: list) -> None:
    WHITE, GREY, BLACK = 0, 1, 2
    colour = {rid: WHITE for rid in graph.requirements}

    def visit(rid: str, stack: list) -> None:
        colour[rid] = GREY
        parent = graph.requirements[rid].parent
        if parent in graph.requirements:
            if colour[parent] == GREY:
                findings.append(Finding(
                    code="REFINES_CYCLE", severity=SEVERITY_ERROR,
                    message=f"parent cycle detected: {' -> '.join(stack + [rid, parent])}",
                    node_id=rid))
            elif colour[parent] == WHITE:
                visit(parent, stack + [rid])
        colour[rid] = BLACK

    for rid in graph.requirements:
        if colour[rid] == WHITE:
            visit(rid, [])


def build_graph(requirements: list, code_links: list, tests: dict,
                results: list, prior_findings: list):
    """Assemble the graph and run all link checks.

    Returns (Graph, findings) where findings includes prior_findings.
    """
    findings: list = list(prior_findings)
    graph = Graph(
        requirements={r.id: r for r in requirements},
        code_links=list(code_links), tests=dict(tests),
        results=list(results))

    # ID collisions across types.
    for tid in sorted(set(graph.tests) & set(graph.requirements)):
        findings.append(Finding(
            code="ID_COLLISION", severity=SEVERITY_ERROR,
            message=f"id {tid} is used by both a requirement and a test",
            node_id=tid))

    # Code annotation links.
    for lnk in graph.code_links:
        for rid in lnk.req_ids:
            if rid not in graph.requirements:
                findings.append(Finding(
                    code="DANGLING_CODE_LINK", severity=SEVERITY_ERROR,
                    message=f"@req references unknown requirement {rid}",
                    node_id=rid, file=lnk.file, line=lnk.line))
            else:
                graph.edges.append(Edge(rid, lnk.code_unit_id,
                                        "IMPLEMENTED_BY", "annotation"))
        for tid in lnk.test_ids:
            if tid not in graph.tests:
                findings.append(Finding(
                    code="DANGLING_CODE_LINK", severity=SEVERITY_ERROR,
                    message=f"@test references unknown test {tid}",
                    node_id=tid, file=lnk.file, line=lnk.line))
            for rid in lnk.req_ids:
                if rid in graph.requirements:
                    graph.edges.append(Edge(tid, rid, "VERIFIES", "annotation"))

    # Requirement-side links.
    for req in graph.requirements.values():
        if req.parent is not None:
            if req.parent not in graph.requirements:
                findings.append(Finding(
                    code="DANGLING_REFERENCE", severity=SEVERITY_ERROR,
                    message=f"requirement {req.id} has unknown parent {req.parent}",
                    node_id=req.id, file=req.source_file, line=req.source_line))
            else:
                graph.edges.append(Edge(req.id, req.parent, "REFINES", "requirement"))
                parent = graph.requirements[req.parent]
                if LEVEL_ORDER[parent.level] >= LEVEL_ORDER[req.level]:
                    findings.append(Finding(
                        code="LEVEL_ORDER_VIOLATION", severity=SEVERITY_ERROR,
                        message=f"parent {parent.id} (level {parent.level}) is "
                                f"not a higher level than {req.id} (level {req.level})",
                        node_id=req.id, file=req.source_file, line=req.source_line))
        for tid in req.verifies_via:
            if tid not in graph.tests:
                findings.append(Finding(
                    code="DANGLING_REFERENCE", severity=SEVERITY_ERROR,
                    message=f"requirement {req.id} verifies_via unknown test {tid}",
                    node_id=req.id, file=req.source_file, line=req.source_line))
            else:
                graph.edges.append(Edge(tid, req.id, "VERIFIES", "requirement"))

    # Test-side links.
    for test in graph.tests.values():
        for rid in test.verifies:
            if rid not in graph.requirements:
                findings.append(Finding(
                    code="DANGLING_REFERENCE", severity=SEVERITY_ERROR,
                    message=f"test {test.id} verifies unknown requirement {rid}",
                    node_id=test.id))
            else:
                graph.edges.append(Edge(test.id, rid, "VERIFIES", "registry"))

    # One-sided requirement<->test links (both nodes exist).
    for req in graph.requirements.values():
        for tid in req.verifies_via:
            test = graph.tests.get(tid)
            if test is not None and req.id not in test.verifies:
                findings.append(Finding(
                    code="ONE_SIDED_LINK", severity=SEVERITY_WARN,
                    message=f"requirement {req.id} lists test {tid} in "
                            f"verifies_via but the test registry does not "
                            f"list {req.id}",
                    node_id=req.id))
    for test in graph.tests.values():
        for rid in test.verifies:
            req = graph.requirements.get(rid)
            if req is not None and test.id not in req.verifies_via:
                findings.append(Finding(
                    code="ONE_SIDED_LINK", severity=SEVERITY_WARN,
                    message=f"test {test.id} verifies {rid} in the registry "
                            f"but the requirement does not list {test.id} "
                            f"in verifies_via",
                    node_id=rid))

    # Results referencing unregistered tests.
    warned = set()
    for result in graph.results:
        if result.test_id not in graph.tests and result.test_id not in warned:
            warned.add(result.test_id)
            findings.append(Finding(
                code="UNMAPPED_TEST", severity=SEVERITY_WARN,
                message=f"result for unregistered test {result.test_id}; "
                        f"ingested but not linked to any requirement by "
                        f"the registry",
                node_id=result.test_id))
        if (result.req_id and result.req_id not in graph.requirements):
            findings.append(Finding(
                code="UNMAPPED_RESULT_REQ", severity=SEVERITY_WARN,
                message=f"result for test {result.test_id} names unknown "
                        f"requirement {result.req_id}",
                node_id=result.test_id))

    _check_refines_cycles(graph, findings)
    return graph, findings
