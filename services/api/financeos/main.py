"""Sidecar entrypoint: binds loopback-only on an OS-assigned port, prints the
JSON handshake line {"port":...,"token":...} expected by the Tauri host
(02-architecture.md #2), then serves until terminated."""
from __future__ import annotations

import json
import socket
import sys

import uvicorn

from .api.app import create_app
from .config import load_settings


def main() -> None:
    settings = load_settings()
    app = create_app(settings)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    print(json.dumps({"port": port, "token": settings.session_token}), flush=True)

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    sys.exit(main())
