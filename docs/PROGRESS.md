# DecisionGraph Progress

## Done (P1)
- Implemented `src/decisiongraph/relate_client.py` (the sole module touching Relate):
  - Dual-mode backend (`auto`, `native`, `cli`, selectable via `backend=` or `DG_RELATE_BACKEND`), automatically falling back to `relate` CLI subprocess when `relate._native` is blocked by Windows Application Control.
  - Typed exceptions (`RelateConflictError`, `RelateValidationError`, `RelateTimeoutError`, `RelateUnavailableError`) with actionable hints.
  - Automatic exponential backoff + jitter retry on write/lock conflicts (CLI exit code `5` / native `retryable=True`).
  - `--fetch-params` JSON binding for multiline/quoted strings, lists, dicts, and `null`; `execute_script()` for batched DDL; `info()` wrapper for `relate info`.
- Implemented `src/decisiongraph/schema.py`:
  - Typed enums and dataclasses for all 9 node labels (`Person`, `Agent`, `Component`, `File`, `Commit`, `Decision`, `Evidence`, `Source`, `Task`) and all 13 relationship types from `PROJECT_SPEC.md`.
  - Strict `validate_evidence_quote()` provenance check enforcing exact verbatim substring and character span alignment (`ProvenanceError`).
  - Idempotent `apply_schema()` and `verify_schema()` creating all 9 uniqueness constraints, 3 range indexes, and 1 fulltext index (`decision_ft`).
- Implemented `scripts/build_fixture.py`:
  - Deterministically generates the synthetic "Tidewater" checkout API repository at `data/fixture/tidewater` (25 files, 40 commits with fixed UTC timestamps and `@tidewater.synthetic` authors, identical `head_sha` across runs).
  - Includes 10 ADR markdown files (`docs/adr/ADR-*.md`), PR review comments (`docs/pr_comments.json`, including Maya's PR-142 outage quote for `D-014`), `docs/ownership.json`, and `docs/tasks.json` (`T-19`, `T-31`, `T-32`, `T-35`).
- Added `tests/test_relate_client.py`, `tests/test_schema.py`, and `tests/test_build_fixture.py`; updated `pyproject.toml` (`pythonpath = ["src"]`) and `docs/RELATE_NOTES.md`.
- Verified `ruff check .` (0 errors) and `pytest -v` (12/12 passed).

## Done (P0)
- Verified `Relate v1.5.0` CLI, installed `relate-db 1.5.0`, `pytest 9.2.0`, and `ruff 0.17.6` in `.venv`.
- Created `docs/RELATE_NOTES.md` and proved `.rl` persistence across OS processes via `scripts/spike.py`.
- Created initial project skeleton (`Makefile`, `pyproject.toml`, `LICENSE`, `.gitignore`, `README.md`, `docs/`, `src/decisiongraph/`, `tests/`).

## Next (P2)
- Implement `src/decisiongraph/ingest.py` to deterministically parse `data/fixture/tidewater` (git history, ADRs, `pr_comments.json`, `ownership.json`, `tasks.json`) into `data/decisiongraph.rl`.
- Enforce verbatim Evidence quote validation during ingestion (fail loudly on non-verbatim quotes).
- Wire `make seed` (and `dg seed` entry point / helper) so running `make seed` twice produces the exact same graph idempotently.
- Add P2 ingestion and quote-rejection tests.

## Blockers / Unverified
- **Windows Host Policy:** Windows Application Control blocks unsigned `relate/_native.pyd`, so local execution runs through the verified `relate.exe` CLI backend in `relate_client.py`. Native `relate.connect()` execution (`db.autocommit = False` / `commit()`) remains **UNVERIFIED** on this host and will be verified in Linux CI.
- **GNU `make`:** `make` is not installed on Windows PowerShell on this machine (tests and scripts ran via `.venv\Scripts\python.exe`). `Makefile` targets remain aligned for Linux/Git Bash/CI.

## Verified Facts
- `relate query` rejects `BEGIN`/`COMMIT` keywords with exit code `6` (`validation_error`); single-statement Cypher is the atomic transaction boundary on CLI.
- `--fetch-params N=PATH` cleanly binds JSON maps, lists, multiline strings, quotes, and `null`.
- All 9 uniqueness constraints, 3 range indexes, and `decision_ft` fulltext index go `ONLINE` immediately on `.rl` stores.
- `scripts/build_fixture.py` produces deterministic commit SHA `95c4d63a6f0506394510def32395c8a87862694a` across repeated builds.
