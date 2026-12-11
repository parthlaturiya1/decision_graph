# DecisionGraph demo video script

**Target runtime:** 1:45–1:55. Start from a fresh store: `py -3 scripts/demo.py --reseed`.
Keep the browser window and one terminal visible.

## 0:00–0:12 — The problem

**Show:** The running viewer. Slowly orbit the graph once.

**Say:** “Coding agents repeat rejected decisions because the reason is buried in project history. DecisionGraph keeps decisions in a graph, with their evidence, owners and consequences. Decisions with receipts.”

## 0:12–0:40 — Ask the graph

**Show:** In *Pre-flight check*, pick `auth-sessions`, click the chip *Replace session storage with Redis*, press **Check against the graph**.

**Say:** “This is a real question from an agent: may I replace session storage with Redis? The answer is BLOCKED. Decision D-014 forbids it, and the graph hands back the receipt: the ADR line, the incident comment from PR 42, the owner Maya, and the commits that removed Redis. Not a keyword hit — a path.”

**Show:** Open *See the Cypher that produced this verdict* for two seconds.

**Say:** “These are parameterized Cypher queries against the local Relate store.”

## 0:40–1:05 — Explore the connected context

**Show:** *Explore graph* tab, search `webhooks`, click `D-012`.

**Say:** “Click a decision and its path lights up: the evidence, the source, the component it constrains, the owner, and the older decision it replaced. Here D-012 superseded D-003, so nobody proposes polling again.”

**Show:** Health panel: 80/100, one evidence gap, one contradiction.

**Say:** “Health is honest. D-011 has no evidence, so it shows a gap. D-016 and D-017 are both active and contradict each other, so the graph reports the conflict instead of hiding it.”

## 1:05–1:28 — Same check in the terminal

**Run:**

```bash
PYTHONPATH=src python -m decisiongraph.cli guard --component auth-sessions --plan "Replace session storage with Redis"
```

**Say:** “The same check is one command, with exit code 2, so an agent can call it before it edits code. The guard is deterministic: it checks explicit stored patterns and says so. It never guesses.”

## 1:28–1:50 — Close

**Show:** README quickstart and the repository on GitHub.

**Say:** “One command seeds the synthetic project and opens this view. Relate is the graph store: one `.rl` file that judges can open and query. DecisionGraph: decisions with receipts.”

## Capture notes

- Terminal text large; keep terminal and browser both visible.
- Run `py -3 scripts/demo.py --reseed` right before recording.
- Say once that all people, commits and documents are synthetic.
- Do not show keys, unrelated windows or desktop notifications.
- `docs/site/` is a static snapshot for GitHub Pages, not the live app. Record the live app.
