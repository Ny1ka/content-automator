"""M5.1 media library: scanning, sidecars, search, generated media, the daemon methods."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

from engine.client import DaemonClient
from engine.daemon import Daemon
from engine.panel_api import register
from engine.settings import Settings
from media import clip, generate
from media.library import FOLDERS, SIDECAR, Library, kind_of, stem, words, write_sidecar
from media.search import clip_scale, search, text_score
from tests.test_engine_daemon import daemon as daemon  # pyright: ignore[reportUnusedImport]


def _img(path: Path, color: tuple[int, int, int] = (200, 30, 30), size: tuple[int, int] = (64, 48)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


def _no_vision(paths: list[Path]) -> dict[str, dict[str, Any]]:
    return {}


def test_words_and_stems() -> None:
    assert words("ShockedCat_02 final.png") == ["shocked", "cat"]
    assert stem("cats") == "cat" and stem("laughing") == "laugh" and stem("glass") == "glass"
    assert [stem(w) for w in ("images", "boxes", "memes", "bus", "puppies", "king")] == [
        "image", "box", "meme", "bus", "puppy", "king"]  # fmt: skip
    assert words("the Big-Map of Brazil") == ["big", "map", "brazil"]
    assert kind_of(Path("a.GIF")) == "video" and kind_of(Path("b.heic")) == "image" and kind_of(Path("c.txt")) is None


def test_scan_reads_names_folders_and_sidecars(tmp_path: Path) -> None:
    lib_dir = tmp_path / "Library"
    _img(lib_dir / "reactions" / "ShockedCat.png")
    _img(lib_dir / "images" / "maps" / "brazil map.jpg", size=(80, 40))
    _img(lib_dir / "loose.png")
    got = _img(lib_dir / "images" / "Pollos.jpg")
    write_sidecar(got, {"source": "commons", "url": "https://commons.wikimedia.org/wiki/File:X.jpg",
                        "license": "CC BY-SA 4.0", "credit": "Jane Doe", "tags": ["los pollos hermanos"]})  # fmt: skip
    (lib_dir / "notes.txt").write_text("ignored")
    lib = Library(lib_dir, tmp_path / "lib.sqlite", root=tmp_path)
    res = lib.scan(analyze=_no_vision)
    assert res.files == 4 and res.added == 4 and res.embedded == 0
    assert all((lib_dir / f).is_dir() for f in FOLDERS) and (lib_dir / "README.txt").exists()
    by = {Path(a.path).name: a for a in lib.assets()}
    cat = by["ShockedCat.png"]
    assert cat.category == "reactions" and cat.tags == ["reaction", "shocked", "cat"] and cat.license == "own"
    assert by["brazil map.jpg"].tags == ["image", "map", "brazil"] and by["brazil map.jpg"].aspect == 2.0
    assert by["loose.png"].category == "other"
    pollos = by["Pollos.jpg"]
    assert pollos.source == "commons" and pollos.license == "CC BY-SA 4.0" and pollos.credit == "Jane Doe"
    assert "hermano" in pollos.tags
    assert lib.status()["files"] == 4


def test_scan_is_incremental(tmp_path: Path) -> None:
    lib_dir = tmp_path / "Library"
    a = _img(lib_dir / "memes" / "a.png")
    _img(lib_dir / "memes" / "b.png")
    seen: list[list[Path]] = []

    def analyze(paths: list[Path]) -> dict[str, dict[str, Any]]:
        seen.append(paths)
        return {str(p): {"labels": [["cat", 0.9]], "text": [["NO WAY", 0.9, 0, 0, 1, 1]], "faces": []} for p in paths}

    lib = Library(lib_dir, tmp_path / "lib.sqlite", root=tmp_path)
    lib.scan(analyze=analyze)
    again = lib.scan(analyze=analyze)
    assert again.added == again.updated == again.removed == 0 and len(seen) == 1
    os.utime(a, (1, 1))
    (lib_dir / "memes" / "b.png").unlink()
    third = lib.scan(analyze=analyze)
    assert (third.updated, third.removed) == (1, 1) and seen[-1] == [a]
    only = lib.assets()[0]
    assert only.labels == [("cat", 0.9)] and only.ocr == "NO WAY"


def test_sidecar_change_rescans(tmp_path: Path) -> None:
    lib_dir = tmp_path / "Library"
    f = _img(lib_dir / "images" / "x.png")
    lib = Library(lib_dir, tmp_path / "lib.sqlite", root=tmp_path)
    lib.scan(analyze=_no_vision)
    side = f.with_name(f.name + SIDECAR)
    side.write_text(json.dumps({"tags": ["eiffel tower"]}))
    os.utime(side, (f.stat().st_mtime + 10, f.stat().st_mtime + 10))
    assert lib.scan(analyze=_no_vision).updated == 1
    assert "eiffel" in lib.assets()[0].tags


def test_text_score() -> None:
    from media.library import Asset

    a = Asset(id="a1", path="/L/reactions/shocked cat.png", category="reactions", kind="image",
              tags=["reaction", "shocked", "cat"], labels=[("feline", 0.9)], ocr="WHAT")  # fmt: skip
    assert text_score("shocked cat", a)[0] == 1.0  # the whole phrase in the name
    s, why = text_score("shocked dog", a)
    assert s == pytest.approx(0.5) and why == ["shocked (name)"]
    assert text_score("feline", a)[0] == pytest.approx(0.7)  # a Vision label: 0.7 × min(1, 0.9 + 0.3)
    assert text_score("what", a)[0] == 1.0  # OCR phrase
    assert text_score("shock", a)[0] == pytest.approx(0.8)  # prefix
    assert text_score("the", a)[0] == 0.0


class _FakeClip:
    """Text vectors: 'red' and 'blue' point at two axes."""

    def texts(self, texts: list[str]) -> np.ndarray[Any, Any]:
        v = np.zeros((len(texts), 512), np.float32)
        for i, t in enumerate(texts):
            v[i, 0 if "red" in t else 1] = 1.0
        return v


def test_search_combines_names_and_pictures(tmp_path: Path) -> None:
    lib_dir = tmp_path / "Library"
    _img(lib_dir / "images" / "x1.png", (220, 10, 10))
    _img(lib_dir / "images" / "x2.png", (10, 10, 220))
    _img(lib_dir / "memes" / "red alert.png", (180, 60, 10))
    _img(lib_dir / "sfx" / "nothing.png")

    def embed(paths: list[Path]) -> np.ndarray[Any, Any]:
        out = np.zeros((len(paths), 512), np.float32)
        for i, p in enumerate(paths):
            px: Any = Image.open(p).convert("RGB").getpixel((0, 0))
            r, b = int(px[0]), int(px[2])
            out[i, 0], out[i, 1] = (0.3, 0.0) if r > b else (0.0, 0.3)  # cos 0.3: a clear match
        return out

    lib = Library(lib_dir, tmp_path / "lib.sqlite", root=tmp_path)
    assert lib.scan(analyze=_no_vision, embed=embed).embedded == 4
    hits = search(lib, "red", model=_FakeClip())  # pyright: ignore[reportArgumentType]
    names = [Path(h.asset.path).name for h in hits]
    assert names[0] == "red alert.png" and hits[0].score == 1.0  # name and picture agree
    assert "x1.png" in names and "x2.png" not in names
    assert search(lib, "red", model=None, use_clip=False)[0].asset.path.endswith("red alert.png")
    only_images = search(lib, "red", categories=["images"], model=_FakeClip())  # pyright: ignore[reportArgumentType]
    assert [Path(h.asset.path).name for h in only_images] == ["x1.png"]
    assert clip_scale(0.18) == 0 and clip_scale(0.28) == 1 and 0 < clip_scale(0.23) < 1


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_scan_video_keyframe_and_still_gif(tmp_path: Path) -> None:
    import subprocess

    lib_dir = tmp_path / "Library"
    (lib_dir / "clips").mkdir(parents=True)
    src = "testsrc=s=96x64:d=1"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", src, str(lib_dir / "clips" / "boom.mp4")], check=True)
    (lib_dir / "memes").mkdir()
    Image.new("RGB", (32, 32), (1, 2, 3)).save(lib_dir / "memes" / "still.gif")
    lib = Library(lib_dir, tmp_path / "lib.sqlite", root=tmp_path)
    lib.scan(analyze=_no_vision)
    by = {Path(a.path).name: a for a in lib.assets()}
    assert by["boom.mp4"].kind == "video" and by["boom.mp4"].duration_s == pytest.approx(1.0, abs=0.1)
    assert Path(by["boom.mp4"].thumb).is_file()
    assert by["still.gif"].kind == "image"


def test_generated_media(tmp_path: Path) -> None:
    card = generate.text_card("3 hours later", 360, 640, tmp_path)
    im = Image.open(card)
    assert im.size == (360, 640) and im.mode == "RGBA"
    assert im.getpixel((5, 5))[3] < 255  # pyright: ignore[reportIndexIssue,reportOptionalSubscript]  # the A-roll shows through
    assert generate.text_card("3 hours later", 360, 640, tmp_path) == card  # cached by content
    chat = Image.open(generate.chat_card("viewer", "no way 💀", 300, tmp_path))
    assert chat.width == 300 and chat.getpixel((0, 0))[3] == 0  # pyright: ignore[reportIndexIssue,reportOptionalSubscript]  # rounded corner
    slot = Image.open(generate.slot_placeholder("Los Pollos", "this is the guy", 360, 640, tmp_path))
    assert slot.size == (360, 640)
    if Path(generate.EMOJI_FONT).exists():
        st = Image.open(generate.sticker("😂", tmp_path, size=128))
        assert st.width == 128 and st.getbbox() is not None


def test_clip_not_installed_means_no_model(tmp_path: Path) -> None:
    assert not clip.installed(tmp_path) and clip.Clip.load(tmp_path) is None
    assert clip.TOTAL_BYTES == 22876479 + 84971030 + 2224081


def test_media_rpc(daemon: Daemon, tmp_path: Path) -> None:
    settings = register(daemon, daemon.engine)
    lib_dir = tmp_path / "MyLibrary"
    settings.patch({"folders": {"library": str(lib_dir)}})
    _img(lib_dir / "memes" / "big brain.png")
    lib = Library(lib_dir, root=daemon.engine.root)
    lib.scan(analyze=_no_vision)
    lib.close()
    assert isinstance(settings, Settings)
    with DaemonClient(daemon.port, daemon.token) as c:
        st = c.call("media.status")
        assert st["library"]["files"] == 1 and st["clip"]["size_mb"] == 110 and st["sources"]["commons"] is False
        hits = c.call("media.search", {"query": "big brain"})["results"]
        assert hits[0]["asset"]["path"].endswith("big brain.png") and hits[0]["score"] == 1.0
        job = c.call("media.scan")
        assert c.call("media.scan")["id"] == job["id"]  # one scan at a time
