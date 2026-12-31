"""Offline entry point for a source checkout. Installed users can use grits directly."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from grits_agent.cli import main

if __name__ == "__main__":
    args = sys.argv[1:]
    if "--find" in args:
        args.remove("--find")
    main(["series" if any(k in args for k in ("--input", "--demo")) else "tools", *args])
