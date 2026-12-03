# PROMPTS (Antigravity): paste in one at a time

Antigravity changes quickly. Where this file disagrees with what you see in the app, trust the app and tell me.

## Setup (once)
1. **Install and sign in:** install the Antigravity IDE (the `agy` CLI is optional) and sign in with your Google account. Check inside the app which models and quotas your account gets. Free-tier limits vary, so expect to hit them if you send huge prompts. Pick the strongest model offered for P1 to P3.
2. **Repo:** create a NEW public GitHub repo, clone it, and copy these files into the root: `AGENTS.md`, `PROJECT_SPEC.md`, `PROMPTS_ANTIGRAVITY.md`. Antigravity reads `AGENTS.md` as always-on rules, so you do not need a separate GEMINI.md. **Do not create both:** if `GEMINI.md` exists it takes precedence over `AGENTS.md` and can silently override our rules.
3. **Keep the rules file short.** It is loaded on every prompt. Ours is about 3 KB, which is fine. Put detail in `PROJECT_SPEC.md` (the agent reads it on demand), not in the rules file.
4. **Open the repo folder** in Antigravity and use the agent pane. One prompt per conversation. After each: tests pass, a commit exists, then start a fresh conversation. State carries over through `docs/PROGRESS.md`.
5. **Plan first, every time.** Start each prompt with: *"Plan first. Show me the plan and wait for me to say 'go' before editing any file."* If your version offers a planning mode, use it too.
6. **Terminal safety:** keep command approval on (review before running), especially for P0 installs. Do not enable fully automatic execution on your own machine.
7. **Skip workflows.** Some guides say legacy `.agents/workflows` stop working after October 19, 2026. Use `AGENTS.md` only (plus optional skills if you already know them).
8. **MCP (after P4 verifies the Relate command):** project servers go in `.agents/mcp_config.json` and global ones in `~/.gemini/config/mcp_config.json`, as a `mcpServers` object. Older guides mention `~/.gemini/antigravity/mcp_config.json`. The safest route is in the app: Agent pane, MCP Servers, Manage MCP Servers, View raw config, which opens the correct file for your version. In the CLI, `/mcp` opens the manager. Never copy launch arguments from this file, because P4 must verify the real Relate flags first.
9. **Demo recording tip:** nested `AGENTS.md` files are an opt-in setting, so for the video open `fixture/tidewater` as its OWN workspace. Then its `AGENTS.md` (telling the agent to run `dg brief` and `dg guard`) is the root rules file and nothing from the main repo interferes.
10. **When something fails,** paste the exact error with: *"Read docs/RELATE_NOTES.md, find the root cause, propose the smallest fix, and don't touch unrelated files."*

Schedule: P0 Dec 3, P1 to P2 Dec 4, P3 Dec 5, P4 to P5 Dec 6, P6 to P7 Dec 7, P8 Dec 8 (freeze), video Dec 9, submit Dec 10.

---

## P0: Verify Relate and create the skeleton (do this today)
```
Read AGENTS.md and PROJECT_SPEC.md. Do NOT write application code yet.

1. Check whether Relate is installed (`relate --version`). If it is not, tell me the exact install command from relatedb.ai and wait for me.
2. Run `relate agent-context` and read the quickstart at relatedb.ai.
3. Create docs/RELATE_NOTES.md with VERIFIED facts only, each with the command or page that proves it: how to create/open a single-file store; how to run Cypher from the CLI; JSON/TOON output options; Python library install name and basic usage (and a CLI-subprocess fallback if the Python library is awkward); how to declare constraints/indexes; vector and full-text syntax; list-property support; transaction and write-conflict behaviour and error codes; the MCP serve command and flags; `relate skill install`.
4. Write scripts/spike.py: create ./data/spike.rl, write 3 nodes and 2 relationships, exit, reopen in a NEW process and read them back. Run it and show me the output.
5. Create the repo skeleton from PROJECT_SPEC.md (Makefile with stub targets, pyproject.toml, MIT LICENSE, .gitignore, README stub, docs/PROGRESS.md, docs/IDEAS.md).
6. Commit. Stop and report what is verified and what is UNVERIFIED.
```

## P1: Client, schema and seed data
```
Read AGENTS.md, PROJECT_SPEC.md, docs/RELATE_NOTES.md, docs/PROGRESS.md.
Implement src/decisiongraph/relate_client.py (the ONLY module that touches Relate; connection, run query, transactions, retry on write conflict, clear errors) and schema.py (constraints/indexes and typed models for every node and relationship in the spec).
Then write scripts/build_fixture.py to deterministically build the "Tidewater" synthetic fixture: a small git repo (about 25 files, about 40 commits, fixed dates/authors), ADR markdown files, PR-comment JSON. Everything labelled synthetic.
Add tests for the client and schema using temp stores. `make test` must pass. Update PROGRESS.md and commit.
```

## P2: Ingest (deterministic, no LLM)
```
Read the rules, spec and notes. Implement ingest.py: parse the fixture's git history, ADRs and PR JSON into the graph exactly as in PROJECT_SPEC.md (all decisions, evidence, sources, tasks, relationships, the D-003/D-012 supersession, the D-016/D-017 conflict, the evidence-less D-011).
Enforce: every Evidence quote must be a verbatim substring of its Source text, otherwise ingestion fails loudly.
Make `make seed` produce data/decisiongraph.rl from scratch, idempotently (running it twice gives the same graph). Write tests, including the verbatim-quote rejection. Update PROGRESS.md, commit.
```

## P3: The deterministic reasoning core
```
Implement queries.py, guard.py and health.py per the spec: brief, guard, blast, history, contradictions, evidence gaps, circular-dependency detection, stale-dependency detection, health score.
Use real graph traversals (multi-hop) for blast and brief. Mind relationship directions; test each query against the fixture and assert the exact expected results in acceptance tests 3, 4 and 8.
Include one test building a deliberately broken graph (a cycle, an orphan) to prove health catches it. No LLM anywhere in this task. Update PROGRESS.md, commit.
```

## P4: CLI and agent integration
```
Implement cli.py (`dg seed|brief|guard|blast|health|ui`, every command with --json, clear exit codes).
Create fixture/tidewater/AGENTS.md instructing coding agents to run `dg brief <files>` before editing and `dg guard --diff` before finishing, and to stop and ask when a decision blocks them.
Using docs/RELATE_NOTES.md, add a documented way to run Relate's own read-only MCP server against data/decisiongraph.rl and a short docs/MCP.md with the exact verified commands. Then register the same server for Antigravity in the project's .agents/mcp_config.json (a `mcpServers` object) using the format Antigravity documents, and confirm the tools are listed in the MCP manager.
Write scripts/demo_run.sh that replays the scripted demo (guard blocking the Redis diff, blast radius of D-009, health) with deterministic output. Update PROGRESS.md, commit.
```

## P5: Gated write-back and concurrency
```
Implement `dg propose`, `dg accept`, `dg reject` per the spec: propose requires a source and a verbatim quote and creates a `proposed` decision (never active); accept does the supersession in ONE transaction; reject records the outcome. Add `PROPOSED` provenance (person or agent).
Add a concurrency test: two processes propose/accept at the same time; verify no corruption and a deterministic result using the retry behaviour verified in RELATE_NOTES.md. Update PROGRESS.md, commit.
```

## P6: Minimal UI
```
Build a single static page served by `dg ui` (Python stdlib or FastAPI is fine). Vendor any graph library locally (no CDN, must work offline). Features only: show the graph; search a decision; highlight the brief/blast path; side panel with the evidence quote, source and owner; a health score badge. No React/Next.js. Make it look clean and readable in a 1080p screen recording. Update PROGRESS.md, commit.
```

## P7: Stretch (ONLY if P1 to P6 are solid and tested)
```
Pick at most one, and ask me which first: (a) full-text or vector search combined with traversal in a single Relate query (use only syntax verified in RELATE_NOTES.md; precompute embeddings or use full-text so offline still works); (b) a thin MCP server exposing brief, guard, blast, propose; (c) optional `--llm` extraction mode with quote validation, off by default. Keep `make demo` offline and unchanged.
```

## P8: README, CI, fresh-clone proof (FEATURE FREEZE after this)
```
Write README.md for judges: one-line pitch; the problem; "Why a graph?" (the exact questions vector search cannot answer); "Why Relate?" (embedded single-file store, persistence, transactions, agent mode/MCP, only features we actually use); architecture diagram (ASCII); graph model; "Try it in 60 seconds" (`make setup && make seed && make demo`); example queries and outputs (real outputs from the repo); a `make bench` section with real measured numbers only; limitations; synthetic-data note; AI/tool disclosure (list every AI tool and model used, including Antigravity and the model behind it); license.
Add scripts/fresh_clone_test.sh (clone to a temp dir, run the one-command flow, assert acceptance tests) and a GitHub Actions workflow that runs tests. Run the fresh-clone test and show me the result. Commit.
```

## P9: Demo hardening
```
Make the demo repeatable: seed the exact scenario, make demo outputs deterministic, add `make demo-reset` to restore the clean state between takes. Write docs/DEMO_SCRIPT.md with the shot list, exact commands and expected on-screen output for each scene (about 100 seconds total). List anything that could go wrong on camera and a fallback for each.
```

## P10: Final audit (Dec 10)
```
Audit the repo against the Submission reminders in AGENTS.md and the acceptance tests in PROJECT_SPEC.md. Verify from a fresh clone on a clean directory. Report every gap, any UNVERIFIED claim still in the README, any number not backed by `make bench`, and anything that needs a manual step from me (topics, public visibility, video link, Devpost form). Do not add features.
```
