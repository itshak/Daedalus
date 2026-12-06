#!/usr/bin/env python3
"""Create a self-contained Daedalus.app from the current checked-out source.

This is an *artifact builder*, not an installer. It does not read users'
accounts.toml, browser cookies, cached sessions, or production secrets, and
never writes to /Applications or ~/.ikabot.

Usage:
    python packaging/build_macos_app.py --output-dir dist
    python packaging/build_macos_app.py --dry-run --output-dir /tmp/daedalus-preview
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import plistlib
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_NAME = "Daedalus"
BUNDLE_IDENTIFIER = "io.github.itshak.daedalus"


def build_command(
    launcher: Path, *, output_dir: Path, work_dir: Path, spec_dir: Path
) -> list[str]:
    """Generate a deterministic PyInstaller argument vector, no shell involved."""
    return [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        APP_NAME,
        "--osx-bundle-identifier",
        BUNDLE_IDENTIFIER,
        "--icon",
        str(ROOT / "assets" / "brand" / "app-icons" / "macos" / "Daedalus.icns"),
        "--add-data",
        str(ROOT / "src" / "daedalus" / "desktop" / "resources")
        + os.pathsep + "daedalus/desktop/resources",
        "--add-data",
        str(launcher.parent / "demo_engine_inventory.json") + os.pathsep + "daedalus",
        "--distpath",
        str(output_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(spec_dir),
        "--collect-all",
        "qfluentwidgets",
        "--collect-all",
        "keyring",
        "--collect-all",
        "selenium",
        "--collect-all",
        "webdriver_manager",
        "--collect-all",
        "undetected_chromedriver",
        "--collect-submodules",
        "qframelesswindow",
        "--collect-submodules",
        "uvicorn",
        "--hidden-import",
        "daedalus.desktop.demo_backend",
        "--hidden-import",
        "daedalus.desktop.app",
        "--hidden-import",
        "daedalus.desktop.native_login_dialog",
        "--hidden-import",
        "daedalus.desktop.selenium_auth",
        "--hidden-import",
        "daedalus.desktop.selenium_worker",
        "--hidden-import",
        "daedalus.desktop.selenium_child",
        "--hidden-import",
        "daedalus.desktop.selenium_credentials",
        "--hidden-import",
        "PySide6.QtWebEngineCore",
        "--hidden-import",
        "PySide6.QtWebEngineWidgets",
        "--hidden-import",
        "daedalus.desktop.task_page",
        "--hidden-import",
        "daedalus.desktop.pages",
        "--hidden-import",
        "daedalus.desktop.log_page",
        "--hidden-import",
        "daedalus.desktop.theme",
        str(launcher),
    ]


def launcher_source(build_sha: str = "") -> str:
    """The package entrypoint is all that is needed in the frozen GUI."""
    stamp = build_sha if re.fullmatch(r"[0-9a-f]{40}", build_sha) else ""
    return (
        "from __future__ import annotations\n"
        "from daedalus.release_catalog import set_frozen_build_revision\n"
        f"set_frozen_build_revision({stamp!r})\n"
        "import multiprocessing\n"
        "import sys\n"
        "if __name__ == '__main__':\n"
        "    multiprocessing.freeze_support()\n"
        "    if sys.argv[1:] == ['--selenium-child']:\n"
        "        from daedalus.desktop.selenium_child import main as selenium_main\n"
        "        sys.exit(selenium_main())\n"
        "    if sys.argv[1:] == ['--synthetic-smoke']:\n"
        "        from daedalus.desktop.synthetic_smoke import main as smoke_main\n"
        "        sys.exit(smoke_main())\n"
        "    from daedalus.desktop import main\n"
        "    sys.exit(main())\n"
    )


def write_demo_inventory(path: Path) -> None:
    """Package public AST metadata only, never an engine or runtime directory."""
    from daedalus.engine_registry import inspect_engine

    rows = [item.to_dict() for item in inspect_engine(ROOT / "engine" / "ikabot")]
    path.write_text(json.dumps(rows, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def stamp_bundle_metadata(bundle: Path, revision: str = "") -> None:
    """Record exact product version and optional reviewed source SHA before signing."""
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    match = re.fullmatch(r"(\d+\.\d+\.\d+)(?:[ab]\d+|rc\d+)?", version)
    if match is None:
        raise RuntimeError("Unsupported application release version")
    target = bundle / "Contents" / "Info.plist"
    with target.open("rb") as file:
        metadata = plistlib.load(file)
    metadata["CFBundleShortVersionString"] = match.group(1)
    metadata["DaedalusReleaseVersion"] = version
    metadata["DaedalusSourceRevision"] = revision if re.fullmatch(r"[0-9a-f]{40}", revision) else "unknown"
    with target.open("wb") as file:
        plistlib.dump(metadata, file)


def require_native_browser_runtime(bundle: Path) -> None:
    """Fail the Mac preview build if its private WebEngine helper is missing."""
    if not any(path.is_file() and "QtWebEngineProcess" in path.name
               for path in bundle.rglob("QtWebEngineProcess*")):
        raise RuntimeError("macOS app is missing the Qt WebEngine browser subprocess")
    if not any("QtWebEngine" in path.name for path in bundle.rglob("*QtWebEngine*")):
        raise RuntimeError("macOS app is missing Qt WebEngine resources")


def build(
    *,
    output_dir: Path,
    dry_run: bool = False,
    adhoc_sign: bool = False,
) -> Path:
    """Build one .app without installing it, and optionally ad-hoc sign on macOS."""
    output_dir = output_dir.resolve()
    bundle = output_dir / f"{APP_NAME}.app"

    # Dry-run is portable, to let Linux/Windows CI test command generation.
    if not dry_run and sys.platform != "darwin":
        raise RuntimeError("macOS .app builds require macOS; use --dry-run on other platforms")
    if not dry_run and importlib.util.find_spec("PyInstaller") is None:
        raise RuntimeError('Install packaging dependencies with pip install "daedalus[macos-build]"')
    if not dry_run and importlib.util.find_spec("qfluentwidgets") is None:
        raise RuntimeError('Install GUI dependencies with pip install "daedalus[desktop]"')

    with tempfile.TemporaryDirectory(prefix="daedalus-packaging-") as temporary:
        workspace = Path(temporary)
        launcher = workspace / "launcher.py"
        launcher.write_text(launcher_source(os.environ.get("GITHUB_SHA", "")), encoding="utf-8")
        command = build_command(
            launcher,
            output_dir=output_dir,
            work_dir=workspace / "build",
            spec_dir=workspace / "spec",
        )
        if dry_run:
            print("Dry-run build: " + " ".join(command))
            return bundle
        write_demo_inventory(workspace / "demo_engine_inventory.json")
        output_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(command, check=True, cwd=ROOT)
        if not bundle.is_dir() or not (bundle / "Contents" / "MacOS" / APP_NAME).is_file():
            raise RuntimeError("PyInstaller did not produce a complete Daedalus.app")

        # Native Mac login cannot work if the Qt WebEngine renderer/helper is
        # omitted from the .app, even if ordinary Fluent widgets still launch.
        require_native_browser_runtime(bundle)
        stamp_bundle_metadata(bundle, os.environ.get("GITHUB_SHA", ""))

        if adhoc_sign:
            subprocess.run(
                ["codesign", "--force", "--deep", "--sign", "-", str(bundle)],
                check=True,
            )
    print(f"Bundle created: {bundle}")
    return bundle


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "dist",
        help="Output directory (never /Applications by default)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate command without building")
    parser.add_argument(
        "--adhoc-sign",
        action="store_true",
        help="Ad-hoc code-sign for local testing, not for notarized distribution",
    )
    args = parser.parse_args(argv)

    if args.adhoc_sign and args.dry_run:
        parser.error("--adhoc-sign and --dry-run cannot be combined")
    if args.adhoc_sign and platform.system() != "Darwin":
        parser.error("--adhoc-sign requires macOS")
    try:
        build(output_dir=args.output_dir, dry_run=args.dry_run, adhoc_sign=args.adhoc_sign)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
