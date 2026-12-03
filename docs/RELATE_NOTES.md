# Relate verified facts (DecisionGraph)

Source of truth: https://relatedb.ai (release 1.5.0, 2026-12-01). Every fact below lists the command or page that proves it. Anything marked UNVERIFIED has not been confirmed by running `relate` and is isolated behind `src/decisiongraph/relate_client.py`.

Installed binary: `C:\Users\HP\AppData\Local\Programs\relate\relate.exe` (add this dir to PATH, or call it by full path).

## Install

- Windows (outside WSL): `powershell -ExecutionPolicy ByPass -c "irm https://relatedb.ai/install.ps1 | iex"` — verifies release signature + SHA-256, installs `relate.exe` on the user PATH. Verified by running it: installed to `C:\Users\HP\AppData\Local\Programs\relate\relate.exe`, then `relate --version` printed `Relate v1.5.0` / `License: Apache 2.0 (binary)`.
  Source: https://relatedb.ai/docs/get-started/install/
- macOS/Linux: `curl -sSfL https://relatedb.ai/install.sh | bash` — installs to `~/.local/bin` after checking the signed SHA-256SUMS.
  Source: https://relatedb.ai/docs/get-started/install/

## Version check

`relate --version` → `Relate v1.5.0` / `License: Apache 2.0 (binary)`. Verified by running.

## Command reference

`relate agent-context` prints the compact agent briefing (commands, flags, exit codes). Verified by running; output captured at the end of this doc.

Commands: `query`, `clone`, `info`, `pull`, `import`, `push`, `skill`, `upgrade`, `telemetry`, `feedback`, `run`, `serve`, `agent-context`, `extension`.

Query-run flags include: `--help --version --database --json --csv --markdown --jsonl --toon --noheader --mode --format --pretty --timings --param ... --read-only ... --timeout ...`.

Exit codes: 0 success, 1 fatal/runtime failure, 2 usage error, 5 conflict/locked store, 6 validation/rejected statement, 7 timeout. `relate serve` exits 1 on a locked store. Source: `relate agent-context`; https://relatedb.ai/docs/get-started/agent-quickstart.md

## Single-file store

- A store is `:memory:` (default), a directory, or a single `.rl` file, named by `--database`/`-d`. A `.rl` file holds snapshot + WAL together; `.rl` stays exclusive to one writer.
  Source: https://relatedb.ai/docs/get-started/agent-quickstart.md ; https://relatedb.ai/docs/guides/embed/ ; https://relatedb.ai/docs/concepts/transactions-and-concurrency.md
- Open stores with `--read-only` until asked to write; a write on a read-only handle fails with exit 6.
  Source: https://relatedb.ai/docs/get-started/llms-full.txt (install block)

## Run Cypher from the CLI

- Read-only query: `relate --database ./graph.rl --read-only --mode envelope "MATCH (n) RETURN count(n) AS n"`; drop `--read-only` to write.
  Source: https://relatedb.ai/docs/get-started/llms-full.txt
- `--mode envelope` prints one JSON object per result set: `{columns, columnTypes, rows, truncated, notifications, timings, planCache}`.
  Source: https://relatedb.ai/docs/get-started/llms-full.txt
- Output modes: `envelope`, `csv`, `markdown`, `jsonl`, `toon`, `--noheader`, `--format`, `--pretty`. (TOON output itself not yet exercised — see UNVERIFIED.)
  Source: `relate agent-context` flag list
- Bind values as `$parameters` with `--param name=<value>`; never paste values into the statement.
  Source: https://relatedb.ai/docs/get-started/agent-quickstart.md

## Python library

- Pip package: `relate-db`; import: `import relate`. Verified from docs page (not yet pip-installed — see UNVERIFIED).
  Source: https://relatedb.ai/docs/guides/embed/
- `relate.connect(database, namespace="neo4j", read_only=False)` opens a store and returns a connection. Path decides layout: `:memory:`, `./team` (directory), `./team.rl` (single-file).
  Source: https://relatedb.ai/docs/guides/embed/

## Constraints / indexes

- Vector index DDL: `CREATE VECTOR INDEX <name> [IF NOT EXISTS] FOR (<var>:<Label>) ON (<var>.<property>) [WITH ...] [OPTIONS {indexConfig: {...}}]`
- Full-text index DDL: `CREATE FULLTEXT INDEX <name> [IF NOT EXISTS] FOR (<var>:<Label>) ON EACH [<var>.<property>, …]`
- `DROP INDEX <name> [IF EXISTS]`
  Source: https://relatedb.ai/docs/reference/cypher/search/
- Plain `CREATE CONSTRAINT` / `CREATE INDEX` syntax and list-property support NOT yet confirmed from docs or by running. Marked UNVERIFIED.

## Vector / full-text search

- `SEARCH` clause restricts a `MATCH` to an index's top results and names their score. Exact `SEARCH ...` clause syntax and vector functions NOT yet confirmed by running. Marked UNVERIFIED.
  Source: https://relatedb.ai/docs/reference/cypher/search/

## Transactions and write-conflict behaviour

- Writers run side by side but commit one at a time. When two transactions change the same node or relationship, the later commit fails with a retryable write-write conflict instead of overwriting.
  Source: https://relatedb.ai/docs/concepts/transactions-and-concurrency.md
- A persistent store belongs to the process that opened it for writing. A second writable open of the same store fails at once with `storage locked: <path>` (exit code 5, not retryable until the first process exits).
  Source: https://relatedb.ai/docs/concepts/transactions-and-concurrency.md
- Several read-only opens can share a directory store with its writer. A `.rl` file stays exclusive because the whole store is one file (a `.rl` opened `--read-only` works only while no writer holds it).
  Source: https://relatedb.ai/docs/concepts/transactions-and-concurrency.md
- Readers never block and never see a half-finished write; each statement reads the graph as of the last commit before it started.
  Source: https://relatedb.ai/docs/concepts/transactions-and-concurrency.md


## MCP serve command

- Read-only MCP: `relate serve --database PATH --mcp stdio [--read-only[=FRESHNESS]] [--safe]`
  Streamable HTTP: `relate serve --database PATH --mcp PORT [--host HOST] [--auth USER:PASSWORD] [--read-only[=FRESHNESS]] [--safe]`
  Full flag set captured by running `relate serve --help` (database, host, http, origin, mcp, bolt, read-only, load, auth, durability-mode, safe, etc.).
  Source: https://relatedb.ai/docs/reference/server/mcp.md ; `relate serve --help`
- Three MCP tools: `get_schema`, `read_cypher`, `write_cypher`; `write_cypher` is not listed when the store is opened `--read-only`; `read_cypher` refuses writes and schema changes either way. Sessions: none. Auth: none on stdio; HTTP Basic on HTTP transport.
  Source: https://relatedb.ai/docs/reference/server/mcp.md

## relate skill install

- `relate skill install --agent <name>` (one of claude-code, cursor, windsurf, copilot, antigravity, gemini-cli, cline, codex, pi, opencode, junie, vibe). Then `relate agent-context` for the command reference.
  Source: https://relatedb.ai/docs/get-started/agent-quickstart.md
- NOT yet run (`relate skill install --agent cline`). Marked UNVERIFIED.

## UNVERIFIED (isolated behind relate_client.py)

- Plain constraint/index DDL (`CREATE CONSTRAINT`, `CREATE INDEX`) — exact syntax
- List-property support (can a property hold a list of strings?)
- TOON output mode exercised end-to-end
- Full `SEARCH` clause syntax and vector functions
- Python `relate-db` connect/query/transaction/conflict-retry API details and error codes
- `relate skill install --agent cline` run end-to-end

## agent-context output (captured by running `relate agent-context`, v1.5.0)

```
relate v1.5.0 — agent context

Commands (detail: relate agent-context <COMMAND>):
  query          Run a statement session (oneshot, stdin, or shell)
  clone          Copy a database into a new store and exit
  info           Print store metadata for a database without opening it
  pull           Copy a Neo4j/Aura subgraph into a database
  import         Build a new database from CSV or Parquet files
  push           Copy a database subgraph into Neo4j/Aura
  skill          Install, inspect, or remove the embedded agent skill bundle
  upgrade        Update the relate binary (alias: update)
  telemetry      Manage anonymous usage metrics (on, off, status)
  feedback       File a GitHub issue about CLI friction, or manage the agent grant (enable, disable)
  run            Run an installed extension action into a store the host owns
  serve          Host the HTTP Query API and MCP surfaces on a database
  agent-context  Print the compact agent briefing (commands, flags, exit codes)
  extension      Scaffold, install, check, list, or remove command extensions

Query-run flags (relate [OPTIONS] [QUERY]):
  --help --version --database --json --csv --markdown --jsonl --toon --noheader --mode --format --pretty --timings --param --fetch-params --snapshot-format --markdown-body-properties --preview --wal-dir --checkpoint-interval-secs --durability-mode --logical-graph-size-limit --expression-memory-limit --concurrent-logical-workspace-limit --max-traversal-depth --safe --no-safe --agent-mode --no-agent-mode --max-rows --width --timeout --load --read-only --load-csv-dir --load-csv-remote --namespace --command

Exit codes:
  0  success: success, including an empty result
  1  fatal_error: runtime failure: store open or I/O error, capacity limit, query execution failure, internal error
  2  usage_error: unknown flag, bad or missing value, extra positional
  5  conflict: write-write conflict, or the store is locked by another opener
  6  validation_error: the statement is rejected: syntax, semantic or type error
  7  timeout: a statement exceeded --timeout
```
