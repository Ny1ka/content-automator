"""M3.2 context timeline, segment boundaries and segment labels."""

from __future__ import annotations

from collections.abc import Mapping
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from ai.task import Result, estimate_tokens
from ai.tasks import SEGMENT_LABEL, SegmentLabel
from context.label import label_segments, merge_activities, segment_inputs
from context.segments import depth_scores, pick_boundaries, segment_bounds, snap
from context.timeline import build_timeline, overlay_positions, windows_for

GAME_A = "loot storm shotgun shield rotate zone".split()
GAME_B = "operator defuse drone breach wall bomb".split()


class FakeView:
    """Two activities: 0-600 s talks about game A, 600-1200 s about game B. Optional frames/chat/markers."""

    def __init__(self, *, frames: bool = False, twitch: dict[str, Any] | None = None) -> None:
        self.duration = 1200.0
        rng = np.random.default_rng(0)
        picks = rng.integers(0, len(GAME_A), 1200)
        self.words = [
            SimpleNamespace(text=(GAME_A if t < 600 else GAME_B)[int(picks[int(t)])], start=float(t), end=t + 0.4)
            for t in np.arange(0, 1200, 1.0)
            if not (595 <= t < 605)  # a pause at the switch
        ]
        self.loudness = np.full(12000, -24.0, np.float32)
        self.loudness[3000:3050] = -10.0
        self.audio_events = [{"type": "loud_spike", "start": 301.0, "end": 302.0}]
        self.vision_rows: list[dict[str, Any]] = []
        if frames:
            for i, t in enumerate(np.arange(0, 1200, 4.0)):
                text = [["@handle", 0.5, 0.05, 0.04, 0.1, 0.03]]  # overlay: same spot every frame
                if 100 <= t < 140:
                    text.append(["ROUND 3", 0.9, 0.45, 0.5, 0.1, 0.05])
                self.vision_rows.append({"i": i, "t": float(t), "text": text, "labels": [["screenshot", 0.8]]})
        e = np.zeros((2400, 8), np.float32)
        e[:1200, 0] = 1
        e[1200:, 1] = 1
        self.embeddings = (e, np.arange(0, 1200, 0.5, dtype=np.float32)) if frames else None
        self._files = twitch or {}

    def layout_at(self, t: float) -> str:
        return "full_cam" if t < 100 else "corner_cam"

    def has(self, name: str) -> bool:
        return name in self._files

    def read_json(self, name: str) -> Any:
        return self._files[name]


def test_windows_and_overlays() -> None:
    w = windows_for(45.0, 20.0)
    assert [(x.start, x.end) for x in w] == [(0, 20), (20, 40), (40, 45)]
    rows = [{"t": 0, "text": [["@a", 1, 0.05, 0.04, 0.1, 0.1]]}] * 10 + [
        {"t": 1, "text": [["hi", 1, 0.5, 0.5, 0.1, 0.1]]}
    ]
    assert overlay_positions(rows) == {(1, 0)}


def test_timeline_measures_each_window() -> None:
    chat = {"rate": [1.0] * 1200, "categories": {"laugh": [0] * 300 + [5] * 20 + [0] * 880}}
    tw = {"markers": [{"t": 610.0, "text": "switch to B"}], "clips": [{"vod_offset": 305, "duration": 30}]}
    view: Any = FakeView(frames=True, twitch={"chat.json": chat, "twitch.json": tw})
    tl = build_timeline(view)
    rows = tl["windows"]
    assert len(rows) == 60 and rows[0]["layout"] == "full_cam" and rows[10]["layout"] == "corner_cam"
    assert rows[15]["energy"]["z"] > 3 and rows[15]["events"] == {"loud_spike": 1}
    assert rows[15]["chat"]["mix"] == {"laugh": 100} and rows[15]["clips"] == 1
    assert rows[30]["markers"] == ["switch to B"]
    assert rows[5]["ocr"] == ["ROUND 3"] and all("@handle" not in r.get("ocr", []) for r in rows)
    assert rows[0]["scene"] != rows[59]["scene"] and len(tl["scenes"]) == 2
    assert all(len(r["text"]) <= 242 for r in rows)


def test_depth_and_boundary_picking() -> None:
    sim = np.array([0.9, 0.9, 0.2, 0.9, 0.9])
    d = depth_scores(sim)
    assert int(d.argmax()) == 2 and d[2] == pytest.approx(1.4)
    starts = [i * 100.0 for i in range(7)]
    assert pick_boundaries(d, starts, 700.0) == [300.0]
    assert pick_boundaries(np.array([2.0, 0, 0, 0, 0, 0]), starts, 700.0) == []  # 100 s from the start
    assert pick_boundaries(np.array([0, 0, 0, 2.0, 0, 0]), starts, 700.0) == [400.0]
    assert pick_boundaries(np.zeros(6), starts, 700.0, forced=[150.0]) == [150.0]
    assert snap(400.0, [(380.0, 381.0), (410.0, 414.0)]) == 412.0
    assert snap(400.0, [(500.0, 510.0)]) == 400.0


def test_segments_split_where_the_vocabulary_changes() -> None:
    view: Any = FakeView()
    tl = build_timeline(view)
    bounds = segment_bounds(view, tl)
    assert len(bounds) == 2 and abs(bounds[0][1] - 600) <= 20
    assert bounds[0][0] == 0 and bounds[-1][1] == 1200


def test_markers_force_boundaries() -> None:
    view: Any = FakeView(twitch={"twitch.json": {"markers": [{"t": 900.0, "text": "raid"}]}})
    cuts = [b for _, b in segment_bounds(view, build_timeline(view))][:-1]
    assert 900.0 in cuts


def test_summary_stays_under_budget_and_never_dumps_the_transcript() -> None:
    rows = [
        {"i": i, "start": i * 20.0, "end": i * 20.0 + 20, "text": "word " * 60, "words": 60, "layout": "corner_cam"}
        for i in range(540)  # a 3-hour segment
    ]
    from collections import Counter

    inputs = segment_inputs(rows, index=0, count=1, df=Counter(), n_windows=540, previous="")
    assert estimate_tokens(SEGMENT_LABEL.render(inputs)) <= 2600
    assert inputs["transcript"].count("\n") < 60  # sampled, not all 540 windows


class FakeRouter:
    def __init__(self, labels: list[SegmentLabel]) -> None:
        self.labels = labels
        self.prompts: list[str] = []

    def run(self, task: Any, inputs: Mapping[str, Any], **kw: Any) -> Result[Any]:
        self.prompts.append(task.render(inputs))
        return Result(self.labels.pop(0), "tier1", "fake")


def test_label_and_merge_into_activities(monkeypatch: pytest.MonkeyPatch) -> None:
    import context.label

    # this test is about labelling and merging; game grounding has its own test below
    monkeypatch.setattr(context.label, "sanitize_segment_label", lambda out, inputs: out)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    view: Any = FakeView()
    tl = build_timeline(view)
    bounds = [(0.0, 300.0), (300.0, 600.0), (600.0, 1100.0), (1100.0, 1200.0)]
    router = FakeRouter(
        [
            SegmentLabel(activity="gameplay", game="Fortnite", title="Early game", summary="Landing."),
            SegmentLabel(activity="gameplay", game="fortnite", title="Late game", summary="Final zone."),
            SegmentLabel(activity="gameplay", game="Rainbow Six Siege", title="Ranked", summary=""),
            SegmentLabel(activity="just_chatting", game="streamers", title="Chat", summary=""),
        ]
    )
    out = label_segments(tl, bounds, router)
    assert [s["game"] for s in out["segments"]] == ["Fortnite", "fortnite", "Rainbow Six Siege", ""]
    acts = [(a["start"], a["end"], a["segments"]) for a in out["activities"]]
    assert acts == [(0.0, 600.0, [0, 1]), (600.0, 1100.0, [2]), (1100.0, 1200.0, [3])]
    assert "Previous segment: gameplay, Fortnite: Early game" in router.prompts[1]
    assert "storm" in router.prompts[0] and "defuse" in router.prompts[2]


def test_rules_only_labels() -> None:
    view: Any = FakeView()
    out = label_segments(build_timeline(view), [(0.0, 600.0), (600.0, 1200.0)], None)
    assert all(s["tier"] == "tier0" for s in out["segments"])
    assert out["segments"][0]["activity"] == "other" and len(out["segments"][0]["title"]) >= 3
    talk = [{"id": i, "start": i, "end": i + 1, "activity": "just_chatting", "game": ""} for i in range(3)]
    unknown = [{"id": i, "start": i, "end": i + 1, "activity": "other", "game": ""} for i in range(2)]
    assert len(merge_activities(talk)) == 1 and len(merge_activities(unknown)) == 2


def test_segment_label_grounding_check() -> None:
    from ai.tasks import _segment_label_check  # pyright: ignore[reportPrivateUsage]

    inputs = {
        "transcript": "[0:10] we dropped at tilted towers again",
        "ocr": "Fortnite; ROUND 3",
        "keywords": "storm, loot",
        "markers": "none",
        "previous": "none",
    }
    ok = SegmentLabel(
        activity="gameplay", game="Fortnite", title="Dropping at Tilted Towers", summary="They drop again."
    )
    assert _segment_label_check(ok, inputs) == []
    from ai.tasks import sanitize_segment_label

    bad_game = SegmentLabel(activity="gameplay", game="Valorant", title="Valorant round", summary="")
    assert _segment_label_check(bad_game, inputs) == []  # not an error any more: the game is dropped
    assert sanitize_segment_label(bad_game, inputs).model_dump() == {
        **bad_game.model_dump(),
        "game": "",
        "title": "Gameplay",
    }
    assert sanitize_segment_label(ok, inputs) == ok
    names = SegmentLabel(activity="gameplay", game="", title="Tommy wins", summary="Devin and Tommy drop.")
    # sentence-initial capitals are skipped (usually ordinary words), so only the mid-sentence name is caught
    assert "names don't appear in the summary: Tommy;" in _segment_label_check(names, inputs)[0]
