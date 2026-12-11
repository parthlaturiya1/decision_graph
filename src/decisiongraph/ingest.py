"""Ingest the Tidewater fixture into the Relate graph.

Deterministic, no LLM. Rebuilds ``data/decisiongraph.rl`` from scratch
(idempotent). Every Evidence quote is validated as a verbatim substring of
its Source text; ingestion fails loudly otherwise.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

from decisiongraph.relate_client import RelateClient
from decisiongraph.schema import CONSTRAINTS, INDEXES

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = ROOT / "data" / "fixture"
GIT_REPO = FIXTURE_DIR / "git-repo"
ADR_DIR = FIXTURE_DIR / "adrs"
PR_DIR = FIXTURE_DIR / "pr-comments"
STORE_PATH = ROOT / "data" / "decisiongraph-demo.rl"

BASE_DATE = datetime(2024, 1, 2, 10, 0, 0)

PEOPLE = [
    ("maya", "Maya", "auth-sessions"),
    ("alex", "Alex", "checkout"),
    ("priya", "Priya", "inventory"),
    ("sam", "Sam", "api-gateway"),
    ("jo", "Jo", "catalog"),
]
PEOPLE_BY_NAME = {name: pid for pid, name, _ in PEOPLE}

COMPONENTS = ["auth-sessions", "checkout", "inventory", "api-gateway", "catalog"]

DECISION_COMPONENTS = {
    "D-001": ["inventory", "checkout"],
    "D-005": ["auth-sessions"],
    "D-009": ["api-gateway"],
    "D-014": ["auth-sessions"],
    "D-018": ["auth-sessions"],
    "D-021": ["catalog"],
    "D-003": ["checkout"],
    "D-012": ["checkout"],
    "D-016": ["checkout"],
    "D-017": ["checkout"],
    "D-011": ["checkout"],
}

DECISION_STATUS = {
    "D-001": "active", "D-005": "active", "D-009": "active", "D-014": "active",
    "D-018": "active", "D-021": "active", "D-003": "superseded", "D-012": "active",
    "D-016": "active", "D-017": "active", "D-011": "active",
}

DECISION_FORBID = {
    "D-014": ["redis"],
    # D-017 forbids retries, which contradicts the still-active D-016.
    "D-017": ["auto.?retry", "retry.{0,15}payments?"],
}

DECIDED_AT = "2024-01-10T00:00:00"
TASKS = [
    {"id": "T-30", "title": "Investigate polling replacement",
     "depends_on_decision": "D-003", "blocks_task": None, "assigned_to": None},
    {"id": "T-31", "title": "Tune gateway limits",
     "depends_on_decision": "D-009", "blocks_task": "T-32", "assigned_to": None},
    {"id": "T-32", "title": "Load test checkout",
     "depends_on_decision": None, "blocks_task": "T-35", "assigned_to": None},
    {"id": "T-35", "title": "Launch promo traffic",
     "depends_on_decision": None, "blocks_task": None, "assigned_to": "alex"},
]

SUPERSEDES = [("D-012", "D-003")]  # D-012 supersedes D-003
CONFLICTS = [("D-016", "D-017"), ("D-017", "D-016")]


def _validate_quote(quote: str, text: str, source_id: str) -> None:
    if quote not in text:
        raise ValueError(
            f"Evidence for {source_id}: quote is not a verbatim substring of "
            f"source text. quote={quote!r}"
        )


def _run_git_log() -> list[dict]:
    proc = subprocess.run(
        ["git", "log", "--format=%H%x09%an%x09%ad%x09%s", "--date=iso"],
        cwd=GIT_REPO, capture_output=True, text=True, check=True,
    )
    commits = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        sha, author, date, message = line.split("\t", 3)
        commits.append({
            "sha": sha, "author": author, "date": date.strip(), "message": message,
        })
    return commits


def _run_git_paths(sha: str) -> list[str]:
    proc = subprocess.run(
        ["git", "show", "--format=", "--name-only", sha],
        cwd=GIT_REPO, capture_output=True, text=True, check=True,
    )
    return [line.strip().replace("\\", "/") for line in proc.stdout.splitlines() if line.strip()]


def _node(label: str, props: dict) -> tuple[str, dict]:
    keys = ", ".join(f"{k}: ${k}" for k in props)
    return f"CREATE (n:{label} {{{keys}}}) RETURN n.id AS id", props


def _rel(s_label: str, s_id: str, r_type: str, t_label: str, t_id: str) -> tuple[str, dict]:
    return (
        (
            f"MATCH (a:{s_label} {{id: $sid}}), (b:{t_label} {{id: $tid}}) "
            f"CREATE (a)-[r:{r_type}]->(b)"
        ),
        {"sid": s_id, "tid": t_id},
    )


def _run_in_chunks(client: RelateClient, statements: list[tuple[str, dict[str, Any] | None]],
                   chunk_size: int = 20) -> None:
    """Keep CLI arguments below Windows' process command-line limit."""
    for offset in range(0, len(statements), chunk_size):
        client.run_batch(statements[offset:offset + chunk_size])

def main(store_path: str | Path = STORE_PATH) -> None:
    store_path = Path(store_path)
    if store_path.exists():
        store_path.unlink()
    store_path.parent.mkdir(parents=True, exist_ok=True)

    client = RelateClient(store_path)

    node_statements: list[tuple[str, dict[str, Any] | None]] = []
    rel_statements: list[tuple[str, dict[str, Any] | None]] = []

    # Schema
    for stmt in CONSTRAINTS + INDEXES:
        node_statements.append((stmt, None))

    # People + components
    for pid, name, comp in PEOPLE:
        node_statements.append(
            _node("Person", {"id": pid, "name": name, "role": f"owner of {comp}"})
        )
    for comp in COMPONENTS:
        node_statements.append(_node("Component", {"id": comp, "name": comp}))
    node_statements.append(_node("Agent", {
        "id": "agent-codex", "name": "Synthetic coding agent",
    }))

    # Files
    file_counter = 0
    file_ids: dict[str, str] = {}
    for comp in COMPONENTS:
        for i in range(5):
            fid = f"f-{file_counter:03d}"
            file_ids[f"src/{comp}/module_{i}.py"] = fid
            node_statements.append(
                _node("File", {"id": fid, "path": f"src/{comp}/module_{i}.py"})
            )
            file_counter += 1
    for rel_path in ("README.md", "requirements.txt", "config.yml"):
        fid = f"f-{file_counter:03d}"
        file_ids[rel_path] = fid
        comp = "checkout" if rel_path == "README.md" else "api-gateway"
        node_statements.append(_node("File", {"id": fid, "path": rel_path}))
        file_counter += 1

    # Commits from git history
    commit_info: list[tuple[str, str, list[str], list[str]]] = []
    for commit in _run_git_log():
        msg = commit["message"]
        author_name = commit["author"].split()[-1] if commit["author"] else ""
        pid = PEOPLE_BY_NAME.get(author_name, "maya")
        cid = commit["sha"][:12]
        node_statements.append(_node("Commit", {
            "id": cid, "sha": commit["sha"], "message": msg, "authored_at": commit["date"],
        }))
        dids = [did for did in DECISION_COMPONENTS if did in msg]
        commit_info.append((cid, msg, dids, _run_git_paths(commit["sha"])))

    # Person -> OWNS -> Component
    for pid, name, comp in PEOPLE:
        rel_statements.append(_rel("Person", pid, "OWNS", "Component", comp))

    # Decisions
    title_map = {
        "D-001": "Postgres is the primary store",
        "D-005": "JWT with 15-minute expiry",
        "D-009": "Token-bucket rate limiting at the gateway",
        "D-014": "No Redis for session storage",
        "D-018": "In-process LRU cache allowed for auth lookups",
        "D-021": "Redis allowed for read-through catalog cache only",
        "D-003": "Poll for order status",
        "D-012": "Webhooks for order status",
        "D-016": "Retry failed payments 3 times",
        "D-017": "Never auto-retry payments",
        "D-011": "Adopt feature flags",
    }
    rationale_map = {
        "D-001": "ACID compliance and operational maturity.",
        "D-005": "Limit stolen-token abuse window.",
        "D-009": "Protect gateway from traffic spikes.",
        "D-014": "Redis outage; must not use for sessions.",
        "D-018": "Sanctioned alternative to Redis for auth lookups.",
        "D-021": "Catalog reads are cache-friendly.",
        "D-003": "Simple polling before webhooks.",
        "D-012": "More efficient than polling; replaces D-003.",
        "D-016": "Transient failures retried automatically.",
        "D-017": "Duplicate charges worse than transients.",
        "D-011": "Safer gradual rollouts.",
    }
    for did, comps in DECISION_COMPONENTS.items():
        node_statements.append(_node("Decision", {
            "id": did, "title": title_map[did], "rationale": rationale_map[did],
            "status": DECISION_STATUS[did],
            "decided_at": DECIDED_AT, "valid_from": DECIDED_AT,
            "valid_until": None,
            "forbid_patterns": DECISION_FORBID.get(did, []),
        }))
        for comp in comps:
            rel_statements.append(_rel("Decision", did, "CONSTRAINS", "Component", comp))

    proposers = {
        "D-001": "priya", "D-003": "alex", "D-005": "maya", "D-009": "sam",
        "D-011": "alex", "D-012": "alex", "D-014": "maya", "D-016": "alex",
        "D-017": "priya", "D-018": "maya", "D-021": "jo",
    }
    for did, pid in proposers.items():
        rel_statements.append(_rel("Person", pid, "PROPOSED", "Decision", did))

    # Supersession + conflicts
    for new_id, old_id in SUPERSEDES:
        rel_statements.append(_rel("Decision", new_id, "SUPERSEDES", "Decision", old_id))
    for a, b in CONFLICTS:
        rel_statements.append(_rel("Decision", a, "CONFLICTS_WITH", "Decision", b))

    # Evidence + Source from PR comments (verbatim-validated)
    for pr_path in sorted(PR_DIR.glob("*.json")):
        pc = json.loads(pr_path.read_text())
        quote = pc["quote"]
        body = pc["body"]
        _validate_quote(quote, body, pc["source_id"])
        node_statements.append(_node("Evidence", {
            "id": pc["source_id"], "quote": quote,
            "span_start": pc.get("span_start"), "span_end": pc.get("span_end"),
        }))
        node_statements.append(_node("Source", {
            "id": pc["source_id"], "type": pc["source_type"],
            "ref": pc["source_ref"], "text": body,
        }))
        rel_statements.append(_rel("Decision", pc["decision_id"], "SUPPORTED_BY", "Evidence", pc["source_id"]))
        rel_statements.append(_rel("Evidence", pc["source_id"], "FROM", "Source", pc["source_id"]))

    # ADR evidence fills the provenance trail for decisions without PR receipts.
    # D-011 is intentionally unsupported for the health-gap demonstration.
    for adr_path in sorted(ADR_DIR.glob("*.md")):
        text = adr_path.read_text(encoding="utf-8")
        decision_match = re.search(r"\*\*Decision ID:\*\*\s*(D-\d+)", text)
        if not decision_match:
            continue
        did = decision_match.group(1)
        if did == "D-011":
            continue
        decision_section = re.search(r"## Decision\s+(.+?)(?:\n## |\Z)", text, re.DOTALL)
        if not decision_section:
            raise ValueError(f"ADR {adr_path.name} has no Decision section")
        quote = decision_section.group(1).strip()
        _validate_quote(quote, text, f"ADR:{adr_path.name}")
        source_id = f"ADR-{did}"
        span_start = text.index(quote)
        node_statements.append(_node("Evidence", {
            "id": f"EV-{did}", "quote": quote,
            "span_start": span_start, "span_end": span_start + len(quote),
        }))
        node_statements.append(_node("Source", {
            "id": source_id, "type": "adr", "ref": f"adrs/{adr_path.name}", "text": text,
        }))
        rel_statements.append(_rel("Decision", did, "SUPPORTED_BY", "Evidence", f"EV-{did}"))
        rel_statements.append(_rel("Evidence", f"EV-{did}", "FROM", "Source", source_id))

    # Tasks
    for t in TASKS:
        node_statements.append(_node("Task", {
            "id": t["id"], "title": t["title"],
            "depends_on_decision": t["depends_on_decision"],
            "blocks_task": t["blocks_task"], "assigned_to": t["assigned_to"],
        }))
        if t["depends_on_decision"]:
            rel_statements.append(_rel("Task", t["id"], "DEPENDS_ON", "Decision", t["depends_on_decision"]))
        if t["blocks_task"]:
            rel_statements.append(_rel("Task", t["id"], "BLOCKS", "Task", t["blocks_task"]))
        if t["assigned_to"]:
            rel_statements.append(_rel("Task", t["id"], "ASSIGNED_TO", "Person", t["assigned_to"]))

    # File PART_OF + Commit TOUCHES/IMPLEMENTS
    for path, fid in file_ids.items():
        comp = path.split("/")[1] if path.startswith("src/") else ("checkout" if path == "README.md" else "api-gateway")
        rel_statements.append(_rel("File", fid, "PART_OF", "Component", comp))
    for cid, msg, dids, paths in commit_info:
        for path in paths:
            if path in file_ids:
                rel_statements.append(_rel("Commit", cid, "TOUCHES", "File", file_ids[path]))
        for did in dids:
            rel_statements.append(_rel("Commit", cid, "IMPLEMENTS", "Decision", did))

    # Execute: nodes/schema first, then relationships.
    _run_in_chunks(client, node_statements)
    _run_in_chunks(client, rel_statements)

    print(f"Ingested Tidewater fixture into {store_path}")


if __name__ == "__main__":
    main()
