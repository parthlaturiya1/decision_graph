"""Tests for P4 CLI (dg), exit codes, JSON output, and Relate MCP stdio integration."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from decisiongraph.cli import (
    EXIT_GUARD_BLOCK,
    EXIT_NOT_FOUND,
    EXIT_OK,
    EXIT_RUNTIME,
    EXIT_USAGE,
    main,
)
from decisiongraph.ingest import ingest_fixture

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = REPO_ROOT / "data" / "fixture" / "tidewater"


@pytest.fixture(scope="module")
def cli_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not (FIXTURE_DIR / "AGENTS.md").exists():
        subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "build_fixture.py"), "--output", str(FIXTURE_DIR)],
            check=True,
        )
    db_path = tmp_path_factory.mktemp("p4_cli") / "decisiongraph.rl"
    ingest_fixture(FIXTURE_DIR, db_path)
    return db_path


def test_cli_brief_and_history_and_search_json(cli_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["brief", "src/tidewater/auth/session_store.py", "--db", str(cli_db), "--json"])
    assert rc == EXIT_OK
    brief_out = json.loads(capsys.readouterr().out)
    assert brief_out["owners"] == ["Maya"]
    assert [d["id"] for d in brief_out["active_decisions"]] == ["D-005", "D-014", "D-018"]

    rc_hist = main(["history", "--component", "checkout", "--db", str(cli_db), "--json"])
    assert rc_hist == EXIT_OK
    hist_out = json.loads(capsys.readouterr().out)
    assert hist_out["history"][0]["new_id"] == "D-012"
    assert hist_out["history"][0]["old_id"] == "D-003"

    rc_search = main(["search", "Redis", "--db", str(cli_db), "--json"])
    assert rc_search == EXIT_OK
    search_out = json.loads(capsys.readouterr().out)
    assert {"D-014", "D-021"}.issubset({r["id"] for r in search_out["results"]})


def test_cli_guard_block_allow_and_usage_errors(
    cli_db: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    redis_diff = (
        "diff --git a/src/tidewater/auth/session_store.py b/src/tidewater/auth/session_store.py\n"
        "--- a/src/tidewater/auth/session_store.py\n"
        "+++ b/src/tidewater/auth/session_store.py\n"
        "@@ -1,2 +1,3 @@\n"
        "+import redis\n"
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO(redis_diff))
    rc_block = main(["guard", "--diff", "-", "--db", str(cli_db), "--json"])
    assert rc_block == EXIT_GUARD_BLOCK
    payload = json.loads(capsys.readouterr().out)
    assert payload["verdict"] == "BLOCK"
    assert payload["violations"][0]["decision_id"] == "D-014"
    assert payload["violations"][0]["suggested_alternative"]["id"] == "D-018"

    cat_diff = tmp_path / "catalog.diff"
    cat_diff.write_text(
        "diff --git a/src/tidewater/catalog/read_through_cache.py b/src/tidewater/catalog/read_through_cache.py\n"
        "--- a/src/tidewater/catalog/read_through_cache.py\n"
        "+++ b/src/tidewater/catalog/read_through_cache.py\n"
        "@@ -1,2 +1,3 @@\n"
        "+import redis\n",
        encoding="utf-8",
    )
    rc_allow = main(["guard", "--diff", str(cat_diff), "--db", str(cli_db), "--json"])
    assert rc_allow == EXIT_OK
    allow_out = json.loads(capsys.readouterr().out)
    assert allow_out["verdict"] == "ALLOW"

    rc_bad = main(["guard", "--db", str(cli_db), "--json"])
    assert rc_bad == EXIT_USAGE
    assert "error" in json.loads(capsys.readouterr().out)


def test_cli_blast_health_and_ui_placeholder(cli_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc_blast = main(["blast", "D-009", "--db", str(cli_db), "--json"])
    assert rc_blast == EXIT_OK
    blast_out = json.loads(capsys.readouterr().out)
    assert blast_out["affected_owners"] == ["Alex", "Sam"]
    assert [t["id"] for t in blast_out["impacted_tasks"]] == ["T-31", "T-32", "T-35"]

    rc_missing = main(["blast", "D-999", "--db", str(cli_db), "--json"])
    assert rc_missing == EXIT_NOT_FOUND
    assert "not found" in json.loads(capsys.readouterr().out)["error"].lower()

    rc_health = main(["health", "--db", str(cli_db), "--json"])
    assert rc_health == EXIT_OK
    health_out = json.loads(capsys.readouterr().out)
    assert health_out["score"] == 55
    assert health_out["total_issues"] == 3

    rc_ui = main(["ui", "--db", str(cli_db), "--json"])
    assert rc_ui == EXIT_OK
    ui_out = json.loads(capsys.readouterr().out)
    assert ui_out["status"] == "ready"
    assert ui_out["url"].startswith("http://127.0.0.1:")


def test_relate_mcp_stdio_readonly_roundtrip(cli_db: Path) -> None:
    mcp_cfg = json.loads((REPO_ROOT / ".agents" / "mcp_config.json").read_text(encoding="utf-8"))
    srv = mcp_cfg["mcpServers"]["decisiongraph-relate"]
    assert srv["command"] == "relate"
    assert "--mcp" in srv["args"] and "stdio" in srv["args"] and "--read-only" in srv["args"]

    proc = subprocess.Popen(
        ["relate", "serve", "--database", str(cli_db), "--mcp", "stdio", "--read-only"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    reqs = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "1.0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "read_cypher",
                "arguments": {
                    "statement": "MATCH (d:Decision {id: 'D-014'}) RETURN d.id AS id, d.title AS title"
                },
            },
        },
    ]
    assert proc.stdin is not None
    for req in reqs:
        proc.stdin.write(json.dumps(req) + "\n")
    proc.stdin.flush()
    proc.stdin.close()
    out, _err = proc.communicate(timeout=15)
    assert proc.returncode == 0

    responses = [json.loads(line) for line in out.strip().splitlines() if line.strip()]
    tools = {t["name"] for t in responses[1]["result"]["tools"]}
    assert {"read_cypher", "get_schema"}.issubset(tools)
    tool_payload = json.loads(responses[2]["result"]["content"][0]["text"])
    assert tool_payload["rows"] == [{"id": "D-014", "title": "No Redis for session storage"}]


def test_cli_bootstrap_repo_and_install_hook(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = tmp_path / "real_repo"
    (repo / ".git" / "hooks").mkdir(parents=True)
    (repo / "src" / "payments").mkdir(parents=True)
    (repo / "docs" / "adr").mkdir(parents=True)
    (repo / "src" / "payments" / "stripe_client.py").write_text("def charge(): pass\n", encoding="utf-8")
    (repo / "docs" / "adr" / "ADR-001-payments.md").write_text(
        "# ADR-001: Standardize payments on Stripe\n\n"
        "**Status:** active\n"
        "**Forbid-Patterns:** paypal\n\n"
        "All checkout charges must route through our Stripe payment adapter for PCI auditability.\n",
        encoding="utf-8",
    )
    db_path = tmp_path / "real_repo.rl"

    assert main(["bootstrap-repo", "--repo", str(repo), "--db", str(db_path), "--owner", "Elena", "--json"]) == EXIT_OK
    boot_out = json.loads(capsys.readouterr().out)
    assert boot_out["adrs_ingested"] == 1
    assert boot_out["files"] >= 1

    # Guard must enforce bootstrapped rule even on a brand-new sibling file
    assert (
        main(["guard", "--db", str(db_path), "--file", "src/payments/legacy_paypal.py", "--plan", "import paypal", "--json"])
        == EXIT_GUARD_BLOCK
    )
    capsys.readouterr()

    # Initialize real git index in repo and verify `dg guard --staged` works end-to-end
    subprocess.run(["git", "-C", str(repo), "init", "--quiet"], check=True)
    staged_file = repo / "src" / "payments" / "checkout_paypal.py"
    staged_file.write_text("import paypal\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "src/payments/checkout_paypal.py"], check=True)
    assert main(["guard", "--staged", "--repo", str(repo), "--db", str(db_path), "--json"]) == EXIT_GUARD_BLOCK
    staged_res = json.loads(capsys.readouterr().out)
    assert staged_res["violations"][0]["decision_id"] == "D-001"

    assert main(["install-hook", "--repo", str(repo), "--db", str(db_path), "--json"]) == EXIT_OK
    hook_out = json.loads(capsys.readouterr().out)
    hook_text = Path(hook_out["hook_path"]).read_text(encoding="utf-8")
    assert "dg guard --staged" in hook_text

    # Re-installing over custom non-DG hook without --force fails; with --force succeeds
    Path(hook_out["hook_path"]).write_text("#!/bin/sh\necho custom\n", encoding="utf-8")
    assert main(["install-hook", "--repo", str(repo), "--db", str(db_path), "--json"]) == EXIT_RUNTIME
    capsys.readouterr()
    assert main(["install-hook", "--repo", str(repo), "--db", str(db_path), "--force", "--json"]) == EXIT_OK
