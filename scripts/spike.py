"""P0 persistence spike: write 3 nodes & 2 relationships to ./data/spike.rl,
then reopen in a brand-new OS process and read them back.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

DB_PATH = Path("data/spike.rl")


def _try_native():
    """Return the relate module if native extension loads, else None."""
    try:
        import relate  # type: ignore[import-not-found]

        return relate
    except (ImportError, OSError):
        return None


def _cli_query(db_path: Path, cypher: str, read_only: bool = False) -> list[dict]:
    """Execute a Cypher statement via the relate CLI and return parsed rows."""
    relate_bin = shutil.which("relate")
    if not relate_bin:
        raise RuntimeError("relate CLI binary not found on PATH")
    cmd = [relate_bin, "query", "--database", str(db_path), "--json"]
    if read_only:
        cmd.append("--read-only")
    cmd.extend(["-c", cypher])
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"relate exited {proc.returncode}: {proc.stderr or proc.stdout}")
    # Multi-statement or single-statement JSON lines; take last statement's data
    last_obj: dict = {}
    for line in proc.stdout.strip().splitlines():
        if line.strip():
            last_obj = json.loads(line)
    return last_obj.get("data", [])


def write_graph(db_path: Path) -> str:
    """Create ./data/spike.rl with 3 nodes and 2 relationships."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    cypher = (
        "CREATE (p:Person {name: 'Maya'})"
        "-[:OWNS]->(c:Component {name: 'auth-sessions'})"
        "<-[:CONSTRAINS]-(d:Decision {id: 'D-014', title: 'No Redis for session storage'}) "
        "RETURN p.name AS owner, c.name AS component, d.id AS decision"
    )
    relate_mod = _try_native()
    if relate_mod is not None:
        conn = relate_mod.connect(str(db_path))
        rows = [dict(r) for r in conn.execute(cypher)]
        conn.close()
        backend = "native"
    else:
        rows = _cli_query(db_path, cypher)
        backend = "cli-subprocess"

    print(f"[write process pid={os_pid()}] backend={backend} wrote={rows}")
    return backend


def read_graph(db_path: Path) -> None:
    """Reopen ./data/spike.rl in read-only mode and read back nodes & relationships."""
    cypher = (
        "MATCH (p:Person)-[:OWNS]->(c:Component)<-[:CONSTRAINS]-(d:Decision) "
        "RETURN p.name AS owner, c.name AS component, d.id AS decision, d.title AS title"
    )
    relate_mod = _try_native()
    if relate_mod is not None:
        conn = relate_mod.connect(str(db_path), read_only=True)
        rows = [dict(r) for r in conn.execute(cypher)]
        counts = dict(
            conn.execute(
                "MATCH (n) WITH count(n) AS nodes "
                "OPTIONAL MATCH ()-[r]->() "
                "RETURN nodes, count(r) AS rels"
            ).single()
        )
        conn.close()
        backend = "native"
    else:
        rows = _cli_query(db_path, cypher, read_only=True)
        counts = _cli_query(
            db_path,
            "MATCH (n) WITH count(n) AS nodes "
            "OPTIONAL MATCH ()-[r]->() RETURN nodes, count(r) AS rels",
            read_only=True,
        )[0]
        backend = "cli-subprocess"

    print(f"[read process  pid={os_pid()}] backend={backend} counts={counts} rows={rows}")
    assert counts["nodes"] == 3, f"Expected 3 nodes, got {counts['nodes']}"
    assert counts["rels"] == 2, f"Expected 2 relationships, got {counts['rels']}"
    assert len(rows) == 1 and rows[0]["decision"] == "D-014"


def os_pid() -> int:
    import os

    return os.getpid()


def main() -> None:
    if "--read" in sys.argv:
        read_graph(DB_PATH)
        return

    write_graph(DB_PATH)
    # Spawn a brand-new Python process to prove on-disk persistence across restarts.
    proc = subprocess.run(
        [sys.executable, __file__, "--read"],
        capture_output=True,
        text=True,
        check=True,
    )
    print(proc.stdout.strip())


if __name__ == "__main__":
    main()
