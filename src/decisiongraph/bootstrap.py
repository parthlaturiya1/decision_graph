"""Real-repository onboarding and pre-commit git hook installation for DecisionGraph."""

from __future__ import annotations

import os
import re
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from decisiongraph.relate_client import RelateClient
from decisiongraph.schema import (
    Component,
    Decision,
    DecisionStatus,
    Evidence,
    FileNode,
    Person,
    Source,
    SourceType,
    apply_schema,
    validate_evidence_quote,
)

_HOOK_MARKER = "# Managed by DecisionGraph (dg install-hook)"
_ADR_DIRS = ("docs/adr", "docs/adrs", "adr", "decisions")
_HEADING_RE = re.compile(r"^#\s+(?:(?P<did>D-\d+|ADR-\d+)\s*[:\-]\s*)?(?P<title>.+?)\s*$")
_STATUS_RE = re.compile(r"(?im)^\*{0,2}status\*{0,2}\s*:\s*(?P<status>active|superseded|proposed|rejected)")
_FORBID_RE = re.compile(r"(?im)^\*{0,2}forbid(?:_patterns|-patterns)?\*{0,2}\s*:\s*(?P<pats>.+)$")


def install_pre_commit_hook(
    repo_root: Path,
    *,
    db_path: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Install a ``.git/hooks/pre-commit`` script that runs ``dg guard`` on staged diffs."""
    root = Path(repo_root).resolve()
    git_dir = root / ".git"
    if not git_dir.exists():
        raise FileNotFoundError(f"Expected git repository at '{root}' (missing .git directory).")

    hooks_dir = git_dir / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook_path = hooks_dir / "pre-commit"

    target_db = db_path if db_path is not None else (root / "data" / "decisiongraph.rl")
    db_arg = str(target_db).replace("\\", "/")

    if hook_path.exists() and not force:
        existing = hook_path.read_text(encoding="utf-8", errors="ignore")
        if _HOOK_MARKER not in existing:
            raise FileExistsError(
                f"Existing pre-commit hook at '{hook_path}' was not created by DecisionGraph. Pass --force to overwrite."
            )

    script = (
        "#!/usr/bin/env sh\n"
        f"{_HOOK_MARKER}\n"
        "set -eu\n"
        f'DB_PATH="${{DG_DB:-{db_arg}}}"\n'
        'DIFF_CONTENT="$(git diff --cached --unified=3)"\n'
        'if [ -z "$DIFF_CONTENT" ]; then\n'
        "  exit 0\n"
        "fi\n"
        'if command -v dg >/dev/null 2>&1; then\n'
        '  printf "%s\\n" "$DIFF_CONTENT" | dg guard --db "$DB_PATH" --diff -\n'
        "else\n"
        '  printf "%s\\n" "$DIFF_CONTENT" | python -m decisiongraph.cli guard --db "$DB_PATH" --diff -\n'
        "fi\n"
    )
    hook_path.write_text(script, encoding="utf-8", newline="\n")
    try:
        mode = hook_path.stat().st_mode
        os.chmod(hook_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError:
        pass

    return {
        "installed": True,
        "hook_path": str(hook_path),
        "db_path": str(target_db),
    }


def _discover_repo_files(repo_root: Path) -> list[tuple[str, str]]:
    """Return ``(posix_rel_path, inferred_component)`` tuples for code files in ``repo_root``."""
    results: list[tuple[str, str]] = []
    skip_dirs = {".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache", ".ruff_cache", "data"}
    code_exts = {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".sql"}

    for path in sorted(repo_root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in code_exts:
            continue
        rel = path.relative_to(repo_root)
        parts = rel.parts
        if any(p in skip_dirs or p.startswith(".") for p in parts):
            continue
        if parts[0] == "src" and len(parts) >= 4:
            comp = parts[2]
        elif parts[0] == "src" and len(parts) == 3:
            comp = parts[1]
        elif len(parts) >= 2:
            comp = parts[0]
        else:
            comp = "core"
        results.append((rel.as_posix(), comp))
    return results


def _first_quote_paragraph(text: str) -> str:
    for block in re.split(r"\r?\n\r?\n+", text):
        cleaned = block.strip()
        if not cleaned or cleaned.startswith(("#", "**", "---", "```")):
            continue
        if cleaned.startswith(">"):
            cleaned = cleaned.lstrip("> ").strip()
        if len(cleaned) >= 12:
            return cleaned
    return text.strip().splitlines()[0].strip() if text.strip() else ""


def bootstrap_repo(
    repo_root: Path,
    db_path: Path,
    *,
    owner: str = "team",
) -> dict[str, Any]:
    """Scan a real repository's code files and Markdown ADRs into a Relate DecisionGraph store."""
    root = Path(repo_root).resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Repository directory '{root}' does not exist.")

    files = _discover_repo_files(root)
    components_set = {comp for _, comp in files} or {"core"}

    adr_files: list[Path] = []
    for rel_dir in _ADR_DIRS:
        candidate = root / rel_dir
        if candidate.is_dir():
            adr_files.extend(sorted(candidate.glob("*.md")))

    ts = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    decisions: list[Decision] = []
    sources: list[Source] = []
    evidence_rows: list[tuple[Decision, Evidence, Source, list[str]]] = []

    for idx, adr_path in enumerate(adr_files, start=1):
        text = adr_path.read_text(encoding="utf-8", errors="replace")
        if not text.strip():
            continue
        first_line = next((ln for ln in text.splitlines() if ln.strip()), adr_path.stem)
        m_head = _HEADING_RE.match(first_line)
        did = f"D-{idx:03d}"
        title = (m_head.group("title") if m_head else first_line).strip()[:120]
        m_status = _STATUS_RE.search(text)
        status = DecisionStatus(m_status.group("status").lower()) if m_status else DecisionStatus.ACTIVE

        forbid_patterns: list[str] = []
        m_forbid = _FORBID_RE.search(text)
        if m_forbid:
            forbid_patterns = [p.strip() for p in m_forbid.group("pats").split(",") if p.strip()]

        quote = _first_quote_paragraph(text)
        span_start, span_end = validate_evidence_quote(quote, text)

        rel_adr = adr_path.relative_to(root).as_posix()
        src = Source(id=f"ADR-{idx:03d}", type=SourceType.ADR, ref=rel_adr, text=text)
        dec = Decision(
            id=did,
            title=title,
            rationale=quote,
            status=status,
            decided_at=ts,
            valid_from=ts,
            forbid_patterns=forbid_patterns,
        )
        ev = Evidence(id=f"EV-{did}", quote=quote, span_start=span_start, span_end=span_end)

        matched_comps = sorted(c for c in components_set if re.search(rf"\b{re.escape(c)}\b", text, re.IGNORECASE))
        target_comps = matched_comps or [min(components_set)]
        decisions.append(dec)
        sources.append(src)
        evidence_rows.append((dec, ev, src, target_comps))

    with RelateClient(db_path) as client:
        apply_schema(client)
        person = Person(name=owner, role="maintainer")
        client.execute("MERGE (p:Person {name: $name}) SET p.role = $role", person.to_cypher_params())

        comp_items = [Component(name=c, description=f"Inferred component {c}").to_cypher_params() for c in sorted(components_set)]
        client.execute(
            "UNWIND $items AS row MERGE (c:Component {name: row.name}) SET c.description = row.description",
            {"items": comp_items},
        )
        client.execute(
            "UNWIND $comps AS cname MATCH (p:Person {name: $owner}) MATCH (c:Component {name: cname}) MERGE (p)-[:OWNS]->(c)",
            {"comps": sorted(components_set), "owner": owner},
        )

        if files:
            file_items = [FileNode(path=p, language=Path(p).suffix.lstrip(".")).to_cypher_params() for p, _ in files]
            part_items = [{"path": p, "component": c} for p, c in files]
            client.execute(
                "UNWIND $items AS row MERGE (f:File {path: row.path}) SET f.language = row.language",
                {"items": file_items},
            )
            client.execute(
                "UNWIND $items AS row MATCH (f:File {path: row.path}) MATCH (c:Component {name: row.component}) MERGE (f)-[:PART_OF]->(c)",
                {"items": part_items},
            )

        for dec, ev, src, comps in evidence_rows:
            client.execute(
                "MERGE (d:Decision {id: $id}) SET d.title = $title, d.rationale = $rationale, "
                "d.status = $status, d.decided_at = $decided_at, d.valid_from = $valid_from, "
                "d.valid_until = $valid_until, d.forbid_patterns = $forbid_patterns, "
                "d.alternative_to = $alternative_to",
                dec.to_cypher_params(),
            )
            client.execute(
                "MERGE (s:Source {id: $id}) SET s.type = $type, s.ref = $ref, s.text = $text",
                src.to_cypher_params(),
            )
            client.execute(
                "MERGE (e:Evidence {id: $id}) SET e.quote = $quote, e.span_start = $span_start, e.span_end = $span_end",
                ev.to_cypher_params(),
            )
            client.execute(
                "MATCH (d:Decision {id: $did}), (e:Evidence {id: $eid}), (s:Source {id: $sid}), (p:Person {name: $owner}) "
                "MERGE (d)-[:SUPPORTED_BY]->(e) MERGE (e)-[:FROM]->(s) MERGE (p)-[:PROPOSED]->(d)",
                {"did": dec.id, "eid": ev.id, "sid": src.id, "owner": owner},
            )
            client.execute(
                "UNWIND $comps AS cname MATCH (d:Decision {id: $did}), (c:Component {name: cname}) MERGE (d)-[:CONSTRAINS]->(c)",
                {"did": dec.id, "comps": comps},
            )

    return {
        "repo_root": str(root),
        "db_path": str(db_path),
        "components": len(components_set),
        "files": len(files),
        "adrs_ingested": len(decisions),
    }
