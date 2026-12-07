#!/usr/bin/env bash
# Builds the FastAPI sidecar as a standalone PyInstaller binary and drops it
# into apps/desktop/src-tauri/binaries/ under Tauri's externalBin naming
# convention (financeos-sidecar-<rust-target-triple>), so `tauri build`
# bundles a real distributable instead of relying on a pre-existing
# `.venv` on the dev machine (see ../../docs/known-limitations.md).
#
# Run from anywhere; paths below are resolved relative to this script.
set -euo pipefail

API_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BINARIES_DIR="$API_DIR/../../apps/desktop/src-tauri/binaries"

TRIPLE="$(rustc -vV | sed -n 's/^host: //p')"
if [ -z "$TRIPLE" ]; then
    echo "error: could not determine the Rust host target triple (is rustc on PATH?)" >&2
    exit 1
fi

cd "$API_DIR"
.venv/bin/pyinstaller --onefile --name financeos-sidecar --paths . sidecar_entry.py

mkdir -p "$BINARIES_DIR"
cp "dist/financeos-sidecar" "$BINARIES_DIR/financeos-sidecar-$TRIPLE"
echo "built $BINARIES_DIR/financeos-sidecar-$TRIPLE"
