#!/usr/bin/env python3
"""VergeDocs Publisher Rescue — Windows GUI-Subsystem MSIX Launcher.

Launches the Tkinter desktop UI with zero console window. Supports:
  - Zero arguments (Start Menu launch)
  - Single `.pub` file or folder path argument (Windows double-click / file association)
  - Explicit CLI subcommands (`convert`, `audit`, `license`, `--version`) if invoked from a shell

Copyright (c) 2026 VergeDocs — support@vergedocs.com
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Sequence

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))


def main(argv: Sequence[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    known_cli = {"convert", "inspect-license", "license", "check-engine", "audit", "--version", "-h", "--help"}
    if raw and raw[0] in known_cli:
        import cli

        return cli.main(raw)

    initial_path: Path | None = None
    for arg in raw:
        if arg.startswith("-"):
            continue
        candidate = Path(arg)
        if candidate.exists() or candidate.suffix.lower() == ".pub":
            initial_path = candidate
            break

    from app_gui import launch_gui

    launch_gui(initial_path=initial_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
