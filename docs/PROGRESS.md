# DecisionGraph Progress

## Done (P3)
- Implemented the deterministic reasoning core (zero LLM):
  - `src/decisiongraph/queries.py`: `brief()` (file -> component -> active decisions with verbatim receipts, owners, superseded history, stale tasks), `blast()` (multi-hop traversal `Decision -> Component -> Task -[:BLOCKS*0..10]-> Task -> Person` with depth and stale dependency flags), `history()` (`SUPERSEDES` traversal), and `search_decisions()` (`decision_ft` full-text index + graph enrichment).
  - `src/decisiongraph/guard.py`: `guard()` + `parse_unified_diff()` checking (a) `forbid_patterns` on added/modified diff lines or plan text scoped strictly to touched components (returns receipts, owners, and linked alternatives like `D-018`), and (b) direct references to superseded decisions plus stale-component warnings.
  - `src/decisiongraph/health.py`: `health()` detecting evidence gaps, unowned/orphan decisions, canonical `BLOCKS` cycles, stale task dependencies on superseded decisions, and unresolved active `CONFLICTS_WITH` pairs, with deterministic 0–100 scoring (`55/100` on Tidewater's 3 seeded issues).
- Added `tests/test_reasoning.py` verifying Acceptance Tests 3 (`D-014` blocks Redis in `auth-sessions` with `PR-142` quote + `Maya` + `D-018` while allowing Redis in `catalog`), 4 (`D-009` 4-hop blast radius to `T-31` -> `T-32` -> `T-35` -> `Alex`), and 8 (`D-011` evidence gap, `D-016`/`D-017` conflict, `T-19 -> D-003` stale task), plus a deliberately broken graph with a 3-node `BLOCKS` cycle and orphan/unowned decisions.
- Updated `docs/RELATE_NOTES.md` with verified `[:BLOCKS*0..10]`, `nodes(p)`, and `length(p)` multi-hop Cypher behavior.
- Verified `ruff check .` (0 errors) and full `pytest -v` (22/22 passed).

## Done (P2)
- Implemented deterministic `src/decisiongraph/ingest.py`, wired `make seed`, verified idempotent `113` nodes / `139` relationships in `data/decisiongraph.rl`, and tested verbatim quote rejection (`tests/test_ingest.py`).

## Done (P1)
- Implemented `src/decisiongraph/relate_client.py`, `src/decisiongraph/schema.py`, and deterministic `scripts/build_fixture.py` with tests (`test_relate_client.py`, `test_schema.py`, `test_build_fixture.py`).

## Done (P0)
- Verified `Relate v1.5.0`, recorded `docs/RELATE_NOTES.md`, proved `.rl` persistence (`scripts/spike.py`), and initialized repo skeleton.

## Next (P4)
- Implement `src/decisiongraph/cli.py` (`dg seed|brief|guard|blast|health|ui` with `--json` and clear exit codes).
- Create `AGENTS.md` inside Tidewater fixture (`data/fixture/tidewater/AGENTS.md` / `build_fixture.py` or `fixture/tidewater/AGENTS.md` per spec) instructing agents to run `dg brief` before editing and `dg guard` before finishing.
- Verify `relate serve --mcp stdio` against `data/decisiongraph.rl`, document exact commands in `docs/MCP.md`, and register in `.agents/mcp_config.json`.
- Write `scripts/demo_run.sh` replaying the scripted demo deterministically.

## Blockers / Unverified
- **Windows Host Policy:** Windows Application Control blocks unsigned `relate/_native.pyd`, so local execution runs through the verified `relate.exe` CLI backend in `relate_client.py`. Native `relate.connect()` execution remains **UNVERIFIED** on this host.
- **GNU `make`:** `make` is not installed on Windows PowerShell here; `Makefile` targets remain aligned for Linux/Git Bash/CI.
- **`relate serve --mcp`:** Live MCP tool-call roundtrip will be verified in P4.

## Verified Facts
- `OPTIONAL MATCH p=(t0)-[:BLOCKS*0..10]->(tn:Task)` with `CASE WHEN p IS NULL THEN [] ELSE [x IN nodes(p) | x.id] END` and `length(p)` executes in ~4–6 ms against `data/decisiongraph.rl`.
- Seeded Tidewater reasoning results: `guard` blocks Redis in `auth-sessions` (`D-014`, `PR-142`, `Maya`, suggests `D-018`) while allowing Redis in `catalog`; `blast("D-009")` traverses 4 hops to `Alex`; `health` reports `score=55`, `total_issues=3`.
