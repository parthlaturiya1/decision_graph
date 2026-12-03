# DecisionGraph — 100-Second Hackathon Demo Script

Total runtime target: **~100 seconds** (5 crisp shots, zero dead air).

## Before Rolling Camera
Reset `data/decisiongraph.rl` back to the deterministic seeded snapshot (`113` nodes, `139` relationships, Health `55/100`):

- **Linux / macOS:** `make demo-reset`
- **Windows PowerShell:**
  ```powershell
  $env:PYTHONPATH = "src"
  .\.venv\Scripts\python.exe -m decisiongraph.cli seed --db data/decisiongraph.rl --rebuild-fixture --reset-db
  ```
- Optional pre-launch UI check (`http://127.0.0.1:8765/`):
  ```powershell
  .\.venv\Scripts\python.exe -m decisiongraph.cli ui --db data/decisiongraph.rl --no-open
  ```

---

## Shot List & Verbatim Expected Output

### Shot 1 (0:00 – 0:15) — The Problem & 3D/4D Studio
- **On screen:** Open `http://127.0.0.1:8765/` at `1080p` (`01 Overview`). Drag the 3D glass layers gently (`Owners & Proof` / `Rules` / `Code & Tasks`) and toggle **`4D Timelapse`**.
- **Narration:** *"AI coding agents move fast, but they miss engineering rules buried in old ADRs and PR comments. DecisionGraph puts those rules, files, owners, and exact source receipts inside a single embedded Relate graph."*

---

### Shot 2 (0:15 – 0:40) — Agent Brief & Guard Intercepts Redis
- **Command 1 (Terminal):**
  ```bash
  dg brief src/tidewater/auth/session_store.py
  ```
- **Command 2 (Terminal — blocked Redis diff on auth):**
  ```bash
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
- **Switch to UI `02 Guard`:** Toggle between **`Auth Redis Diff (Blocked)`** and **`Catalog Redis Diff (Allowed)`** (`D-021`).
- **Narration:** *"Same word (`redis`), opposite decision — vector RAG blurs them together, while DecisionGraph enforces component scope with Maya's exact PR-142 quote and points straight to approved alternative D-018."*

---

### Shot 3 (0:40 – 0:65) — 4-Hop Downstream Blast Radius
- **Command (Terminal):**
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
- **Switch to UI `03 Blast`:** Show `D-009 Rate Limit` -> 4 hops -> `T-35` (Alex).
- **Narration:** *"Task T-35 never mentions gateway rate limits in text. Walking Relate's graph finds Alex's blocked promo launch in 4 hops."*

---

### Shot 4 (0:65 – 0:85) — Verbatim Write-Back Gate & Deterministic Health (`55/100`)
- **On screen (`02 Guard` Verbatim Gate or CLI `dg propose`):** Edit one word in the quote box to show live **`REJECTED (ProvenanceError)`** (exit `5`), restore exact words to show **`VERIFIED`**.
- **Switch to UI `04 Health` (or run `dg health`):** Show radial gauge **`55 / 100`** (`D-011` missing proof `-10`, `D-016 vs D-017` conflict `-20`, `T-19 -> D-003` stale task `-15`).
- **Narration:** *"No LLM can hallucinate a rule without a verbatim substring match, and `dg health` catches contradictions and stale dependencies deterministically."*

---

### Shot 5 (0:85 – 1:40) — Relate MCP, Persistence & Closing Pitch
- **Show Terminal / UI `05 Setup`:**
  ```bash
  relate serve --database data/decisiongraph.rl --mcp stdio --read-only
  make setup && make seed && make demo
  ```
- **Narration:** *"Everything persists in one offline Relate `.rl` file, exposes read-only MCP tools out of the box, and runs in 60 seconds from a fresh clone. DecisionGraph: decisions with receipts."*

---

## Camera Risks & Fallbacks

| What Could Go Wrong | Fast Fallback |
| :--- | :--- |
| Leftover test mutations in `data/decisiongraph.rl` from earlier run | Run `make demo-reset` (or `dg seed --rebuild-fixture --reset-db`). |
| Port `8765` already in use when starting `dg ui` | Run `dg ui --db data/decisiongraph.rl --port 8766` (or open offline standalone `decisiongraph_stitch_showcase.html` preview). |
| Terminal window hides long wrapped lines | Append `--json` on any `dg` command or show Stage `02`–`04` directly inside the UI frame. |
| OS blocks native `_native.pyd` (Windows App Control) | `RelateClient` automatically uses `relate.exe` CLI subprocesses; no config change needed. |
| Screen-recording without internet / venue Wi-Fi drops | Zero CDNs and zero external API calls are used anywhere in CLI or UI (`tests/test_ui.py` asserts `http://` & `https://` absence). |
