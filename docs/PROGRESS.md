# DecisionGraph progress

Updated 2026-12-11.

## Working in this checkout

- Relate v1.5.0 CLI subprocess adapter with parameterized queries, envelope parsing, error mapping, and chunked writes for Windows command-line limits.
- Deterministic synthetic Tidewater fixture with ADRs, PR comments, source-control history, decisions, components, tasks, owners, and evidence.
- Ingest rebuilds a local `.rl` graph. Evidence quotes are checked as verbatim substrings before writes. D-011 intentionally demonstrates an evidence gap.
- CLI commands: `health`, `brief`, `guard`, and `blast`.
- Loopback-only HTTP adapter and vendored 3D graph viewer at `python -m decisiongraph.web` (`http://127.0.0.1:8765`). It reads graph nodes, edges, health, evidence gaps, contradictions, and decision receipts from the same local Relate store.
- The guard is deterministic and evaluates configured forbidden patterns. It does not claim general semantic understanding.
- `docs/DEMO_SCRIPT.md` is aligned with the current command behavior.

## Verification completed

- `python -m pytest -q -p no:cacheprovider`: 27 passed on 2026-12-11.
- Fresh-store CLI smoke run: ingest, `brief`, blocking `guard` case (exit code 2), `health`, and `blast` all completed successfully.
- Fresh-store viewer adapter smoke run: 100 graph nodes, 100 edges, health, D-011 gap, active conflict, and D-014 receipts were returned.
- Opened the viewer in Windows Chrome and verified the 100-node graph, health counters, Redis search, and D-014 owner and exact source receipts.
- `GET /`, `/api/health`, `/api/graph`, `/static/3d_graph.js`, and `/static/vendor/three.min.js` returned successfully. Fixed `/static/...` path mapping, which had left the page stuck before the 3D scripts loaded.
- `node --check ui/static/3d_graph.js` passed.
- The first ingest attempt exposed a Windows process command-line length limit; ingest now splits CLI batches into groups of 20.

## Before public submission

- Push the completed branch to the public repository and add the required Relate hackathon topic in GitHub.
- Record and upload an accessible demo of no more than two minutes; use actual CLI output, not the static concept preview.
- Add the final public repository and video links to the hackathon submission form, and verify access from a signed-out browser.
- Mention that the fixture is synthetic and that the guard checks explicit patterns only.

## Relate implementation note

All Relate access in this checkout is isolated in `src/decisiongraph/relate_client.py` and uses the CLI subprocess path. The native Python binding is not used. See [`RELATE_NOTES.md`](RELATE_NOTES.md) for verified commands and known limits.
