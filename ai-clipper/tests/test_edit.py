"""New edit (design/proposals/NewEdit.md): guidance read back with no AI, and the job's inputs checked."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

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
        ("a short of the raid", "raid", None, 1),
        ("a short of my best moment", None, None, 1),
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
    assert u.which is None and u.style == ["more zooms", "memes", "text smaller"]


def test_a_format_the_style_cant_make_is_said_not_ignored() -> None:
    u = understand("a square clip", style_aspect="9:16")
    assert u.chips[0].label == "Short · 9:16" and u.notes and "square" in u.notes[0]


def test_windows_fit_the_asked_length_with_room_for_trimmed_pauses() -> None:
    a, b = _clamp(100, 110, 60, 3600, short=True)
    assert b - a == pytest.approx(69) and a < 105 < b
    assert _clamp(0, 5, None, 3600, short=True)[1] == 15  # a short is at least 15 s
    assert _clamp(3590, 3600, 60, 3600, short=True) == (3531, 3600)  # stays inside the video


def test_validate_needs_footage_and_a_style_is_optional(tmp_path: Path) -> None:
    vod = tmp_path / "stream.mp4"
    vod.write_bytes(b"x")
    with pytest.raises(ValueError, match="video file"):
        validate({"footage": str(tmp_path / "nope.mp4"), "style": "shorts_9x16"}, ["shorts_9x16"])
    assert validate({"footage": str(vod)}, ["shorts_9x16"])["style"] is None  # "No style": the words decide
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

    def versions(self, job: str, deliverable: str) -> list[int]:
        return [1, 2] if self.current(job, deliverable) else []

    def load(self, job: str, deliverable: str, version: int) -> object:
        self.loaded = version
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

    from engine.edit import open_in_resolve

    calls: list[str] = []
    store = _Store(tmp_path, SimpleNamespace(timeline=SimpleNamespace(name="c0_reels_v2")))
    params: dict[str, object] = {"job": "edit_ab", "deliverable": "c0_reels"}
    ctx = SimpleNamespace(job=SimpleNamespace(params=params), progress=print)
    out = open_in_resolve(ctx, svc=SimpleNamespace(store=store), renders=tmp_path, app=_App(calls))
    assert out["timeline"] == "c0_reels_v2" and calls == ["current TL", "saved"] and store.loaded == 2
    params["version"] = 1  # the button on an older card
    open_in_resolve(ctx, svc=SimpleNamespace(store=store), renders=tmp_path, app=_App(calls))
    assert store.loaded == 1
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


def test_validate_takes_several_videos_and_a_window_needs_one(tmp_path: Path) -> None:
    a, b = tmp_path / "a.mp4", tmp_path / "b.mkv"
    a.write_bytes(b"x")
    b.write_bytes(b"x")
    out = validate({"footage": [str(a), str(b), str(a)], "style": "s"}, ["s"])
    assert out["footage"] == [str(a.resolve()), str(b.resolve())]
    assert validate({"footage": str(a), "style": "s"}, ["s"])["footage"] == [str(a.resolve())]
    with pytest.raises(ValueError, match="exactly one video"):
        validate({"footage": [str(a), str(b)], "style": "s", "window": [1, 5]}, ["s"])
    with pytest.raises(ValueError, match="isn't one"):
        validate({"footage": [str(a), str(tmp_path / "notes.txt")], "style": "s"}, ["s"])


def test_footage_list_reads_a_folder_newest_first_without_our_own_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    from engine.edit import footage_list
    from index import vod

    def no_ffprobe(_p: object) -> object:
        raise ValueError("no video stream")

    monkeypatch.setattr(vod, "probe", no_ffprobe)
    root = tmp_path / "Movies"
    (root / "2026-12").mkdir(parents=True)
    (root / "Content Automator" / "Renders").mkdir(parents=True)
    (root / ".hidden").mkdir()
    for i, rel in enumerate(["old.mp4", "2026-12/new.mov", "Content Automator/Renders/edit.mp4", ".hidden/x.mp4",
                             ".dot.mp4", "notes.txt"]):  # fmt: skip
        f = root / rel
        f.write_bytes(b"\0" * 64)
        os.utime(f, (1000 + i, 1000 + i))
    ours = next((root / "Content Automator" / "Renders").glob("*.mp4"))
    (root / "link to a render.mp4").symlink_to(ours)
    out = footage_list(str(root), tmp_path / "index", exclude=[root / "Content Automator" / "Renders"])
    assert out["folder"] == str(root.resolve()) and out["more"] == 0
    assert [v["name"] for v in out["videos"]] == ["new.mov", "old.mp4"]
    one = footage_list(str(root / "old.mp4"), tmp_path / "index")
    assert one["folder"] is None and [v["name"] for v in one["videos"]] == ["old.mp4"]


class _V:
    def __init__(self, duration: float) -> None:
        self.duration = duration


def _cand(rank: int, start: float, score: float) -> object:

    return SimpleNamespace(rank=rank, start=start, end=start + 30, score=score, snippet=f"moment {start:.0f}")


def test_find_moments_picks_across_videos(monkeypatch: pytest.MonkeyPatch) -> None:
    from engine import find as findmod
    from engine import segments as seg
    from engine.edit import find_moments

    views = [_V(3600), _V(3600)]
    by_view = {id(views[0]): [_cand(1, 100, 5.0), _cand(2, 900, 2.0)], id(views[1]): [_cand(1, 2000, 8.0)]}
    monkeypatch.setattr(findmod, "find_candidates", lambda v, k=30: by_view[id(v)])  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    picked, others = find_moments(views, understand("a short"), "short")
    assert [(m.source, m.start) for m in picked] == [(1, 2000)]
    assert [(m.source, m.start) for m in others] == [(0, 100), (0, 900)]

    def hits(vs: list[object], text: str, limit: int = 3) -> list[dict[str, object]]:
        return [{"view": 0, "start": 800, "end": 1000, "hit": 900, "title": "ranked", "score": 4.0}]

    monkeypatch.setattr(seg, "find_many", hits)
    picked, _ = find_moments(views, understand("a short of the part where i clutch"), "short")
    assert [(m.source, m.start) for m in picked] == [(0, 900)]


def test_short_videos_are_used_whole_and_a_folder_of_them_isnt_all_made(monkeypatch: pytest.MonkeyPatch) -> None:
    from engine import find as findmod
    from engine.edit import find_moments

    def clips(folder: str, n: int) -> list[Any]:
        paths = [f"/{folder}/Title {i} [Slug{i}].mp4" for i in range(n)]
        return [SimpleNamespace(duration=30.0, manifest={"vod": {"path": p}}) for p in paths]

    def nothing(_v: Any, k: int = 30) -> list[Any]:
        del k
        return []

    monkeypatch.setattr(findmod, "find_candidates", nothing)
    for folder, n, made in (("twitch_clips", 3, 3), ("captures", 1, 1), ("captures", 20, 1)):
        moments, _ = find_moments(clips(folder, n), understand("make one short"), "short")
        assert len(moments) == made and moments[0].end == 30.0


def test_a_twitch_page_goes_with_one_video(tmp_path: Path) -> None:
    vods = [tmp_path / "a.mp4", tmp_path / "b.mp4"]
    for v in vods:
        v.write_bytes(b"x")
    link = "https://www.twitch.tv/videos/2345678901"
    assert validate({"footage": str(vods[0]), "twitch_vod": link}, [])["twitch_vod"] == "2345678901"
    with pytest.raises(ValueError, match="one video"):
        validate({"footage": [str(v) for v in vods], "twitch_vod": link}, [])


def test_time_left_waits_for_a_rate_and_leaves_out_pauses(monkeypatch: pytest.MonkeyPatch) -> None:
    from engine import edit

    now, held = [100.0], [0.0]
    monkeypatch.setattr(edit.time, "monotonic", lambda: now[0])
    eta = edit.Eta(lambda: held[0])
    assert eta.left("index", 0.0) is None
    now[0] += 60
    assert eta.left("index", 0.5) == 60 + edit.Eta.BUILD_S  # as long again to read, then one edit
    now[0] += 3600
    held[0] += 3600  # live for an hour: nothing learned about the speed
    assert eta.left("index", 0.5) == 60 + edit.Eta.BUILD_S


@pytest.mark.parametrize(
    ("target", "opens", "anyway", "running", "want"),
    [
        ("auto", True, False, True, "auto"),
        ("auto", False, False, True, "ffmpeg"),
        ("auto", True, True, False, "resolve"),
        ("auto", True, False, False, "auto"),
        ("ffmpeg", True, True, False, "ffmpeg"),
    ],
)
def test_where_an_edit_is_built(target: str, opens: bool, anyway: bool, running: bool, want: str) -> None:
    from engine.edit import where_to_build

    assert where_to_build(target, {"open_edits": opens, "build_anyway": anyway}, running) == want
