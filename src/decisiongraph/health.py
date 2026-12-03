"""Deterministic graph health audit and scoring for DecisionGraph.

Checks:
- Evidence gaps (active/proposed Decisions without SUPPORTED_BY Evidence)
- Unowned or orphan Decisions (missing OWNS Person or missing CONSTRAINS Component)
- Circular task BLOCKS chains
- Stale task dependencies (Tasks depending on superseded Decisions)
- Unresolved active Decision CONFLICTS_WITH pairs
"""

from __future__ import annotations

from typing import Any

from decisiongraph.relate_client import RelateClient

_PENALTIES = {
    "unresolved_conflicts": 20,
    "circular_blocks": 20,
    "stale_dependencies": 15,
    "evidence_gaps": 10,
    "unowned_decisions": 10,
}


def _find_canonical_cycles(edges: list[tuple[str, str]]) -> list[list[str]]:
    """Return sorted canonical cycles (each closed as [n1, ..., n1]) from directed edges."""
    adj: dict[str, list[str]] = {}
    nodes: set[str] = set()
    for src, dst in edges:
        adj.setdefault(src, []).append(dst)
        nodes.add(src)
        nodes.add(dst)
    for neighbors in adj.values():
        neighbors.sort()

    found: dict[tuple[str, ...], list[str]] = {}

    def dfs(start: str, current: str, path: list[str], on_path: set[str]) -> None:
        for nxt in adj.get(current, []):
            if nxt == start:
                cycle = [*path, start]
                found[tuple(cycle)] = cycle
            elif nxt > start and nxt not in on_path:
                on_path.add(nxt)
                path.append(nxt)
                dfs(start, nxt, path, on_path)
                path.pop()
                on_path.remove(nxt)

    for start in sorted(nodes):
        dfs(start, start, [start], {start})

    return [found[k] for k in sorted(found)]


def health(client: RelateClient) -> dict[str, Any]:
    """Compute deterministic graph health findings and a 0-100 score."""
    # 1. Evidence gaps: active/proposed decisions with 0 Evidence nodes
    evidence_gaps = client.execute(
        "MATCH (d:Decision) "
        "WHERE d.status IN ['active', 'proposed'] "
        "OPTIONAL MATCH (d)-[:SUPPORTED_BY]->(e:Evidence) "
        "WITH d, count(e) AS ev_count "
        "WHERE ev_count = 0 "
        "OPTIONAL MATCH (d)-[:CONSTRAINS]->(c:Component) "
        "RETURN d.id AS id, d.title AS title, d.status AS status, "
        "collect(DISTINCT c.name) AS components "
        "ORDER BY d.id"
    ).rows
    for row in evidence_gaps:
        row["components"] = sorted(str(c) for c in (row.get("components") or []) if c)

    # 2. Unowned / orphan decisions: active/proposed with 0 owning Person on constrained components
    unowned_rows = client.execute(
        "MATCH (d:Decision) "
        "WHERE d.status IN ['active', 'proposed'] "
        "OPTIONAL MATCH (d)-[:CONSTRAINS]->(c:Component) "
        "OPTIONAL MATCH (owner:Person)-[:OWNS]->(c) "
        "WITH d, collect(DISTINCT c.name) AS comps, collect(DISTINCT owner.name) AS owners "
        "WHERE size(comps) = 0 OR size(owners) = 0 "
        "RETURN d.id AS id, d.title AS title, d.status AS status, comps AS components "
        "ORDER BY d.id"
    ).rows
    unowned_decisions: list[dict[str, Any]] = []
    for row in unowned_rows:
        comps = sorted(str(c) for c in (row.get("components") or []) if c)
        unowned_decisions.append(
            {
                "id": str(row["id"]),
                "title": str(row["title"]),
                "status": str(row["status"]),
                "components": comps,
                "reason": "orphan_no_component" if not comps else "unowned_component",
            }
        )

    # 3. Circular BLOCKS dependencies
    block_rows = client.execute(
        "MATCH (a:Task)-[:BLOCKS]->(b:Task) RETURN a.id AS src, b.id AS dst ORDER BY src, dst"
    ).rows
    block_edges = [(str(r["src"]), str(r["dst"])) for r in block_rows]
    circular_blocks = [
        {"cycle": cycle, "length": len(cycle) - 1}
        for cycle in _find_canonical_cycles(block_edges)
    ]

    # 4. Stale task dependencies (Tasks depending on superseded Decisions)
    stale_dependencies = client.execute(
        "MATCH (t:Task)-[:DEPENDS_ON]->(d:Decision {status: 'superseded'}) "
        "OPTIONAL MATCH (newer:Decision)-[:SUPERSEDES]->(d) "
        "OPTIONAL MATCH (t)-[:ASSIGNED_TO]->(p:Person) "
        "RETURN t.id AS task_id, t.title AS task_title, d.id AS decision_id, "
        "d.title AS decision_title, newer.id AS replaced_by, p.name AS assignee "
        "ORDER BY t.id, d.id"
    ).rows

    # 5. Unresolved contradictions between active/proposed Decisions
    conflict_rows = client.execute(
        "MATCH (d1:Decision)-[:CONFLICTS_WITH]->(d2:Decision) "
        "WHERE d1.status IN ['active', 'proposed'] AND d2.status IN ['active', 'proposed'] "
        "OPTIONAL MATCH (d1)-[:CONSTRAINS]->(c1:Component) "
        "OPTIONAL MATCH (d2)-[:CONSTRAINS]->(c2:Component) "
        "RETURN d1.id AS id1, d1.title AS title1, d2.id AS id2, d2.title AS title2, "
        "collect(DISTINCT c1.name) AS c1, collect(DISTINCT c2.name) AS c2"
    ).rows
    seen_pairs: set[tuple[str, str]] = set()
    unresolved_conflicts: list[dict[str, Any]] = []
    for row in conflict_rows:
        id1, id2 = str(row["id1"]), str(row["id2"])
        pair = (min(id1, id2), max(id1, id2))
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        shared_comps = sorted(
            {str(c) for c in (row.get("c1") or []) if c}
            | {str(c) for c in (row.get("c2") or []) if c}
        )
        unresolved_conflicts.append(
            {
                "left_id": pair[0],
                "right_id": pair[1],
                "left_title": str(row["title1"]) if pair[0] == id1 else str(row["title2"]),
                "right_title": str(row["title2"]) if pair[1] == id2 else str(row["title1"]),
                "components": shared_comps,
            }
        )
    unresolved_conflicts.sort(key=lambda x: (x["left_id"], x["right_id"]))

    counts = {
        "evidence_gaps": len(evidence_gaps),
        "unowned_decisions": len(unowned_decisions),
        "circular_blocks": len(circular_blocks),
        "stale_dependencies": len(stale_dependencies),
        "unresolved_conflicts": len(unresolved_conflicts),
    }
    penalties = {k: counts[k] * _PENALTIES[k] for k in counts}
    total_penalty = sum(penalties.values())
    score = max(0, 100 - total_penalty)
    total_issues = sum(counts.values())
    status = "healthy" if score >= 90 else "attention" if score >= 60 else "critical"

    return {
        "score": score,
        "status": status,
        "total_issues": total_issues,
        "counts": counts,
        "penalties": penalties,
        "evidence_gaps": evidence_gaps,
        "unowned_decisions": unowned_decisions,
        "circular_blocks": circular_blocks,
        "stale_dependencies": stale_dependencies,
        "unresolved_conflicts": unresolved_conflicts,
    }
