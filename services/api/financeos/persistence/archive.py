"""Content-addressed source archive (05-data-rules.md #1, FOS-011).

Original file bytes are never mutated once written; re-importing identical
bytes creates a separate dataset rather than silently deduplicating.
"""
from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path


class SourceArchive:
    def __init__(self, root_dir: str):
        self.root_dir = Path(root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def sha256_of(raw_bytes: bytes) -> str:
        return hashlib.sha256(raw_bytes).hexdigest()

    def write(self, raw_bytes: bytes) -> tuple[str, str]:
        """Writes bytes under their content hash. Returns (sha256, archive_key)."""
        digest = self.sha256_of(raw_bytes)
        archive_key = f"{digest[:2]}/{digest}"
        path = self.root_dir / archive_key
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            # Concurrent writers of identical bytes race on the exists()
            # check above; a tmp name shared by content hash alone (as a
            # plain .with_suffix(".tmp") would be) lets two threads collide
            # on the same temp file, so whichever calls os.replace() second
            # finds it already consumed by the first. A per-call unique
            # suffix avoids the collision; os.replace() onto the same final
            # path is still safe for either writer since the bytes it's
            # writing are identical (same content hash).
            tmp_path = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
            tmp_path.write_bytes(raw_bytes)
            os.replace(tmp_path, path)
        return digest, archive_key

    def read(self, archive_key: str) -> bytes:
        return (self.root_dir / archive_key).read_bytes()

    def verify(self, archive_key: str, expected_sha256: str) -> bool:
        data = self.read(archive_key)
        return self.sha256_of(data) == expected_sha256
