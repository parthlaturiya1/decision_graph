# Relate Notes (Verified Facts Only)

All facts below were directly verified on this environment (`Relate v1.5.0`, `relate-db 1.5.0`) using the listed commands or installed package files. Anything not executed locally is marked **UNVERIFIED**.

## 1. Binary & Version
- **Installed binary:** `C:\Users\HP\AppData\Local\Programs\relate\relate.exe`
- **Command:** `relate --version`
  - Output: `Relate v1.5.0` / `License: Apache 2.0 (binary)`
- **Agent briefing command:** `relate agent-context` (and `relate agent-context <COMMAND>` for `query`, `serve`, `skill`, etc.)

## 2. Single-File Store (`.rl`) & Persistence
- **Command:** `relate --database <path>.rl ...` or `relate query --database <path>.rl ...`
- Passing a path ending in `.rl` creates and persists a single-file bundle (`layout: "bundle"`, `codec: "parquet"`, `format_version: 5`).
- Verified via `relate info --database <path>.rl --json`, which reports `layout`, `checkpoint_lsn`, `node_count`, `rel_count`, `indexes`, `constraints`, `wal_segments`, `total_bytes` without opening a write session.
- **Note on flag ordering:** Always pass `--database PATH` with `-c`/`--command`. Passing a bare positional `:memory:` alongside `-c` fails with exit code 2 (`Error: --command cannot be combined with a positional query`).
- **Read-only access:** `--read-only` or `--read-only=snapshot` (for `.rl`, `--read-only=live` is refused per `relate --help`, and a `.rl` file opens read-only only while no writer holds it).

## 3. Running Cypher from CLI & Output Modes
- **One-shot:** `relate query --database <db> --json -c "<CYPHER>"`
- **Multi-statement via stdin:** Pipe `;`-separated Cypher statements to `relate query --database <db> --json`.
  - **Verified behavior:** Each `;`-separated statement runs and commits independently (`statement 2 of 2 failed; 1 completed and committed; 0 not run`).
  - **No `BEGIN`/`COMMIT` keywords on CLI:** Verified `relate query --json -c "BEGIN; RETURN 1 AS x; COMMIT"` fails with exit code `6` (`validation_error`, unexpected token `"BEGIN"`).
  - **Single-statement atomicity:** A single Cypher statement (e.g. `CREATE (a...) WITH a CREATE (b...)`) runs in one atomic transaction; if the second part fails (`ConstraintValidationFailed`, exit 6), the earlier `CREATE` in that same statement is rolled back.
- **Parameters:**
  - `--param N=V` (repeatable; `V` parsed as JSON scalar/list, bare words are strings). Avoid PowerShell quote-stripping by invoking via `subprocess.run` directly or using `--fetch-params`.
  - `--fetch-params N=PATH` reads a JSON file at `PATH` and binds its parsed value as `$N` (verified with multiline text, single quotes, double quotes, nested maps, lists, and `null`).
- **Output formats:** `--json` (auto-indented on TTY, compact when piped; JSON object `{"data": [...], "timings": {...}, "planCache": ...}`), `--pretty`, `--jsonl`, `--toon` (TOON compact rows), `--csv`, `--markdown`, `--mode envelope`.

## 4. Python Library (`relate-db`) & Windows CLI Subprocess Fallback
- **PyPI package:** `relate-db` (`1.5.0` installed in `.venv`, exposes `import relate`).
- **API documented in installed `.venv/Lib/site-packages/relate/__init__.py` and `.agents/skills/relate/SKILL.md`:**
  - `db = relate.connect(":memory:" | "./path.rl", read_only=False)`
  - `db.execute(cypher, params_dict)` (named `$param` keys; `None` must be passed explicitly for null params)
  - Transactions: `db.autocommit = False`, `db.commit()`, `db.rollback()`.
  - Native exceptions carry `.kind`, `.tck_class`, `.neo4j_code`, `.gql_status`, `.stage`, `.retryable`.
- **CRITICAL WINDOWS FINDING (Verified locally):**
  - Importing `relate` on this Windows host fails with:
    `ImportError: DLL load failed while importing _native: An Application Control policy has blocked this file.` (both inside and outside the sandbox).
  - Because Windows Application Control blocks `_native.pyd`, `src/decisiongraph/relate_client.py` MUST support:
    1. Native `relate-db` (`relate.connect`) when `_native.pyd` loads (e.g., Linux/macOS/CI), AND
    2. Automatic fallback to `relate.exe` CLI subprocess (`relate query --database <db> --json --fetch-params ...`) when `relate._native` is blocked/unavailable.
- **UNVERIFIED locally:** Live execution of native `relate.connect()` / `db.autocommit = False` on Windows (blocked by local Application Control policy; will be verified on Linux CI or after policy exemption).

## 5. Constraints, Indexes, Lists, Full-Text & Vector Syntax
All verified via `relate --database ... --json -c ...`:
- **Uniqueness constraint:**
  `CREATE CONSTRAINT decision_id IF NOT EXISTS FOR (d:Decision) REQUIRE d.id IS UNIQUE`
  - Appears in `SHOW CONSTRAINTS` as `NODE_PROPERTY_UNIQUENESS`.
  - Duplicate insert fails with exit code `6` (`ConstraintValidationFailed`).
- **Range index:**
  `CREATE INDEX decision_status IF NOT EXISTS FOR (d:Decision) ON (d.status)`
- **Full-text index & query:**
  - `CREATE FULLTEXT INDEX decision_ft IF NOT EXISTS FOR (d:Decision) ON EACH [d.title, d.rationale]`
  - `CALL db.index.fulltext.queryNodes('decision_ft', 'Redis') YIELD node, score RETURN node.id AS id, score`
- **Vector index & query:**
  - `CREATE VECTOR INDEX d_vec IF NOT EXISTS FOR (d:Decision) ON (d.embedding) OPTIONS {indexConfig: {\`vector.dimensions\`: 3, \`vector.similarity_function\`: 'cosine'}}`
  - Store with `vector([1.0, 0.0, 0.0], 3, FLOAT32)`
  - Query with `CALL db.index.vector.queryNodes('d_vec', 1, vector([1.0, 0.0, 0.0], 3, FLOAT32)) YIELD node, score RETURN node.id AS id, score`
- **List properties:**
  - Natively supported on nodes, e.g. `forbid_patterns: ['redis', 'elasticache']`, returned cleanly as JSON arrays.
- **Verified DecisionGraph schema DDL (`SHOW CONSTRAINTS; SHOW INDEXES;`):**
  - All 9 node uniqueness constraints (`Person.name`, `Agent.id`, `Component.name`, `File.path`, `Commit.sha`, `Decision.id`, `Evidence.id`, `Source.id`, `Task.id`), 3 range indexes (`Decision.status`, `Source.type`, `Task.status`), and 1 `FULLTEXT` index (`decision_ft` on `Decision[title, rationale]`) create cleanly with `IF NOT EXISTS` and report `state: "ONLINE"`.
- **Variable-length multi-hop traversals:**
  - Verified against `data/decisiongraph.rl`: `OPTIONAL MATCH p=(t0)-[:BLOCKS*0..10]->(tn:Task)` with `CASE WHEN p IS NULL THEN [] ELSE [x IN nodes(p) | x.id] END` and `length(p)` executes cleanly in ~4–6 ms.

## 6. Exit Codes & Concurrency / Write-Conflict Behavior
Verified via `relate agent-context` and concurrent subprocess stress test on a `.rl` file:
- `0` — `success` (including empty result)
- `1` — `fatal_error` (store open/I/O error, capacity limit, internal error)
- `2` — `usage_error` (unknown flag, bad value)
- `5` — `conflict` (write-write conflict, or store locked by another opener)
  - **Verified with 4 concurrent writers on one `.rl` file:** 1 succeeded (`RC: 0`), 3 failed with `RC: 5` and stderr `Failed to open Relate: storage locked: ...`.
  - Retry strategy in `relate_client.py`: retry with exponential backoff + jitter on CLI exit code `5` (and in native mode when `exc.retryable is True`).
- `6` — `validation_error` (syntax, semantic, type, or constraint violation; JSON error includes `"retryable": false`)
- `7` — `timeout` (statement exceeded `--timeout`)

## 7. MCP & HTTP Server (`relate serve`)
Verified via `relate serve --help`, `relate agent-context serve`, and live JSON-RPC stdio round-trip against `data/decisiongraph.rl`:
- `relate serve --database PATH [--host HOST] [--http PORT] [--mcp PORT|stdio] [--read-only[=FRESHNESS]] [--auth USER:PASSWORD]`
- `--mcp stdio`: newline-delimited JSON-RPC on stdin/stdout (no auth challenge), ideal for local MCP host integration.
- `--mcp PORT`: streamable HTTP MCP transport on `--host:PORT`.
- `--http PORT`: HTTP Query API v2 (`POST /db/<name>/query/v2` + `GET /`).
- **Verified live MCP tools (`relate-mcp 1.5.0`)** via `relate serve --database data/decisiongraph.rl --mcp stdio --read-only`:
  - `read_cypher(statement, parameters?, timeout_seconds?)` — executes one read-only Cypher statement and returns columns, rows, counters, timings, and query plan (`RANGE INDEX d:Decision(id)` executed in `4.54 ms`). Rejects write/DDL statements.
  - `get_schema(sample_size?)` — returns node labels, counts, inferred property types, and outgoing relationships.

## 8. Embedded Agent Skill (`relate skill`)
Verified via `relate skill --help` and `relate skill list`:
- `relate skill install|remove|list|check [--agent NAME] [--force]`
- `relate skill list` detects `claude-code`, `copilot`, `antigravity` (`C:\Users\HP\.gemini\antigravity\skills\relate`), `gemini-cli`, `cline`, `codex`.
- Python package `relate-db` also bundles `.agents/skills/relate/SKILL.md` inside `site-packages/relate/`.
