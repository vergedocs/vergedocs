"""VergeDocs 1099 Converter — Desktop GUI Entry Point (Windows EXE / MSIX / File Association).

Launches the local 127.0.0.1 desktop web UI on an ephemeral port (0) and opens
the default browser. If invoked with an existing `.fire`, `.1099`, `.txt`, or
`.dat` file path (e.g., via Explorer file association or drag-onto-EXE), that
file is automatically pre-loaded into the workspace.

Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/1099-converter/)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app_gui import run_gui


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="VergeDocs-1099-Converter",
        description="Launch VergeDocs 1099 Converter desktop UI (100% offline, 127.0.0.1).",
    )
    parser.add_argument(
        "file",
        nargs="?",
        default=None,
        help="Optional IRS Pub. 1220 FIRE file (.txt, .fire, .1099, .dat) to pre-load.",
    )
    parser.add_argument("--port", type=int, default=0, help="Local TCP port on 127.0.0.1 (0 = auto).")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open the web browser.")
    parser.add_argument("--tk", action="store_true", help="Show the Tkinter desktop controller window.")
    args = parser.parse_args(argv)

    initial_path: Path | None = None
    if args.file:
        candidate = Path(args.file)
        if candidate.is_file():
            initial_path = candidate

    return run_gui(
        port=args.port,
        open_browser=not args.no_browser,
        use_tk=args.tk,
        initial_file=initial_path,
    )


if __name__ == "__main__":
    sys.exit(main())
