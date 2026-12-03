"""Deterministic graph queries for DecisionGraph (brief, blast, history, search).

All reasoning is deterministic Cypher + Python; no LLM is used here.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import PurePosixPath
from typing import Any

from decisiongraph.relate_client import RelateClient


class DecisionNotFoundError(ValueError):
    """Raised when a requested Decision ID does not exist in the graph."""


def normalize_repo_path(raw: str) -> str:
    """Normalize a repository-relative path (slashes, leading './', git diff a/ b/)."""
    path = raw.strip().replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    if path.startswith(("a/", "b/")):
        path = path[2:]
    return path


def resolve_file_components(
    client: RelateClient,
    normalized_paths: Sequence[str],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Map repo paths to Components, inheriting deepest unambiguous parent directories."""
    if not normalized_paths:
        return [], []

    file_rows = client.execute(
        "UNWIND $paths AS p "
        "MATCH (f:File {path: p})-[:PART_OF]->(c:Component) "
        "OPTIONAL MATCH (owner:Person)-[:OWNS]->(c) "
        "RETURN f.path AS path, c.name AS component, c.description AS comp_desc, "
        "collect(DISTINCT owner.name) AS owners "
        "ORDER BY path",
        {"paths": list(normalized_paths)},
    ).rows

    by_path: dict[str, dict[str, Any]] = {}
    for row in file_rows:
        p = str(row["path"])
        by_path[p] = {
            "path": p,
            "component": str(row["component"]),
            "comp_desc": str(row.get("comp_desc") or ""),
            "owners": sorted(str(o) for o in (row.get("owners") or []) if o),
            "inherited": False,
        }

    unmapped = [p for p in normalized_paths if p not in by_path]
    if unmapped:
        all_mapped = client.execute(
            "MATCH (f:File)-[:PART_OF]->(c:Component) "
            "OPTIONAL MATCH (owner:Person)-[:OWNS]->(c) "
            "RETURN f.path AS path, c.name AS component, c.description AS comp_desc, "
            "collect(DISTINCT owner.name) AS owners"
        ).rows

        dir_candidates: dict[str, dict[str, dict[str, Any]]] = {}
        for row in all_mapped:
            parent = PurePosixPath(str(row["path"])).parent.as_posix()
            if parent in {"", "."}:
                continue
            comp = str(row["component"])
            dir_candidates.setdefault(parent, {})[comp] = {
                "component": comp,
                "comp_desc": str(row.get("comp_desc") or ""),
                "owners": sorted(str(o) for o in (row.get("owners") or []) if o),
            }

        # Keep only directories that map unambiguously to a single Component.
        unique_dirs = {
            prefix: next(iter(comps.values()))
            for prefix, comps in dir_candidates.items()
            if len(comps) == 1
        }
        for path in unmapped:
            cur = PurePosixPath(path).parent
            while cur.as_posix() not in {"", "."}:
                prefix = cur.as_posix()
                if prefix in unique_dirs:
                    meta = unique_dirs[prefix]
                    by_path[path] = {
                        "path": path,
                        "component": meta["component"],
                        "comp_desc": meta["comp_desc"],
                        "owners": meta["owners"],
                        "inherited": True,
                        "inherited_from": prefix,
                    }
                    break
                cur = cur.parent

    resolved = [by_path[p] for p in sorted(by_path.keys())]
    still_unmapped = [p for p in normalized_paths if p not in by_path]
    return resolved, still_unmapped


def brief(client: RelateClient, paths: Sequence[str]) -> dict[str, Any]:
    """Return component context, active decisions with receipts, owners, and history for file paths."""
    normalized = sorted({normalize_repo_path(p) for p in paths if p and p.strip()})
    if not normalized:
        return {
            "files": [],
            "unmapped_files": [],
            "components": [],
            "owners": [],
            "active_decisions": [],
            "superseded_history": [],
            "stale_tasks": [],
        }

    file_rows, unmapped = resolve_file_components(client, normalized)

    comp_map: dict[str, dict[str, Any]] = {}
    all_owners: set[str] = set()
    files_out: list[dict[str, Any]] = []
    for row in file_rows:
        comp_name = str(row["component"])
        owners = sorted(str(o) for o in (row.get("owners") or []) if o)
        all_owners.update(owners)
        entry: dict[str, Any] = {"path": str(row["path"]), "component": comp_name, "owners": owners}
        if row.get("inherited"):
            entry["inherited_from"] = row.get("inherited_from")
        files_out.append(entry)
        if comp_name not in comp_map:
            comp_map[comp_name] = {
                "name": comp_name,
                "description": str(row.get("comp_desc") or ""),
                "owners": owners,
                "files": [],
            }
        comp_map[comp_name]["files"].append(str(row["path"]))

    component_names = sorted(comp_map.keys())
    if not component_names:
        return {
            "files": files_out,
            "unmapped_files": unmapped,
            "components": [],
            "owners": [],
            "active_decisions": [],
            "superseded_history": [],
            "stale_tasks": [],
        }

    dec_rows = client.execute(
        "UNWIND $components AS cname "
        "MATCH (d:Decision)-[:CONSTRAINS]->(c:Component {name: cname}) "
        "OPTIONAL MATCH (proposer:Person)-[:PROPOSED]->(d) "
        "OPTIONAL MATCH (d)-[:SUPPORTED_BY]->(e:Evidence)-[:FROM]->(s:Source) "
        "OPTIONAL MATCH (d)-[:SUPERSEDES]->(old:Decision) "
        "OPTIONAL MATCH (newer:Decision)-[:SUPERSEDES]->(d) "
        "OPTIONAL MATCH (d)-[:CONFLICTS_WITH]-(conf:Decision) "
        "RETURN d.id AS id, d.title AS title, d.rationale AS rationale, "
        "d.status AS status, d.decided_at AS decided_at, "
        "d.valid_from AS valid_from, d.valid_until AS valid_until, "
        "d.forbid_patterns AS forbid_patterns, d.alternative_to AS alternative_to, "
        "c.name AS component, "
        "collect(DISTINCT proposer.name) AS proposers, "
        "collect(DISTINCT CASE WHEN e IS NULL THEN NULL ELSE {id: e.id, quote: e.quote, span_start: e.span_start, span_end: e.span_end, source_id: s.id, source_type: s.type, source_ref: s.ref} END) AS evidence, "
        "collect(DISTINCT CASE WHEN old IS NULL THEN NULL ELSE {id: old.id, title: old.title} END) AS supersedes, "
        "collect(DISTINCT CASE WHEN newer IS NULL THEN NULL ELSE {id: newer.id, title: newer.title, rationale: newer.rationale} END) AS superseded_by, "
        "collect(DISTINCT conf.id) AS conflicts_with "
        "ORDER BY d.id",
        {"components": component_names},
    ).rows

    decisions_by_id: dict[str, dict[str, Any]] = {}
    for row in dec_rows:
        did = str(row["id"])
        comp = str(row["component"])
        if did not in decisions_by_id:
            ev_list = [e for e in (row.get("evidence") or []) if e is not None]
            sup_list = [x for x in (row.get("supersedes") or []) if x is not None]
            sup_by_list = [x for x in (row.get("superseded_by") or []) if x is not None]
            decisions_by_id[did] = {
                "id": did,
                "title": str(row["title"]),
                "rationale": str(row["rationale"]),
                "status": str(row["status"]),
                "decided_at": row["decided_at"],
                "valid_from": row["valid_from"],
                "valid_until": row["valid_until"],
                "forbid_patterns": list(row.get("forbid_patterns") or []),
                "alternative_to": row.get("alternative_to"),
                "components": [],
                "component_owners": [],
                "proposers": sorted(str(p) for p in (row.get("proposers") or []) if p),
                "evidence": sorted(ev_list, key=lambda x: str(x.get("id", ""))),
                "supersedes": sorted(sup_list, key=lambda x: str(x.get("id", ""))),
                "superseded_by": sorted(sup_by_list, key=lambda x: str(x.get("id", ""))),
                "conflicts_with": sorted(str(c) for c in (row.get("conflicts_with") or []) if c),
            }
        entry = decisions_by_id[did]
        if comp not in entry["components"]:
            entry["components"].append(comp)
            for ow in comp_map[comp]["owners"]:
                if ow not in entry["component_owners"]:
                    entry["component_owners"].append(ow)

    active_decisions: list[dict[str, Any]] = []
    superseded_history: list[dict[str, Any]] = []

    for dec in sorted(decisions_by_id.values(), key=lambda x: x["id"]):
        dec["components"].sort()
        dec["component_owners"].sort()
        if dec["status"] == "active":
            active_decisions.append(dec)
        elif dec["status"] == "superseded":
            replacement = dec["superseded_by"][0] if dec["superseded_by"] else None
            summary = (
                f"We used to do {dec['id']} ({dec['title']}) until {replacement['id']} "
                f"({replacement['title']}) because {replacement['rationale']}"
                if replacement
                else f"{dec['id']} ({dec['title']}) was superseded on {dec['valid_until']}."
            )
            superseded_history.append(
                {
                    "id": dec["id"],
                    "title": dec["title"],
                    "valid_until": dec["valid_until"],
                    "superseded_by": replacement,
                    "components": dec["components"],
                    "summary": summary,
                }
            )

    stale_rows = client.execute(
        "UNWIND $components AS cname "
        "MATCH (t:Task)-[:DEPENDS_ON]->(d:Decision {status: 'superseded'})-[:CONSTRAINS]->(:Component {name: cname}) "
        "OPTIONAL MATCH (t)-[:ASSIGNED_TO]->(p:Person) "
        "OPTIONAL MATCH (newer:Decision)-[:SUPERSEDES]->(d) "
        "RETURN DISTINCT t.id AS task_id, t.title AS task_title, d.id AS decision_id, "
        "newer.id AS replaced_by, p.name AS assignee "
        "ORDER BY t.id",
        {"components": component_names},
    ).rows

    return {
        "files": files_out,
        "unmapped_files": unmapped,
        "components": [comp_map[name] for name in component_names],
        "owners": sorted(all_owners),
        "active_decisions": active_decisions,
        "superseded_history": superseded_history,
        "stale_tasks": stale_rows,
    }


def blast(client: RelateClient, decision_id: str) -> dict[str, Any]:
    """Compute multi-hop blast radius for changing or superseding ``decision_id``."""
    dec_rows = client.execute(
        "MATCH (d:Decision {id: $id}) "
        "OPTIONAL MATCH (d)-[:SUPERSEDES]->(old:Decision) "
        "OPTIONAL MATCH (newer:Decision)-[:SUPERSEDES]->(d) "
        "RETURN d.id AS id, d.title AS title, d.status AS status, "
        "d.rationale AS rationale, d.valid_until AS valid_until, "
        "collect(DISTINCT old.id) AS supersedes, "
        "collect(DISTINCT newer.id) AS superseded_by",
        {"id": decision_id},
    ).rows
    if not dec_rows:
        raise DecisionNotFoundError(
            f"Decision '{decision_id}' not found. Run 'dg health' or check seeded decision IDs."
        )
    dec = dec_rows[0]

    comp_rows = client.execute(
        "MATCH (d:Decision {id: $id})-[:CONSTRAINS]->(c:Component) "
        "OPTIONAL MATCH (owner:Person)-[:OWNS]->(c) "
        "RETURN c.name AS component, collect(DISTINCT owner.name) AS owners "
        "ORDER BY component",
        {"id": decision_id},
    ).rows

    task_rows = client.execute(
        "MATCH (d:Decision {id: $id})<-[:DEPENDS_ON]-(t0:Task) "
        "OPTIONAL MATCH p=(t0)-[:BLOCKS*0..10]->(tn:Task) "
        "OPTIONAL MATCH (tn)-[:ASSIGNED_TO]->(ao:Person) "
        "RETURN t0.id AS root_task, "
        "CASE WHEN p IS NULL THEN [] ELSE [x IN nodes(p) | x.id] END AS chain, "
        "length(p) AS block_hops, "
        "tn.id AS task_id, tn.title AS task_title, tn.status AS task_status, "
        "ao.name AS owner "
        "ORDER BY block_hops, task_id",
        {"id": decision_id},
    ).rows

    components: list[dict[str, Any]] = []
    affected_owners: set[str] = set()
    for row in comp_rows:
        owners = sorted(str(o) for o in (row.get("owners") or []) if o)
        affected_owners.update(owners)
        components.append({"name": str(row["component"]), "owners": owners, "depth": 1})

    tasks_by_id: dict[str, dict[str, Any]] = {}
    chains: list[list[str]] = []
    stale_dependencies: list[dict[str, Any]] = []
    is_superseded = str(dec["status"]) == "superseded"

    for row in task_rows:
        tid = row.get("task_id")
        if not tid:
            continue
        tid_str = str(tid)
        block_hops = int(row["block_hops"] or 0)
        # Depth convention: 1 = constrained component, 2 = task depending on decision, 3+ = blocked tasks
        depth = 2 + block_hops
        owner = str(row["owner"]) if row.get("owner") else None
        if owner:
            affected_owners.add(owner)

        chain = [str(x) for x in (row.get("chain") or [])]
        if chain and chain not in chains:
            chains.append(chain)

        existing = tasks_by_id.get(tid_str)
        if existing is None or depth < existing["depth"]:
            tasks_by_id[tid_str] = {
                "id": tid_str,
                "title": str(row.get("task_title") or ""),
                "status": str(row.get("task_status") or ""),
                "depth": depth,
                "owner": owner,
                "depends_directly": block_hops == 0,
                "stale_dependency": is_superseded and block_hops == 0,
                "chain": [decision_id, *[c["name"] for c in components[:1]], *chain],
            }

    impacted_tasks = sorted(tasks_by_id.values(), key=lambda t: (t["depth"], t["id"]))
    for t in impacted_tasks:
        if t["stale_dependency"]:
            stale_dependencies.append(
                {
                    "task_id": t["id"],
                    "task_title": t["title"],
                    "decision_id": decision_id,
                    "superseded_by": sorted(str(x) for x in (dec.get("superseded_by") or []) if x),
                    "owner": t["owner"],
                }
            )

    return {
        "decision": {
            "id": str(dec["id"]),
            "title": str(dec["title"]),
            "status": str(dec["status"]),
            "rationale": str(dec["rationale"]),
            "valid_until": dec["valid_until"],
            "supersedes": sorted(str(x) for x in (dec.get("supersedes") or []) if x),
            "superseded_by": sorted(str(x) for x in (dec.get("superseded_by") or []) if x),
        },
        "components": components,
        "impacted_tasks": impacted_tasks,
        "affected_owners": sorted(affected_owners),
        "chains": chains,
        "stale_dependencies": stale_dependencies,
        "max_depth": max((t["depth"] for t in impacted_tasks), default=1 if components else 0),
    }


def history(
    client: RelateClient,
    *,
    component: str | None = None,
    decision_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return supersession history edges optionally filtered by component or decision ID."""
    rows = client.execute(
        "MATCH (new:Decision)-[:SUPERSEDES]->(old:Decision) "
        "OPTIONAL MATCH (old)-[:CONSTRAINS]->(c:Component) "
        "OPTIONAL MATCH (new)-[:CONSTRAINS]->(nc:Component) "
        "OPTIONAL MATCH (new)-[:SUPPORTED_BY]->(e:Evidence)-[:FROM]->(s:Source) "
        "RETURN new.id AS new_id, new.title AS new_title, new.rationale AS new_rationale, "
        "new.decided_at AS new_decided_at, old.id AS old_id, old.title AS old_title, "
        "old.valid_until AS old_valid_until, "
        "collect(DISTINCT COALESCE(c.name, nc.name)) AS components, "
        "collect(DISTINCT e.quote) AS quotes, "
        "collect(DISTINCT s.ref) AS source_refs "
        "ORDER BY new.decided_at, new.id",
    ).rows

    results: list[dict[str, Any]] = []
    for row in rows:
        comps = sorted(str(c) for c in (row.get("components") or []) if c)
        if component and component not in comps:
            continue
        if decision_id and decision_id not in {row["new_id"], row["old_id"]}:
            continue
        results.append(
            {
                "new_id": str(row["new_id"]),
                "new_title": str(row["new_title"]),
                "new_rationale": str(row["new_rationale"]),
                "decided_at": row["new_decided_at"],
                "old_id": str(row["old_id"]),
                "old_title": str(row["old_title"]),
                "old_valid_until": row["old_valid_until"],
                "components": comps,
                "quotes": [str(q) for q in (row.get("quotes") or []) if q],
                "source_refs": [str(r) for r in (row.get("source_refs") or []) if r],
            }
        )
    return results


def search_decisions(
    client: RelateClient,
    query_text: str,
    *,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Full-text search over Decision title & rationale combined with component/owner enrichment."""
    cleaned = query_text.strip()
    if not cleaned:
        return []
    rows = client.execute(
        "CALL db.index.fulltext.queryNodes('decision_ft', $q) YIELD node, score "
        "OPTIONAL MATCH (node)-[:CONSTRAINS]->(c:Component)<-[:OWNS]-(owner:Person) "
        "RETURN node.id AS id, node.title AS title, node.status AS status, "
        "score, collect(DISTINCT c.name) AS components, collect(DISTINCT owner.name) AS owners "
        "ORDER BY score DESC, id ASC LIMIT $limit",
        {"q": cleaned, "limit": max(1, limit)},
    ).rows
    return [
        {
            "id": str(r["id"]),
            "title": str(r["title"]),
            "status": str(r["status"]),
            "score": float(r["score"]),
            "components": sorted(str(c) for c in (r.get("components") or []) if c),
            "owners": sorted(str(o) for o in (r.get("owners") or []) if o),
        }
        for r in rows
    ]
