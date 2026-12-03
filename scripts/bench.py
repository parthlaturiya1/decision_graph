"""Reproducible performance benchmark for DecisionGraph (``make bench``)."""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from decisiongraph.guard import guard  # noqa: E402
from decisiongraph.health import health  # noqa: E402
from decisiongraph.ingest import ingest_fixture  # noqa: E402
from decisiongraph.queries import blast, brief, search_decisions  # noqa: E402
from decisiongraph.relate_client import RelateClient  # noqa: E402
from decisiongraph.schema import SourceType  # noqa: E402
from decisiongraph.writeback import accept_decision, propose_decision  # noqa: E402

BLOCKING_REDIS_DIFF = """diff --git a/src/tidewater/auth/session_store.py b/src/tidewater/auth/session_store.py
--- a/src/tidewater/auth/session_store.py
+++ b/src/tidewater/auth/session_store.py
@@ -1,3 +1,5 @@
+import redis
+client = redis.Redis(host="localhost")
 def lookup_session(session_id: str):
"""

ALLOW_CATALOG_DIFF = """diff --git a/src/tidewater/catalog/read_through_cache.py b/src/tidewater/catalog/read_through_cache.py
--- a/src/tidewater/catalog/read_through_cache.py
+++ b/src/tidewater/catalog/read_through_cache.py
@@ -1,2 +1,3 @@
+import redis
"""


def _bundle_size_bytes(db_path: Path) -> int:
    if db_path.is_file():
        return db_path.stat().st_size
    if db_path.is_dir():
        return sum(p.stat().st_size for p in db_path.rglob("*") if p.is_file())
    return 0


def _time_iterations(fn: Callable[[], Any], iterations: int) -> dict[str, float]:
    samples_ms: list[float] = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        fn()
        samples_ms.append((time.perf_counter() - t0) * 1000.0)
    ordered = sorted(samples_ms)
    p95_idx = min(len(ordered) - 1, max(0, int(0.95 * (len(ordered) - 1))))
    return {
        "runs": float(iterations),
        "min_ms": round(ordered[0], 2),
        "median_ms": round(statistics.median(ordered), 2),
        "p95_ms": round(ordered[p95_idx], 2),
    }


def run_benchmark(iterations: int = 5) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="dg_bench_") as tmp_dir:
        tmp = Path(tmp_dir)
        fixture_dir = tmp / "tidewater"
        db_path = tmp / "decisiongraph.rl"

        t0 = time.perf_counter()
        subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "build_fixture.py"),
                "--output",
                str(fixture_dir),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        build_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        t1 = time.perf_counter()
        ingest_summary = ingest_fixture(fixture_dir, db_path)
        seed_ms = round((time.perf_counter() - t1) * 1000.0, 2)

        with RelateClient(db_path, read_only=True) as ro_client:
            backend = ro_client.backend
            # Warmup call so Relate process/store overhead settles before timed runs.
            ro_client.execute("RETURN 1 AS ok")

            metrics = {
                "brief": _time_iterations(
                    lambda: brief(ro_client, ["src/tidewater/auth/session_store.py"]),
                    iterations,
                ),
                "guard_block": _time_iterations(
                    lambda: guard(ro_client, BLOCKING_REDIS_DIFF),
                    iterations,
                ),
                "guard_allow": _time_iterations(
                    lambda: guard(ro_client, ALLOW_CATALOG_DIFF),
                    iterations,
                ),
                "blast_d009": _time_iterations(
                    lambda: blast(ro_client, "D-009"),
                    iterations,
                ),
                "search_ft": _time_iterations(
                    lambda: search_decisions(ro_client, "Redis"),
                    iterations,
                ),
                "health": _time_iterations(
                    lambda: health(ro_client),
                    iterations,
                ),
            }

        source_doc = (
            "ADR-022: After load testing token buckets at 40k RPS, we replace static limits "
            "with adaptive gateway rate limiting."
        )
        quote = "we replace static limits with adaptive gateway rate limiting"
        with RelateClient(db_path) as rw_client:
            t_prop0 = time.perf_counter()
            propose_decision(
                rw_client,
                decision_id="D-099",
                title="Adaptive gateway rate limiting",
                rationale="Benchmark writeback supersession flow.",
                components=["api-gateway"],
                quote=quote,
                source_id="ADR-022",
                source_type=SourceType.ADR,
                source_ref="docs/adr/ADR-022.md",
                source_text=source_doc,
                proposer="bench-agent",
                proposer_type="agent",
                proposer_name="Bench Agent",
                supersedes="D-009",
            )
            propose_ms = round((time.perf_counter() - t_prop0) * 1000.0, 2)

            t_acc0 = time.perf_counter()
            accept_decision(rw_client, "D-099", supersedes="D-009")
            accept_ms = round((time.perf_counter() - t_acc0) * 1000.0, 2)

        return {
            "backend": backend,
            "iterations": iterations,
            "fixture_build_ms": build_ms,
            "ingest_seed_ms": seed_ms,
            "propose_ms": propose_ms,
            "accept_supersede_ms": accept_ms,
            "store_bytes": _bundle_size_bytes(db_path),
            "nodes": ingest_summary["nodes"],
            "relationships": ingest_summary["rels"],
            "operations": metrics,
        }


def _print_table(result: dict[str, Any]) -> None:
    print("DecisionGraph Benchmark")
    print(f"  Relate backend : {result['backend']}")
    print(f"  Store footprint: {result['nodes']} nodes, {result['relationships']} rels, {result['store_bytes']} bytes")
    print(f"  Fixture build  : {result['fixture_build_ms']} ms")
    print(f"  Cold ingest    : {result['ingest_seed_ms']} ms")
    print(f"  Propose write  : {result['propose_ms']} ms")
    print(f"  Accept atomic  : {result['accept_supersede_ms']} ms")
    print(f"\nQuery Latencies ({result['iterations']} runs each):")
    print(f"  {'Operation':<14} {'Min (ms)':>10} {'Median (ms)':>12} {'p95 (ms)':>10}")
    print("  " + "-" * 48)
    for name, stats in result["operations"].items():
        print(
            f"  {name:<14} {stats['min_ms']:>10.2f} {stats['median_ms']:>12.2f} {stats['p95_ms']:>10.2f}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark DecisionGraph queries and write-back.")
    parser.add_argument("--iterations", type=int, default=5, help="Timed runs per query operation.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    args = parser.parse_args(argv)
    result = run_benchmark(iterations=max(1, args.iterations))
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        _print_table(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
