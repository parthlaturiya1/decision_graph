# DecisionGraph demo video script

**Target runtime:** 1:45–1:55. Record from the freshly seeded local Relate store. Keep both the app and terminal live in the recording.

## 0:00–0:15 — The problem

**Show:** DecisionGraph title and the running local viewer.

**Say:** “Coding agents can repeat a rejected approach when the reason is buried in project history. DecisionGraph connects decisions to the components they affect and keeps the source receipt beside each decision.”

## 0:15–0:45 — Explore the 3D graph

**Show:** Orbit the graph, search for “Redis”, choose D-014, and keep its side panel readable.

**Say:** “This is the live graph from the local Relate store. Decisions, components, evidence, sources, files, and commits each have their own visual layer. Selecting D-014 shows its owner, rationale, and exact source quotes.”

## 0:45–1:10 — Guard before editing

**Run in a terminal:** `python -m decisiongraph.cli guard --component auth-sessions --plan "Replace session storage with Redis"`

**Say:** “Before changing code, the guard checks the plan against the explicit rules for this component. It blocks Redis and points back to D-014. The check is deterministic and explainable.”

**Optional:** Show the allowed result with `--plan "Add a metrics counter"`. Explain that a clear result means no stored rule matched; it is not a promise that every natural-language conflict was detected.

## 1:10–1:35 — Health and impact

**Show:** The health and conflict counts in the viewer; then select a checkout decision and show its direct graph neighbors. In the terminal, run `python -m decisiongraph.cli health` and `python -m decisiongraph.cli blast --component checkout`.

**Say:** “The health panel makes evidence gaps and active conflicts visible. D-011 is intentionally missing evidence in this fixture, so the system reports the gap instead of inventing a citation. The impact view follows graph links to related checkout decisions, files, and commits.”

## 1:35–1:52 — Close

**Show:** README setup commands and the public repository URL.

**Say:** “The demo runs locally on a synthetic project, with Relate as its graph store. The README explains setup and the limits: this prototype checks configured guard patterns, while broader semantic review remains with the developer. DecisionGraph: decisions with receipts.”

## Capture notes

- Run `python scripts/build_fixture.py`, then `python -m decisiongraph.ingest`, then `python -m decisiongraph.web` before recording.
- Keep terminal text large and the demo below two minutes. Upload video accessibly without requiring judges to sign in.
- All people, commits, and project data are synthetic. Do not show private data, keys, or unrelated desktop notifications.
- The separate concept-preview HTML is static. The recording should show this local viewer and actual CLI results.
