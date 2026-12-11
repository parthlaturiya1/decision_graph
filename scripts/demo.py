"""One-command demo: seed the synthetic fixture, rebuild the Relate store, serve the UI.

    py -3 scripts/demo.py

Flags: --reseed (rebuild from scratch), --port N, --no-open, --store PATH.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from decisiongraph import ingest, web  # noqa: E402

DEFAULT_STORE = ROOT / "data" / "decisiongraph-demo.rl"


def seed(store: Path, force: bool) -> None:
    fixture = ROOT / "data" / "fixture" / "git-repo"
    if force or not fixture.exists():
        print("Building the synthetic Tidewater fixture…")
        subprocess.run([sys.executable, "scripts/build_fixture.py"], cwd=ROOT, check=True)
    if force or not store.exists():
        print(f"Ingesting the fixture into {store} …")
        ingest.main(store)
    else:
        print(f"Using the existing store at {store} (use --reseed to rebuild).")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the DecisionGraph local demo.")
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--reseed", action="store_true", help="rebuild the fixture and store")
    parser.add_argument("--no-open", action="store_true", help="do not open a browser tab")
    args = parser.parse_args()

    seed(args.store, args.reseed)
    os.environ["DECISIONGRAPH_DB"] = str(args.store)
    os.environ["DECISIONGRAPH_PORT"] = str(args.port)
    url = f"http://127.0.0.1:{args.port}"
    print(f"\nDecisionGraph is ready at {url}")
    print("Press Ctrl+C to stop.\n")
    if not args.no_open:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    web.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
