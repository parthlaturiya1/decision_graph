"""DecisionGraph CLI (``dg``) — deterministic institutional memory for AI coding agents.

Every subcommand supports ``--json``, uses deterministic output ordering, and
exits with clear status codes:
  0  success (or guard ALLOW)
  1  runtime / store error
  2  CLI usage or input error
  3  guard BLOCK (policy violation with receipts)
  4  decision not found
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from decisiongraph.bootstrap import bootstrap_repo, install_pre_commit_hook
from decisiongraph.guard import guard
from decisiongraph.health import health
from decisiongraph.ingest import DEFAULT_DB_PATH, DEFAULT_FIXTURE_DIR, seed_database
from decisiongraph.queries import (
    DecisionNotFoundError,
    blast,
    brief,
    history,
    search_decisions,
)
from decisiongraph.relate_client import RelateClient, RelateClientError
from decisiongraph.schema import ProvenanceError
from decisiongraph.ui import serve_ui
from decisiongraph.writeback import (
    WritebackStateError,
    accept_decision,
    propose_decision,
    reject_decision,
)

EXIT_OK = 0
EXIT_RUNTIME = 1
EXIT_USAGE = 2
EXIT_GUARD_BLOCK = 3
EXIT_NOT_FOUND = 4
EXIT_PROVENANCE = 5
EXIT_CONFLICT_STATE = 6


def _default_db() -> Path:
    return Path(os.environ.get("DG_DB", str(DEFAULT_DB_PATH)))


def _add_common_flags(parser: argparse.ArgumentParser, *, include_db: bool = True) -> None:
    if include_db:
        parser.add_argument(
            "--db",
            type=Path,
            default=_default_db(),
            help="Path to Relate .rl database (default: data/decisiongraph.rl or $DG_DB).",
        )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )


def _emit_json(payload: dict[str, Any] | list[Any]) -> None:
    print(json.dumps(payload, indent=2))


def _emit_error(message: str, *, as_json: bool, code: int) -> int:
    if as_json:
        _emit_json({"error": message, "exit_code": code})
    else:
        print(f"Error: {message}", file=sys.stderr)
    return code


def _print_brief_human(res: dict[str, Any]) -> None:
    comps = res["components"]
    if not comps:
        print("No mapped components found for the provided file paths.")
        if res["unmapped_files"]:
            print(f"Unmapped files: {', '.join(res['unmapped_files'])}")
        return

    print("=== DecisionGraph Brief ===")
    print(f"Components: {', '.join(c['name'] for c in comps)}")
    print(f"Owners:     {', '.join(res['owners']) or 'none'}")
    if res["unmapped_files"]:
        print(f"Unmapped:   {', '.join(res['unmapped_files'])}")

    print(f"\nActive Decisions ({len(res['active_decisions'])}):")
    for dec in res["active_decisions"]:
        forbid = f" [forbids: {', '.join(dec['forbid_patterns'])}]" if dec["forbid_patterns"] else ""
        alt = f" [alternative to: {dec['alternative_to']}]" if dec.get("alternative_to") else ""
        print(f"  - {dec['id']}: {dec['title']}{forbid}{alt}")
        print(f"    Rationale: {dec['rationale']}")
        print(f"    Owners:    {', '.join(dec['component_owners']) or 'unowned'}")
        for ev in dec["evidence"]:
            print(f"    Receipt [{ev['source_ref']}]: \"{ev['quote']}\"")
        if not dec["evidence"]:
            print("    Receipt:   <MISSING EVIDENCE>")

    if res["superseded_history"]:
        print(f"\nSuperseded History ({len(res['superseded_history'])}):")
        for item in res["superseded_history"]:
            print(f"  - {item['summary']}")

    if res["stale_tasks"]:
        print(f"\nStale Tasks ({len(res['stale_tasks'])}):")
        for task in res["stale_tasks"]:
            print(
                f"  - {task['task_id']} ({task['task_title']}) depends on superseded "
                f"{task['decision_id']} -> replaced by {task['replaced_by'] or 'none'}"
            )


def _print_guard_human(res: dict[str, Any]) -> None:
    print(f"=== DecisionGraph Guard: {res['verdict']} ===")
    print(f"Touched files:      {', '.join(res['touched_files']) or 'none'}")
    print(f"Touched components: {', '.join(res['touched_components']) or 'none'}")
    if res["allowed"]:
        print("Result: No policy violations found.")
    else:
        print(f"\nViolations ({len(res['violations'])}):")
        for v in res["violations"]:
            if v["kind"] == "forbid_pattern":
                print(
                    f"  [BLOCKED] {v['decision_id']} ({v['decision_title']}) on "
                    f"{v['component']} ({v['file']})"
                )
                print(f"    Matched pattern: {v['pattern']!r} -> {v['matched_text']!r}")
            else:
                print(
                    f"  [BLOCKED] References superseded {v['decision_id']} ({v['decision_title']})"
                )
            print(f"    Owners: {', '.join(v['owners']) or 'unowned'}")
            for rc in v["receipts"]:
                print(f"    Receipt [{rc['source_ref']}]: \"{rc['quote']}\"")
            if v.get("suggested_alternative"):
                alt = v["suggested_alternative"]
                print(f"    Allowed alternative: {alt['id']} — {alt['title']}")

    if res["warnings"]:
        print(f"\nWarnings ({len(res['warnings'])}):")
        for w in res["warnings"]:
            print(
                f"  - Task {w['task_id']} ({w['task_title']}) on {w['component']} "
                f"still depends on superseded {w['superseded_decision_id']} "
                f"(replaced by {w['replaced_by'] or 'none'})"
            )


def _print_blast_human(res: dict[str, Any]) -> None:
    dec = res["decision"]
    print(f"=== Blast Radius: {dec['id']} ({dec['title']}) ===")
    print(f"Status:          {dec['status']}")
    print(
        "Components:      "
        + (", ".join(f"{c['name']} (owner: {', '.join(c['owners']) or 'none'})" for c in res["components"]) or "none")
    )
    print(f"Affected owners: {', '.join(res['affected_owners']) or 'none'}")
    print(f"Max hop depth:   {res['max_depth']}")

    print(f"\nImpacted Tasks ({len(res['impacted_tasks'])}):")
    for t in res["impacted_tasks"]:
        stale_tag = " [STALE]" if t["stale_dependency"] else ""
        print(
            f"  - Hop {t['depth']}: {t['id']} ({t['title']}) "
            f"[status={t['status']}, owner={t['owner'] or 'unassigned'}]{stale_tag}"
        )


def _print_health_human(res: dict[str, Any]) -> None:
    print(f"=== DecisionGraph Health: {res['score']}/100 ({res['status'].upper()}) ===")
    print(f"Total issues: {res['total_issues']}")
    pen = res.get("penalties", {})
    cnt = res.get("counts", {})
    terms = [
        f"-{pen[k]} ({cnt[k]} {k.replace('_', ' ')})"
        for k in ("evidence_gaps", "unowned_decisions", "circular_blocks", "stale_dependencies", "unresolved_conflicts")
        if pen.get(k, 0) > 0
    ]
    formula = " ".join(terms) if terms else "-0 (no penalties)"
    print(f"Calculation:  100 {formula} = {res['score']}/100")
    print("\nEvidence gaps:")
    for g in res["evidence_gaps"]:
        print(f"  - {g['id']}: {g['title']} (components: {', '.join(g['components']) or 'none'})")
    if not res["evidence_gaps"]:
        print("  - none")

    print("\nUnowned / orphan decisions:")
    for u in res["unowned_decisions"]:
        print(f"  - {u['id']}: {u['title']} ({u['reason']})")
    if not res["unowned_decisions"]:
        print("  - none")

    print("\nCircular BLOCKS:")
    for c in res["circular_blocks"]:
        print(f"  - {' -> '.join(c['cycle'])}")
    if not res["circular_blocks"]:
        print("  - none")

    print("\nStale task dependencies:")
    for s in res["stale_dependencies"]:
        print(
            f"  - {s['task_id']} ({s['task_title']}) depends on superseded "
            f"{s['decision_id']} (replaced by {s['replaced_by'] or 'none'})"
        )
    if not res["stale_dependencies"]:
        print("  - none")

    print("\nUnresolved conflicts:")
    for cf in res["unresolved_conflicts"]:
        print(
            f"  - {cf['left_id']} ({cf['left_title']}) CONFLICTS_WITH "
            f"{cf['right_id']} ({cf['right_title']})"
        )
    if not res["unresolved_conflicts"]:
        print("  - none")


def _cmd_seed(args: argparse.Namespace) -> int:
    summary = seed_database(
        db_path=args.db,
        fixture_dir=args.fixture,
        rebuild_fixture=args.rebuild_fixture,
        reset_db=args.reset_db,
    )
    if args.json:
        _emit_json(summary)
    else:
        print(
            f"Seeded {summary['db_path']} ({summary['nodes']} nodes, "
            f"{summary['rels']} relationships, backend={summary['backend']})"
        )
    return EXIT_OK


def _cmd_brief(args: argparse.Namespace) -> int:
    with RelateClient(args.db, read_only=True) as client:
        res = brief(client, args.paths)
    if args.json:
        _emit_json(res)
    else:
        _print_brief_human(res)
    return EXIT_OK


def _cmd_guard(args: argparse.Namespace) -> int:
    modes = sum([bool(args.diff), bool(args.plan), bool(args.staged)])
    if modes != 1:
        return _emit_error(
            "Pass exactly one of --diff <file|->, --plan <text>, or --staged.",
            as_json=args.json,
            code=EXIT_USAGE,
        )

    if args.staged:
        proc = subprocess.run(
            ["git", "-C", str(args.repo), "diff", "--cached", "--unified=3"],
            capture_output=True,
            text=True,
            check=False,
            encoding="utf-8",
        )
        if proc.returncode != 0:
            return _emit_error(
                f"git diff --cached failed in '{args.repo}': {proc.stderr or proc.stdout}",
                as_json=args.json,
                code=EXIT_RUNTIME,
            )
        content = proc.stdout
        if not content.strip():
            empty_res = {
                "allowed": True,
                "verdict": "ALLOW",
                "is_diff": True,
                "touched_files": [],
                "unmapped_files": [],
                "touched_components": [],
                "violations": [],
                "warnings": [],
            }
            if args.json:
                _emit_json(empty_res)
            else:
                _print_guard_human(empty_res)
            return EXIT_OK
    elif args.diff:
        if args.diff == "-":
            content = sys.stdin.read()
        else:
            diff_path = Path(args.diff)
            if not diff_path.is_file():
                return _emit_error(f"Diff file not found: '{diff_path}'.", as_json=args.json, code=EXIT_USAGE)
            content = diff_path.read_text(encoding="utf-8")
    else:
        content = args.plan

    with RelateClient(args.db, read_only=True) as client:
        res = guard(client, content, files=args.file)

    if args.json:
        _emit_json(res)
    else:
        _print_guard_human(res)
    return EXIT_OK if res["allowed"] else EXIT_GUARD_BLOCK


def _cmd_blast(args: argparse.Namespace) -> int:
    with RelateClient(args.db, read_only=True) as client:
        res = blast(client, args.decision_id)
    if args.json:
        _emit_json(res)
    else:
        _print_blast_human(res)
    return EXIT_OK


def _cmd_health(args: argparse.Namespace) -> int:
    with RelateClient(args.db, read_only=True) as client:
        res = health(client)
    if args.json:
        _emit_json(res)
    else:
        _print_health_human(res)
    return EXIT_OK


def _cmd_history(args: argparse.Namespace) -> int:
    with RelateClient(args.db, read_only=True) as client:
        items = history(client, component=args.component, decision_id=args.decision)
    if args.json:
        _emit_json({"history": items})
    else:
        if not items:
            print("No supersession history found.")
        for item in items:
            print(
                f"{item['new_id']} ({item['new_title']}) SUPERSEDES "
                f"{item['old_id']} ({item['old_title']}) on {', '.join(item['components'])}"
            )
    return EXIT_OK


def _cmd_search(args: argparse.Namespace) -> int:
    with RelateClient(args.db, read_only=True) as client:
        hits = search_decisions(client, args.query, limit=args.limit)
    if args.json:
        _emit_json({"query": args.query, "results": hits})
    else:
        if not hits:
            print("No matching decisions found.")
        for h in hits:
            print(
                f"{h['id']} [{h['status']}] {h['title']} "
                f"(components: {', '.join(h['components']) or 'none'}; score={h['score']:.3f})"
            )
    return EXIT_OK


def _cmd_propose(args: argparse.Namespace) -> int:
    if args.source_file and args.source_text:
        return _emit_error("Pass either --source-file or --source-text, not both.", as_json=args.json, code=EXIT_USAGE)
    if not args.source_file and not args.source_text:
        return _emit_error("One of --source-file or --source-text is required.", as_json=args.json, code=EXIT_USAGE)

    if args.source_file:
        src_path = Path(args.source_file)
        if not src_path.is_file():
            return _emit_error(f"Source file not found: '{src_path}'.", as_json=args.json, code=EXIT_USAGE)
        source_text = src_path.read_text(encoding="utf-8")
        source_ref = args.source_ref or src_path.as_posix()
    else:
        source_text = args.source_text
        source_ref = args.source_ref or args.source_id

    with RelateClient(args.db) as client:
        res = propose_decision(
            client,
            decision_id=args.id,
            title=args.title,
            rationale=args.rationale,
            components=args.component,
            quote=args.quote,
            source_id=args.source_id,
            source_type=args.source_type,
            source_ref=source_ref,
            source_text=source_text,
            proposer=args.proposer,
            proposer_type=args.proposer_type,
            proposer_model=args.proposer_model,
            forbid_patterns=args.forbid,
            supersedes=args.supersedes,
            alternative_to=args.alternative_to,
        )
    if args.json:
        _emit_json(res)
    else:
        print(
            f"Proposed {res['decision_id']} ({res['title']}) [status={res['status']}, "
            f"proposer={res['proposer_type']}:{res['proposer']}, span={res['span']}]"
        )
    return EXIT_OK


def _cmd_accept(args: argparse.Namespace) -> int:
    with RelateClient(args.db) as client:
        res = accept_decision(client, args.decision_id, supersedes=args.supersedes)
    if args.json:
        _emit_json(res)
    else:
        sup = f", superseded {res['superseded_id']}" if res.get("superseded_id") else ""
        print(f"Accepted {res['decision_id']} [status={res['status']}{sup}]")
    return EXIT_OK


def _cmd_reject(args: argparse.Namespace) -> int:
    with RelateClient(args.db) as client:
        res = reject_decision(client, args.decision_id, reason=args.reason)
    if args.json:
        _emit_json(res)
    else:
        print(f"Rejected {res['decision_id']} [status={res['status']}]")
    return EXIT_OK


def _cmd_bootstrap_repo(args: argparse.Namespace) -> int:
    res = bootstrap_repo(args.repo, args.db, owner=args.owner)
    if args.json:
        _emit_json(res)
    else:
        print(
            f"Bootstrapped {res['repo_root']} -> {res['db_path']} "
            f"({res['components']} components, {res['files']} files, {res['adrs_ingested']} ADRs)"
        )
    return EXIT_OK


def _cmd_install_hook(args: argparse.Namespace) -> int:
    res = install_pre_commit_hook(args.repo, db_path=args.db, force=args.force)
    if args.json:
        _emit_json(res)
    else:
        print(f"Installed DecisionGraph pre-commit hook at {res['hook_path']} (db={res['db_path']})")
    return EXIT_OK


def _cmd_ui(args: argparse.Namespace) -> int:
    if args.json:
        _emit_json(
            {
                "status": "ready",
                "url": f"http://{args.host}:{args.port}/",
                "db": str(args.db),
            }
        )
        return EXIT_OK
    if not Path(args.db).exists():
        return _emit_error(
            f"Relate store does not exist at '{args.db}'. Run 'dg seed' first.",
            as_json=False,
            code=EXIT_RUNTIME,
        )
    serve_ui(
        args.db,
        host=args.host,
        port=args.port,
        open_browser=not args.no_open,
    )
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dg",
        description="DecisionGraph CLI — institutional memory for AI coding agents.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_seed = sub.add_parser("seed", help="Seed Relate database from Tidewater fixture.")
    p_seed.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE_DIR, help="Fixture directory.")
    p_seed.add_argument("--rebuild-fixture", action="store_true", help="Rebuild synthetic fixture before ingest.")
    p_seed.add_argument("--reset-db", action="store_true", help="Delete existing .rl store before seeding.")
    _add_common_flags(p_seed)
    p_seed.set_defaults(func=_cmd_seed)

    p_brief = sub.add_parser("brief", help="Show active decisions, receipts, and history for file paths.")
    p_brief.add_argument("paths", nargs="+", help="Repository-relative file paths.")
    _add_common_flags(p_brief)
    p_brief.set_defaults(func=_cmd_brief)

    p_guard = sub.add_parser("guard", help="Check a unified diff or plan text against active/superseded decisions.")
    p_guard.add_argument("--diff", help="Path to unified diff file, or '-' for stdin.")
    p_guard.add_argument("--plan", help="Plain text plan to check.")
    p_guard.add_argument("--staged", action="store_true", help="Inspect git diff --cached directly in --repo.")
    p_guard.add_argument("--repo", type=Path, default=Path("."), help="Repository directory for --staged (default: '.').")
    p_guard.add_argument("--file", action="append", default=[], help="Explicit touched file path (repeatable).")
    _add_common_flags(p_guard)
    p_guard.set_defaults(func=_cmd_guard)

    p_blast = sub.add_parser("blast", help="Traverse multi-hop blast radius for a Decision ID.")
    p_blast.add_argument("decision_id", help="Decision ID (e.g. D-009).")
    _add_common_flags(p_blast)
    p_blast.set_defaults(func=_cmd_blast)

    p_health = sub.add_parser("health", help="Audit graph health (gaps, conflicts, cycles, stale deps).")
    _add_common_flags(p_health)
    p_health.set_defaults(func=_cmd_health)

    p_history = sub.add_parser("history", help="Show decision supersession history.")
    p_history.add_argument("--component", help="Filter by component name.")
    p_history.add_argument("--decision", help="Filter by decision ID.")
    _add_common_flags(p_history)
    p_history.set_defaults(func=_cmd_history)

    p_search = sub.add_parser("search", help="Full-text search over Decisions with graph enrichment.")
    p_search.add_argument("query", help="Search terms.")
    p_search.add_argument("--limit", type=int, default=10, help="Maximum hits.")
    _add_common_flags(p_search)
    p_search.set_defaults(func=_cmd_search)

    p_propose = sub.add_parser("propose", help="Propose a new Decision with verbatim Source quote.")
    p_propose.add_argument("--id", required=True, help="Decision ID (e.g. D-022).")
    p_propose.add_argument("--title", required=True, help="Short Decision title.")
    p_propose.add_argument("--rationale", required=True, help="Decision rationale.")
    p_propose.add_argument("--component", action="append", required=True, help="Constrained component (repeatable).")
    p_propose.add_argument("--quote", required=True, help="Exact verbatim substring from source.")
    p_propose.add_argument("--source-id", required=True, help="Source ID (e.g. ADR-022 or PR-170).")
    p_propose.add_argument("--source-type", default="adr", choices=["adr", "pr", "issue", "commit"], help="Source type.")
    p_propose.add_argument("--source-ref", default="", help="Source reference path or URL.")
    p_propose.add_argument("--source-file", help="Path to source text file.")
    p_propose.add_argument("--source-text", help="Inline source text.")
    p_propose.add_argument("--proposer", required=True, help="Proposing Person name or Agent ID.")
    p_propose.add_argument("--proposer-type", default="person", choices=["person", "agent"], help="Proposer entity type.")
    p_propose.add_argument("--proposer-model", default="", help="Optional model name when proposer-type=agent.")
    p_propose.add_argument("--forbid", action="append", default=[], help="Forbidden regex pattern (repeatable).")
    p_propose.add_argument("--supersedes", help="Optional old Decision ID to supersede upon accept.")
    p_propose.add_argument("--alternative-to", help="Optional Decision ID this offers an alternative for.")
    _add_common_flags(p_propose)
    p_propose.set_defaults(func=_cmd_propose)

    p_accept = sub.add_parser("accept", help="Accept a proposed Decision (and supersede old one in one tx).")
    p_accept.add_argument("decision_id", help="Proposed Decision ID to activate.")
    p_accept.add_argument("--supersedes", help="Override old Decision ID to supersede atomically.")
    _add_common_flags(p_accept)
    p_accept.set_defaults(func=_cmd_accept)

    p_reject = sub.add_parser("reject", help="Reject a proposed Decision without deleting history.")
    p_reject.add_argument("decision_id", help="Proposed Decision ID to reject.")
    p_reject.add_argument("--reason", default="", help="Optional rejection reason.")
    _add_common_flags(p_reject)
    p_reject.set_defaults(func=_cmd_reject)

    p_ui = sub.add_parser("ui", help="Launch local interactive 3D graph UI (offline, zero CDN).")
    p_ui.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1).")
    p_ui.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765).")
    p_ui.add_argument("--no-open", action="store_true", help="Do not automatically open browser.")
    _add_common_flags(p_ui)
    p_ui.set_defaults(func=_cmd_ui)

    p_boot = sub.add_parser("bootstrap-repo", help="Onboard an arbitrary Git/ADR repository into a Relate store.")
    p_boot.add_argument("--repo", type=Path, default=Path("."), help="Target repository directory.")
    p_boot.add_argument("--owner", default="team", help="Default owner assigned to inferred components.")
    _add_common_flags(p_boot)
    p_boot.set_defaults(func=_cmd_bootstrap_repo)

    p_hook = sub.add_parser("install-hook", help="Install .git/hooks/pre-commit running dg guard automatically.")
    p_hook.add_argument("--repo", type=Path, default=Path("."), help="Target git repository directory.")
    p_hook.add_argument("--force", action="store_true", help="Overwrite an existing non-DecisionGraph pre-commit hook.")
    _add_common_flags(p_hook)
    p_hook.set_defaults(func=_cmd_install_hook)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    as_json = bool(getattr(args, "json", False))
    try:
        return int(args.func(args))
    except ProvenanceError as exc:
        return _emit_error(str(exc), as_json=as_json, code=EXIT_PROVENANCE)
    except WritebackStateError as exc:
        return _emit_error(str(exc), as_json=as_json, code=EXIT_CONFLICT_STATE)
    except DecisionNotFoundError as exc:
        return _emit_error(str(exc), as_json=as_json, code=EXIT_NOT_FOUND)
    except (RelateClientError, FileNotFoundError, FileExistsError, ValueError) as exc:
        return _emit_error(str(exc), as_json=as_json, code=EXIT_RUNTIME)


if __name__ == "__main__":
    raise SystemExit(main())
