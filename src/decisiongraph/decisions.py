"""Deterministic decision checks shared by the CLI and the web viewer.

The guard is deliberately simple: it compares a proposed plan against the
explicit ``forbid_patterns`` stored on active decisions, then follows the graph
to collect the receipt (source quote, owner, supersession, conflicts, commits).
No language model is involved, so every verdict is explainable.
"""

from __future__ import annotations

import re
from typing import Any

from decisiongraph.relate_client import RelateClient

# Active decisions for one component plus their evidence receipts.
ACTIVE_DECISIONS = (
    "MATCH (d:Decision)-[:CONSTRAINS]->(c:Component {id: $component}) "
    "WHERE d.status = 'active' "
    "OPTIONAL MATCH (d)-[:SUPPORTED_BY]->(e:Evidence)-[:FROM]->(s:Source) "
    "RETURN d.id AS id, d.title AS title, d.rationale AS rationale, "
    "d.status AS status, d.decided_at AS decided_at, "
    "d.forbid_patterns AS forbid_patterns, "
    "collect({quote: e.quote, source: s.ref, source_id: s.id, "
    "span_start: e.span_start, span_end: e.span_end}) AS receipts "
    "ORDER BY d.id"
)

OWNERS = (
    "MATCH (d:Decision {id: $id})-[:CONSTRAINS]->(:Component)<-[:OWNS]-(p:Person) "
    "RETURN collect(DISTINCT p.name) AS names"
)

SUPERSEDED_BY = (
    "MATCH (newer:Decision)-[:SUPERSEDES]->(d:Decision {id: $id}) "
    "RETURN newer.id AS id, newer.title AS title ORDER BY newer.id"
)

SUPERSEDES = (
    "MATCH (d:Decision {id: $id})-[:SUPERSEDES]->(older:Decision) "
    "RETURN older.id AS id, older.title AS title ORDER BY older.id"
)

CONFLICTS = (
    "MATCH (d:Decision {id: $id})-[:CONFLICTS_WITH]-(other:Decision) "
    "RETURN DISTINCT other.id AS id, other.title AS title ORDER BY other.id"
)

COMMITS = (
    "MATCH (c:Commit)-[:IMPLEMENTS]->(d:Decision {id: $id}) "
    "RETURN c.sha AS sha, c.message AS message, c.authored_at AS authored_at "
    "ORDER BY c.authored_at DESC"
)

COMPONENTS = (
    "MATCH (c:Component) "
    "OPTIONAL MATCH (d:Decision)-[:CONSTRAINS]->(c) "
    "RETURN c.id AS id, count(d) AS decisions ORDER BY c.id"
)


def active_rows(client: RelateClient, component: str) -> list[dict]:
    """Return active decisions that constrain ``component``."""
    return client.run_query(
        ACTIVE_DECISIONS, params={"component": component}, read_only=True
    ).rows


def clean_receipts(receipts: list[dict] | None) -> list[dict]:
    """Drop the placeholder row that Cypher returns when no evidence exists."""
    return [r for r in (receipts or []) if r and r.get("quote")]


def match_violations(rows: list[dict], plan: str) -> list[dict]:
    """Match ``plan`` against every stored forbid pattern.

    Raises ``ValueError`` when a stored pattern is not a valid regular
    expression, so a broken rule is loud instead of silently ignored.
    """
    violations: list[dict] = []
    for row in rows:
        for pattern in row.get("forbid_patterns") or []:
            try:
                match = re.search(pattern, plan, flags=re.IGNORECASE)
            except re.error as exc:
                raise ValueError(f"invalid guard pattern on {row.get('id')}: {exc}") from exc
            if match:
                violations.append({"decision_id": row["id"], "pattern": pattern,
                                   "matched": match.group(0)})
    return violations


def decision_trail(client: RelateClient, decision_id: str) -> dict[str, Any]:
    """Connected context around one decision: owners, history, commits."""
    owners = client.run_query(OWNERS, params={"id": decision_id}, read_only=True).rows
    return {
        "owners": (owners[0].get("names") if owners else None) or [],
        "superseded_by": client.run_query(
            SUPERSEDED_BY, params={"id": decision_id}, read_only=True).rows,
        "supersedes": client.run_query(
            SUPERSEDES, params={"id": decision_id}, read_only=True).rows,
        "conflicts": client.run_query(
            CONFLICTS, params={"id": decision_id}, read_only=True).rows,
        "commits": client.run_query(
            COMMITS, params={"id": decision_id}, read_only=True).rows,
    }


def guard_report(client: RelateClient, component: str, plan: str) -> dict[str, Any]:
    """Full pre-flight verdict for one plan and one component."""
    rows = active_rows(client, component)
    violations = match_violations(rows, plan)
    matches = []
    for violation in violations:
        row = next(r for r in rows if r["id"] == violation["decision_id"])
        matches.append({
            "decision": {
                "id": row["id"], "title": row.get("title"),
                "rationale": row.get("rationale"), "status": row.get("status"),
                "decided_at": row.get("decided_at"),
            },
            "pattern": violation["pattern"],
            "matched": violation["matched"],
            "receipts": clean_receipts(row.get("receipts")),
            **decision_trail(client, row["id"]),
        })
    return {
        "component": component,
        "plan": plan,
        "verdict": "blocked" if matches else "clear",
        "checked": len(rows),
        "matches": matches,
        "queries": {
            "decisions": ACTIVE_DECISIONS,
            "evidence": (
                "MATCH (d:Decision)-[:SUPPORTED_BY]->(e:Evidence)"
                "-[:FROM]->(s:Source) RETURN e.quote, s.ref"
            ),
            "trail": "MATCH (d:Decision)-[:CONSTRAINS]->(:Component)<-[:OWNS]-(p:Person)",
        },
    }


__all__ = [
    "ACTIVE_DECISIONS",
    "COMPONENTS",
    "active_rows",
    "clean_receipts",
    "decision_trail",
    "guard_report",
    "match_violations",
]
