# DecisionGraph — 100-Second Hackathon Demo Script

Total runtime target: **~100 seconds** (5 crisp shots, showing both the live Relate-backed UI and real terminal commands).

## Before Rolling Camera
Reset `data/decisiongraph.rl` back to the deterministic seeded snapshot (`113` nodes, `139` relationships, Health `55/100`):

- **Linux / macOS:** `make demo-reset`
- **Windows PowerShell:**
  ```powershell
  $env:PYTHONPATH = "src"
  .\.venv\Scripts\python.exe -m decisiongraph.cli seed --db data/decisiongraph.rl --rebuild-fixture --reset-db
  ```
- Launch the offline UI server (`http://127.0.0.1:8765/`):
  ```powershell
  .\.venv\Scripts\python.exe -m decisiongraph.cli ui --db data/decisiongraph.rl --no-open
  ```

---

## Shot List & Verbatim Expected Output

### Shot 1 (0:00 – 0:20) — Overview: Live 3D Decision Graph & Guard Moment
- **On screen:** Open `http://127.0.0.1:8765/` (`Overview`). Show the live header badge (`LOCAL GRAPH · 113N / 139R`). Drag the **Live Decision Graph** 3D tilted perspective view (`D-009 -> api-gateway -> T-31 -> T-32 -> T-35`) and click `T-35` (or use keyboard node pills) to inspect `Alex`'s launch ownership.
- **Show the bottom Guard Split Card:** Point to `D-014 · ACTIVE` blocking Redis with Maya's exact PR-142 quote (`"Do not use Redis for session storage — last month's Redis failover locked out every user for 22 minutes."`) and the `D-018` LRU safe alternative.
- **Narration:** *"AI coding agents forget why teams said no. DecisionGraph stores rules, files, owners, and verbatim receipts in one local Relate graph."*

---

### Shot 2 (0:20 – 0:45) — Live Guard: Auth Redis Blocked (D-014), LRU Allowed (D-018), Catalog Redis Allowed (D-021)
- **Terminal (`make demo` or direct CLI):**
  ```bash
  dg brief src/tidewater/auth/session_store.py
  dg guard --diff - <<'EOF'
  diff --git a/src/tidewater/auth/session_store.py b/src/tidewater/auth/session_store.py
  +import redis
  +client = redis.Redis(host="localhost")
  EOF
  ```
- **Exact On-Screen Output (Exit Code `3`):**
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
- **In UI (`Guard` tab or Overview presets):** Toggle `2. Auth + D-018 LRU` (`EXIT 0: ALLOWED`) and `3. Catalog + Redis (D-021)` (`EXIT 0: ALLOWED`).
- **Narration:** *"Same word `redis`, opposite decision—component-scoped graph edges block auth sessions with Maya's PR-142 receipt, suggest D-018 LRU, and still allow Redis in catalog."*

---

### Shot 3 (0:45 – 1:05) — 4-Hop Downstream Blast Radius & Node Inspection
- **Terminal:**
  ```bash
  dg blast D-009
  ```
- **Exact On-Screen Output:**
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
- **In UI (`Blast Radius` tab):** Orbit the 3D graph, click `T-35`, and show its live Node Inspector (Owner `Alex`, incoming `BLOCKS` edge from `T-32`). Switch briefly to `Full Tidewater Graph` to show the complete Relate graph.

---

### Shot 4 (1:05 – 1:25) — Deterministic Health (`55/100`) & Verbatim Write-Back Gate
- **In UI (`Health` tab) or Terminal (`dg health`):**
  Show `55/100 (CRITICAL)` and exact calculation:
  `100 - 10 (evidence gap: D-011) - 20 (conflict: D-016 vs D-017) - 15 (stale dep: T-19 -> D-003) = 55/100`.
- **In UI (`Write-Back & Setup` tab):**
  Click `Test Paraphrased Quote (Reject)` to show `REJECTED (ProvenanceError)`, then click `2. Propose & Accept (Supersede D-009)` to show atomic supersession with preserved history.

---

### Shot 5 (1:25 – 1:40) — Persistence Across Restarts & One-Command Setup
- **In UI (`Write-Back & Setup` tab):** Click `Verify Restart Persistence Now` (writes `D-998` to an isolated `.rl` copy, closes client, reopens a fresh `RelateClient`, and reads it back).
- **Terminal:**
  ```bash
  make setup && make seed && make demo
  ```
- **Narration:** *"Everything persists in a single offline `decisiongraph.rl` Relate file, runs with one command from a fresh clone, and backs every agent decision with receipts."*

---

## Camera Risks & Fallbacks

| What Could Go Wrong | Fast Fallback |
| :--- | :--- |
| Leftover test mutations in `data/decisiongraph.rl` from earlier run | Run `make demo-reset` (or `dg seed --rebuild-fixture --reset-db`). |
| Port `8765` already in use when starting `dg ui` | Run `dg ui --db data/decisiongraph.rl --port 8766`. |
| OS blocks native `_native.pyd` (Windows App Control) | `RelateClient` automatically uses `relate.exe` CLI subprocesses; no config change needed. |
| Venue Wi-Fi drops during recording | Zero CDNs and zero external API calls are used anywhere in CLI or UI (`tests/test_ui.py` asserts `http://` & `https://` absence). |
