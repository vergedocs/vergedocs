"""Isolate flat imports when the standalone apps share one pytest process.

Each app imports its own modules by bare name (e.g. license_gate, cli, server).
Their test files can also share names. Keep each app's imports across collection
and execution so imports inside tests see the same objects as module-level ones.
"""

import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
APPS = (
    ROOT / "suite",
    ROOT / "tools/1099-converter",
    ROOT / "tools/publisher-rescue",
    ROOT / "tools/scan-relay",
)
MODULE_NAMES = {
    app: {p.stem for folder in (app, app / "tests") for p in folder.glob("*.py") if p.stem != "__init__"}
    for app in APPS
}
_app_modules = {app: {} for app in APPS}


def _take_modules(app):
    return {name: sys.modules.pop(name) for name in MODULE_NAMES[app] if name in sys.modules}


@contextmanager
def _app_imports(path):
    app = path.parent.parent
    if app not in APPS:
        yield
        return

    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(app))
        previous = _take_modules(app)
        sys.modules.update(_app_modules[app])
        try:
            yield
        finally:
            _app_modules[app] = _take_modules(app)
            sys.modules.update(previous)


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(collector):
    with _app_imports(collector.path):
        return (yield)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item):
    with _app_imports(item.path):
        return (yield)
