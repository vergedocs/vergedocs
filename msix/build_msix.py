#!/usr/bin/env python3
"""Build all 3 policy-safe VergeDocs Microsoft Store .msix packages via PyInstaller --onedir --windowed + makeappx.exe.

Key Store Certification guarantees:
  - GUI-subsystem (--windowed) --onedir layout inside app/ (zero runtime %TEMP%\\_MEI* unpacking;
    Microsoft Store signing covers every .exe, .dll, and .pyd in the package).
  - Clean-room build environment (C:\\work\\_build_venv + PYTHONNOUSERSITE=1 + C:\\work\\_build_tmp)
    so zero local user profile paths leak into compiled bytecode.
  - Includes unplated Square44x44Logo.targetsize-48_altform-unplated.png (48x48) for Windows 11 taskbar.
  - Excludes unused StoreIcon300x300.png from inside the .msix archive (kept on disk for Partner Center upload).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

MSIX_ROOT = Path(__file__).resolve().parent
REPO_ROOT = MSIX_ROOT.parent
RELEASES_DIR = REPO_ROOT / "releases"
DIST_DIR = MSIX_ROOT / "dist"
BUILD_VENV_PYTHON = Path(r"C:\work\_build_venv\Scripts\python.exe")
BUILD_TMP_ROOT = Path(r"C:\work\_build_tmp")

DEFAULT_MAKEAPPX_PATHS = [
    Path(r"C:\Program Files (x86)\Windows Kits\10\bin\10.0.19041.0\x64\makeappx.exe"),
]


# Minimal runtime extraction modules required by VergeDocs Studio (never bundle airgap-engine/server.py,
# license_manager.py, keygen_cli.py, Dockerfile, docker-compose*, tests/, .pytest_cache/, or .pyc).
STUDIO_MINIMAL_ENGINE_FILES: tuple[str, ...] = (
    "extractors.py",
    "chunker.py",
    "ole2_parser.py",
    "redactor.py",
)

# Policy 10.1.1: exclude IRS 1099 FIRE corpus fixture from VergeDocs Studio MSIX.
STUDIO_EXCLUDED_CORPUS_FILES: frozenset[str] = frozenset({"irs_fire_1099.txt"})
STUDIO_EXCLUDED_CORPUS_FORMATS: frozenset[str] = frozenset({"fire", "fire_1099", "pub"})


def filter_studio_corpus_manifest(raw_json_text: str) -> str:
    """Filter Store-excluded 1099/pub fixtures out of staged benchmarks/corpus/manifest.json."""
    data = json.loads(raw_json_text)
    if isinstance(data, dict) and isinstance(data.get("fixtures"), list):
        data["fixtures"] = [
            entry
            for entry in data["fixtures"]
            if not (
                isinstance(entry, dict)
                and (
                    str(entry.get("file", "")).strip() in STUDIO_EXCLUDED_CORPUS_FILES
                    or str(entry.get("format", "")).strip().lower() in STUDIO_EXCLUDED_CORPUS_FORMATS
                )
            )
        ]
    return json.dumps(data, indent=2) + "\n"


# Windows Store WinRT entitlement modules required in all 3 MSIX packages so
# StoreContext.get_default().get_app_license_async() resolves paid Store purchases.
WINRT_STORE_HIDDEN_IMPORTS: tuple[str, ...] = (
    "winrt",
    "winrt.runtime",
    "winrt.windows.foundation",
    "winrt.windows.services.store",
)

WINRT_STORE_COLLECT_SUBMODULES: tuple[str, ...] = (
    "winrt",
    "winrt.runtime",
    "winrt.windows.foundation",
    "winrt.windows.services.store",
)


@dataclass(frozen=True)
class AppSpec:
    key: str
    identity_suffix: str
    identity_name: str
    exe_name: str
    msix_name: str
    entrypoint_rel: str
    fallback_entrypoint_rel: str
    extra_paths: tuple[str, ...]
    add_data: tuple[tuple[str, str], ...]
    hidden_imports: tuple[str, ...]
    collect_submodules: tuple[str, ...] = ()


APPS: tuple[AppSpec, ...] = (
    AppSpec(
        key="vergedocs-studio",
        identity_suffix="VergeDocsStudio",
        identity_name="VergeDocs.VergeDocsStudio",
        exe_name="VergeDocs-Suite-1.0.0-win64.exe",
        msix_name="VergeDocs-Studio-1.0.0-x64.msix",
        entrypoint_rel="suite/gui_launcher.py",
        fallback_entrypoint_rel="suite/server.py",
        extra_paths=("suite", "airgap-engine"),
        add_data=(
            ("suite/static", "static"),
        ),
        hidden_imports=(
            "server",
            "batch_export",
            "license_gate",
            "extractors",
            "chunker",
            "ole2_parser",
            "redactor",
            "tkinter",
            "cryptography.hazmat.primitives.asymmetric.ed25519",
            *WINRT_STORE_HIDDEN_IMPORTS,
        ),
        collect_submodules=WINRT_STORE_COLLECT_SUBMODULES,
    ),
    AppSpec(
        key="publisher-rescue",
        identity_suffix="PublisherRescue",
        identity_name="VergeDocs.PublisherRescue",
        exe_name="VergeDocs-PublisherRescue-1.0.0-win64.exe",
        msix_name="VergeDocs-PublisherRescue-1.0.0-x64.msix",
        entrypoint_rel="tools/publisher-rescue/gui_launcher.py",
        fallback_entrypoint_rel="tools/publisher-rescue/cli.py",
        extra_paths=("tools/publisher-rescue",),
        add_data=(),
        hidden_imports=(
            "app_gui",
            "audit_report",
            "cli",
            "converter",
            "license_gate",
            "tkinter",
            "cryptography.hazmat.primitives.asymmetric.ed25519",
            *WINRT_STORE_HIDDEN_IMPORTS,
        ),
        collect_submodules=WINRT_STORE_COLLECT_SUBMODULES,
    ),
    AppSpec(
        key="1099-iris-converter",
        identity_suffix="1099IRISConverter",
        identity_name="VergeDocs.1099IRISConverter",
        exe_name="VergeDocs-1099Converter-1.0.0-win64.exe",
        msix_name="VergeDocs-1099IRISConverter-1.0.0-x64.msix",
        entrypoint_rel="tools/1099-converter/gui_main.py",
        fallback_entrypoint_rel="tools/1099-converter/app_gui.py",
        extra_paths=("tools/1099-converter",),
        add_data=(),
        hidden_imports=(
            "app_gui",
            "cli",
            "fire_parser",
            "iris_exchange",
            "license_gate",
            "preflight",
            "tkinter",
            "cryptography.hazmat.primitives.asymmetric.ed25519",
            *WINRT_STORE_HIDDEN_IMPORTS,
        ),
        collect_submodules=WINRT_STORE_COLLECT_SUBMODULES,
    ),
)

# Packaged inside .msix Assets/ (excludes unused StoreIcon300x300.png; includes unplated taskbar icon)
PACKAGED_ASSETS: tuple[str, ...] = (
    "Square44x44Logo.png",
    "Square44x44Logo.targetsize-48_altform-unplated.png",
    "Square71x71Logo.png",
    "Square150x150Logo.png",
    "Wide310x150Logo.png",
    "StoreLogo.png",
    "SplashScreen.png",
)

# Required on disk for Partner Center portal upload (includes StoreIcon300x300.png)
REQUIRED_ASSETS: tuple[str, ...] = PACKAGED_ASSETS + ("StoreIcon300x300.png",)


def find_makeappx(explicit: str | None = None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            raise FileNotFoundError(f"makeappx.exe not found at explicit path: {p}")
        return p

    for candidate in DEFAULT_MAKEAPPX_PATHS:
        if candidate.is_file():
            return candidate

    kits_root = Path(r"C:\Program Files (x86)\Windows Kits\10\bin")
    if kits_root.is_dir():
        matches = sorted(kits_root.glob("*/x64/makeappx.exe"), reverse=True)
        if matches:
            return matches[0]

    which = shutil.which("makeappx.exe") or shutil.which("makeappx")
    if which:
        return Path(which)

    raise FileNotFoundError(
        "Windows SDK makeappx.exe not found. Install Windows 10/11 SDK or pass --makeappx."
    )


def resolve_build_python(explicit: str | None = None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            raise FileNotFoundError(f"Build Python not found: {p}")
        return p
    if BUILD_VENV_PYTHON.is_file():
        return BUILD_VENV_PYTHON
    return Path(sys.executable)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _has_winrt_store_entries(normalized_paths: list[str], *, context_label: str) -> None:
    """Assert that normalized relative paths under winrt/ contain runtime, foundation, and services.store."""
    if not normalized_paths:
        raise RuntimeError(
            f"WinRT Store runtime missing from {context_label}: no files found under _internal/winrt/. "
            "Install winrt-runtime, winrt-Windows.Foundation, and winrt-Windows.Services.Store in the build Python."
        )
    # PyWinRT 4 uses projection tables. Older versions ship native projections.
    # Ignore Python wrappers and strip only a CPython Windows ABI suffix.
    modules = {
        match[1]
        for path in normalized_paths
        if (match := re.fullmatch(r"(_winrt(?:_[a-z_]+)?)(?:\.cp\d+t?-win(?:32|_amd64|_arm64))?\.pyd", path))
    }
    if ("_winrt_windows_services_store" not in modules
            and "windows/services/store/_table.pywinrt" not in normalized_paths):
        raise RuntimeError(
            f"WinRT Store module 'winrt.windows.services.store' missing from {context_label}. "
            "Paying Microsoft Store customers would be locked out without StoreContext."
        )
    if ("_winrt_windows_foundation" not in modules
            and "windows/foundation/_table.pywinrt" not in normalized_paths):
        raise RuntimeError(
            f"WinRT Foundation module 'winrt.windows.foundation' missing from {context_label}."
        )
    if "_winrt" not in modules:
        raise RuntimeError(
            f"WinRT Runtime module 'winrt.runtime' missing from {context_label}."
        )


def verify_winrt_bundled_in_stage(stage_app_dir: Path, app: AppSpec) -> None:
    """Verify at build time that PyInstaller --onedir output bundles WinRT Store runtime under _internal/winrt/."""
    winrt_dir = stage_app_dir / "_internal" / "winrt"
    if not winrt_dir.is_dir():
        raise RuntimeError(
            f"Build verification failed for {app.key}: missing directory {winrt_dir}. "
            "Ensure winrt-runtime, winrt-Windows.Foundation, and winrt-Windows.Services.Store are installed."
        )
    rel_paths = [
        p.relative_to(winrt_dir).as_posix().lower()
        for p in winrt_dir.rglob("*")
        if p.is_file() and p.stat().st_size > 0
    ]
    _has_winrt_store_entries(rel_paths, context_label=f"staged {app.key} ({winrt_dir})")


def verify_winrt_bundled_in_msix(msix_path: Path) -> None:
    """Verify a compiled .msix archive bundles app/_internal/winrt/ and winrt.windows.services.store."""
    if not msix_path.is_file():
        raise FileNotFoundError(f"MSIX package not found: {msix_path}")
    with zipfile.ZipFile(msix_path, "r") as zf:
        prefix = "app/_internal/winrt/"
        winrt_members = []
        for info in zf.infolist():
            name = info.filename.replace("\\", "/").lower()
            if name.startswith(prefix) and not name.endswith("/") and info.file_size > 0:
                winrt_members.append(name[len(prefix):])
    _has_winrt_store_entries(winrt_members, context_label=f"MSIX archive {msix_path.name}")


def build_pyinstaller_command(
    app: AppSpec,
    entry: Path,
    *,
    build_python: Path,
    dist_parent: Path,
    work_dir: Path,
    spec_dir: Path,
    extra_add_data: tuple[tuple[Path, str], ...] = (),
) -> list[str]:
    """Construct the clean-room PyInstaller --onedir --windowed CLI command for an AppSpec."""
    exe_stem = Path(app.exe_name).stem
    cmd: list[str] = [
        str(build_python),
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--runtime-hook",
        str(MSIX_ROOT / "check_winrt.py"),
        "--name",
        exe_stem,
        "--distpath",
        str(dist_parent),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(spec_dir),
    ]

    for rel_p in app.extra_paths:
        abs_p = REPO_ROOT / rel_p
        if abs_p.is_dir():
            cmd.extend(["--paths", str(abs_p)])

    sep = ";" if os.name == "nt" else ":"
    for src_rel, dst_rel in app.add_data:
        abs_src = REPO_ROOT / src_rel
        if abs_src.exists():
            cmd.extend(["--add-data", f"{abs_src}{sep}{dst_rel}"])

    for abs_src, dst_rel in extra_add_data:
        cmd.extend(["--add-data", f"{abs_src}{sep}{dst_rel}"])

    for mod in app.hidden_imports:
        cmd.extend(["--hidden-import", mod])

    for pkg in app.collect_submodules:
        cmd.extend(["--collect-submodules", pkg])

    if "winrt" in app.collect_submodules:
        cmd.extend(["--collect-binaries", "winrt", "--collect-data", "winrt"])

    cmd.append(str(entry))
    return cmd


def build_onedir_bundle(
    app: AppSpec,
    stage_app_dir: Path,
    *,
    build_python: Path,
    tmp_root: Path,
    require_winrt: bool | None = None,
) -> Path:
    """Compile a clean-room GUI-subsystem (--windowed) PyInstaller --onedir layout into stage_app_dir."""
    entry = REPO_ROOT / app.entrypoint_rel
    if not entry.is_file():
        entry = REPO_ROOT / app.fallback_entrypoint_rel
    if not entry.is_file():
        raise FileNotFoundError(f"Missing entrypoint for {app.key}: {entry}")

    exe_stem = Path(app.exe_name).stem
    work_dir = tmp_root / f"msix-pyi-work-{app.key}"
    dist_parent = tmp_root / f"msix-pyi-dist-{app.key}"
    spec_dir = tmp_root / f"msix-pyi-spec-{app.key}"
    data_stage_dir = tmp_root / f"msix-pyi-data-{app.key}"

    for d in (work_dir, dist_parent, spec_dir, data_stage_dir):
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True, exist_ok=True)

    extra_add_data: list[tuple[Path, str]] = []

    # C3 fix: For vergedocs-studio, stage ONLY minimal extraction modules + Policy-10.1.1-clean corpus
    if app.key == "vergedocs-studio":
        staged_engine = data_stage_dir / "airgap-engine"
        staged_engine.mkdir(parents=True, exist_ok=True)
        engine_src = REPO_ROOT / "airgap-engine"
        for fname in STUDIO_MINIMAL_ENGINE_FILES:
            src_f = engine_src / fname
            if not src_f.is_file():
                raise FileNotFoundError(f"Missing required Studio runtime module: {src_f}")
            shutil.copy2(src_f, staged_engine / fname)
        extra_add_data.append((staged_engine, "airgap-engine"))

        corpus_src = REPO_ROOT / "benchmarks" / "corpus"
        if corpus_src.is_dir():
            staged_corpus = data_stage_dir / "corpus"
            staged_corpus.mkdir(parents=True, exist_ok=True)
            for item in sorted(corpus_src.iterdir()):
                if not item.is_file():
                    continue
                if item.name in STUDIO_EXCLUDED_CORPUS_FILES or item.suffix.lower() == ".pyc":
                    continue
                if item.name == "manifest.json":
                    filtered = filter_studio_corpus_manifest(item.read_text(encoding="utf-8"))
                    (staged_corpus / item.name).write_text(filtered, encoding="utf-8")
                else:
                    shutil.copy2(item, staged_corpus / item.name)
            extra_add_data.append((staged_corpus, "benchmarks/corpus"))

    cmd = build_pyinstaller_command(
        app,
        entry,
        build_python=build_python,
        dist_parent=dist_parent,
        work_dir=work_dir,
        spec_dir=spec_dir,
        extra_add_data=tuple(extra_add_data),
    )

    env = os.environ.copy()
    env["PYTHONNOUSERSITE"] = "1"
    env["TMP"] = str(tmp_root)
    env["TEMP"] = str(tmp_root)
    env["PYINSTALLER_CONFIG_DIR"] = str(tmp_root / "pyi-cache")

    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"PyInstaller --onedir --windowed failed for {app.key} (exit {proc.returncode}):\n"
            f"STDOUT:\n{proc.stdout[-2000:]}\nSTDERR:\n{proc.stderr[-2000:]}"
        )

    built_dir = dist_parent / exe_stem
    built_exe = built_dir / app.exe_name
    if not built_exe.is_file():
        raise FileNotFoundError(f"Expected compiled binary not found: {built_exe}")

    if stage_app_dir.exists():
        shutil.rmtree(stage_app_dir)
    shutil.copytree(built_dir, stage_app_dir)

    # Prune any stray bytecode/cache artifacts before packing MSIX
    for stray_dir in list(stage_app_dir.rglob("__pycache__")) + list(stage_app_dir.rglob(".pytest_cache")):
        if stray_dir.is_dir():
            shutil.rmtree(stray_dir, ignore_errors=True)
    for stray_pyc in list(stage_app_dir.rglob("*.pyc")):
        if stray_pyc.is_file():
            stray_pyc.unlink(missing_ok=True)

    # Clean up temporary build dirs after copying into stage
    for d in (work_dir, dist_parent, spec_dir, data_stage_dir):
        shutil.rmtree(d, ignore_errors=True)

    should_verify_winrt = (os.name == "nt") if require_winrt is None else require_winrt
    if should_verify_winrt:
        verify_winrt_bundled_in_stage(stage_app_dir, app)
        if os.name == "nt":
            subprocess.run([str(stage_app_dir / app.exe_name), "--check-winrt"], check=True, timeout=60)

    return stage_app_dir / app.exe_name


def build_one(
    app: AppSpec,
    makeappx: Path,
    dist_dir: Path = DIST_DIR,
    *,
    build_python: Path | None = None,
) -> Path:
    app_dir = MSIX_ROOT / app.key
    manifest_src = app_dir / "AppxManifest.xml"
    assets_src = app_dir / "assets"

    if not manifest_src.is_file():
        raise FileNotFoundError(f"Missing AppxManifest.xml: {manifest_src}")
    for asset_name in REQUIRED_ASSETS:
        asset_path = assets_src / asset_name
        if not asset_path.is_file():
            raise FileNotFoundError(
                f"Missing visual asset {asset_path}. Run generate_assets.py first."
            )

    dist_dir.mkdir(parents=True, exist_ok=True)
    out_msix = dist_dir / app.msix_name
    py = resolve_build_python(str(build_python) if build_python else None)

    tmp_base = BUILD_TMP_ROOT
    try:
        tmp_base.mkdir(parents=True, exist_ok=True)
    except OSError:
        tmp_base = Path(tempfile.gettempdir()) / "vergedocs_msix_build"
        tmp_base.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=f"vd-msix-{app.key}-", dir=str(tmp_base)) as tmp:
        stage = Path(tmp) / "stage"
        (stage / "Assets").mkdir(parents=True, exist_ok=True)
        (stage / "app").mkdir(parents=True, exist_ok=True)

        shutil.copy2(manifest_src, stage / "AppxManifest.xml")
        for asset_name in PACKAGED_ASSETS:
            shutil.copy2(assets_src / asset_name, stage / "Assets" / asset_name)

        build_onedir_bundle(app, stage / "app", build_python=py, tmp_root=tmp_base)

        cmd = [str(makeappx), "pack", "/d", str(stage), "/p", str(out_msix), "/o"]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"makeappx pack failed for {app.key} (exit {proc.returncode}):\n"
                f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )

    if os.name == "nt":
        verify_winrt_bundled_in_msix(out_msix)

    return out_msix


def write_checksums(built_files: list[Path]) -> None:
    lines = [f"{sha256_file(p)}  {p.name}" for p in sorted(built_files, key=lambda x: x.name)]
    content = "\n".join(lines) + "\n"
    (MSIX_ROOT / "SHA256SUMS.txt").write_text(content, encoding="utf-8")
    (DIST_DIR / "SHA256SUMS.txt").write_text(content, encoding="utf-8")


def build_all(
    selected_keys: list[str] | None = None,
    makeappx_path: str | None = None,
    build_python: str | None = None,
) -> list[Path]:
    makeappx = find_makeappx(makeappx_path)
    py = resolve_build_python(build_python)
    targets = [a for a in APPS if not selected_keys or a.key in selected_keys]
    built: list[Path] = []
    for app in targets:
        out = build_one(app, makeappx, build_python=py)
        built.append(out)
        print(f"[OK] {app.identity_name:32s} -> {out.name} ({out.stat().st_size:,} B)")

    if not selected_keys:
        write_checksums(built)
    else:
        existing = [DIST_DIR / a.msix_name for a in APPS if (DIST_DIR / a.msix_name).is_file()]
        if existing:
            write_checksums(existing)

    return built


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compile VergeDocs GUI --onedir MSIX packages via PyInstaller + makeappx.exe"
    )
    parser.add_argument(
        "--app",
        action="append",
        choices=[a.key for a in APPS],
        help="Optional subset of app keys to build (default: all 3).",
    )
    parser.add_argument("--makeappx", help="Optional explicit path to makeappx.exe.")
    parser.add_argument("--python", dest="build_python", help="Optional clean-room Python executable.")
    parser.add_argument(
        "--verify-msix",
        action="store_true",
        help="Verify that existing built .msix packages in msix/dist/ bundle WinRT Store modules (no rebuild).",
    )
    args = parser.parse_args(argv)

    if args.verify_msix:
        targets = [a for a in APPS if not args.app or a.key in args.app]
        for app in targets:
            msix_path = DIST_DIR / app.msix_name
            verify_winrt_bundled_in_msix(msix_path)
            print(f"[OK] WinRT verified inside {msix_path.name}")
        return 0

    built = build_all(
        selected_keys=args.app,
        makeappx_path=args.makeappx,
        build_python=args.build_python,
    )
    print(f"Built {len(built)} MSIX package(s) in {DIST_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
