"""Where user data lives (ADR 0001). `CA_DATA_DIR` overrides it (tests, portable runs)."""

from __future__ import annotations

import os
from pathlib import Path


def data_root() -> Path:
    env = os.environ.get("CA_DATA_DIR")
    root = Path(env) if env else Path.home() / "Library" / "Application Support" / "content-automator"
    root.mkdir(parents=True, exist_ok=True)
    return root


def index_root() -> Path:
    return data_root() / "index"


def bin_dir() -> Path:
    d = data_root() / "bin"
    d.mkdir(parents=True, exist_ok=True)
    return d
