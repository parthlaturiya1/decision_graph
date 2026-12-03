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
- **Constraints & Indexes:** Uniqueness constraints (`Decision.id`, `Source.id`, `Evidence.id`, `Component.name`, `File.path`, `Task.id`, `Person.name`, `Agent.id`, `Tag.name`), 3 range indexes (`Decision.status`, `Decision.decided_at`, `Evidence.source_id`), and 1 full-text index (`decision_ft` over `Decision.title` & `Decision.rationale`).
- **Single-statement write transactions & conflict retry:** Write-back supersession updates old and new decisions in one Cypher transaction; transient write-lock conflicts (Relate CLI exit code `5`) trigger automatic backoff retry without partial corruption.
- **Built-in read-only MCP server:** `relate serve --database data/decisiongraph.rl --mcp stdio --read-only` exposes `read_cypher` and `get_schema` directly to Antigravity/IDE agents via `.agents/mcp_config.json`.

> **Environment Note (Windows App Control):** On hosts where OS policy blocks unsigned native Cython binaries (`_native.pyd`), `RelateClient` transparently executes through `relate.exe` CLI subprocesses with identical schema, transaction, and persistence guarantees.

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
  • dg blast <decision_id>            • dg ui (offline 3D/4D web studio, 0 CDN)
  • dg health / search / history
  • dg propose | accept | reject
  • dg bootstrap-repo | install-hook      • Enforce staged git commits automatically
```

---

## Graph Model

- **9 Node Labels:** `Decision`, `Source`, `Evidence`, `Component`, `File`, `Task`, `Person`, `Agent`, `Tag`
- **13 Relationship Types:** `SUPPORTED_BY`, `FROM`, `PROPOSED`, `OWNS`, `CONSTRAINS`, `PART_OF`, `DEPENDS_ON`, `BLOCKS`, `ASSIGNED_TO`, `SUPERSEDES`, `ALTERNATIVE_TO`, `CONFLICTS_WITH`, `TAGGED`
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

### 2. Guard blocks prohibited Redis diff (Exit Code `3`)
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

Evidence gaps:
  - D-011: Adopt feature flags (components: checkout)

Stale task dependencies:
  - T-19 (Verify order polling backoff) depends on superseded D-003 (replaced by D-012)

Unresolved conflicts:
  - D-016 (Retry failed payments 3 times) CONFLICTS_WITH D-017 (Never auto-retry payments)
```

---

## Benchmarks (`make bench`)

Measured directly on this workspace via `python scripts/bench.py --iterations 3` (`backend: cli`, Windows host using the `relate.exe` CLI subprocess fallback over the `94,208`-byte `.rl` store containing `113` nodes and `139` relationships):

| Metric / Operation | Min (ms) | Median (ms) | p95 (ms) |
| :--- | ---: | ---: | ---: |
| Fixture build (`build_fixture.py`) | — | 10669.74 | — |
| Cold ingest (`ingest_fixture`) | — | 3897.47 | — |
| `propose_decision` (with quote check) | — | 155.30 | — |
| `accept_decision` (atomic supersession) | — | 81.10 | — |
| `brief` (`session_store.py`) | 82.68 | 85.69 | 85.69 |
| `guard_block` (`redis` on auth) | 87.69 | 94.61 | 94.61 |
| `guard_allow` (`redis` on catalog) | 81.43 | 85.86 | 85.86 |
| `blast` (`D-009`, 4 hops) | 84.70 | 92.97 | 92.97 |
| `search_ft` (`decision_ft` query) | 28.18 | 33.90 | 33.90 |
| `health` (full integrity audit) | 104.23 | 104.88 | 104.88 |

*Note: Per-query latencies above include Windows `relate.exe` subprocess startup overhead (~`30–100 ms`). On Linux CI where `relate._native` Cython bindings load natively, in-process timings are expected to be lower (**UNVERIFIED** on Windows due to App Control policy blocking `_native.pyd`).*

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

- **Coding & Architecture Agent:** Built in **Google Antigravity** (AI coding agent powered by **Gemini** models) for scaffolding, graph schema, deterministic core, CLI, tests, and the offline HTML5 3D/4D canvas studio.
- **UI Quality Linting:** [`Nutlope/hallmark`](https://github.com/Nutlope/hallmark) (`sloplint.mjs`) ran locally as an offline HTML/CSS quality checker on the static frontend.
- **Runtime Dependencies:** `relate-db >= 1.5.0`, Python 3.12+ stdlib (`http.server`, `json`, `argparse`, `pathlib`), `pytest`, and `ruff`. All `decisiongraph` core reasoning and `dg ui` runtime require zero external API calls and zero network CDNs.

---

## License

MIT — see [`LICENSE`](LICENSE).
