#!/usr/bin/env python3
"""Build all 3 policy-safe VergeDocs Microsoft Store .msix packages via Windows SDK makeappx.exe."""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

MSIX_ROOT = Path(__file__).resolve().parent
REPO_ROOT = MSIX_ROOT.parent
RELEASES_DIR = REPO_ROOT / "releases"
DIST_DIR = MSIX_ROOT / "dist"

DEFAULT_MAKEAPPX_PATHS = [
    Path(r"C:\Program Files (x86)\Windows Kits\10\bin\10.0.19041.0\x64\makeappx.exe"),
]


@dataclass(frozen=True)
class AppSpec:
    key: str
    identity_name: str
    exe_name: str
    msix_name: str


APPS: tuple[AppSpec, ...] = (
    AppSpec(
        key="vergedocs-studio",
        identity_name="VergeDocs.VergeDocsStudio",
        exe_name="VergeDocs-Suite-1.0.0-win64.exe",
        msix_name="VergeDocs-Studio-1.0.0-x64.msix",
    ),
    AppSpec(
        key="publisher-rescue",
        identity_name="VergeDocs.PublisherRescue",
        exe_name="VergeDocs-PublisherRescue-1.0.0-win64.exe",
        msix_name="VergeDocs-PublisherRescue-1.0.0-x64.msix",
    ),
    AppSpec(
        key="1099-iris-converter",
        identity_name="VergeDocs.1099IRISConverter",
        exe_name="VergeDocs-1099Converter-1.0.0-win64.exe",
        msix_name="VergeDocs-1099IRISConverter-1.0.0-x64.msix",
    ),
)

REQUIRED_ASSETS: tuple[str, ...] = (
    "Square44x44Logo.png",
    "Square71x71Logo.png",
    "Square150x150Logo.png",
    "Wide310x150Logo.png",
    "StoreLogo.png",
    "StoreIcon300x300.png",
    "SplashScreen.png",
)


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


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_one(app: AppSpec, makeappx: Path, dist_dir: Path = DIST_DIR) -> Path:
    app_dir = MSIX_ROOT / app.key
    manifest_src = app_dir / "AppxManifest.xml"
    assets_src = app_dir / "assets"
    exe_src = RELEASES_DIR / app.exe_name

    if not manifest_src.is_file():
        raise FileNotFoundError(f"Missing AppxManifest.xml: {manifest_src}")
    if not exe_src.is_file():
        raise FileNotFoundError(f"Missing Win64 binary: {exe_src}")
    for asset_name in REQUIRED_ASSETS:
        asset_path = assets_src / asset_name
        if not asset_path.is_file():
            raise FileNotFoundError(
                f"Missing visual asset {asset_path}. Run generate_assets.py first."
            )

    dist_dir.mkdir(parents=True, exist_ok=True)
    out_msix = dist_dir / app.msix_name

    with tempfile.TemporaryDirectory(prefix=f"vd-msix-{app.key}-") as tmp:
        stage = Path(tmp)
        (stage / "Assets").mkdir(parents=True, exist_ok=True)
        (stage / "app").mkdir(parents=True, exist_ok=True)

        shutil.copy2(manifest_src, stage / "AppxManifest.xml")
        for asset_name in REQUIRED_ASSETS:
            shutil.copy2(assets_src / asset_name, stage / "Assets" / asset_name)
        shutil.copy2(exe_src, stage / "app" / app.exe_name)

        cmd = [str(makeappx), "pack", "/d", str(stage), "/p", str(out_msix), "/o"]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"makeappx pack failed for {app.key} (exit {proc.returncode}):\n"
                f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )

    return out_msix


def write_checksums(built_files: list[Path]) -> None:
    lines = [f"{sha256_file(p)}  {p.name}" for p in sorted(built_files, key=lambda x: x.name)]
    content = "\n".join(lines) + "\n"
    (MSIX_ROOT / "SHA256SUMS.txt").write_text(content, encoding="utf-8")
    (DIST_DIR / "SHA256SUMS.txt").write_text(content, encoding="utf-8")


def build_all(
    selected_keys: list[str] | None = None,
    makeappx_path: str | None = None,
) -> list[Path]:
    makeappx = find_makeappx(makeappx_path)
    targets = [a for a in APPS if not selected_keys or a.key in selected_keys]
    built: list[Path] = []
    for app in targets:
        out = build_one(app, makeappx)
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
    parser = argparse.ArgumentParser(description="Compile VergeDocs MSIX packages via makeappx.exe")
    parser.add_argument(
        "--app",
        action="append",
        choices=[a.key for a in APPS],
        help="Optional subset of app keys to build (default: all 3).",
    )
    parser.add_argument("--makeappx", help="Optional explicit path to makeappx.exe.")
    args = parser.parse_args(argv)

    built = build_all(selected_keys=args.app, makeappx_path=args.makeappx)
    print(f"Built {len(built)} MSIX package(s) in {DIST_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
