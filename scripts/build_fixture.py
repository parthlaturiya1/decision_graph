"""Deterministic synthetic fixture builder for "Tidewater" (fictional checkout API).

Creates ``data/fixture/tidewater`` containing:
- A deterministic git repository (~25 code/test/doc files, ~40 commits, fixed
  UTC dates and synthetic ``@tidewater.synthetic`` authors).
- ADR markdown files under ``docs/adr/`` with verbatim evidence quotes.
- PR review comments under ``docs/pr_comments.json`` (including Maya's PR-142
  outage quote supporting D-014).
- Component ownership and file mapping under ``docs/ownership.json``.
- Engineering tasks under ``docs/tasks.json``.

All data is synthetic and explicitly labelled as such.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

DEFAULT_OUTPUT = Path("data/fixture/tidewater")
BASE_TIME = datetime(2026, 1, 5, 10, 0, 0, tzinfo=UTC)


@dataclass(frozen=True)
class CommitStep:
    """Single deterministic commit in the Tidewater synthetic history."""

    author_name: str
    author_email: str
    message: str
    files: dict[str, str]


def _remove_readonly(func: Any, path: str, _exc_info: Any) -> None:
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _run_git(
    repo_dir: Path,
    args: list[str],
    *,
    env_extra: dict[str, str] | None = None,
) -> str:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(
        ["git", *args],
        cwd=repo_dir,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} failed (exit {proc.returncode}): {proc.stderr or proc.stdout}"
        )
    return proc.stdout.strip()


def _write_lf(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


OWNERSHIP_DATA: dict[str, Any] = {
    "_synthetic": True,
    "project": "Tidewater (synthetic checkout API)",
    "people": [
        {"name": "Maya", "email": "maya@tidewater.synthetic", "role": "staff-auth-engineer", "owns": ["auth-sessions"]},
        {"name": "Alex", "email": "alex@tidewater.synthetic", "role": "checkout-lead", "owns": ["checkout"]},
        {"name": "Priya", "email": "priya@tidewater.synthetic", "role": "data-architect", "owns": ["inventory"]},
        {"name": "Sam", "email": "sam@tidewater.synthetic", "role": "platform-engineer", "owns": ["api-gateway"]},
        {"name": "Jo", "email": "jo@tidewater.synthetic", "role": "catalog-engineer", "owns": ["catalog"]},
    ],
    "components": [
        {"name": "auth-sessions", "description": "JWT issuance, validation, and session lookup caching."},
        {"name": "checkout", "description": "Cart, payment execution, retries, and order status updates."},
        {"name": "inventory", "description": "Stock ledger and atomic reservations backed by Postgres."},
        {"name": "api-gateway", "description": "Public HTTP ingress, routing, and rate limiting."},
        {"name": "catalog", "description": "Product metadata queries and read-through catalog cache."},
    ],
    "files": [
        {"path": "README.md", "component": "api-gateway", "language": "markdown"},
        {"path": "src/tidewater/__init__.py", "component": "api-gateway", "language": "python"},
        {"path": "src/tidewater/auth/__init__.py", "component": "auth-sessions", "language": "python"},
        {"path": "src/tidewater/auth/jwt_tokens.py", "component": "auth-sessions", "language": "python"},
        {"path": "src/tidewater/auth/session_store.py", "component": "auth-sessions", "language": "python"},
        {"path": "src/tidewater/auth/lru_cache.py", "component": "auth-sessions", "language": "python"},
        {"path": "tests/test_auth_sessions.py", "component": "auth-sessions", "language": "python"},
        {"path": "src/tidewater/checkout/__init__.py", "component": "checkout", "language": "python"},
        {"path": "src/tidewater/checkout/cart.py", "component": "checkout", "language": "python"},
        {"path": "src/tidewater/checkout/payment_client.py", "component": "checkout", "language": "python"},
        {"path": "src/tidewater/checkout/order_status.py", "component": "checkout", "language": "python"},
        {"path": "src/tidewater/checkout/webhooks.py", "component": "checkout", "language": "python"},
        {"path": "tests/test_checkout.py", "component": "checkout", "language": "python"},
        {"path": "src/tidewater/inventory/__init__.py", "component": "inventory", "language": "python"},
        {"path": "src/tidewater/inventory/stock_repo.py", "component": "inventory", "language": "python"},
        {"path": "src/tidewater/inventory/reservations.py", "component": "inventory", "language": "python"},
        {"path": "tests/test_inventory.py", "component": "inventory", "language": "python"},
        {"path": "src/tidewater/gateway/__init__.py", "component": "api-gateway", "language": "python"},
        {"path": "src/tidewater/gateway/rate_limiter.py", "component": "api-gateway", "language": "python"},
        {"path": "src/tidewater/gateway/router.py", "component": "api-gateway", "language": "python"},
        {"path": "tests/test_gateway.py", "component": "api-gateway", "language": "python"},
        {"path": "src/tidewater/catalog/__init__.py", "component": "catalog", "language": "python"},
        {"path": "src/tidewater/catalog/catalog_service.py", "component": "catalog", "language": "python"},
        {"path": "src/tidewater/catalog/read_through_cache.py", "component": "catalog", "language": "python"},
        {"path": "tests/test_catalog.py", "component": "catalog", "language": "python"},
    ],
}


ADR_DOCS: dict[str, str] = {
    "docs/adr/ADR-001-postgres-primary-store.md": """# ADR-001: Postgres is the primary store
<!-- synthetic: true -->
- **Decision-ID:** D-001
- **Status:** active
- **Decided-At:** 2026-01-06T10:00:00Z
- **Valid-From:** 2026-01-06T10:00:00Z
- **Valid-Until:** null
- **Proposed-By:** Priya
- **Components:** inventory, checkout
- **Forbid-Patterns:** []

## Context
Tidewater manages stock reservations and payment ledgers across concurrent requests.

## Decision
Postgres is the primary store for all transactional inventory and checkout records because ACID row locks prevent overselling during flash drops.

## Evidence Quote
> Postgres is the primary store for all transactional inventory and checkout records because ACID row locks prevent overselling during flash drops.
""",
    "docs/adr/ADR-003-order-status-polling.md": """# ADR-003: Poll for order status
<!-- synthetic: true -->
- **Decision-ID:** D-003
- **Status:** superseded
- **Decided-At:** 2026-01-08T10:00:00Z
- **Valid-From:** 2026-01-08T10:00:00Z
- **Valid-Until:** 2026-01-25T10:00:00Z
- **Proposed-By:** Alex
- **Components:** checkout
- **Forbid-Patterns:** []

## Context
Early checkout workers needed a quick way to reconcile settlement state from the payment processor.

## Decision
Checkout workers poll for order status every 15 seconds until the upstream processor marks settlement complete.

## Evidence Quote
> Checkout workers poll for order status every 15 seconds until the upstream processor marks settlement complete.
""",
    "docs/adr/ADR-005-jwt-15m-expiry.md": """# ADR-005: JWT with 15-minute expiry
<!-- synthetic: true -->
- **Decision-ID:** D-005
- **Status:** active
- **Decided-At:** 2026-01-10T10:00:00Z
- **Valid-From:** 2026-01-10T10:00:00Z
- **Valid-Until:** null
- **Proposed-By:** Maya
- **Components:** auth-sessions
- **Forbid-Patterns:** []

## Context
Long-lived bearer tokens widen the blast radius when a browser session is compromised.

## Decision
Issue signed JWT access tokens with a strict 15-minute expiry and require refresh rotation for active sessions.

## Evidence Quote
> Issue signed JWT access tokens with a strict 15-minute expiry and require refresh rotation for active sessions.
""",
    "docs/adr/ADR-009-token-bucket-rate-limit.md": """# ADR-009: Token-bucket rate limiting at the gateway
<!-- synthetic: true -->
- **Decision-ID:** D-009
- **Status:** active
- **Decided-At:** 2026-01-14T10:00:00Z
- **Valid-From:** 2026-01-14T10:00:00Z
- **Valid-Until:** null
- **Proposed-By:** Sam
- **Components:** api-gateway
- **Forbid-Patterns:** []

## Context
Burst traffic from automated promo bots can saturate downstream checkout and inventory pools.

## Decision
Enforce token-bucket rate limiting at the gateway edge before forwarding requests to upstream services.

## Evidence Quote
> Enforce token-bucket rate limiting at the gateway edge before forwarding requests to upstream services.
""",
    "docs/adr/ADR-011-feature-flags.md": """# ADR-011: Adopt feature flags
<!-- synthetic: true -->
- **Decision-ID:** D-011
- **Status:** active
- **Decided-At:** 2026-01-20T10:00:00Z
- **Valid-From:** 2026-01-20T10:00:00Z
- **Valid-Until:** null
- **Proposed-By:** Alex
- **Components:** checkout
- **Forbid-Patterns:** []
- **Evidence-Mode:** none

## Context
Rollout notes were discussed informally without archiving a written justification.

## Decision
Adopt feature flags for staged checkout experiments.
""",
    "docs/adr/ADR-012-order-status-webhooks.md": """# ADR-012: Webhooks for order status
<!-- synthetic: true -->
- **Decision-ID:** D-012
- **Status:** active
- **Decided-At:** 2026-01-25T10:00:00Z
- **Valid-From:** 2026-01-25T10:00:00Z
- **Valid-Until:** null
- **Proposed-By:** Alex
- **Components:** checkout
- **Supersedes:** D-003
- **Forbid-Patterns:** []

## Context
Polling created noisy 429 bursts during peak checkout traffic and delayed confirmation events.

## Decision
Replace status polling with signed processor webhooks for order status transitions to eliminate idle polling load.

## Evidence Quote
> Replace status polling with signed processor webhooks for order status transitions to eliminate idle polling load.
""",
    "docs/adr/ADR-016-payment-retry-3x.md": """# ADR-016: Retry failed payments 3 times
<!-- synthetic: true -->
- **Decision-ID:** D-016
- **Status:** active
- **Decided-At:** 2026-01-30T10:00:00Z
- **Valid-From:** 2026-01-30T10:00:00Z
- **Valid-Until:** null
- **Proposed-By:** Alex
- **Components:** checkout
- **Forbid-Patterns:** []

## Context
Transient network blips occasionally drop payment gateway responses.

## Decision
Retry failed payments 3 times with exponential backoff when the processor returns a 502 or 504.

## Evidence Quote
> Retry failed payments 3 times with exponential backoff when the processor returns a 502 or 504.
""",
    "docs/adr/ADR-017-never-auto-retry-payments.md": """# ADR-017: Never auto-retry payments
<!-- synthetic: true -->
- **Decision-ID:** D-017
- **Status:** active
- **Decided-At:** 2026-02-02T10:00:00Z
- **Valid-From:** 2026-02-02T10:00:00Z
- **Valid-Until:** null
- **Proposed-By:** Priya
- **Components:** checkout
- **Conflicts-With:** D-016
- **Forbid-Patterns:** []

## Context
Without end-to-end idempotency keys from every card acquirer, automatic retries risk double charges.

## Decision
Never auto-retry payments automatically; surface a manual retry prompt to the buyer instead.

## Evidence Quote
> Never auto-retry payments automatically; surface a manual retry prompt to the buyer instead.
""",
    "docs/adr/ADR-018-auth-inprocess-lru.md": """# ADR-018: In-process LRU cache allowed for auth lookups
<!-- synthetic: true -->
- **Decision-ID:** D-018
- **Status:** active
- **Decided-At:** 2026-02-05T10:00:00Z
- **Valid-From:** 2026-02-05T10:00:00Z
- **Valid-Until:** null
- **Proposed-By:** Maya
- **Components:** auth-sessions
- **Alternative-To:** D-014
- **Forbid-Patterns:** []

## Context
Auth workers need sub-millisecond session lookup caching without introducing a shared Redis failure domain.

## Decision
Use a bounded in-process LRU cache (max 4,096 entries, 30-second TTL) for auth session lookups as the sanctioned alternative to Redis.

## Evidence Quote
> Use a bounded in-process LRU cache (max 4,096 entries, 30-second TTL) for auth session lookups as the sanctioned alternative to Redis.
""",
    "docs/adr/ADR-021-catalog-redis-cache.md": """# ADR-021: Redis allowed for the read-through catalog cache only
<!-- synthetic: true -->
- **Decision-ID:** D-021
- **Status:** active
- **Decided-At:** 2026-02-08T10:00:00Z
- **Valid-From:** 2026-02-08T10:00:00Z
- **Valid-Until:** null
- **Proposed-By:** Jo
- **Components:** catalog
- **Forbid-Patterns:** []

## Context
Product browse endpoints tolerate brief staleness and benefit from a shared cache across catalog replicas.

## Decision
Redis is allowed for the read-through catalog cache only because product pages fall back cleanly to Postgres on cache miss.

## Evidence Quote
> Redis is allowed for the read-through catalog cache only because product pages fall back cleanly to Postgres on cache miss.
""",
}


PR_COMMENTS_DATA: dict[str, Any] = {
    "_synthetic": True,
    "pull_requests": [
        {
            "source_id": "PR-142",
            "ref": "PR-142#comment-1",
            "author": "Maya",
            "component": "auth-sessions",
            "decision_id": "D-014",
            "decision_title": "No Redis for session storage",
            "decision_rationale": "A Redis cluster failover caused a 22-minute login outage and stale revocation reads; keep auth sessions off Redis.",
            "decided_at": "2026-01-28T10:00:00Z",
            "forbid_patterns": ["redis"],
            "quote": "Do not use Redis for session storage — last month's Redis failover locked out every user for 22 minutes.",
            "text": (
                "Review on auth-sessions PR #142 by Maya (synthetic): "
                "Do not use Redis for session storage — last month's Redis failover locked out every user for 22 minutes. "
                "Keep auth lookups backed by Postgres + signed JWTs or an in-process LRU."
            ),
        },
        {
            "source_id": "PR-156",
            "ref": "PR-156#comment-3",
            "author": "Sam",
            "component": "api-gateway",
            "decision_id": None,
            "quote": "Verified token-bucket burst refill keeps gateway p99 under 8ms.",
            "text": "Review on api-gateway PR #156 by Sam (synthetic): Verified token-bucket burst refill keeps gateway p99 under 8ms.",
        },
        {
            "source_id": "PR-163",
            "ref": "PR-163#comment-2",
            "author": "Jo",
            "component": "catalog",
            "decision_id": None,
            "quote": "Catalog cache misses fall back straight to Postgres read replicas.",
            "text": "Review on catalog PR #163 by Jo (synthetic): Catalog cache misses fall back straight to Postgres read replicas.",
        },
    ],
}


TASKS_DATA: dict[str, Any] = {
    "_synthetic": True,
    "tasks": [
        {
            "id": "T-19",
            "title": "Verify order polling backoff",
            "status": "open",
            "description": "Legacy task created when D-003 polling was active.",
            "depends_on": ["D-003"],
            "blocks": [],
            "assigned_to": "Alex",
        },
        {
            "id": "T-31",
            "title": "Tune gateway limits",
            "status": "open",
            "description": "Adjust token-bucket burst limits at the gateway before promo load testing.",
            "depends_on": ["D-009"],
            "blocks": ["T-32"],
            "assigned_to": "Sam",
        },
        {
            "id": "T-32",
            "title": "Load test checkout",
            "status": "blocked",
            "description": "Run synthetic promo load test once gateway limits are tuned.",
            "depends_on": [],
            "blocks": ["T-35"],
            "assigned_to": "Alex",
        },
        {
            "id": "T-35",
            "title": "Launch promo traffic",
            "status": "blocked",
            "description": "Open promo traffic campaign after checkout load testing clears.",
            "depends_on": [],
            "blocks": [],
            "assigned_to": "Alex",
        },
    ],
}


def _build_commit_steps() -> list[CommitStep]:
    """Return 40 deterministic commits building out the Tidewater synthetic repo."""
    people = {
        "Maya": "maya@tidewater.synthetic",
        "Alex": "alex@tidewater.synthetic",
        "Priya": "priya@tidewater.synthetic",
        "Sam": "sam@tidewater.synthetic",
        "Jo": "jo@tidewater.synthetic",
    }

    def step(who: str, msg: str, files: dict[str, str]) -> CommitStep:
        return CommitStep(who, people[who], msg, files)

    steps: list[CommitStep] = [
        # 1
        step(
            "Sam",
            "chore: initialize synthetic Tidewater checkout repo",
            {
                "README.md": (
                    "# Tidewater (Synthetic Fixture)\n\n"
                    "> **Note:** Synthetic repository generated deterministically for DecisionGraph.\n\n"
                    "Components: `auth-sessions`, `checkout`, `inventory`, `api-gateway`, `catalog`.\n"
                ),
                "AGENTS.md": (
                    "# AGENTS.md — Tidewater DecisionGraph Guardrails\n\n"
                    "This repository uses **DecisionGraph** (`../../decisiongraph.rl`) as its institutional memory.\n\n"
                    "## Mandatory Workflow for Coding Agents\n"
                    "1. **Before editing any file**, run `dg brief <file_paths...>` (with `--db ../../decisiongraph.rl` if running from this repo) to read active Decisions, verbatim receipts, component owners, and superseded history.\n"
                    "2. **Before finishing or committing**, pipe your proposed changes into `dg guard --diff -` (or `git diff | dg guard --diff -`).\n"
                    "3. **If `dg guard` returns `BLOCK` (exit code 3):** STOP immediately. Cite the blocking Decision ID, its verbatim receipt quote, and the component owner, and switch to any linked allowed alternative (such as `D-018`) or ask the human before proceeding.\n"
                    "4. **Never bypass or overwrite history.** Use `dg propose` to submit new decisions with verbatim source quotes for human approval.\n"
                ),
                "src/tidewater/__init__.py": '"""Tidewater synthetic checkout API."""\n\n__version__ = "0.1.0"\n',
            },
        ),
        # 2
        step(
            "Priya",
            "feat(inventory): scaffold inventory package and stock repository",
            {
                "src/tidewater/inventory/__init__.py": '"""Inventory component (synthetic)."""\n',
                "src/tidewater/inventory/stock_repo.py": (
                    '"""Postgres-backed stock repository."""\n\n'
                    "def get_stock(sku: str) -> int:\n"
                    "    return 100\n"
                ),
            },
        ),
        # 3
        step(
            "Priya",
            "docs(adr): add ADR-001 Postgres primary store (D-001)",
            {"docs/adr/ADR-001-postgres-primary-store.md": ADR_DOCS["docs/adr/ADR-001-postgres-primary-store.md"]},
        ),
        # 4
        step(
            "Priya",
            "feat(inventory): add atomic reservation helper implementing D-001",
            {
                "src/tidewater/inventory/reservations.py": (
                    '"""Atomic Postgres row-lock reservations (D-001)."""\n\n'
                    "def reserve_stock(sku: str, qty: int) -> bool:\n"
                    "    return qty > 0\n"
                ),
            },
        ),
        # 5
        step(
            "Priya",
            "test(inventory): add reservation unit tests",
            {
                "tests/test_inventory.py": (
                    "from tidewater.inventory.reservations import reserve_stock\n\n"
                    "def test_reserve_positive() -> None:\n"
                    "    assert reserve_stock('SKU-1', 2)\n"
                ),
            },
        ),
        # 6
        step(
            "Alex",
            "feat(checkout): scaffold checkout package and cart model",
            {
                "src/tidewater/checkout/__init__.py": '"""Checkout component (synthetic)."""\n',
                "src/tidewater/checkout/cart.py": (
                    '"""Shopping cart totals."""\n\n'
                    "def compute_total(items: list[int]) -> int:\n"
                    "    return sum(items)\n"
                ),
            },
        ),
        # 7
        step(
            "Alex",
            "docs(adr): add ADR-003 order status polling (D-003)",
            {"docs/adr/ADR-003-order-status-polling.md": ADR_DOCS["docs/adr/ADR-003-order-status-polling.md"]},
        ),
        # 8
        step(
            "Alex",
            "feat(checkout): implement polling order status worker (D-003)",
            {
                "src/tidewater/checkout/order_status.py": (
                    '"""Order status tracker."""\n\n'
                    "POLL_INTERVAL_SECONDS = 15\n\n"
                    "def fetch_status(order_id: str) -> str:\n"
                    "    return 'pending'\n"
                ),
            },
        ),
        # 9
        step(
            "Maya",
            "feat(auth): scaffold auth-sessions package",
            {
                "src/tidewater/auth/__init__.py": '"""Auth-sessions component (synthetic)."""\n',
                "src/tidewater/auth/session_store.py": (
                    '"""Postgres-backed session lookup store."""\n\n'
                    "def lookup_session(session_id: str) -> dict[str, str] | None:\n"
                    "    return {'id': session_id, 'role': 'buyer'}\n"
                ),
            },
        ),
        # 10
        step(
            "Maya",
            "docs(adr): add ADR-005 JWT with 15-minute expiry (D-005)",
            {"docs/adr/ADR-005-jwt-15m-expiry.md": ADR_DOCS["docs/adr/ADR-005-jwt-15m-expiry.md"]},
        ),
        # 11
        step(
            "Maya",
            "feat(auth): enforce 15-minute JWT TTL (D-005)",
            {
                "src/tidewater/auth/jwt_tokens.py": (
                    '"""Signed JWT helpers (D-005)."""\n\n'
                    "JWT_EXPIRY_SECONDS = 900\n\n"
                    "def issue_token(subject: str) -> dict[str, object]:\n"
                    "    return {'sub': subject, 'ttl': JWT_EXPIRY_SECONDS}\n"
                ),
            },
        ),
        # 12
        step(
            "Maya",
            "test(auth): add JWT expiry tests",
            {
                "tests/test_auth_sessions.py": (
                    "from tidewater.auth.jwt_tokens import JWT_EXPIRY_SECONDS\n\n"
                    "def test_jwt_ttl() -> None:\n"
                    "    assert JWT_EXPIRY_SECONDS == 900\n"
                ),
            },
        ),
        # 13
        step(
            "Sam",
            "feat(gateway): scaffold api-gateway router",
            {
                "src/tidewater/gateway/__init__.py": '"""API gateway component (synthetic)."""\n',
                "src/tidewater/gateway/router.py": (
                    '"""Gateway route table."""\n\n'
                    "ROUTES = {'/checkout': 'checkout', '/catalog': 'catalog'}\n"
                ),
            },
        ),
        # 14
        step(
            "Sam",
            "docs(adr): add ADR-009 token-bucket rate limiting (D-009)",
            {"docs/adr/ADR-009-token-bucket-rate-limit.md": ADR_DOCS["docs/adr/ADR-009-token-bucket-rate-limit.md"]},
        ),
        # 15
        step(
            "Sam",
            "feat(gateway): implement token-bucket rate limiter (D-009)",
            {
                "src/tidewater/gateway/rate_limiter.py": (
                    '"""Token-bucket rate limiter (D-009)."""\n\n'
                    "class TokenBucket:\n"
                    "    def __init__(self, capacity: int = 100, refill_per_sec: int = 20) -> None:\n"
                    "        self.capacity = capacity\n"
                    "        self.refill_per_sec = refill_per_sec\n"
                    "        self.tokens = float(capacity)\n"
                ),
            },
        ),
        # 16
        step(
            "Sam",
            "test(gateway): verify token-bucket defaults",
            {
                "tests/test_gateway.py": (
                    "from tidewater.gateway.rate_limiter import TokenBucket\n\n"
                    "def test_bucket_init() -> None:\n"
                    "    assert TokenBucket().capacity == 100\n"
                ),
            },
        ),
        # 17
        step(
            "Jo",
            "feat(catalog): scaffold catalog service",
            {
                "src/tidewater/catalog/__init__.py": '"""Catalog component (synthetic)."""\n',
                "src/tidewater/catalog/catalog_service.py": (
                    '"""Product catalog query service."""\n\n'
                    "def get_product(sku: str) -> dict[str, str]:\n"
                    "    return {'sku': sku, 'name': 'Synthetic Widget'}\n"
                ),
            },
        ),
        # 18
        step(
            "Jo",
            "test(catalog): add initial catalog test",
            {
                "tests/test_catalog.py": (
                    "from tidewater.catalog.catalog_service import get_product\n\n"
                    "def test_get_product() -> None:\n"
                    "    assert get_product('W-1')['sku'] == 'W-1'\n"
                ),
            },
        ),
        # 19
        step(
            "Alex",
            "feat(checkout): add payment client skeleton",
            {
                "src/tidewater/checkout/payment_client.py": (
                    '"""Checkout payment processor adapter."""\n\n'
                    "def charge(order_id: str, cents: int) -> dict[str, object]:\n"
                    "    return {'order_id': order_id, 'cents': cents, 'status': 'ok'}\n"
                ),
            },
        ),
        # 20
        step(
            "Alex",
            "test(checkout): add cart and payment baseline tests",
            {
                "tests/test_checkout.py": (
                    "from tidewater.checkout.cart import compute_total\n\n"
                    "def test_cart_total() -> None:\n"
                    "    assert compute_total([500, 250]) == 750\n"
                ),
            },
        ),
        # 21
        step(
            "Alex",
            "docs(adr): add ADR-011 adopt feature flags (D-011)",
            {"docs/adr/ADR-011-feature-flags.md": ADR_DOCS["docs/adr/ADR-011-feature-flags.md"]},
        ),
        # 22
        step(
            "Alex",
            "docs(adr): add ADR-012 webhooks superseding polling (D-012)",
            {"docs/adr/ADR-012-order-status-webhooks.md": ADR_DOCS["docs/adr/ADR-012-order-status-webhooks.md"]},
        ),
        # 23
        step(
            "Alex",
            "feat(checkout): add signed webhook receiver implementing D-012",
            {
                "src/tidewater/checkout/webhooks.py": (
                    '"""Signed payment processor webhook handler (D-012)."""\n\n'
                    "def handle_webhook(event_type: str, order_id: str) -> str:\n"
                    "    return f'{order_id}:{event_type}'\n"
                ),
            },
        ),
        # 24
        step(
            "Alex",
            "refactor(checkout): switch order_status to webhook updates (D-012)",
            {
                "src/tidewater/checkout/order_status.py": (
                    '"""Order status updated via processor webhooks (D-012)."""\n\n'
                    "def apply_webhook_status(order_id: str, state: str) -> dict[str, str]:\n"
                    "    return {'order_id': order_id, 'state': state}\n"
                ),
            },
        ),
        # 25
        step(
            "Maya",
            "docs(pr): record PR-142 review banning Redis for auth-sessions (D-014)",
            {"docs/pr_comments.json": json.dumps(PR_COMMENTS_DATA, indent=2) + "\n"},
        ),
        # 26
        step(
            "Maya",
            "fix(auth): harden session_store against cache outages (D-014)",
            {
                "src/tidewater/auth/session_store.py": (
                    '"""Postgres-backed session lookup store (no Redis per D-014)."""\n\n'
                    "def lookup_session(session_id: str) -> dict[str, str] | None:\n"
                    "    if not session_id:\n"
                    "        return None\n"
                    "    return {'id': session_id, 'role': 'buyer'}\n"
                ),
            },
        ),
        # 27
        step(
            "Alex",
            "docs(adr): add ADR-016 payment retry policy (D-016)",
            {"docs/adr/ADR-016-payment-retry-3x.md": ADR_DOCS["docs/adr/ADR-016-payment-retry-3x.md"]},
        ),
        # 28
        step(
            "Alex",
            "feat(checkout): add retry_count parameter to payment_client (D-016)",
            {
                "src/tidewater/checkout/payment_client.py": (
                    '"""Checkout payment processor adapter."""\n\n'
                    "MAX_RETRIES = 3\n\n"
                    "def charge(order_id: str, cents: int, retries: int = MAX_RETRIES) -> dict[str, object]:\n"
                    "    return {'order_id': order_id, 'cents': cents, 'retries': retries, 'status': 'ok'}\n"
                ),
            },
        ),
        # 29
        step(
            "Priya",
            "docs(adr): add ADR-017 never auto-retry payments (D-017)",
            {"docs/adr/ADR-017-never-auto-retry-payments.md": ADR_DOCS["docs/adr/ADR-017-never-auto-retry-payments.md"]},
        ),
        # 30
        step(
            "Maya",
            "docs(adr): add ADR-018 in-process LRU cache for auth (D-018)",
            {"docs/adr/ADR-018-auth-inprocess-lru.md": ADR_DOCS["docs/adr/ADR-018-auth-inprocess-lru.md"]},
        ),
        # 31
        step(
            "Maya",
            "feat(auth): implement bounded in-process LRU cache (D-018)",
            {
                "src/tidewater/auth/lru_cache.py": (
                    '"""Bounded in-process LRU cache for auth lookups (D-018)."""\n\n'
                    "from collections import OrderedDict\n\n"
                    "class AuthLruCache:\n"
                    "    def __init__(self, max_entries: int = 4096) -> None:\n"
                    "        self.max_entries = max_entries\n"
                    "        self._items: OrderedDict[str, str] = OrderedDict()\n"
                ),
            },
        ),
        # 32
        step(
            "Maya",
            "test(auth): cover AuthLruCache capacity bound",
            {
                "tests/test_auth_sessions.py": (
                    "from tidewater.auth.jwt_tokens import JWT_EXPIRY_SECONDS\n"
                    "from tidewater.auth.lru_cache import AuthLruCache\n\n"
                    "def test_jwt_ttl() -> None:\n"
                    "    assert JWT_EXPIRY_SECONDS == 900\n\n"
                    "def test_lru_default_size() -> None:\n"
                    "    assert AuthLruCache().max_entries == 4096\n"
                ),
            },
        ),
        # 33
        step(
            "Jo",
            "docs(adr): add ADR-021 Redis allowed for catalog cache only (D-021)",
            {"docs/adr/ADR-021-catalog-redis-cache.md": ADR_DOCS["docs/adr/ADR-021-catalog-redis-cache.md"]},
        ),
        # 34
        step(
            "Jo",
            "feat(catalog): add Redis read-through catalog cache (D-021)",
            {
                "src/tidewater/catalog/read_through_cache.py": (
                    '"""Read-through Redis cache for catalog only (D-021)."""\n\n'
                    "CACHE_BACKEND = 'redis'\n\n"
                    "def get_cached_sku(sku: str) -> str | None:\n"
                    "    return None\n"
                ),
            },
        ),
        # 35
        step(
            "Jo",
            "feat(catalog): wire read-through cache into catalog_service (D-021)",
            {
                "src/tidewater/catalog/catalog_service.py": (
                    '"""Product catalog query service."""\n\n'
                    "from tidewater.catalog.read_through_cache import get_cached_sku\n\n"
                    "def get_product(sku: str) -> dict[str, str]:\n"
                    "    cached = get_cached_sku(sku)\n"
                    "    return {'sku': sku, 'name': cached or 'Synthetic Widget'}\n"
                ),
            },
        ),
        # 36
        step(
            "Sam",
            "docs(meta): record component ownership and file map",
            {"docs/ownership.json": json.dumps(OWNERSHIP_DATA, indent=2) + "\n"},
        ),
        # 37
        step(
            "Sam",
            "docs(tasks): add synthetic roadmap tasks T-19, T-31, T-32, T-35",
            {"docs/tasks.json": json.dumps(TASKS_DATA, indent=2) + "\n"},
        ),
        # 38
        step(
            "Priya",
            "chore(inventory): refine stock_repo query docstring (D-001)",
            {
                "src/tidewater/inventory/stock_repo.py": (
                    '"""Postgres-backed stock repository (D-001)."""\n\n'
                    "def get_stock(sku: str) -> int:\n"
                    "    return 100\n"
                ),
            },
        ),
        # 39
        step(
            "Alex",
            "test(checkout): verify webhook status payload",
            {
                "tests/test_checkout.py": (
                    "from tidewater.checkout.cart import compute_total\n"
                    "from tidewater.checkout.webhooks import handle_webhook\n\n"
                    "def test_cart_total() -> None:\n"
                    "    assert compute_total([500, 250]) == 750\n\n"
                    "def test_webhook() -> None:\n"
                    "    assert handle_webhook('paid', 'ord-1') == 'ord-1:paid'\n"
                ),
            },
        ),
        # 40
        step(
            "Sam",
            "chore(gateway): expose rate limiter health check",
            {
                "src/tidewater/gateway/router.py": (
                    '"""Gateway route table (D-009)."""\n\n'
                    "ROUTES = {'/checkout': 'checkout', '/catalog': 'catalog', '/health': 'gateway'}\n"
                ),
            },
        ),
    ]
    return steps


def build_fixture(output_dir: Path = DEFAULT_OUTPUT, *, clean: bool = True) -> dict[str, Any]:
    """Deterministically build the Tidewater synthetic fixture repository."""
    output_dir = Path(output_dir)
    if clean and output_dir.exists():
        shutil.rmtree(output_dir, onexc=_remove_readonly)

    output_dir.mkdir(parents=True, exist_ok=True)
    _run_git(output_dir, ["init", "-b", "main"])
    _run_git(output_dir, ["config", "core.autocrlf", "false"])
    _run_git(output_dir, ["config", "core.eol", "lf"])
    _run_git(output_dir, ["config", "commit.gpgsign", "false"])

    steps = _build_commit_steps()
    shas: list[str] = []
    for idx, commit_step in enumerate(steps):
        for rel_path, content in commit_step.files.items():
            _write_lf(output_dir / rel_path, content)
        _run_git(output_dir, ["add", *sorted(commit_step.files.keys())])

        stamp = (BASE_TIME + timedelta(days=idx)).strftime("%Y-%m-%dT%H:%M:%SZ")
        env_extra = {
            "GIT_AUTHOR_NAME": commit_step.author_name,
            "GIT_AUTHOR_EMAIL": commit_step.author_email,
            "GIT_AUTHOR_DATE": stamp,
            "GIT_COMMITTER_NAME": commit_step.author_name,
            "GIT_COMMITTER_EMAIL": commit_step.author_email,
            "GIT_COMMITTER_DATE": stamp,
        }
        _run_git(output_dir, ["commit", "--no-gpg-sign", "-m", commit_step.message], env_extra=env_extra)
        shas.append(_run_git(output_dir, ["rev-parse", "HEAD"]))

    return {
        "output_dir": str(output_dir),
        "commit_count": len(shas),
        "head_sha": shas[-1],
        "file_count": len(OWNERSHIP_DATA["files"]),
        "adr_count": len(ADR_DOCS),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build deterministic Tidewater synthetic fixture.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Target fixture directory.")
    parser.add_argument("--no-clean", action="store_true", help="Do not delete existing directory first.")
    args = parser.parse_args()

    summary = build_fixture(args.output, clean=not args.no_clean)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
