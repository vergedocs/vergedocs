"""VergeDocs 1099 Converter — Desktop GUI Entry Point (Windows EXE / MSIX / File Association).

Launches the local 127.0.0.1 desktop web UI on an ephemeral port (0), opens
the default browser, and displays the native Tkinter control/status window
(with "Open in Browser", active local URL, and "Quit VergeDocs 1099") so
windowed PyInstaller / MSIX launches always have a visible Quit control.

Disable the Tkinter controller explicitly for headless tests via `--no-tk` or
`VERGEDOCS_NO_TK=1`.

If invoked with an existing `.fire`, `.1099`, `.txt`, or `.dat` file path
(e.g., via Explorer file association or drag-onto-EXE), that file is
automatically pre-loaded into the workspace.

Copyright (c) 2026 VergeDocs (https://vergedocs.com/tools/1099-converter/)
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from app_gui import run_gui

ENV_NO_TK = "VERGEDOCS_NO_TK"


def _is_env_no_tk() -> bool:
    return os.environ.get(ENV_NO_TK, "").strip().lower() in {"1", "true", "yes", "on"}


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
    parser.add_argument(
        "--tk",
        action="store_true",
        help="Show the Tkinter desktop controller window (enabled by default for GUI launches).",
    )
    parser.add_argument(
        "--no-tk",
        action="store_true",
        help="Disable the Tkinter desktop controller window (for headless/automated runs).",
    )
    args = parser.parse_args(argv)

    initial_path: Path | None = None
    if args.file:
        candidate = Path(args.file)
        if candidate.is_file():
            initial_path = candidate

    use_tk = not args.no_tk and not _is_env_no_tk()
    if args.tk and not args.no_tk:
        use_tk = True

    return run_gui(
        port=args.port,
        open_browser=not args.no_browser,
        use_tk=use_tk,
        initial_file=initial_path,
    )


if __name__ == "__main__":
    sys.exit(main())
