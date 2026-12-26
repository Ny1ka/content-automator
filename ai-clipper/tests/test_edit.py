"""New edit (design/proposals/NewEdit.md): guidance read back with no AI, and the job's inputs checked."""

from __future__ import annotations

from pathlib import Path

import pytest

from engine.edit import _clamp, understand, validate  # pyright: ignore[reportPrivateUsage]


def labels(g: str, aspect: str | None = "9:16") -> list[str]:
    return [c.label for c in understand(g, style_aspect=aspect).chips]


def test_the_mockup_sentence_reads_as_format_length_part_and_two_style_changes() -> None:
    u = understand("A 60-second funny short of the part where I lose to the bot. Big captions, no music.")
    assert u.format == "short" and u.length_s == 60 and u.count == 1
    assert u.which == "i lose to the bot"
    assert u.style == ["captions bigger", "no music"]
    assert labels("A 60-second funny short of the part where I lose to the bot. Big captions, no music.") == [
        "Short · 9:16", "About 60 s", "Where I lose to the bot", "Captions bigger", "No music",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("guidance", "which", "length", "count"),
    [
        ("make 3 shorts from the door dash part", "door dash", None, 3),
        ("long-form video about riot internships, under 10 minutes", "riot internships", 600, 1),
        ("square clip when chat spams W", "chat spams w", None, 1),
        ("a short where I rage at the game and quit", "i rage at the game and quit", None, 1),
        ("two clips, 30 seconds each", None, 30, 2),
        ("", None, None, 1),
    ],
)
def test_guidance_parts(guidance: str, which: str | None, length: float | None, count: int) -> None:
    u = understand(guidance)
    assert (u.which, u.length_s, u.count) == (which, length, count)


def test_no_guidance_means_the_best_moment_in_the_styles_shape() -> None:
    assert labels("") == ["Short · 9:16", "The best moment"]
    assert labels("", "16:9") == ["Long-form · 16:9", "The best moment"]


def test_style_words_never_become_the_search() -> None:
    u = understand("lots of zooms and memes, small text")
    assert u.which is None and u.style == ["text smaller"] and u.unread


def test_a_format_the_style_cant_make_is_said_not_ignored() -> None:
    u = understand("a square clip", style_aspect="9:16")
    assert u.chips[0].label == "Short · 9:16" and u.notes and "square" in u.notes[0]


def test_windows_fit_the_asked_length_with_room_for_trimmed_pauses() -> None:
    a, b = _clamp(100, 110, 60, 3600, short=True)
    assert b - a == pytest.approx(69) and a < 105 < b
    assert _clamp(0, 5, None, 3600, short=True)[1] == 15  # a short is at least 15 s
    assert _clamp(3590, 3600, 60, 3600, short=True) == (3531, 3600)  # stays inside the video


def test_validate_needs_footage_and_a_style_or_references(tmp_path: Path) -> None:
    vod = tmp_path / "stream.mp4"
    vod.write_bytes(b"x")
    with pytest.raises(ValueError, match="video file"):
        validate({"footage": str(tmp_path / "nope.mp4"), "style": "shorts_9x16"}, ["shorts_9x16"])
    with pytest.raises(ValueError, match="pick a style"):
        validate({"footage": str(vod)}, ["shorts_9x16"])
    with pytest.raises(ValueError, match="no style"):
        validate({"footage": str(vod), "style": "nope"}, ["shorts_9x16"])
    ref = tmp_path / "a.mp4"
    ref.write_bytes(b"x")
    with pytest.raises(ValueError, match="name the new style"):
        validate({"footage": str(vod), "refs": [str(ref)]}, [])
    ok = validate({"footage": str(vod), "refs": [str(ref), " "], "style_name": "Kai", "guidance": "x" * 900}, [])
    assert ok["refs"] == [str(ref.resolve())] and len(ok["guidance"]) == 500 and ok["target"] == "auto"


def test_footage_info_says_whether_the_video_is_indexed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from engine.edit import footage_info
    from index import vod

    clip = tmp_path / "stream.mp4"
    clip.write_bytes(b"\0" * 1024)

    def no_ffprobe(_p: object) -> object:
        raise ValueError("no video stream")

    monkeypatch.setattr(vod, "probe", no_ffprobe)
    out = footage_info(str(clip), tmp_path / "index")
    assert out["name"] == "stream.mp4" and out["indexed"] is False and out["duration_s"] is None
    (tmp_path / "index" / vod.vod_hash(clip)).mkdir(parents=True)
    (tmp_path / "index" / vod.vod_hash(clip) / "manifest.json").write_text("{}")
    assert footage_info(str(clip), tmp_path / "index")["indexed"] is True
    with pytest.raises(ValueError, match="video file"):
        footage_info(str(tmp_path / "notes.txt"), tmp_path / "index")


class _Store:
    def __init__(self, root: Path, ir: object) -> None:
        self.root, self.ir = root, ir

    def current(self, job: str, deliverable: str) -> int | None:
        return 2 if (job, deliverable) == ("edit_ab", "c0_reels") else None

    def load(self, job: str, deliverable: str, version: int) -> object:
        return self.ir


class _Project:
    def __init__(self, calls: list[str]) -> None:
        self.calls = calls

    def timeline(self, name: str) -> str | None:
        return "TL" if name == "c0_reels_v2" else None

    def set_current(self, tl: str) -> None:
        self.calls.append(f"current {tl}")


class _App:
    def __init__(self, calls: list[str]) -> None:
        self.calls, self.proj = calls, _Project(calls)

    def current_project(self) -> _Project:
        return self.proj

    def save_project(self) -> None:
        self.calls.append("saved")


def test_open_in_resolve_switches_to_a_timeline_already_in_the_project(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from engine.edit import open_in_resolve

    calls: list[str] = []
    store = _Store(tmp_path, SimpleNamespace(timeline=SimpleNamespace(name="c0_reels_v2")))
    params = {"job": "edit_ab", "deliverable": "c0_reels"}
    ctx = SimpleNamespace(job=SimpleNamespace(params=params), progress=print)
    out = open_in_resolve(ctx, svc=SimpleNamespace(store=store), renders=tmp_path, app=_App(calls))
    assert out["timeline"] == "c0_reels_v2" and calls == ["current TL", "saved"]
    params["deliverable"] = "nope"
    with pytest.raises(ValueError, match="no edit"):
        open_in_resolve(ctx, svc=SimpleNamespace(store=store), renders=tmp_path, app=_App(calls))


def test_validate_checks_references_up_front_and_drops_repeats(tmp_path: Path) -> None:
    from styles.store import PresetError

    vod = tmp_path / "vod.mp4"
    vod.write_bytes(b"x")
    ref = tmp_path / "ref.mp4"
    ref.write_bytes(b"x")
    out = validate(
        {"footage": str(vod), "refs": [str(ref), str(ref), "https://www.tiktok.com/@a/video/1"], "style_name": "A"}, []
    )
    assert out["refs"] == [str(ref.resolve()), "https://www.tiktok.com/@a/video/1"]
    with pytest.raises(PresetError):
        validate({"footage": str(vod), "refs": ["file:///etc/passwd"], "style_name": "A"}, [])
    with pytest.raises(PresetError):
        validate({"footage": str(vod), "refs": [str(tmp_path / "missing.mp4")], "style_name": "A"}, [])
