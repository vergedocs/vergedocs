"""PyInstaller runtime hook for the staged Windows build smoke test."""

import sys

if sys.argv[1:] == ["--check-winrt"]:
    try:
        import winrt.runtime
        import winrt.windows.foundation
        from winrt.windows.services.store import StoreContext
    except Exception:
        sys.exit(1)
    sys.exit(0)
