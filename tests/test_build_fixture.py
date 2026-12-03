"""Tests for scripts/build_fixture.py deterministic Tidewater synthetic repo."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from decisiongraph.schema import validate_evidence_quote

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build_fixture.py"


def test_build_fixture_is_deterministic_and_complete(tmp_path: Path) -> None:
    out_a = tmp_path / "tidewater_a"
    out_b = tmp_path / "tidewater_b"

    proc_a = subprocess.run(
        [sys.executable, str(BUILD_SCRIPT), "--output", str(out_a)],
        capture_output=True,
        text=True,
        check=True,
    )
    proc_b = subprocess.run(
        [sys.executable, str(BUILD_SCRIPT), "--output", str(out_b)],
        capture_output=True,
        text=True,
        check=True,
    )

    summary_a = json.loads(proc_a.stdout)
    summary_b = json.loads(proc_b.stdout)

    assert summary_a["head_sha"] == summary_b["head_sha"]
    assert summary_a["commit_count"] == 40
    assert summary_a["file_count"] == 25
    assert summary_a["adr_count"] == 10

    # Verify git commit count matches
    git_count = subprocess.run(
        ["git", "-C", str(out_a), "rev-list", "--count", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert git_count == "40"

    # Verify PR comment quote for D-014 is a verbatim substring
    pr_data = json.loads((out_a / "docs" / "pr_comments.json").read_text(encoding="utf-8"))
    d014 = next(p for p in pr_data["pull_requests"] if p.get("decision_id") == "D-014")
    start, end = validate_evidence_quote(d014["quote"], d014["text"])
    assert d014["text"][start:end] == d014["quote"]

    # Verify ADR evidence quotes are verbatim substrings (except D-011 intentional gap)
    for adr_path in sorted((out_a / "docs" / "adr").glob("ADR-*.md")):
        text = adr_path.read_text(encoding="utf-8")
        if "ADR-011" in adr_path.name:
            assert "**Evidence-Mode:** none" in text
            continue
        assert "## Evidence Quote\n> " in text
        quote = text.split("## Evidence Quote\n> ", 1)[1].strip().splitlines()[0]
        validate_evidence_quote(quote, text)

    assert (out_a / "AGENTS.md").is_file()
    agents_text = (out_a / "AGENTS.md").read_text(encoding="utf-8")
    assert "dg brief" in agents_text and "dg guard" in agents_text

    # Verify ownership & tasks
    ownership = json.loads((out_a / "docs" / "ownership.json").read_text(encoding="utf-8"))
    assert len(ownership["people"]) == 5
    assert len(ownership["components"]) == 5
    assert len(ownership["files"]) == 25

    tasks = json.loads((out_a / "docs" / "tasks.json").read_text(encoding="utf-8"))
    task_ids = {t["id"] for t in tasks["tasks"]}
    assert {"T-19", "T-31", "T-32", "T-35"}.issubset(task_ids)
