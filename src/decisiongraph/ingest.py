"""Deterministic ingestion of Tidewater git history, ADRs, PR comments, and tasks into Relate.

No LLM is used anywhere in this module. Every Evidence quote is strictly validated
as an exact verbatim substring of its Source text before any graph writes occur.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from decisiongraph.relate_client import RelateClient
from decisiongraph.schema import (
    CommitNode,
    Component,
    Decision,
    DecisionStatus,
    Evidence,
    FileNode,
    Person,
    ProvenanceError,
    Source,
    SourceType,
    Task,
    TaskStatus,
    apply_schema,
    validate_evidence_quote,
)

DEFAULT_FIXTURE_DIR = Path("data/fixture/tidewater")
DEFAULT_DB_PATH = Path("data/decisiongraph.rl")

_META_LINE_RE = re.compile(r"^- \*\*([A-Za-z0-9-]+):\*\*\s*(.+?)\s*$")
_DECISION_REF_RE = re.compile(r"\b(D-\d{3,})\b")


@dataclass(frozen=True)
class ParsedBundle:
    """Validated domain bundle ready for deterministic graph ingestion."""

    people: list[Person]
    owns_links: list[dict[str, str]]
    components: list[Component]
    files: list[FileNode]
    part_of_links: list[dict[str, str]]
    commits: list[CommitNode]
    touches_links: list[dict[str, str]]
    implements_links: list[dict[str, str]]
    decisions: list[Decision]
    sources: list[Source]
    evidence: list[Evidence]
    supported_by_links: list[dict[str, str]]
    from_links: list[dict[str, str]]
    constrains_links: list[dict[str, str]]
    proposed_links: list[dict[str, str]]
    supersedes_links: list[dict[str, str]]
    conflicts_links: list[dict[str, str]]
    tasks: list[Task]
    depends_on_links: list[dict[str, str]]
    blocks_links: list[dict[str, str]]
    assigned_to_links: list[dict[str, str]]


def _extract_section(markdown: str, heading: str) -> str:
    """Extract body text under a ``## <heading>`` markdown section."""
    pattern = re.compile(rf"^##\s+{re.escape(heading)}\s*$", re.MULTILINE)
    match = pattern.search(markdown)
    if not match:
        return ""
    rest = markdown[match.end() :]
    next_heading = re.search(r"^##\s+", rest, re.MULTILINE)
    section = rest[: next_heading.start()] if next_heading else rest
    return section.strip()


def _parse_list_value(raw: str) -> list[str]:
    text = raw.strip()
    if text in {"", "[]", "none", "null"}:
        return []
    if text.startswith("[") and text.endswith("]"):
        parsed = json.loads(text)
        return [str(x).strip() for x in parsed if str(x).strip()]
    return [part.strip() for part in text.split(",") if part.strip()]


def parse_adr_file(adr_path: Path, fixture_root: Path) -> dict[str, Any]:
    """Parse and validate a single ADR markdown file and its verbatim Evidence quote."""
    text = adr_path.read_text(encoding="utf-8")
    meta: dict[str, str] = {}
    for line in text.splitlines():
        m = _META_LINE_RE.match(line.strip())
        if m:
            meta[m.group(1)] = m.group(2).strip()

    decision_id = meta.get("Decision-ID", "")
    if not decision_id:
        raise ValueError(f"ADR file {adr_path} is missing '**Decision-ID:**'.")

    title_line = next(
        (ln.lstrip("#").strip() for ln in text.splitlines() if ln.startswith("# ")),
        decision_id,
    )
    # Strip leading "ADR-012: " prefix for concise Decision title if present
    title = title_line.split(":", 1)[1].strip() if ":" in title_line else title_line

    rationale = _extract_section(text, "Decision")
    if not rationale:
        raise ValueError(f"ADR file {adr_path} is missing a '## Decision' section.")

    valid_until_raw = meta.get("Valid-Until", "null")
    valid_until = None if valid_until_raw in {"", "null", "None"} else valid_until_raw
    forbid_patterns = tuple(_parse_list_value(meta.get("Forbid-Patterns", "[]")))
    alternative_to = meta.get("Alternative-To") or None

    decision = Decision(
        id=decision_id,
        title=title,
        rationale=rationale,
        status=DecisionStatus(meta["Status"]),
        decided_at=meta["Decided-At"],
        valid_from=meta["Valid-From"],
        valid_until=valid_until,
        forbid_patterns=forbid_patterns,
        alternative_to=alternative_to,
    )

    rel_ref = adr_path.relative_to(fixture_root).as_posix()
    source_id = adr_path.stem.split("-")[0] + "-" + adr_path.stem.split("-")[1]
    # Validate and index against the ADR body prior to "## Evidence Quote" so
    # a fabricated quote line can never trivially match itself in Source.text.
    source_body = text.split("## Evidence Quote", 1)[0].rstrip()
    source = Source(id=source_id, type=SourceType.ADR, ref=rel_ref, text=source_body)

    evidence_mode = meta.get("Evidence-Mode", "").lower()
    quote_section = _extract_section(text, "Evidence Quote")
    quote_lines = [
        ln[1:].lstrip() if ln.startswith(">") else ln
        for ln in quote_section.splitlines()
        if ln.strip()
    ]
    quote = " ".join(quote_lines).strip()

    evidence: Evidence | None = None
    if evidence_mode == "none":
        if quote:
            raise ProvenanceError(
                f"{adr_path}: Evidence-Mode is 'none' but an Evidence Quote was provided."
            )
    else:
        if not quote:
            raise ProvenanceError(
                f"{adr_path}: Decision {decision.id} requires a verbatim '## Evidence Quote' "
                "(or explicit '**Evidence-Mode:** none')."
            )
        span_start, span_end = validate_evidence_quote(quote, source.text)
        evidence = Evidence(
            id=f"EV-{decision.id}",
            quote=quote,
            span_start=span_start,
            span_end=span_end,
        )

    return {
        "decision": decision,
        "source": source,
        "evidence": evidence,
        "components": _parse_list_value(meta.get("Components", "")),
        "proposed_by": meta.get("Proposed-By", ""),
        "supersedes": _parse_list_value(meta.get("Supersedes", "")),
        "conflicts_with": _parse_list_value(meta.get("Conflicts-With", "")),
    }


def parse_git_history(
    repo_dir: Path,
    tracked_files: set[str],
) -> tuple[list[CommitNode], list[dict[str, str]], list[dict[str, str]]]:
    """Parse git commits, touched tracked files, and implemented Decision refs."""
    if not (repo_dir / ".git").exists():
        raise FileNotFoundError(
            f"Expected git repository at '{repo_dir}'. Run scripts/build_fixture.py first."
        )

    proc = subprocess.run(
        [
            "git",
            "-C",
            str(repo_dir),
            "log",
            "--reverse",
            "--name-only",
            "--format====COMMIT===%n%H%x09%an%x09%aI%x09%s",
        ],
        capture_output=True,
        text=True,
        check=False,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"git log failed in '{repo_dir}' (exit {proc.returncode}): {proc.stderr or proc.stdout}"
        )

    commits: list[CommitNode] = []
    touches_links: list[dict[str, str]] = []
    implements_links: list[dict[str, str]] = []

    blocks = [blk.strip() for blk in proc.stdout.split("===COMMIT===") if blk.strip()]
    for blk in blocks:
        lines = blk.splitlines()
        header_parts = lines[0].split("\t")
        if len(header_parts) != 4:
            raise ValueError(f"Unexpected git log header line: {lines[0]!r}")
        sha, author, authored_at, message = header_parts
        commits.append(
            CommitNode(sha=sha, message=message, author=author, authored_at=authored_at)
        )

        for raw_path in lines[1:]:
            rel_path = raw_path.strip().replace("\\", "/")
            if rel_path and rel_path in tracked_files:
                touches_links.append({"sha": sha, "path": rel_path})

        for decision_id in sorted(set(_DECISION_REF_RE.findall(message))):
            implements_links.append({"sha": sha, "decision_id": decision_id})

    return commits, touches_links, implements_links


def load_fixture_bundle(fixture_dir: Path) -> ParsedBundle:
    """Parse and strictly validate all Tidewater fixture inputs before writing."""
    fixture_dir = Path(fixture_dir)
    docs_dir = fixture_dir / "docs"
    ownership_path = docs_dir / "ownership.json"
    pr_path = docs_dir / "pr_comments.json"
    tasks_path = docs_dir / "tasks.json"
    adr_dir = docs_dir / "adr"

    for required in (ownership_path, pr_path, tasks_path, adr_dir):
        if not required.exists():
            raise FileNotFoundError(
                f"Missing fixture input '{required}'. Run scripts/build_fixture.py first."
            )

    ownership = json.loads(ownership_path.read_text(encoding="utf-8"))
    pr_data = json.loads(pr_path.read_text(encoding="utf-8"))
    tasks_data = json.loads(tasks_path.read_text(encoding="utf-8"))

    people: list[Person] = []
    owns_links: list[dict[str, str]] = []
    for p in sorted(ownership["people"], key=lambda x: x["name"]):
        person = Person(name=p["name"], email=p.get("email", ""), role=p.get("role", "engineer"))
        people.append(person)
        for comp in sorted(p.get("owns", [])):
            owns_links.append({"person": person.name, "component": comp})

    components = [
        Component(name=c["name"], description=c.get("description", ""))
        for c in sorted(ownership["components"], key=lambda x: x["name"])
    ]

    files: list[FileNode] = []
    part_of_links: list[dict[str, str]] = []
    tracked_files: set[str] = set()
    for f in sorted(ownership["files"], key=lambda x: x["path"]):
        fnode = FileNode(path=f["path"], language=f.get("language", ""))
        files.append(fnode)
        tracked_files.add(fnode.path)
        part_of_links.append({"path": fnode.path, "component": f["component"]})

    decisions: list[Decision] = []
    sources: list[Source] = []
    evidence_list: list[Evidence] = []
    supported_by_links: list[dict[str, str]] = []
    from_links: list[dict[str, str]] = []
    constrains_links: list[dict[str, str]] = []
    proposed_links: list[dict[str, str]] = []
    supersedes_links: list[dict[str, str]] = []
    conflicts_links: list[dict[str, str]] = []

    # Parse ADRs deterministically
    for adr_path in sorted(adr_dir.glob("ADR-*.md")):
        parsed = parse_adr_file(adr_path, fixture_dir)
        d: Decision = parsed["decision"]
        s: Source = parsed["source"]
        ev: Evidence | None = parsed["evidence"]
        decisions.append(d)
        sources.append(s)
        if ev is not None:
            evidence_list.append(ev)
            supported_by_links.append({"decision_id": d.id, "evidence_id": ev.id})
            from_links.append({"evidence_id": ev.id, "source_id": s.id})
        for comp in parsed["components"]:
            constrains_links.append({"decision_id": d.id, "component": comp})
        if parsed["proposed_by"]:
            proposed_links.append({"person": parsed["proposed_by"], "decision_id": d.id})
        for target_id in parsed["supersedes"]:
            supersedes_links.append({"new_id": d.id, "old_id": target_id})
        for other_id in parsed["conflicts_with"]:
            conflicts_links.append({"left_id": d.id, "right_id": other_id})

    # Parse PR comments & PR-backed decisions (such as D-014)
    for pr in sorted(pr_data.get("pull_requests", []), key=lambda x: x["source_id"]):
        src = Source(
            id=pr["source_id"],
            type=SourceType.PR,
            ref=pr["ref"],
            text=pr["text"],
        )
        sources.append(src)
        decision_id = pr.get("decision_id")
        if decision_id:
            quote = pr.get("quote", "")
            span_start, span_end = validate_evidence_quote(quote, src.text)
            dec = Decision(
                id=decision_id,
                title=pr["decision_title"],
                rationale=pr["decision_rationale"],
                status=DecisionStatus(pr.get("status", "active")),
                decided_at=pr["decided_at"],
                valid_from=pr.get("valid_from", pr["decided_at"]),
                valid_until=pr.get("valid_until"),
                forbid_patterns=tuple(pr.get("forbid_patterns", [])),
                alternative_to=pr.get("alternative_to"),
            )
            ev = Evidence(
                id=f"EV-{dec.id}",
                quote=quote,
                span_start=span_start,
                span_end=span_end,
            )
            decisions.append(dec)
            evidence_list.append(ev)
            supported_by_links.append({"decision_id": dec.id, "evidence_id": ev.id})
            from_links.append({"evidence_id": ev.id, "source_id": src.id})
            if pr.get("component"):
                constrains_links.append({"decision_id": dec.id, "component": pr["component"]})
            if pr.get("author"):
                proposed_links.append({"person": pr["author"], "decision_id": dec.id})

    known_decision_ids = {d.id for d in decisions}
    commits, touches_links, raw_implements = parse_git_history(fixture_dir, tracked_files)
    implements_links = [
        link for link in raw_implements if link["decision_id"] in known_decision_ids
    ]

    # Parse Tasks
    tasks: list[Task] = []
    depends_on_links: list[dict[str, str]] = []
    blocks_links: list[dict[str, str]] = []
    assigned_to_links: list[dict[str, str]] = []
    for t in sorted(tasks_data.get("tasks", []), key=lambda x: x["id"]):
        task = Task(
            id=t["id"],
            title=t["title"],
            status=TaskStatus(t.get("status", "open")),
            description=t.get("description", ""),
        )
        tasks.append(task)
        for dep_id in sorted(t.get("depends_on", [])):
            depends_on_links.append({"task_id": task.id, "decision_id": dep_id})
        for blocked_id in sorted(t.get("blocks", [])):
            blocks_links.append({"blocker_id": task.id, "blocked_id": blocked_id})
        if t.get("assigned_to"):
            assigned_to_links.append({"task_id": task.id, "person": t["assigned_to"]})

    decisions.sort(key=lambda d: d.id)
    sources.sort(key=lambda s: s.id)
    evidence_list.sort(key=lambda e: e.id)

    return ParsedBundle(
        people=people,
        owns_links=owns_links,
        components=components,
        files=files,
        part_of_links=part_of_links,
        commits=commits,
        touches_links=touches_links,
        implements_links=implements_links,
        decisions=decisions,
        sources=sources,
        evidence=evidence_list,
        supported_by_links=supported_by_links,
        from_links=from_links,
        constrains_links=constrains_links,
        proposed_links=proposed_links,
        supersedes_links=supersedes_links,
        conflicts_links=conflicts_links,
        tasks=tasks,
        depends_on_links=depends_on_links,
        blocks_links=blocks_links,
        assigned_to_links=assigned_to_links,
    )


def ingest_bundle(bundle: ParsedBundle, client: RelateClient) -> dict[str, Any]:
    """Idempotently write a validated :class:`ParsedBundle` into Relate."""
    apply_schema(client)

    client.execute(
        "UNWIND $items AS row "
        "MERGE (p:Person {name: row.name}) "
        "SET p.email = row.email, p.role = row.role",
        {"items": [p.to_props() for p in bundle.people]},
    )
    client.execute(
        "UNWIND $items AS row "
        "MERGE (c:Component {name: row.name}) "
        "SET c.description = row.description",
        {"items": [c.to_props() for c in bundle.components]},
    )
    client.execute(
        "UNWIND $items AS row "
        "MATCH (p:Person {name: row.person}) "
        "MATCH (c:Component {name: row.component}) "
        "MERGE (p)-[:OWNS]->(c)",
        {"items": bundle.owns_links},
    )
    client.execute(
        "UNWIND $items AS row "
        "MERGE (f:File {path: row.path}) "
        "SET f.language = row.language",
        {"items": [f.to_props() for f in bundle.files]},
    )
    client.execute(
        "UNWIND $items AS row "
        "MATCH (f:File {path: row.path}) "
        "MATCH (c:Component {name: row.component}) "
        "MERGE (f)-[:PART_OF]->(c)",
        {"items": bundle.part_of_links},
    )
    client.execute(
        "UNWIND $items AS row "
        "MERGE (cm:Commit {sha: row.sha}) "
        "SET cm.message = row.message, cm.author = row.author, cm.authored_at = row.authored_at",
        {"items": [cm.to_props() for cm in bundle.commits]},
    )
    client.execute(
        "UNWIND $items AS row "
        "MERGE (s:Source {id: row.id}) "
        "SET s.type = row.type, s.ref = row.ref, s.text = row.text",
        {"items": [s.to_props() for s in bundle.sources]},
    )
    client.execute(
        "UNWIND $items AS row "
        "MERGE (d:Decision {id: row.id}) "
        "SET d.title = row.title, "
        "    d.rationale = row.rationale, "
        "    d.status = row.status, "
        "    d.decided_at = row.decided_at, "
        "    d.valid_from = row.valid_from, "
        "    d.valid_until = row.valid_until, "
        "    d.forbid_patterns = row.forbid_patterns, "
        "    d.alternative_to = row.alternative_to",
        {"items": [d.to_props() for d in bundle.decisions]},
    )
    client.execute(
        "UNWIND $items AS row "
        "MERGE (e:Evidence {id: row.id}) "
        "SET e.quote = row.quote, e.span_start = row.span_start, e.span_end = row.span_end",
        {"items": [e.to_props() for e in bundle.evidence]},
    )
    client.execute(
        "UNWIND $items AS row "
        "MERGE (t:Task {id: row.id}) "
        "SET t.title = row.title, t.status = row.status, t.description = row.description",
        {"items": [t.to_props() for t in bundle.tasks]},
    )

    # Relationships (all idempotent via MERGE)
    rel_batches: list[tuple[str, list[dict[str, str]]]] = [
        (
            "UNWIND $items AS row MATCH (cm:Commit {sha: row.sha}) MATCH (f:File {path: row.path}) MERGE (cm)-[:TOUCHES]->(f)",
            bundle.touches_links,
        ),
        (
            "UNWIND $items AS row MATCH (cm:Commit {sha: row.sha}) MATCH (d:Decision {id: row.decision_id}) MERGE (cm)-[:IMPLEMENTS]->(d)",
            bundle.implements_links,
        ),
        (
            "UNWIND $items AS row MATCH (d:Decision {id: row.decision_id}) MATCH (c:Component {name: row.component}) MERGE (d)-[:CONSTRAINS]->(c)",
            bundle.constrains_links,
        ),
        (
            "UNWIND $items AS row MATCH (p:Person {name: row.person}) MATCH (d:Decision {id: row.decision_id}) MERGE (p)-[:PROPOSED]->(d)",
            bundle.proposed_links,
        ),
        (
            "UNWIND $items AS row MATCH (d:Decision {id: row.decision_id}) MATCH (e:Evidence {id: row.evidence_id}) MERGE (d)-[:SUPPORTED_BY]->(e)",
            bundle.supported_by_links,
        ),
        (
            "UNWIND $items AS row MATCH (e:Evidence {id: row.evidence_id}) MATCH (s:Source {id: row.source_id}) MERGE (e)-[:FROM]->(s)",
            bundle.from_links,
        ),
        (
            "UNWIND $items AS row MATCH (dnew:Decision {id: row.new_id}) MATCH (dold:Decision {id: row.old_id}) MERGE (dnew)-[:SUPERSEDES]->(dold)",
            bundle.supersedes_links,
        ),
        (
            "UNWIND $items AS row MATCH (dl:Decision {id: row.left_id}) MATCH (dr:Decision {id: row.right_id}) MERGE (dl)-[:CONFLICTS_WITH]->(dr)",
            bundle.conflicts_links,
        ),
        (
            "UNWIND $items AS row MATCH (t:Task {id: row.task_id}) MATCH (d:Decision {id: row.decision_id}) MERGE (t)-[:DEPENDS_ON]->(d)",
            bundle.depends_on_links,
        ),
        (
            "UNWIND $items AS row MATCH (tb:Task {id: row.blocker_id}) MATCH (tx:Task {id: row.blocked_id}) MERGE (tb)-[:BLOCKS]->(tx)",
            bundle.blocks_links,
        ),
        (
            "UNWIND $items AS row MATCH (t:Task {id: row.task_id}) MATCH (p:Person {name: row.person}) MERGE (t)-[:ASSIGNED_TO]->(p)",
            bundle.assigned_to_links,
        ),
    ]

    for cypher, items in rel_batches:
        if items:
            client.execute(cypher, {"items": items})

    return summarize_graph(client)


def summarize_graph(client: RelateClient) -> dict[str, Any]:
    """Query exact node and relationship counts from Relate."""
    totals = client.execute(
        "MATCH (n) WITH count(n) AS nodes "
        "OPTIONAL MATCH ()-[r]->() "
        "RETURN nodes, count(r) AS rels"
    ).single()
    label_rows = client.execute(
        "MATCH (n) UNWIND labels(n) AS label "
        "RETURN label, count(*) AS count ORDER BY label"
    ).rows
    rel_rows = client.execute(
        "MATCH ()-[r]->() RETURN type(r) AS rel_type, count(*) AS count ORDER BY rel_type"
    ).rows
    return {
        "backend": client.backend,
        "nodes": int(totals["nodes"]),
        "rels": int(totals["rels"]),
        "labels": {str(r["label"]): int(r["count"]) for r in label_rows},
        "rel_types": {str(r["rel_type"]): int(r["count"]) for r in rel_rows},
    }


def ingest_fixture(fixture_dir: Path, db_path: Path, *, reset_db: bool = False) -> dict[str, Any]:
    """Validate and ingest ``fixture_dir`` into ``db_path``."""
    bundle = load_fixture_bundle(fixture_dir)
    if reset_db and db_path != Path(":memory:") and db_path.exists():
        db_path.unlink()

    with RelateClient(db_path) as client:
        summary = ingest_bundle(bundle, client)
    summary["db_path"] = str(db_path)
    summary["fixture_dir"] = str(fixture_dir)
    return summary


def seed_database(
    db_path: Path = DEFAULT_DB_PATH,
    fixture_dir: Path = DEFAULT_FIXTURE_DIR,
    *,
    rebuild_fixture: bool = False,
    reset_db: bool = False,
) -> dict[str, Any]:
    """Ensure the Tidewater fixture exists (or rebuild it) and ingest into ``db_path``."""
    if rebuild_fixture or not fixture_dir.exists():
        build_script = Path(__file__).resolve().parents[2] / "scripts" / "build_fixture.py"
        if not build_script.exists():
            raise FileNotFoundError(
                f"Cannot find fixture builder at '{build_script}' and '{fixture_dir}' does not exist."
            )
        proc = subprocess.run(
            [sys.executable, str(build_script), "--output", str(fixture_dir)],
            capture_output=True,
            text=True,
            check=False,
            encoding="utf-8",
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"build_fixture.py failed (exit {proc.returncode}): {proc.stderr or proc.stdout}"
            )

    return ingest_fixture(fixture_dir, db_path, reset_db=reset_db)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest Tidewater synthetic fixture into Relate.")
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE_DIR, help="Fixture directory.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH, help="Target .rl database path.")
    parser.add_argument("--rebuild-fixture", action="store_true", help="Rebuild fixture before ingesting.")
    parser.add_argument("--reset-db", action="store_true", help="Delete existing .rl store before seeding.")
    parser.add_argument("--json", action="store_true", help="Print JSON summary.")
    args = parser.parse_args()

    summary = seed_database(
        db_path=args.db,
        fixture_dir=args.fixture,
        rebuild_fixture=args.rebuild_fixture,
        reset_db=args.reset_db,
    )
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"Seeded {summary['db_path']} ({summary['nodes']} nodes, {summary['rels']} relationships, "
            f"backend={summary['backend']})"
        )


if __name__ == "__main__":
    main()
