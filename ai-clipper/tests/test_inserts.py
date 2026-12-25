# pyright: reportUnknownMemberType=false, reportPrivateUsage=false
"""ADR 0024: inserted media in references (M4.3): excursions, placement, kinds, triggers, rules, the patch."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from ai.tasks import INSERT_LABEL
from styles.measure import inserts as im
from styles.measure import layout as lo
from styles.measure import measure as me
from styles.store import PresetStore
from tests.test_measure import measurement

FPS = im.SAMPLE_FPS


def _aroll(n: int, seed: int = 0) -> np.ndarray:
    """Footage that keeps its look: a fixed picture with a little noise each sample."""
    rng = np.random.default_rng(seed)
    base = rng.integers(60, 120, (40, 24, 3))
    return np.clip(base[None] + rng.integers(-4, 5, (n, 40, 24, 3)), 0, 255).astype(np.uint8)


def test_an_excursion_is_found_and_a_page_turn_is_not() -> None:
    t = _aroll(150)
    t[30:60] = 230  # an insert over the whole frame for 2 s, then back
    t[90:, 20:] = 10  # the lower half changes for good: a page turn, not an insert
    found = im.excursions(t, im.boundaries(t))
    assert [(f["start"], f["end"]) for f in found] == [(2.0, 4.0)]
    assert found[0]["region"] == [0.0, 0.0, 1.0, 1.0]


def test_a_band_insert_keeps_its_region_and_a_zoom_is_left_out() -> None:
    t = _aroll(120)
    t[30:60, 16:] = 240  # over the lower 60% only
    found = im.excursions(t, im.boundaries(t))
    assert len(found) == 1 and found[0]["region"][1] == 0.4
    assert im.placement(tuple(found[0]["region"]), [(0.0, 0.4), (0.4, 1.0)]) == "band"
    assert im.excursions(t, im.boundaries(t), skip=[(2.05, 3.9)]) == []  # a confirmed zoom in and out


def test_placement_full_band_box() -> None:
    assert im.placement((0.0, 0.0, 1.0, 1.0), []) == "full"
    assert im.placement((0.16, 0.02, 1.0, 1.0), []) == "full"  # stops short where colours match: 3 edges
    assert im.placement((0.1, 0.3, 0.9, 0.8), []) == "box"
    assert im.placement((0.0, 0.38, 1.0, 1.0), [(0.0, 0.381), (0.381, 1.0)]) == "band"


def _feats(**kw: Any) -> dict[str, Any]:
    return {"motion": 0.0, "lines": [], "flat": 0.1, "labels": {}, **kw}


def _lines(*ys: float) -> list[dict[str, Any]]:
    return [{"text": f"LINE {k}", "y": y, "h": 0.05} for k, y in enumerate(ys)]


def test_tier0_kinds() -> None:
    assert im.label_fallback(_feats(motion=5.0)) == "clip"
    assert im.label_fallback(_feats(lines=_lines(*(0.1 * k for k in range(8))))) == "screenshot"
    assert im.label_fallback(_feats(lines=_lines(0.4, 0.55), flat=0.9)) == "text_card"
    assert im.label_fallback(_feats(lines=_lines(0.1, 0.88))) == "meme"
    assert im.label_fallback(_feats(labels={"outdoor": 0.7})) == "photo"
    assert INSERT_LABEL.fallback({"features": _feats(lines=_lines(0.1, 0.9))}).kind == "meme"


def test_ocr_lines_only_inside_the_region() -> None:
    rows = [{"t": 1.0, "text": [["3 HOURS", 1, 0.3, 0.4, 0.4, 0.08], ["outside", 1, 0.0, 0.0, 0.2, 0.03]]}] * 3
    lines = im.ocr_lines(rows, (0.1, 0.3, 0.9, 0.8))
    assert [ln["text"] for ln in lines] == ["3 HOURS"]


def test_rules_count_media_per_trigger() -> None:
    items = [
        {"kind": "photo", "triggers": ["names"]},
        {"kind": "photo", "triggers": ["names", "pause"]},
        {"kind": "meme", "triggers": ["reaction"]},
        {"kind": "screenshot", "triggers": ["names"]},
    ]
    rules = im.rules(items)
    assert {"trigger": "names", "media": "photo", "share": 0.67, "count": 2} in rules
    assert {"trigger": "reaction", "media": "meme", "share": 1.0, "count": 1} in rules


def test_patch_turns_inserts_on_and_validates(tmp_path: Path) -> None:
    items = [
        {"kind": "photo", "triggers": ["names"], "duration": 2.0, "placement": "full", "sfx": "whoosh"},
        {"kind": "meme", "triggers": ["reaction"], "duration": 1.5, "placement": "full", "sfx": "whoosh"},
    ]
    ins = {"per_min": 2.4, "duration_s": {"p25": 1.5, "median": 1.8, "p75": 2.0}, "placement": "full",
           "items": items, "sfx": {"asset": "whoosh"}}  # fmt: skip
    patch = me.style_patch(me.aggregate([measurement(inserts=ins), measurement(inserts=ins)]), 1080)
    p = patch["inserts"]
    assert p["enabled"] and p["per_min"] == 2.4 and (p["min_s"], p["max_s"]) == (1.5, 2.0)
    assert p["sfx"] == "whoosh" and p["placement"] == "full"
    assert {"trigger": "names", "media": "photo", "share": 1.0, "count": 2} in p["rules"]  # pooled
    store = PresetStore(tmp_path)
    slug = store.create("Learned")["slug"]
    out = store.update(slug, patch, source="measured")
    assert out["style"]["inserts"]["rules"][0]["trigger"] in im.TRIGGERS


def test_no_inserts_leaves_them_off() -> None:
    ins: dict[str, Any] = {"per_min": 0.0, "duration_s": {"p25": None, "median": None, "p75": None}, "items": []}
    patch = me.style_patch(me.aggregate([measurement(inserts=ins)]), 1080)
    assert patch["inserts"] == {"enabled": False, "per_min": 0.0}


def test_split_ignores_change_across_excluded_samples() -> None:
    rng = np.random.default_rng(1)
    frames = np.zeros((40, 60, 20), dtype=np.float32)
    frames[:, :24] = rng.normal(100, 20, (40, 24, 20))  # a moving facecam on top, a still screen below
    frames[:, 24:] = 50
    assert lo.find_split(frames, 0.3) == 0.4
    frames[10:13, 24:] = 250  # an insert over the screen
    frames[13:, 24:] = 50
    frames[10:13] = np.nan  # left out: no change is taken across it
    assert lo.find_split(frames, 0.3) == 0.4
