# DecisionGraph Progress

## Done (P2)
- Implemented `src/decisiongraph/ingest.py` (deterministic, zero-LLM ingestion):
  - Parses `data/fixture/tidewater` git history (`Commit`, `TOUCHES`, `IMPLEMENTS`), `docs/adr/ADR-*.md`, `docs/pr_comments.json`, `docs/ownership.json`, and `docs/tasks.json`.
  - Validates every Evidence quote via `validate_evidence_quote()` against its Source text before writing any nodes (for ADRs, validates against the ADR body prior to `## Evidence Quote` so fabricated quotes fail loudly with `ProvenanceError`; only `D-011` with `Evidence-Mode: none` is permitted without evidence).
  - Idempotently merges all 113 nodes (40 Commits, 5 Components, 11 Decisions, 10 Evidence, 25 Files, 5 People, 13 Sources, 4 Tasks) and 139 relationships across all 13 spec relationship types using batched `UNWIND ... MERGE` Cypher statements.
- Wired `make seed` in `Makefile` (`scripts/build_fixture.py` + `decisiongraph.ingest`) and added `python -m decisiongraph.ingest --json`.
- Added `tests/test_ingest.py` verifying idempotent seeding, exact Tidewater graph topology (D-014/PR-142/D-018, D-012->D-003->T-19, D-016/D-017 conflict, D-011 zero evidence, D-009 4-hop chain to Alex), and `ProvenanceError` rejection on tampered ADR/PR quotes or missing evidence.
- Verified `ruff check .` (0 errors) and `pytest -v` (16/16 passed).

## Done (P1)
- Implemented `src/decisiongraph/relate_client.py` (dual-mode `auto`/`native`/`cli`, conflict retry on exit code `5`, `--fetch-params` JSON binding, `execute_script()`, `run_in_tx()`, `info()`).
- Implemented `src/decisiongraph/schema.py` (9 node models, 13 relationship types, 9 uniqueness constraints, 3 range indexes, `decision_ft` fulltext index, `validate_evidence_quote()`).
- Implemented `scripts/build_fixture.py` (deterministic Tidewater repo: 25 files, 40 commits, fixed dates, `HEAD` `95c4d63a6f0506394510def32395c8a87862694a`).

## Done (P0)
- Verified `Relate v1.5.0` CLI, installed `relate-db 1.5.0`, `pytest 9.2.0`, and `ruff 0.17.6` in `.venv`.
- Created `docs/RELATE_NOTES.md`, proved `.rl` persistence across OS processes (`scripts/spike.py`), and initialized repo skeleton.

## Next (P3)
- Implement the deterministic reasoning core (`src/decisiongraph/queries.py`, `src/decisiongraph/guard.py`, `src/decisiongraph/health.py`):
  - `brief` (file paths -> components -> active decisions, quotes, owners, superseded history)
  - `guard` (diff/plan text -> `forbid_patterns` on touched components + superseded dependency flags + receipts + allowed alternatives)
  - `blast` (multi-hop traversal decision -> component -> tasks -> blocked tasks -> owners with depth and stale dependency flags)
  - `health` (evidence gaps, unowned decisions, circular `BLOCKS`, stale dependencies, unresolved conflicts, deterministic health score)
- Verify acceptance tests 3, 4, and 8 plus a broken-graph cycle/orphan test.

## Blockers / Unverified
- **Windows Host Policy:** Windows Application Control blocks unsigned `relate/_native.pyd`, so local execution runs through the verified `relate.exe` CLI backend in `relate_client.py`. Native `relate.connect()` execution (`db.autocommit = False` / `commit()`) remains **UNVERIFIED** on this host and will be verified in Linux CI.
- **GNU `make`:** `make` is not installed on Windows PowerShell on this machine; `Makefile` targets remain aligned for Linux/Git Bash/CI.

## Verified Facts
- Double-running `python -m decisiongraph.ingest --json` against `data/decisiongraph.rl` is idempotent: `113` nodes and `139` relationships on both runs.
- `relate query` rejects `BEGIN`/`COMMIT` keywords with exit code `6`; single-statement Cypher is the atomic transaction boundary on CLI.
- All 9 uniqueness constraints, 3 range indexes, and `decision_ft` fulltext index go `ONLINE` immediately on `.rl` stores.
