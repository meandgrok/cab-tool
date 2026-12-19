#!/usr/bin/env python3
"""CAB -> The Deck Host. Same launch shape as DATBOX."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PROD = Path(__file__).resolve().parent
SYS = PROD / "cab_sys"
DECK = PROD.parents[1] / "ROM_DECK" / "shell" / "deck_host.py"
PORT = os.environ.get("CAB_PORT", "43189")
URL = f"http://127.0.0.1:{PORT}/"
HEALTH = f"http://127.0.0.1:{PORT}/api/health"


def main() -> int:
    if not (SYS / "server.py").is_file():
        print("server missing", file=sys.stderr)
        return 1
    if not DECK.is_file():
        print(f"Deck Host missing: {DECK}", file=sys.stderr)
        return 1
    cmd = [
        sys.executable, str(DECK),
        "--title", "CAB",
        "--profile", "desk",
        "--width", os.environ.get("CAB_WIDTH", "420"),
        "--height", os.environ.get("CAB_HEIGHT", "680"),
        "--url", URL,
        "--health", HEALTH,
        "--health-timeout", "20",
        "--spawn", f"{sys.executable} server.py",
        "--spawn-cwd", str(SYS),
    ]
    print("CAB - cc.cab - Deck Host")
    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
