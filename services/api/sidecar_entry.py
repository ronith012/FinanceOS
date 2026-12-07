"""PyInstaller entrypoint for the bundled Tauri sidecar binary.

Thin wrapper around financeos.main.main() -- PyInstaller needs a script
file to analyze, not a `python -m` module invocation.
"""
from financeos.main import main

if __name__ == "__main__":
    main()
