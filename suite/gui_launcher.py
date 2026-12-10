#!/usr/bin/env python3
"""VergeDocs Studio / Suite — Windows GUI-Subsystem Launcher.

Runs the local zero-retention VergeDocs workbench on an ephemeral loopback port
(127.0.0.1:<free>), opens the UI automatically in the user's browser (with
?autoload=1 when double-clicking a supported document file), and displays a
calm, compact Deep Sovereign Pine status window with "Open in Browser" and
"Quit" controls so no black console window appears.

Copyright (c) 2026 VergeDocs — support@vergedocs.com
"""

from __future__ import annotations

import os
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Sequence

SUITE_DIR = Path(__file__).resolve().parent
if str(SUITE_DIR) not in sys.path:
    sys.path.insert(0, str(SUITE_DIR))

from license_gate import is_msix_packaged  # noqa: E402
from server import PRODUCT_VERSION, VergeDocsSuiteServer, create_server  # noqa: E402

THEME = {
    "bg_primary": "#081B14",
    "bg_surface": "#103226",
    "border": "#2E5A44",
    "accent": "#34D399",
    "accent_text": "#081B14",
    "text_primary": "#F6F8F7",
    "text_secondary": "#D4DCE0",
}


def run_status_window(
    server: VergeDocsSuiteServer,
    *,
    launch_url: str,
    autoload_file: Path | None = None,
    auto_exit_ms: int = 0,
) -> int:
    """Serve the HTTP workbench in a background thread with a lightweight Tkinter status window."""
    import tkinter as tk

    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    msix = is_msix_packaged()
    app_title = "VergeDocs Studio" if msix else "VergeDocs Suite"

    root = tk.Tk()
    root.title(f"{app_title} — Local Workbench")
    root.geometry("460x230")
    root.resizable(False, False)
    root.configure(bg=THEME["bg_primary"])

    container = tk.Frame(root, bg=THEME["bg_primary"], padx=22, pady=18)
    container.pack(fill="both", expand=True)

    tk.Label(
        container,
        text=app_title,
        font=("Segoe UI", 15, "bold"),
        fg=THEME["text_primary"],
        bg=THEME["bg_primary"],
        anchor="w",
    ).pack(fill="x")

    tk.Label(
        container,
        text=f"Local zero-retention workbench running (v{PRODUCT_VERSION})",
        font=("Segoe UI", 9),
        fg=THEME["text_secondary"],
        bg=THEME["bg_primary"],
        anchor="w",
    ).pack(fill="x", pady=(2, 12))

    card = tk.Frame(
        container,
        bg=THEME["bg_surface"],
        padx=14,
        pady=10,
        highlightthickness=1,
        highlightbackground=THEME["border"],
    )
    card.pack(fill="x", pady=(0, 14))

    url_label = launch_url.split("?", 1)[0]
    tk.Label(
        card,
        text=f"Local URL:  {url_label}",
        font=("Consolas", 9, "bold"),
        fg=THEME["accent"],
        bg=THEME["bg_surface"],
        anchor="w",
    ).pack(fill="x")

    detail_line = (
        f"Loaded file: {autoload_file.name}"
        if autoload_file is not None
        else "100% offline in-memory processing · Zero cloud uploads"
    )
    tk.Label(
        card,
        text=detail_line,
        font=("Segoe UI", 9),
        fg=THEME["text_secondary"],
        bg=THEME["bg_surface"],
        anchor="w",
    ).pack(fill="x", pady=(4, 0))

    actions = tk.Frame(container, bg=THEME["bg_primary"])
    actions.pack(fill="x")

    def _open_browser() -> None:
        webbrowser.open(launch_url)

    def _quit() -> None:
        try:
            root.destroy()
        except Exception:
            pass

    tk.Button(
        actions,
        text="Open in Browser",
        command=_open_browser,
        font=("Segoe UI", 10, "bold"),
        fg=THEME["accent_text"],
        bg=THEME["accent"],
        activebackground="#2BC48B",
        activeforeground=THEME["accent_text"],
        relief="flat",
        padx=18,
        pady=7,
        cursor="hand2",
    ).pack(side="left")

    tk.Button(
        actions,
        text="Quit",
        command=_quit,
        font=("Segoe UI", 10),
        fg=THEME["text_primary"],
        bg=THEME["bg_surface"],
        activebackground=THEME["border"],
        activeforeground=THEME["text_primary"],
        relief="flat",
        highlightthickness=1,
        highlightbackground=THEME["border"],
        padx=16,
        pady=6,
        cursor="hand2",
    ).pack(side="right")

    root.protocol("WM_DELETE_WINDOW", _quit)
    if auto_exit_ms > 0:
        root.after(auto_exit_ms, _quit)

    try:
        root.mainloop()
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=3)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)

    # Support explicit CLI subcommands if ever invoked via terminal
    known_cli = {"serve", "formats", "batch-export", "verify-license", "--version", "-h", "--help"}
    if raw and raw[0] in known_cli:
        from server import main as server_main

        return server_main(raw)

    autoload_file: Path | None = None
    for arg in raw:
        if arg.startswith("-"):
            continue
        candidate = Path(arg)
        if candidate.is_file():
            autoload_file = candidate.resolve()
            break

    server = create_server(
        host="127.0.0.1",
        port=0,
        quiet_logs=True,
        autoload_file=autoload_file,
    )
    bound_port = int(server.server_address[1])
    base_url = f"http://127.0.0.1:{bound_port}/"
    launch_url = f"{base_url}?autoload=1" if autoload_file is not None else base_url

    no_browser = os.environ.get("VERGEDOCS_NO_BROWSER", "").strip().lower() in {"1", "true", "yes"}
    if not no_browser:
        threading.Timer(0.25, lambda: webbrowser.open(launch_url)).start()

    auto_exit_ms_raw = os.environ.get("VERGEDOCS_AUTO_EXIT_MS", "").strip()
    auto_exit_ms = int(auto_exit_ms_raw) if auto_exit_ms_raw.isdigit() else 0

    try:
        return run_status_window(
            server,
            launch_url=launch_url,
            autoload_file=autoload_file,
            auto_exit_ms=auto_exit_ms,
        )
    except Exception:
        if auto_exit_ms > 0:
            threading.Timer(auto_exit_ms / 1000.0, server.shutdown).start()
        try:
            server.serve_forever()
        finally:
            server.server_close()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
