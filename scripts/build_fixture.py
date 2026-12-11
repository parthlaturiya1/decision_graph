"""Build the deterministic "Tidewater" synthetic fixture.

Produces, under ``data/fixture/``:

* ``git-repo/``   — a small git repo (~25 files, ~40 commits, fixed dates/authors)
* ``adrs/``       — ADR markdown files (one per decision)
* ``pr-comments/``— PR-comment JSON files (evidence sources)
* ``synthetic.json`` — metadata labelling everything synthetic

All data is synthetic. No real names, emails, or secrets.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = ROOT / "data" / "fixture"
GIT_REPO = FIXTURE_DIR / "git-repo"
ADR_DIR = FIXTURE_DIR / "adrs"
PR_DIR = FIXTURE_DIR / "pr-comments"

BASE_DATE = datetime(2024, 1, 2, 10, 0, 0)

PEOPLE = [
    ("Maya", "maya@example.test", "auth-sessions"),
    ("Alex", "alex@example.test", "checkout"),
    ("Priya", "priya@example.test", "inventory"),
    ("Sam", "sam@example.test", "api-gateway"),
    ("Jo", "jo@example.test", "catalog"),
]

COMPONENTS = ["auth-sessions", "checkout", "inventory", "api-gateway", "catalog"]


def _run(cmd, cwd=None, env=None):
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    result = subprocess.run(cmd, check=False, cwd=str(cwd) if cwd else None,
                            env=full_env, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"Command failed ({' '.join(cmd)}):\n{result.stderr}\n{result.stdout}"
        )


def _commit_date(offset_days):
    dt = BASE_DATE + timedelta(days=offset_days)
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def _git_env(author_name, author_email, offset_days):
    d = _commit_date(offset_days)
    return {
        "GIT_AUTHOR_NAME": author_name,
        "GIT_AUTHOR_EMAIL": author_email,
        "GIT_AUTHOR_DATE": d,
        "GIT_COMMITTER_NAME": author_name,
        "GIT_COMMITTER_EMAIL": author_email,
        "GIT_COMMITTER_DATE": d,
    }


def _rmtree_readonly(path):
    shutil.rmtree(path, onerror=lambda func, p, exc: (os.chmod(p, 0o777), func(p)))


def _init_git_repo():
    if GIT_REPO.exists():
        _rmtree_readonly(GIT_REPO)
    GIT_REPO.mkdir(parents=True)
    _run(["git", "init"], cwd=GIT_REPO)
    _run(["git", "config", "user.name", "Tidewater Bot"], cwd=GIT_REPO)
    _run(["git", "config", "user.email", "bot@tidewater.example.test"], cwd=GIT_REPO)

    # Deterministic commit schedule: 40 commits, fixed dates, cycling authors.
    # Messages reference decision ids so ingest can link Commit -> Decision
    # via IMPLEMENTS.
    commit_plan = [
        (0,  "chore: initial project structure", None),
        (0,  "feat(auth-sessions): add session module", None),
        (1,  "feat(checkout): add checkout module", None),
        (1,  "feat(inventory): add inventory module", None),
        (2,  "feat(api-gateway): add gateway module", None),
        (2,  "feat(catalog): add catalog module", None),
        (3,  "docs: add README and config", None),
        (3,  "chore: add requirements", None),
        (4,  "fix(auth-sessions): harden session validation", None),
        (5,  "feat(api-gateway): D-009 token-bucket rate limiting", "D-009"),
        (6,  "feat(auth-sessions): D-014 remove Redis session store", "D-014"),
        (7,  "feat(auth-sessions): D-018 add in-process LRU cache", "D-018"),
        (8,  "feat(catalog): D-021 Redis read-through cache", "D-021"),
        (9,  "feat(checkout): D-012 webhooks for order status", "D-012"),
        (10, "fix(checkout): D-003 replace polling with webhooks", "D-003"),
        (11, "feat(checkout): D-016 retry failed payments", "D-016"),
        (12, "fix(checkout): D-017 disable auto-retry payments", "D-017"),
        (13, "feat(api-gateway): D-011 feature flags (proposed)", "D-011"),
        (14, "docs: ADR-001 postgres primary store", "D-001"),
        (15, "docs: ADR-005 JWT 15-minute expiry", "D-005"),
        (16, "chore: add auth-sessions tests", None),
        (17, "chore: add checkout tests", None),
        (18, "chore: add inventory tests", None),
        (19, "chore: add gateway tests", None),
        (20, "chore: add catalog tests", None),
        (21, "refactor(auth-sessions): session cleanup", None),
        (22, "refactor(checkout): cart simplification", None),
        (23, "perf(inventory): query optimization", None),
        (24, "perf(api-gateway): D-009 rate-limit tuning", "D-009"),
        (25, "security(auth-sessions): D-005 JWT rotation", "D-005"),
        (26, "fix(catalog): cache invalidation", None),
        (27, "feat(catalog): D-021 cache warmup", "D-021"),
        (28, "docs: ADR-016/D-017 payment retry conflict", None),
        (29, "ci: add pipeline", None),
        (30, "chore: bump versions", None),
        (31, "fix(auth-sessions): D-014 incident follow-up", "D-014"),
        (32, "feat(checkout): D-012 webhook retries", "D-012"),
        (33, "chore: update dependencies", None),
        (34, "perf(auth-sessions): D-018 LRU tuning", "D-018"),
        (35, "docs: ADR-021 catalog cache notes", "D-021"),
        (36, "chore: cleanup temp files", None),
        (37, "feat(api-gateway): D-009 burst handling", "D-009"),
        (38, "fix(checkout): payment idempotency", None),
        (39, "release: v1.0.0", None),
    ]

    # Create all source files up front so later commits can modify them.
    all_files = []
    for comp in COMPONENTS:
        for i in range(5):
            all_files.append(
                (f"src/{comp}/module_{i}.py",
                 f"# {comp} module {i}\n# synthetic source\nVERSION = \"1.0.{i}\"\n")
            )
    all_files += [
        ("README.md", "# Tidewater\nSynthetic checkout API.\n"),
        ("requirements.txt", "# synthetic deps\nrelate-db\n"),
        ("config.yml", "# synthetic config\nenv: test\n"),
    ]
    all_files = all_files[:25]
    for rel_path, content in all_files:
        target = GIT_REPO / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)

    # Initial commit with all source files.
    _run(["git", "add", "-A"], cwd=GIT_REPO)
    _run(["git", "commit", "-m", "chore: initial project structure"],
         cwd=GIT_REPO,
         env=_git_env("Tidewater Bot", "bot@tidewater.example.test", 0))

    # Each commit changes a source file in its stated component. This keeps
    # Commit -> TOUCHES -> File relationships meaningful in the graph.
    for idx, (offset, message, decision_id) in enumerate(commit_plan[1:], start=1):
        author_name, author_email, author_component = PEOPLE[idx % len(PEOPLE)]
        component = next(
            (comp for comp in COMPONENTS if f"({comp})" in message),
            author_component,
        )
        source_file = GIT_REPO / f"src/{component}/module_{idx % 5}.py"
        with source_file.open("a", encoding="utf-8") as fh:
            fh.write(f"# synthetic change {idx:02d}: {message}\n")
        full_msg = message + (f"\n\nImplements {decision_id}." if decision_id else "")
        _run(["git", "commit", "-a", "-m", full_msg],
             cwd=GIT_REPO,
             env=_git_env(author_name, author_email, offset))
ADRS = [
    {
        "file": "ADR-001-postgres-primary.md",
        "title": "ADR-001: Postgres is the primary store",
        "status": "Accepted",
        "decision": "Use PostgreSQL as the primary data store.",
        "rationale": "ACID compliance and operational maturity for inventory and checkout.",
        "decision_id": "D-001",
        "components": ["inventory", "checkout"],
    },
    {
        "file": "ADR-005-jwt-expiry.md",
        "title": "ADR-005: JWT with 15-minute expiry",
        "status": "Accepted",
        "decision": "JWT access tokens expire after 15 minutes.",
        "rationale": "Limit the window of stolen-token abuse for auth sessions.",
        "decision_id": "D-005",
        "components": ["auth-sessions"],
    },
    {
        "file": "ADR-009-gateway-rate-limiting.md",
        "title": "ADR-009: Token-bucket rate limiting at the gateway",
        "status": "Accepted",
        "decision": "Apply token-bucket rate limiting at the API gateway.",
        "rationale": "Protect the gateway from traffic spikes and abuse.",
        "decision_id": "D-009",
        "components": ["api-gateway"],
    },
    {
        "file": "ADR-014-no-redis-sessions.md",
        "title": "ADR-014: No Redis for session storage",
        "status": "Accepted",
        "decision": "Do not use Redis for session storage.",
        "rationale": "Prior Redis-based session storage caused an outage; see PR comment evidence.",
        "decision_id": "D-014",
        "components": ["auth-sessions"],
    },
    {
        "file": "ADR-018-lru-cache.md",
        "title": "ADR-018: In-process LRU cache allowed for auth lookups",
        "status": "Accepted",
        "decision": "In-process LRU cache is the sanctioned alternative to Redis for auth lookups.",
        "rationale": "Provides fast auth lookups without the operational risk of Redis.",
        "decision_id": "D-018",
        "components": ["auth-sessions"],
    },
    {
        "file": "ADR-021-redis-catalog-cache.md",
        "title": "ADR-021: Redis allowed for read-through catalog cache only",
        "status": "Accepted",
        "decision": "Redis is permitted only for the read-through catalog cache.",
        "rationale": "Catalog reads are cache-friendly and isolated from session data.",
        "decision_id": "D-021",
        "components": ["catalog"],
    },
    {
        "file": "ADR-003-poll-order-status.md",
        "title": "ADR-003: Poll for order status (superseded by D-012)",
        "status": "Superseded",
        "decision": "Poll the order service for status updates.",
        "rationale": "Simple approach before webhooks were available.",
        "decision_id": "D-003",
        "superseded_by": "D-012",
        "components": ["checkout"],
    },
    {
        "file": "ADR-012-webhooks-order-status.md",
        "title": "ADR-012: Webhooks for order status",
        "status": "Accepted",
        "decision": "Use webhooks to notify order status changes.",
        "rationale": "More efficient than polling; replaces D-003.",
        "decision_id": "D-012",
        "supersedes": "D-003",
        "components": ["checkout"],
    },
    {
        "file": "ADR-016-retry-payments.md",
        "title": "ADR-016: Retry failed payments 3 times",
        "status": "Accepted",
        "decision": "Retry failed payments up to 3 times.",
        "rationale": "Transient failures should be retried automatically.",
        "decision_id": "D-016",
        "conflicts_with": "D-017",
        "components": ["checkout"],
    },
    {
        "file": "ADR-017-no-auto-retry-payments.md",
        "title": "ADR-017: Never auto-retry payments",
        "status": "Accepted",
        "decision": "Never automatically retry failed payments.",
        "rationale": "Duplicate charges are worse than transient failures.",
        "decision_id": "D-017",
        "conflicts_with": "D-016",
        "components": ["checkout"],
    },
    {
        "file": "ADR-011-feature-flags.md",
        "title": "ADR-011: Adopt feature flags",
        "status": "Proposed",
        "decision": "Adopt feature flags for gradual rollout.",
        "rationale": "Allows safer deployments.",
        "decision_id": "D-011",
        "evidence_gap": True,
        "components": ["api-gateway"],
    },
]

PR_COMMENTS = [
    {
        "file": "PR-014-redis-outage.json",
        "source_id": "S-014",
        "source_type": "pr",
        "source_ref": "PR #42",
        "decision_id": "D-014",
        "quote": "Redis caused a 45-minute outage last quarter; we must not use it for sessions.",
        "span_start": 0,
        "span_end": 83,
        "author": "Maya",
        "body": "Redis caused a 45-minute outage last quarter; we must not use it for sessions. "
                "Approved: no Redis for session storage.",
    },
    {
        "file": "PR-018-lru-cache.json",
        "source_id": "S-018",
        "source_type": "pr",
        "source_ref": "PR #58",
        "decision_id": "D-018",
        "quote": "Use an in-process LRU cache for auth lookups; it is the sanctioned alternative to Redis.",
        "span_start": 0,
        "span_end": 96,
        "author": "Maya",
        "body": "Use an in-process LRU cache for auth lookups; it is the sanctioned alternative to Redis. "
                "This replaces the banned Redis approach.",
    },
    {
        "file": "PR-021-catalog-cache.json",
        "source_id": "S-021",
        "source_type": "pr",
        "source_ref": "PR #63",
        "decision_id": "D-021",
        "quote": "Redis is allowed for the read-through catalog cache only.",
        "span_start": 0,
        "span_end": 54,
        "author": "Sam",
        "body": "Redis is allowed for the read-through catalog cache only. Session data stays out of Redis.",
    },
    {
        "file": "PR-012-webhooks.json",
        "source_id": "S-012",
        "source_type": "pr",
        "source_ref": "PR #51",
        "decision_id": "D-012",
        "quote": "Replace polling with webhooks for order status updates.",
        "span_start": 0,
        "span_end": 54,
        "author": "Alex",
        "body": "Replace polling with webhooks for order status updates. This supersedes D-003.",
    },
    {
        "file": "PR-001-postgres.json",
        "source_id": "S-001",
        "source_type": "pr",
        "source_ref": "PR #10",
        "decision_id": "D-001",
        "quote": "PostgreSQL will be the primary store for inventory and checkout.",
        "span_start": 0,
        "span_end": 61,
        "author": "Priya",
        "body": "PostgreSQL will be the primary store for inventory and checkout.",
    },
]


def _write_pr_comments():
    PR_DIR.mkdir(parents=True, exist_ok=True)
    for pc in PR_COMMENTS:
        (PR_DIR / pc["file"]).write_text(json.dumps(pc, indent=2) + "\n")


def _write_synthetic_json():
    meta = {
        "project": "Tidewater",
        "synthetic": True,
        "description": (
            "All people, components, decisions, commits, ADRs, and PR comments "
            "in this fixture are synthetic. No real names, emails, or secrets."
        ),
        "people": [{"name": n, "email": e, "owns": c} for n, e, c in PEOPLE],
        "components": COMPONENTS,
        "decisions": [
            {"id": a["decision_id"], "title": a["title"], "status": a["status"]}
            for a in ADRS
        ],
        "generated_at": BASE_DATE.isoformat(),
    }
    (FIXTURE_DIR / "synthetic.json").write_text(json.dumps(meta, indent=2) + "\n")


def _write_adrs():
    ADR_DIR.mkdir(parents=True, exist_ok=True)
    for adr in ADRS:
        lines = [
            f"# {adr['title']}",
            "",
            f"**Status:** {adr['status']}",
            f"**Decision ID:** {adr['decision_id']}",
            "",
            "## Decision",
            "",
            adr["decision"],
            "",
            "## Rationale",
            "",
            adr["rationale"],
            "",
        ]
        if adr.get("superseded_by"):
            lines += [f"**Superseded by:** {adr['superseded_by']}", ""]
        if adr.get("supersedes"):
            lines += [f"**Supersedes:** {adr['supersedes']}", ""]
        if adr.get("conflicts_with"):
            lines += [f"**Conflicts with:** {adr['conflicts_with']}", ""]
        if adr.get("evidence_gap"):
            lines += ["**Evidence:** none (deliberate gap for demo)", ""]
        lines += [f"**Components:** {', '.join(adr['components'])}", ""]
        lines += ["---\n*Synthetic data.*", ""]
        (ADR_DIR / adr["file"]).write_text("\n".join(lines))


def main():
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Building Tidewater fixture in {FIXTURE_DIR}")
    _init_git_repo()
    print(f"  git repo: ~40 commits, {len(COMPONENTS)} components, ~25 files")
    _write_adrs()
    print(f"  ADRs: {len(ADRS)}")
    _write_pr_comments()
    print(f"  PR comments: {len(PR_COMMENTS)}")
    _write_synthetic_json()
    print("  synthetic.json written")
    print("Fixture build complete.")


if __name__ == "__main__":
    main()
