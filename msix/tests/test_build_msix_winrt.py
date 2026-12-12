"""Unit tests for QA-CRIT-02: WinRT Store runtime bundling and build-time MSIX verification."""
from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path
from unittest import mock

import pytest
import yaml

MSIX_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = MSIX_ROOT.parent
if str(MSIX_ROOT) not in sys.path:
    sys.path.insert(0, str(MSIX_ROOT))

import build_msix  # noqa: E402

REQUIRED_WINRT_MODULES = (
    "winrt",
    "winrt.runtime",
    "winrt.windows.foundation",
    "winrt.windows.services.store",
)


@pytest.mark.parametrize("app", build_msix.APPS, ids=lambda a: a.key)
def test_all_appspecs_bundle_winrt_hidden_imports_and_collect_submodules(app: build_msix.AppSpec) -> None:
    """Every MSIX AppSpec must declare all WinRT Store hidden imports and collect_submodules."""
    for mod in REQUIRED_WINRT_MODULES:
        assert mod in app.hidden_imports, f"{app.key} missing hidden_import {mod!r}"
        assert mod in app.collect_submodules, f"{app.key} missing collect_submodules {mod!r}"


@pytest.mark.parametrize("app", build_msix.APPS, ids=lambda a: a.key)
def test_build_pyinstaller_command_emits_winrt_flags(app: build_msix.AppSpec, tmp_path: Path) -> None:
    """PyInstaller CLI command must emit --hidden-import, --collect-submodules, and --collect-binaries for winrt."""
    entry = REPO_ROOT / app.entrypoint_rel
    cmd = build_msix.build_pyinstaller_command(
        app,
        entry,
        build_python=Path(sys.executable),
        dist_parent=tmp_path / "dist",
        work_dir=tmp_path / "work",
        spec_dir=tmp_path / "spec",
    )

    hidden_vals = [cmd[i + 1] for i, arg in enumerate(cmd[:-1]) if arg == "--hidden-import"]
    collect_vals = [cmd[i + 1] for i, arg in enumerate(cmd[:-1]) if arg == "--collect-submodules"]
    binary_vals = [cmd[i + 1] for i, arg in enumerate(cmd[:-1]) if arg == "--collect-binaries"]

    for mod in REQUIRED_WINRT_MODULES:
        assert mod in hidden_vals, f"{app.key}: --hidden-import {mod} missing from PyInstaller cmd"
        assert mod in collect_vals, f"{app.key}: --collect-submodules {mod} missing from PyInstaller cmd"
    assert "winrt" in binary_vals, f"{app.key}: --collect-binaries winrt missing from PyInstaller cmd"


def test_verify_winrt_bundled_in_stage_passes_and_fails_cleanly(tmp_path: Path) -> None:
    app = build_msix.APPS[2]  # 1099-iris-converter
    stage_app = tmp_path / "stage_app"

    # Missing _internal/winrt directory -> fails
    stage_app.mkdir(parents=True)
    with pytest.raises(RuntimeError, match="missing directory"):
        build_msix.verify_winrt_bundled_in_stage(stage_app, app)

    # Empty _internal/winrt directory -> fails
    winrt_root = stage_app / "_internal" / "winrt"
    winrt_root.mkdir(parents=True)
    with pytest.raises(RuntimeError, match="no files found"):
        build_msix.verify_winrt_bundled_in_stage(stage_app, app)

    # Runtime + foundation present, but missing windows/services/store -> fails
    (winrt_root / "_winrt.pyd").write_bytes(b"MZ")
    (winrt_root / "_winrt_windows_foundation.pyd").write_bytes(b"MZ")
    (winrt_root / "_winrt_windows_services_store.pyd").touch()
    with pytest.raises(RuntimeError, match=r"winrt\.windows\.services\.store"):
        build_msix.verify_winrt_bundled_in_stage(stage_app, app)

    # All required modules present -> passes
    (winrt_root / "_winrt_windows_services_store.pyd").write_bytes(b"MZ")
    build_msix.verify_winrt_bundled_in_stage(stage_app, app)


def test_verify_winrt_bundled_in_msix_passes_and_fails_cleanly(tmp_path: Path) -> None:
    bad_empty = tmp_path / "missing_winrt.msix"
    with zipfile.ZipFile(bad_empty, "w") as zf:
        zf.writestr("AppxManifest.xml", "<Package/>")
        zf.writestr("app/_internal/cryptography/__init__.py", "")
    with pytest.raises(RuntimeError, match="no files found"):
        build_msix.verify_winrt_bundled_in_msix(bad_empty)

    bad_no_store = tmp_path / "missing_store.msix"
    with zipfile.ZipFile(bad_no_store, "w") as zf:
        zf.writestr("app/_internal/winrt/_winrt_windows_foundation.cp312-win_amd64.pyd", b"MZ")
        zf.writestr("app/_internal/winrt/windows/foundation/__init__.py", "")
    with pytest.raises(RuntimeError, match=r"winrt\.windows\.services\.store"):
        build_msix.verify_winrt_bundled_in_msix(bad_no_store)

    good_msix = tmp_path / "valid_winrt.msix"
    with zipfile.ZipFile(good_msix, "w") as zf:
        zf.writestr("app/_internal/winrt/_winrt.pyd", b"MZ")
        zf.writestr("app/_internal/winrt/_winrt_windows_foundation.cp312-win_amd64.pyd", b"MZ")
        zf.writestr("app/_internal/winrt/windows/foundation/__init__.py", "")
        zf.writestr("app/_internal/winrt/windows/services/store/__init__.py", "")
        zf.writestr("app/_internal/winrt/_winrt_windows_services_store.pyd", b"MZ")
    build_msix.verify_winrt_bundled_in_msix(good_msix)


def test_build_onedir_bundle_enforces_winrt_verification_when_required(tmp_path: Path) -> None:
    """build_onedir_bundle(require_winrt=True) must fail if PyInstaller output omits _internal/winrt/."""
    app = build_msix.APPS[2]
    exe_stem = Path(app.exe_name).stem

    def _fake_pyinstaller(include_winrt: bool):
        def _runner(cmd, **kwargs):
            if cmd[-1] == "--check-winrt":
                return subprocess.CompletedProcess(cmd, 0)
            dist_idx = cmd.index("--distpath") + 1
            dist_dir = Path(cmd[dist_idx]) / exe_stem
            dist_dir.mkdir(parents=True, exist_ok=True)
            (dist_dir / app.exe_name).write_bytes(b"MZ")
            if include_winrt:
                root = dist_dir / "_internal" / "winrt"
                root.mkdir(parents=True)
                for mod in ("_winrt", "_winrt_windows_foundation", "_winrt_windows_services_store"):
                    (root / f"{mod}.pyd").write_bytes(b"MZ")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        return _runner

    stage_bad = tmp_path / "stage_bad"
    with mock.patch.object(build_msix.subprocess, "run", side_effect=_fake_pyinstaller(False)):
        with pytest.raises(RuntimeError, match="missing directory"):
            build_msix.build_onedir_bundle(
                app,
                stage_bad,
                build_python=Path(sys.executable),
                tmp_root=tmp_path / "tmp_bad",
                require_winrt=True,
            )

    stage_good = tmp_path / "stage_good"
    with mock.patch.object(build_msix.subprocess, "run", side_effect=_fake_pyinstaller(True)):
        out_exe = build_msix.build_onedir_bundle(
            app,
            stage_good,
            build_python=Path(sys.executable),
            tmp_root=tmp_path / "tmp_good",
            require_winrt=True,
        )
        assert out_exe.is_file()


def test_windows_msix_ci_workflow_is_valid_and_checks_winrt() -> None:
    wf_path = REPO_ROOT / ".github" / "workflows" / "build-windows-msix.yml"
    assert wf_path.is_file(), f"Missing Windows MSIX workflow: {wf_path}"
    raw = wf_path.read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw)
    assert isinstance(parsed, dict)

    # PyYAML parses bare `on:` as boolean True
    triggers = parsed.get(True) or parsed.get("on")
    assert isinstance(triggers, dict)
    assert "workflow_dispatch" in triggers
    for event in ("push", "pull_request"):
        assert event in triggers
        paths = triggers[event]["paths"]
        assert "msix/**" in paths
        assert "tools/**" in paths
        assert "suite/**" in paths

    jobs = parsed["jobs"]
    assert any(job.get("runs-on") == "windows-latest" for job in jobs.values())
    for required_token in (
        "pyinstaller",
        "pyyaml",
        "tools/1099-converter/tests",
        "tools/publisher-rescue/tests",
        "suite/tests",
        "msix/tests",
        "cryptography",
        "winrt-runtime",
        "winrt-Windows.Foundation",
        "winrt-Windows.Services.Store",
        "msix/build_msix.py",
        "app/_internal/winrt/",
        "winrt.windows.services.store",
    ):
        assert required_token in raw, f"Missing {required_token!r} in build-windows-msix.yml"


def test_projection_binaries_cannot_substitute_for_runtime(tmp_path: Path) -> None:
    archive = tmp_path / "incomplete.msix"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("app/_internal/winrt/_winrt.pyd", b"")
        zf.writestr("app/_internal/winrt/_winrt_windows_foundation.pyd", b"MZ")
        zf.writestr("app/_internal/winrt/_winrt_windows_services_store.pyd", b"MZ")
    with pytest.raises(RuntimeError, match="Runtime module"):
        build_msix.verify_winrt_bundled_in_msix(archive)


def test_winrt_projection_tables_require_nonempty_files(tmp_path: Path) -> None:
    root = tmp_path / "_internal" / "winrt"
    foundation = root / "windows/foundation/_table.pywinrt"
    store = root / "windows/services/store/_table.pywinrt"
    for table in (foundation, store):
        table.parent.mkdir(parents=True)
        table.write_bytes(b"projection")
    (root / "_winrt.cp312-win_amd64.pyd").write_bytes(b"MZ")
    build_msix.verify_winrt_bundled_in_stage(tmp_path, build_msix.APPS[0])
    foundation.write_bytes(b"")
    with pytest.raises(RuntimeError, match="Foundation module"):
        build_msix.verify_winrt_bundled_in_stage(tmp_path, build_msix.APPS[0])
