"""Where the legacy layers keep their caches.

In a clone that's `ai-clipper/eval/cache/` as it always was, so existing transcripts keep being found. In
an installed copy the source folder is root-owned and read-only, so they go under the data folder
instead (found on the first real .pkg install, 2026-12-26).
"""

from __future__ import annotations

import os
from pathlib import Path

SOURCE_CACHE = Path(__file__).resolve().parent.parent / "eval" / "cache"


def _writable(folder: Path) -> bool:
    probe = folder
    while not probe.exists():  # the nearest folder that exists decides
        probe = probe.parent
    return os.access(probe, os.W_OK)


def cache_dir(sub: str = "") -> Path:
    base = SOURCE_CACHE
    if not _writable(base):
        from index.paths import data_root

        base = data_root() / "cache"
    return base / sub if sub else base
