#!/usr/bin/env bash
# Thin Unix convenience wrapper around build_sidecar.py (the canonical,
# cross-platform build script -- Windows can't execute this .sh directly,
# which is why tauri.conf.json's beforeBuildCommand calls the .py script,
# not this file). Kept so `./build_sidecar.sh` still works from a shell.
set -euo pipefail

API_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
"$API_DIR/.venv/bin/python" "$API_DIR/build_sidecar.py"
