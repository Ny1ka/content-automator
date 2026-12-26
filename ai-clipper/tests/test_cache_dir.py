"""Legacy caches stay in eval/cache in a clone and move to the data folder in a read-only install."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from common import cache_dir as cd
from transcription import cache as tcache


def test_a_clone_keeps_its_eval_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cd, "SOURCE_CACHE", tmp_path / "eval" / "cache")
    assert cd.cache_dir("analysis") == tmp_path / "eval" / "cache" / "analysis"


def test_a_read_only_install_caches_in_the_data_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "engine"
    src.mkdir()
    os.chmod(src, 0o555)  # like the root-owned install
    try:
        monkeypatch.setattr(cd, "SOURCE_CACHE", src / "eval" / "cache")
        monkeypatch.setenv("CA_DATA_DIR", str(tmp_path / "data"))
        assert cd.cache_dir("analysis") == tmp_path / "data" / "cache" / "analysis"
    finally:
        os.chmod(src, 0o755)


def test_looking_up_a_transcript_never_creates_the_cache_folder(tmp_path: Path) -> None:
    vod = tmp_path / "v.mp4"
    vod.write_bytes(b"x")
    cache = tmp_path / "nope" / "cache"
    assert tcache.load_cached(str(vod), "small", cache) is None  # pyright: ignore[reportUnknownMemberType]
    assert not cache.exists()
    tcache.save_cache(str(vod), "small", {"segments": []}, cache)  # pyright: ignore[reportUnknownMemberType]
    assert tcache.load_cached(str(vod), "small", cache) == {"segments": []}  # pyright: ignore[reportUnknownMemberType]
