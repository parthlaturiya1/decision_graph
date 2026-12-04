# DecisionGraph

**Institutional memory for AI coding agents backed by Relate — decisions with receipts.**

DecisionGraph turns scattered ADRs, PR comments, ownership maps, and engineering tasks into a single verifiable **Relate** graph (`data/decisiongraph.rl`). Before an AI agent modifies a file or proposes a change, DecisionGraph briefs it on active constraints, blocks prohibited edits with verbatim source quotes and sanctioned alternatives, traces multi-hop downstream blast radius, and flags contradicting or unproven rules.

---

## The Problem

AI coding agents are fast at writing diffs, but blind to *why* a team chose a rule six months ago:
- A PR outage rule ("never store auth sessions in Redis after last month's 22-minute failover") sits buried in `PR-142#comment-1`.
- An architecture decision ("use token-bucket rate limiting at `api-gateway`") sits in an ADR, while tasks `T-31 -> T-32 -> T-35` depend on it for a promo launch.
- Naive prompt stuffing bloats context and drops citations; vector RAG retrieves loosely similar snippets without component boundaries, active vs superseded state, or multi-hop task dependencies.

When an agent misses one of those rules, the first clue is an outage or a blocked launch.

---

## Why a Graph?

Semantic similarity alone cannot reliably answer structural, temporal, and transitive questions:

1. **Scoped enforcement (`File -> Component <- Decision`):** Why is `redis` blocked in `src/tidewater/auth/session_store.py` (`D-014`) yet permitted in `src/tidewater/catalog/read_through_cache.py` (`D-021`)? Both documents mention "Redis caching" heavily; only component-scoped graph edges distinguish them deterministically.
2. **Multi-hop blast radius (`Decision <-[:DEPENDS_ON]- Task -[:BLOCKS*0..10]-> Task -[:ASSIGNED_TO]-> Person`):** Superseding gateway rule `D-009` impacts `T-31` (hop 2) -> `T-32` (hop 3) -> launch task `T-35` owned by `Alex` (hop 4). `T-35` never mentions `D-009` in text, so vector search cannot connect them.
3. **Contradictions & stale work (`CONFLICTS_WITH`, `SUPERSEDES`):** Detecting that `D-016` and `D-017` both actively constrain `checkout` with opposing rules, or that task `T-19` still depends on superseded `D-003` (replaced by `D-012`), requires explicit edge & status traversal.
4. **Atomic history without overwriting (`accept` transaction):** Replacing an old decision must close the previous rule (`status = 'superseded'`, `valid_until`), activate the new one (`status = 'active'`, `valid_from`), and add `SUPERSEDES` in one transaction while preserving every past receipt.

---

## Why Relate?

DecisionGraph runs directly on **Relate** (`relate-db >= 1.5.0`) using only features verified in our environment ([`docs/RELATE_NOTES.md`](docs/RELATE_NOTES.md)):

- **Embedded single-file store (`data/decisiongraph.rl`):** Zero external database daemon or Docker container required; the seeded Tidewater graph lives in one `94,208`-byte `.rl` bundle.
- **Persistent Cypher + parameterized queries (`--fetch-params`):** Deterministic query execution over 9 node labels and 13 relationship types with explicit JSON parameter binding.
- **Constraints & Indexes:** Uniqueness constraints (`Decision.id`, `Source.id`, `Evidence.id`, `Component.name`, `File.path`, `Task.id`, `Person.name`, `Agent.id`, `Commit.sha`), 3 explicit range indexes (`Decision.status`, `Source.type`, `Task.status`), and 1 full-text index (`decision_ft` over `Decision.title` & `Decision.rationale`).
- **Single-statement write transactions & conflict retry:** Write-back supersession updates old and new decisions in one Cypher transaction; transient write-lock conflicts (exit code `5` / retryable native conflict) trigger automatic backoff retry without partial corruption.
- **Built-in read-only MCP server:** `relate serve --database data/decisiongraph.rl --mcp stdio --read-only` exposes `read_cypher` and `get_schema` directly to Antigravity/IDE agents via `.agents/mcp_config.json`.

> **Environment Note (Dual Backend):** `RelateClient` uses native `relate-db` Cython bindings (`relate.connect`) when available, and automatically falls back to `relate.exe` CLI subprocesses on hosts where OS policy (e.g. Windows App Control) blocks `_native.pyd`, with identical schema, transaction, and persistence guarantees.

---

## Architecture

```
  Engineering Docs (ADRs, PRs, ownership.json, tasks.json)
                          │
                          ▼   validate_evidence_quote() + deterministic ingest
             ┌────────────────────────────┐
             │   Relate Store (.rl file)  │  113 nodes · 139 edges · FT index
             └──────┬──────────┬──────────┘
                    │          │
       ┌────────────┘          └──────────────┐
       ▼                                      ▼
  CLI / Deterministic Core            Agent & Human Surfaces
  • dg brief <files>                  • tidewater/AGENTS.md guardrail workflow
  • dg guard --diff <patch>           • relate serve --mcp stdio --read-only
  • dg blast <decision_id>            • dg ui (offline 3D web studio, 0 CDN)
  • dg health / search / history
  • dg propose | accept | reject
  • dg bootstrap-repo | install-hook      • Enforce staged git commits automatically
```

---

## Graph Model

- **9 Node Labels:** `Person`, `Agent`, `Component`, `File`, `Commit`, `Decision`, `Evidence`, `Source`, `Task`
- **13 Relationship Types:** `OWNS`, `PART_OF`, `CONSTRAINS`, `TOUCHES`, `SUPERSEDES`, `IMPLEMENTS`, `CONFLICTS_WITH`, `SUPPORTED_BY`, `FROM`, `DEPENDS_ON`, `BLOCKS`, `ASSIGNED_TO`, `PROPOSED`
- **Provenance Invariant (`Evidence` Gate):** Every `Evidence` node requires an exact verbatim substring (`source.text[span_start:span_end] == quote`) validated before ingestion and before `dg propose` write-back. History is never deleted or overwritten.

---

## Try It in 60 Seconds

```bash
git clone https://github.com/parthlaturiya1/decision_graph.git
cd decision_graph
make setup && make seed && make demo
```

Or launch the zero-CDN **5-Stage Studio UI** (`http://127.0.0.1:8765/`):

```bash
.venv/bin/dg ui --db data/decisiongraph.rl    # Linux / macOS
.\.venv\Scripts\dg.exe ui --db data/decisiongraph.rl  # Windows
```

### Use on Any Real Repository

```bash
dg bootstrap-repo --repo /path/to/your-repo --db data/myrepo.rl --owner Elena
dg install-hook --repo /path/to/your-repo --db data/myrepo.rl
```

`bootstrap-repo` scans Markdown ADRs (`docs/adr/`, `adr/`, `decisions/`) with exact verbatim `Evidence` spans and maps files/components automatically; `install-hook` writes a `.git/hooks/pre-commit` script running `dg guard --diff -` on every staged commit.

*(Note: on Windows hosts without GNU `make`, create `.venv`, run `pip install -e ".[dev]"`, `python scripts/build_fixture.py --output data/fixture/tidewater`, and `dg seed --db data/decisiongraph.rl`.)*

---

## Example Queries & Real Outputs

All outputs below were captured verbatim from running `dg` against the seeded `data/decisiongraph.rl` store:

### 1. Brief before editing (`dg brief src/tidewater/auth/session_store.py`)
```text
=== DecisionGraph Brief ===
Components: auth-sessions
Owners:     Maya

Active Decisions (3):
  - D-005: JWT with 15-minute expiry
    Rationale: Issue signed JWT access tokens with a strict 15-minute expiry and require refresh rotation for active sessions.
    Owners:    Maya
    Receipt [docs/adr/ADR-005-jwt-15m-expiry.md]: "Issue signed JWT access tokens with a strict 15-minute expiry and require refresh rotation for active sessions."
  - D-014: No Redis for session storage [forbids: redis]
    Rationale: A Redis cluster failover caused a 22-minute login outage and stale revocation reads; keep auth sessions off Redis.
    Owners:    Maya
    Receipt [PR-142#comment-1]: "Do not use Redis for session storage — last month's Redis failover locked out every user for 22 minutes."
  - D-018: In-process LRU cache allowed for auth lookups [alternative to: D-014]
    Rationale: Use a bounded in-process LRU cache (max 4,096 entries, 30-second TTL) for auth session lookups as the sanctioned alternative to Redis.
    Owners:    Maya
    Receipt [docs/adr/ADR-018-auth-inprocess-lru.md]: "Use a bounded in-process LRU cache (max 4,096 entries, 30-second TTL) for auth session lookups as the sanctioned alternative to Redis."
```

### 2. Guard blocks prohibited Redis diff (Exit Code `3`) and allows `D-018` / `D-021`
```text
=== DecisionGraph Guard: BLOCK ===
Touched files:      src/tidewater/auth/session_store.py
Touched components: auth-sessions

Violations (1):
  [BLOCKED] D-014 (No Redis for session storage) on auth-sessions (src/tidewater/auth/session_store.py)
    Matched pattern: 'redis' -> 'redis'
    Owners: Maya
    Receipt [PR-142#comment-1]: "Do not use Redis for session storage — last month's Redis failover locked out every user for 22 minutes."
    Allowed alternative: D-018 — In-process LRU cache allowed for auth lookups
```

Switching `session_store.py` to `AuthLruCache` (`D-018`) or using `redis` inside `src/tidewater/catalog/read_through_cache.py` (`D-021`) both return `=== DecisionGraph Guard: ALLOW ===` (Exit Code `0`), proving component-scoped graph enforcement.

### 3. 4-Hop Downstream Blast Radius (`dg blast D-009`)
```text
=== Blast Radius: D-009 (Token-bucket rate limiting at the gateway) ===
Status:          active
Components:      api-gateway (owner: Sam)
Affected owners: Alex, Sam
Max hop depth:   4

Impacted Tasks (3):
  - Hop 2: T-31 (Tune gateway limits) [status=open, owner=Sam]
  - Hop 3: T-32 (Load test checkout) [status=blocked, owner=Alex]
  - Hop 4: T-35 (Launch promo traffic) [status=blocked, owner=Alex]
```

### 4. Deterministic Health Audit (`dg health`)
```text
=== DecisionGraph Health: 55/100 (CRITICAL) ===
Total issues: 3
Calculation:  100 -10 (1 evidence gaps) -15 (1 stale dependencies) -20 (1 unresolved conflicts) = 55/100

Evidence gaps:
  - D-011: Adopt feature flags (components: checkout)

Unowned / orphan decisions:
  - none

Circular BLOCKS:
  - none

Stale task dependencies:
  - T-19 (Verify order polling backoff) depends on superseded D-003 (replaced by D-012)

Unresolved conflicts:
  - D-016 (Retry failed payments 3 times) CONFLICTS_WITH D-017 (Never auto-retry payments)
```

### 5. Gated Write-Back & Restart Persistence
- **Verbatim provenance gate:** `validate_evidence_quote()` in [`src/decisiongraph/schema.py`](src/decisiongraph/schema.py) checks `source.text[span_start:span_end] == quote` (exact substring match). `dg propose` exits with code `5` (`ProvenanceError`) on paraphrased quotes without writing to Relate.
- **Atomic supersession:** `dg accept <id>` closes the previous Decision (`status = 'superseded'`, `valid_until`), activates the new Decision (`status = 'active'`, `valid_from`), and creates `[:SUPERSEDES]` in a single Relate transaction with automatic retry on write conflict; `dg reject <id>` records `status = 'rejected'` without deleting history.
- **Restart persistence:** `scripts/spike.py` and `POST /api/persistence-check` write to a `.rl` bundle, close the client/process, reopen a fresh `RelateClient`, and read back the persisted nodes and edges.

---

## Benchmarks (`make bench`)

Measured directly on this workspace via `python scripts/bench.py --iterations 3` (`backend: native`, over the seeded `113`-node / `139`-relationship `.rl` store; the seeded `data/decisiongraph.rl` bundle is `94,208` bytes before benchmark write-back):

| Metric / Operation | Min (ms) | Median (ms) | p95 (ms) |
| :--- | ---: | ---: | ---: |
| Fixture build (`build_fixture.py`) | — | 33336.00 | — |
| Cold ingest (`ingest_fixture`) | — | 811.39 | — |
| `propose_decision` (with quote check) | — | 39.86 | — |
| `accept_decision` (atomic supersession) | — | 7.69 | — |
| `brief` (`session_store.py`) | 2.33 | 5.25 | 5.25 |
| `guard_block` (`redis` on auth) | 2.80 | 2.82 | 2.82 |
| `guard_allow` (`redis` on catalog) | 1.78 | 1.80 | 1.80 |
| `blast` (`D-009`, 4 hops) | 1.68 | 3.49 | 3.49 |
| `search_ft` (`decision_ft` query) | 1.04 | 1.18 | 1.18 |
| `health` (full integrity audit) | 4.64 | 4.88 | 4.88 |

---

## Verification (`pytest` & `ruff`)

- `ruff check .`: `All checks passed!` (`0` errors)
- `pytest -v`: `33 passed, 1 skipped` (`test_ui_create_server_live_socket_when_permitted` skips automatically inside restricted loopback sandboxes; live `dg ui` HTTP/JSON endpoints are additionally verified via `_FakeSocket` and live server probes on `http://127.0.0.1:8765/`)
- `python scripts/spike.py`: verifies `.rl` store creation in one OS process (`pid=27732`) and read-back in a separate OS process (`pid=10112`)

---

## Limitations

1. **Deterministic AST + regex guard:** `dg guard` parses valid Python additions using Python's `ast` module (excluding comments and function/module docstrings while detecting imports/calls/literals) and falls back to comment-stripped, identifier-bounded matching on partial or non-Python diffs, plus directory-prefix component inheritance.
2. **Exact verbatim provenance:** `validate_evidence_quote()` requires an exact contiguous substring match against the ingested `Source` document — paraphrased or whitespace-altered quotes are intentionally rejected to prevent LLM hallucinations.
3. **Single-machine Relate bundle:** Designed as a zero-ops local/repo `.rl` store with atomic single-statement retry rather than a multi-node distributed database.

---

## Synthetic Data Notice

All people (`Maya`, `Alex`, `Sam`, `Jo`, `Priya`), components (`auth-sessions`, `checkout`, `catalog`, `api-gateway`, `inventory`), ADRs, PR comments, and tasks inside `data/fixture/tidewater` are **100% synthetic engineering test data** generated deterministically by [`scripts/build_fixture.py`](scripts/build_fixture.py). No real company repositories, credentials, or user records exist in this repository.

---

## AI & Tooling Disclosure

- **Graph Database:** **Relate by Neo4j** (`relate-db >= 1.5.0`, `relate` CLI `v1.5.0`, Apache 2.0 binary) for embedded `.rl` persistence, Cypher traversal, constraints/indexes, full-text search, and read-only MCP (`relate serve --mcp stdio --read-only`).
- **AI Coding Agents & Models Used:** Built with **Google Antigravity** (AI coding assistant powered by **Gemini** models, including Gemini 4 Hydrogen for the final audit/3D UI overhaul and earlier Gemini models for initial scaffolding, tests, and documentation).
- **Third-Party Tools & Runtime Dependencies:** Python 3.12+ stdlib (`http.server`, `ast`, `json`, `argparse`, `pathlib`, `subprocess`), `git`, `pytest`, `ruff`, and [`Nutlope/hallmark`](https://github.com/Nutlope/hallmark) (`sloplint.mjs` used during earlier UI prototyping).
- **Runtime Network Isolation:** DecisionGraph's deterministic reasoning core (`brief`, `guard`, `blast`, `health`, `propose`/`accept`/`reject`) and offline `dg ui` require zero external API calls, zero LLM calls, and zero network CDNs.

---

## License

MIT — see [`LICENSE`](LICENSE).
