"""M3.3 Detect Clips: labeling, evidence, dedupe, persistence, review, clip builds, Resolve preview."""

from __future__ import annotations

import json
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from ai.router import AIConfig, Router
from ai.task import Result
from ai.tasks import ClipLabel
from engine.detect import clip_id, dedupe, detect_clips, evidence, load, reviews, save, set_review, thumbnail
from engine.find import Candidate
from engine.panel_api import clips_list, find_clip, validate_build
from resolve_api import ResolveApp
from resolve_api.fake import FakeResolve
from resolve_api.objects import frames_to_tc

from .test_passes import make_index


def rules_only() -> Router:
    return Router(AIConfig(order=("tier0",)), backends={})


class TitleRouter:
    """Answers every clip with option A, hook H1 and a fixed title, like a model would."""

    def __init__(self) -> None:
        self.calls = 0

    def run(self, task: Any, inputs: Mapping[str, Any], **kw: Any) -> Result[Any]:
        self.calls += 1
        hook = str(inputs["hook_ids"][0])
        return Result(ClipLabel(option="A", type="funny", hook=hook, title="He did that"), "tier1", "fake")


def test_detect_labels_and_explains_each_clip(tmp_path: Path) -> None:
    view = make_index(tmp_path, tmp_path / "vod.mp4", dur=120.0)
    router = TitleRouter()
    res = detect_clips(view, k=3, router=router, thumbs=False)
    assert router.calls >= 1 and res["tiers"] == {"tier1": router.calls}
    assert res["clips"] and res["clips"][0]["score"] == 1.0
    c = res["clips"][0]
    assert c["title"] == "He did that" and c["type"] == "funny" and c["preset"] is None
    assert c["id"] == clip_id(c["start"], c["end"]) and c["signals"]
    assert all(0 <= x["score"] <= 1 for x in res["clips"])
    assert "loud reactions" in res["sources"]


def test_rules_only_detect_still_works(tmp_path: Path) -> None:
    view = make_index(tmp_path, tmp_path / "vod.mp4", dur=120.0)
    res = detect_clips(view, k=2, router=rules_only(), thumbs=False)
    assert set(res["tiers"]) == {"tier0"}
    assert all(len(c["title"]) >= 3 for c in res["clips"])


def test_evidence_is_relative_and_never_empty(tmp_path: Path) -> None:
    view = make_index(tmp_path, tmp_path / "vod.mp4", dur=120.0)
    cand = Candidate(rank=1, start=0, end=30, score=1, signals={}, cues=["no way"], snippet="")
    sig: dict[str, Any] = {}
    assert evidence(cand, (5.0, 15.0), sig, view)[0]["label"] == "Loud reaction"  # the only spike in the VOD
    quiet = Candidate(rank=2, start=60, end=90, score=1, signals={}, cues=[], snippet="")
    assert evidence(quiet, (60.0, 90.0), sig, view) == [{"icon": "messages", "label": "Busy talking"}]
    (view.dir / "chat.json").write_text(
        json.dumps({"rate": [1] * 60 + [6] * 30 + [1] * 30, "categories": {"laugh": [0] * 60 + [1] * 30}})
    )
    labels = [x["label"] for x in evidence(quiet, (60.0, 90.0), sig, view)]
    assert labels == ["Chat ×6.0", "30 laughs in chat"]


def test_dedupe_keeps_the_higher_ranked() -> None:
    a = {"start": 0.0, "end": 30.0}
    b = {"start": 10.0, "end": 40.0}  # 20 of 30 s shared
    c = {"start": 28.0, "end": 58.0}  # 2 s shared with a
    assert dedupe([a, b, c]) == [a, c]


def test_review_round_trip_and_clip_builds(tmp_path: Path) -> None:
    view = make_index(tmp_path, tmp_path / "vod.mp4", dur=120.0)
    res = detect_clips(view, k=2, router=TitleRouter(), thumbs=False)
    save(view.dir, res)
    cid = res["clips"][0]["id"]
    assert set_review(view.dir, cid, "approved") == {cid: "approved"}
    with pytest.raises(ValueError):
        set_review(view.dir, cid, "maybe")
    with pytest.raises(KeyError):
        set_review(view.dir, "1-2", "approved")
    set_review(view.dir, cid, None)
    assert reviews(view.dir) == {}
    loaded = load(view.dir)
    assert loaded is not None and loaded["clips"][0]["id"] == cid
    assert validate_build({"vod": "x", "clip": cid}) == {"vod": "x", "target": "auto", "ai": True, "clip": cid}
    with pytest.raises(ValueError):
        validate_build({"vod": "x", "clip": "../etc"})


def test_clips_list_picks_the_latest_and_merges_reviews(tmp_path: Path) -> None:
    root = tmp_path / "data"
    view = make_index(root / "index", tmp_path / "vod.mp4", dur=120.0)
    real = root / "index" / ("f" * 16)
    shutil.move(str(view.dir), real)

    class E:
        def __init__(self) -> None:
            self.root = root

        def index_dir(self, vod: str) -> Path:
            return real

    eng: Any = E()
    assert clips_list(eng, None) is None
    from index.view import IndexView

    res = detect_clips(IndexView(real), k=2, router=TitleRouter(), thumbs=False)
    save(real, res)
    set_review(real, res["clips"][0]["id"], "rejected")
    got = clips_list(eng, None)
    assert got is not None and got["clips"][0]["status"] == "rejected" and got["name"] == "vod.mp4"
    assert find_clip(eng, "f" * 16, res["clips"][0]["id"])["title"] == "He did that"
    with pytest.raises(KeyError, match="Detect clips again"):
        find_clip(eng, "f" * 16, "9-9")


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_thumbnail_is_a_small_jpeg(tmp_path: Path) -> None:
    import subprocess

    vid = tmp_path / "p.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=2:d=4", "-pix_fmt", "yuv420p", str(vid)],
        check=True,
    )
    url = thumbnail(vid, 1.5)
    assert url is not None and url.startswith("data:image/jpeg;base64,") and len(url) < 40_000
    assert thumbnail(tmp_path / "missing.mp4", 1.0) is None


def test_preview_sets_in_out_on_a_review_timeline(tmp_path: Path) -> None:
    from engine.preview import preview

    raw = FakeResolve(media_info=lambda p: (60.0, 60 * 600, True))
    ResolveApp(raw).open_project("content-automator-spike-unit")
    vod = tmp_path / "My stream.mp4"
    vod.write_bytes(b"")
    got = preview(vod, 12.5, 40.0, raw=raw)
    assert got == {
        "project": "content-automator-spike-unit",
        "timeline": "CA review · My stream",
        "in": 750,
        "out": 2400,
    }
    tl = ResolveApp(raw).current_project()
    assert tl is not None
    timeline = tl.current_timeline()
    assert timeline is not None and timeline.mark_in_out() == (750, 2400)
    assert timeline.playhead_tc() == frames_to_tc(timeline.start_frame + 750, 60)
    preview(vod, 50.0, 60.0, raw=raw)  # reuses the timeline, no second import
    assert [t.name for t in tl.timelines()].count("CA review · My stream") == 1
    assert frames_to_tc(86400 * 60 // 60 * 60, 60) == "24:00:00:00"
