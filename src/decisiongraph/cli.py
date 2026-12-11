"""Human-readable commands for the DecisionGraph synthetic demonstration."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from decisiongraph import decisions as decision_logic
from decisiongraph.relate_client import RelateClient, RelateError

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STORE = ROOT / "data" / "decisiongraph-demo.rl"


def _decisions(client: RelateClient, component: str) -> list[dict]:
    result = client.run_query(
        "MATCH (d:Decision)-[:CONSTRAINS]->(c:Component {id: $component}) "
        "WHERE d.status = 'active' "
        "OPTIONAL MATCH (d)-[:SUPPORTED_BY]->(e:Evidence)-[:FROM]->(s:Source) "
        "RETURN d.id AS id, d.title AS title, d.rationale AS rationale, "
        "d.forbid_patterns AS forbid_patterns, "
        "collect({quote: e.quote, source: s.ref}) AS receipts ORDER BY d.id",
        params={"component": component}, read_only=True,
    )
    return result.rows


def brief(client: RelateClient, component: str) -> int:
    rows = _decisions(client, component)
    print(f"Decision brief · {component} · {len(rows)} active decision(s)")
    if not rows:
        print("No active decisions found for this component.")
        return 0
    for row in rows:
        print(f"\n{row['id']}  {row['title']}\n  {row['rationale']}")
        receipts = [r for r in (row.get("receipts") or []) if r and r.get("quote")]
        if receipts:
            for receipt in receipts:
                print(f"  Receipt: “{receipt['quote']}” [{receipt.get('source') or 'source'}]")
        else:
            print("  Evidence gap: no source quote is attached.")
    return 0


def guard(client: RelateClient, component: str, plan: str) -> int:
    try:
        report = decision_logic.guard_report(client, component, plan)
    except ValueError as exc:
        print(f"Invalid stored guard pattern: {exc}", file=sys.stderr)
        return 2
    if report["verdict"] == "blocked":
        print(f"BLOCKED · plan conflicts with {len(report['matches'])} active decision(s)")
        for match in report["matches"]:
            decision = match["decision"]
            print(f"\n  {decision['id']} {decision['title']}: matched “{match['matched']}”")
            print(f"    Rationale: {decision.get('rationale') or 'none recorded'}")
            if match["owners"]:
                print(f"    Owner: {', '.join(match['owners'])}")
            for receipt in match["receipts"]:
                print(f"    Receipt: “{receipt['quote']}” [{receipt.get('source') or 'source'}]")
            if not match["receipts"]:
                print("    Evidence gap: no source quote is attached.")
            for older in match["supersedes"]:
                print(f"    Supersedes {older['id']} {older['title']}")
            for newer in match["superseded_by"]:
                print(f"    Superseded by {newer['id']} {newer['title']}")
            for conflict in match["conflicts"]:
                print(f"    Conflicts with {conflict['id']} {conflict['title']}")
        print("\nReview the linked decision receipts before implementation.")
        return 2
    print(f"CLEAR · no configured guard pattern matched for {component}.")
    print(f"Checked {report['checked']} active decision(s). "
          "This deterministic check covers stored forbid patterns only.")
    return 0


def health(client: RelateClient) -> int:
    decisions = client.run_query(
        "MATCH (d:Decision) RETURN count(d) AS count", read_only=True
    ).rows[0]["count"]
    gaps = client.run_query(
        "MATCH (d:Decision) WHERE NOT (d)-[:SUPPORTED_BY]->(:Evidence) "
        "RETURN collect(d.id) AS ids", read_only=True
    ).rows[0]["ids"]
    print("DecisionGraph health")
    print(f"  Decisions: {decisions}")
    print(f"  Evidence gaps: {', '.join(gaps or []) or 'none'}")
    print("  Fixture: synthetic Tidewater data")
    return 0


def blast(client: RelateClient, component: str) -> int:
    rows = client.run_query(
        "MATCH (d:Decision)-[:CONSTRAINS]->(c:Component {id: $component}) "
        "OPTIONAL MATCH (f:File)-[:PART_OF]->(c) "
        "OPTIONAL MATCH (commit:Commit)-[:TOUCHES]->(f) "
        "RETURN collect(DISTINCT {id: d.id, title: d.title, status: d.status}) AS decisions, "
        "collect(DISTINCT f.path) AS files, collect(DISTINCT commit.message) AS commits",
        params={"component": component}, read_only=True,
    ).rows
    if not rows:
        print(f"No graph impact found for {component}.")
        return 0
    result = rows[0]
    print(f"Impact view · {component}")
    for title, values in (("Decisions", result.get("decisions")),
                          ("Files", result.get("files")), ("Recent commit messages", result.get("commits"))):
        print(f"\n{title}:")
        for value in (values or [])[:12]:
            print(f"  {json.dumps(value, ensure_ascii=False)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="decisiongraph")
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("health", help="show fixture health and evidence gaps")
    p_brief = sub.add_parser("brief", help="list decisions and receipts for a component")
    p_brief.add_argument("--component", required=True)
    p_guard = sub.add_parser("guard", help="check a proposed plan against stored guard patterns")
    p_guard.add_argument("--component", required=True)
    p_guard.add_argument("--plan", required=True)
    p_blast = sub.add_parser("blast", help="show graph-linked component impact")
    p_blast.add_argument("--component", required=True)
    args = parser.parse_args(argv)
    if not args.store.exists():
        parser.error(f"store not found: {args.store}; run `make seed` first")
    client = RelateClient(args.store)
    try:
        if args.command == "health":
            return health(client)
        if args.command == "brief":
            return brief(client, args.component)
        if args.command == "guard":
            return guard(client, args.component, args.plan)
        if args.command == "blast":
            return blast(client, args.component)
    except (RelateError, KeyError, IndexError, TypeError) as exc:
        print(f"DecisionGraph error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
