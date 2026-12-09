#!/usr/bin/env python3
"""Builds the FastAPI sidecar as a standalone PyInstaller binary and drops
it into apps/desktop/src-tauri/binaries/ under Tauri's externalBin naming
convention (financeos-sidecar-<rust-target-triple>[.exe]), so `tauri build`
bundles a real distributable instead of relying on a pre-existing `.venv`
on the dev machine (see ../../docs/known-limitations.md).

Cross-platform replacement for the old build_sidecar.sh: Windows's default
shell can't execute a .sh file directly, and this script's path handling
(venv Scripts/ vs bin/, .exe suffix) covers all three platforms from one
source instead of a second, parallel Windows-only script.

Run from anywhere; paths below are resolved relative to this file, and the
venv's own interpreter/pyinstaller are used (not whatever "python"/"python3"
happens to be first on PATH).
"""
from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path

API_DIR = Path(__file__).resolve().parent
BINARIES_DIR = API_DIR / ".." / ".." / "apps" / "desktop" / "src-tauri" / "binaries"
IS_WINDOWS = platform.system() == "Windows"


def venv_bin(name: str) -> Path:
    bindir = API_DIR / ".venv" / ("Scripts" if IS_WINDOWS else "bin")
    return bindir / (f"{name}.exe" if IS_WINDOWS else name)


def rust_host_triple() -> str:
    result = subprocess.run(["rustc", "-vV"], capture_output=True, text=True, check=True)
    for line in result.stdout.splitlines():
        if line.startswith("host: "):
            return line.removeprefix("host: ").strip()
    raise RuntimeError("could not determine the Rust host target triple (is rustc on PATH?)")


def main() -> None:
    triple = rust_host_triple()
    pyinstaller = venv_bin("pyinstaller")

    subprocess.run(
        [str(pyinstaller), "--onefile", "--name", "financeos-sidecar", "--paths", ".", "sidecar_entry.py"],
        cwd=API_DIR,
        check=True,
    )

    BINARIES_DIR.mkdir(parents=True, exist_ok=True)
    exe_suffix = ".exe" if IS_WINDOWS else ""
    src = API_DIR / "dist" / f"financeos-sidecar{exe_suffix}"
    dest = BINARIES_DIR / f"financeos-sidecar-{triple}{exe_suffix}"
    # copyfile() only copies bytes, not permissions -- on a fresh checkout
    # with no pre-existing dest, that drops PyInstaller's executable bit.
    shutil.copy(src, dest)
    print(f"built {dest}")


if __name__ == "__main__":
    main()
