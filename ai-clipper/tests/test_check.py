# pyright: reportPrivateUsage=false, reportUnknownMemberType=false
"""ADR 0026: the style check (M4.5): targets from the references' spread, plan and output readings, the
score, the retry loop, technical QC."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from edit_ir import Caption, EditIR, Zoom
from engine.build import plan_with_retries
from engine.panel_api import style_summary
from passes.build import build_short
from passes.context import PassContext
from passes.trim import dead_air_pads
from passes.zoom import emphasis_words, triggers
from styles import check as ck
from styles.pack import load_pack
from styles.store import PresetStore
from tests.test_passes import make_index


def _learning(**values: tuple[float, float, float]) -> dict[str, Any]:
    vals = {k.replace("__", "."): {"median": m, "min": lo, "max": hi, "n": 5} for k, (m, lo, hi) in values.items()}
    return {"references": 5, "values": vals, "signature": [], "choices": {}, "rules": []}


def test_tolerance_is_the_references_spread_never_below_a_floor() -> None:
    pack, _ = load_pack("shorts_9x16")
    learning = _learning(
        pacing__per_min=(10.0, 4.0, 20.0), zoom__per_min=(4.0, 4.0, 4.0), layout__height=(1920, 1920, 1920)
    )
    tg = ck.targets(pack, learning)
    assert (tg["cuts_per_min"].lo, tg["cuts_per_min"].hi) == (4.0, 20.0)  # they vary: the range holds
    assert (tg["zooms_per_min"].lo, tg["zooms_per_min"].hi) == (3.0, 5.0)  # they agree: the 25% floor
    assert tg["cuts_per_min"].source == "references" and tg["zoom_scale"].source == "preset"
    wide = ck.targets(pack.model_copy(update={"check": pack.check.model_copy(update={"tolerance": 2.0})}), learning)
    assert (wide["zooms_per_min"].lo, wide["zooms_per_min"].hi) == (2.0, 6.0)


def test_no_references_checks_the_presets_own_values() -> None:
    pack, _ = load_pack("shorts_9x16")
    tg = ck.targets(pack, None)
    assert "cuts_per_min" not in tg  # an outcome, not a preset value
    assert tg["zooms_per_min"] == ck.Target(pack.zoom.max_per_min / 2, 0.0, pack.zoom.max_per_min, "preset")
    assert tg["words_per_card"].value == pack.captions.words_per_card
    assert tg["loudness"].lo == pack.audio.loudness_lufs - 1.0


def test_one_event_is_never_out_of_style_and_failures_sort_first() -> None:
    tg = {
        "zooms_per_min": ck.Target(4.0, 3.0, 5.0, "references"),
        "words_per_card": ck.Target(3.0, 2.0, 4.0, "references"),
        "cuts_per_min": ck.Target(10.0, 8.0, 12.0, "references"),
    }
    res = ck.compare({"zooms_per_min": 2.0, "words_per_card": 3.0, "cuts_per_min": 25.0}, tg, 30.0)
    by = {r.name: r for r in res}
    assert by["zooms_per_min"].status == "in"  # 30 s: one zoom fewer is 2 a minute, still the style
    assert by["cuts_per_min"].status == "high" and by["cuts_per_min"].score == 0.0
    assert [r.name for r in res][0] == "cuts_per_min"
    assert ck.score(res) == round(100 * (2 + 1 + 0) / 5)
    na = ck.compare({}, {"inserts_per_min": ck.Target(2.0, 1.0, 3.0, "references")}, 30.0, inserts_built=False)
    assert na[0].status == "na" and "Inserts are off" in na[0].note and ck.score(na) is None


def test_plan_values_count_the_ir(tmp_path: Path) -> None:
    view = make_index(tmp_path, tmp_path / "vod.mp4")
    pack, folder = load_pack("shorts_9x16")
    ir = build_short(view, pack, folder, (0.5, 19.5), job="j", deliverable="d")
    v = ck.plan_values(ir)
    minutes = ir.duration / float(ir.timeline.fps) / 60
    zooms = [i for i in ir.items if isinstance(i, Zoom)]
    caps = [i for i in ir.items if isinstance(i, Caption)]
    assert v["zooms_per_min"] == pytest.approx(len(zooms) / minutes)
    assert v["words_per_card"] <= pack.captions.words_per_card and caps
    assert v["caption_size"] == pack.captions.size_px / 1920
    check = ck.check_plan(ir, pack, None, view)
    assert check["score"] is not None and all(m["source"] == "preset" for m in check["metrics"])


def test_retry_retunes_the_failing_passes_and_respects_hand_values() -> None:
    pack, _ = load_pack("shorts_9x16")
    res = [
        ck.Result("cuts_per_min", "Cuts", 30.0, 10.0, 8.0, 12.0, "", "high", 0.0, "references"),
        ck.Result("zooms_per_min", "Zooms", 1.0, 6.0, 4.0, 8.0, "", "low", 0.0, "references"),
    ]
    adj = ck.adjust(pack, res)
    assert adj is not None
    new, why = adj
    assert new.pacing.min_pause_s == 0.6 and "reaction" in new.zoom.triggers and "emphasis_word" in new.zoom.triggers
    assert new.zoom.max_per_min == max(pack.zoom.max_per_min, 8.0) and len(why) == 2
    assert pack.pacing.min_pause_s is None  # the preset itself never changes
    again = ck.adjust(new, res)
    assert again is not None and again[0].zoom.min_gap_s < new.zoom.min_gap_s  # next: closer together
    hand = pack.model_copy(update={"provenance": {"pacing.min_pause_s": "hand", "zoom.triggers": "hand",
                                                  "zoom.min_gap_s": "hand", "zoom.max_per_min": "hand"}})  # fmt: skip
    assert ck.adjust(hand, res) is None


def test_plan_with_retries_keeps_the_best_plan(tmp_path: Path) -> None:
    view = make_index(tmp_path, tmp_path / "vod.mp4")
    pack, folder = load_pack("shorts_9x16")
    learning = _learning(zoom__per_min=(30.0, 28.0, 32.0))  # far above what 19 s of loud spikes give
    plans: list[list[str]] = []

    def plan(s: Any) -> EditIR:
        plans.append(list(s.zoom.triggers))
        return build_short(view, s, folder, (0.5, 19.5), job="j", deliverable="d")

    _, check = plan_with_retries(plan, pack, learning, view)
    assert check is not None and len(check["tries"]) == len(plans) >= 2
    assert "emphasis_word" in plans[1] and check["tries"][1]["changes"]
    assert check["score"] == max(t["score"] for t in check["tries"])
    off, none = plan_with_retries(plan, pack, learning, view, enabled=False)
    assert none is None and isinstance(off, EditIR)


def _ctx(view: Any, pack: Any, folder: Path) -> PassContext:
    return PassContext(view=view, style=pack, style_dir=folder, window=(0.5, 19.5))


def test_learned_pause_length_reaches_the_trim(tmp_path: Path) -> None:
    view = make_index(tmp_path, tmp_path / "vod.mp4")
    pack, folder = load_pack("shorts_9x16")
    assert dead_air_pads(_ctx(view, pack, folder)) == {}  # built-ins keep the tuned padding
    measured = pack.model_copy(update={"pacing": pack.pacing.model_copy(update={"max_dead_air_s": 0.7}),
                                       "provenance": {"pacing.max_dead_air_s": "measured"}})  # fmt: skip
    assert dead_air_pads(_ctx(view, measured, folder)) == {"trailing_pad": 0.5, "leading_pad": 0.2}


def test_reaction_and_emphasis_zoom_triggers(tmp_path: Path) -> None:
    view = make_index(tmp_path, tmp_path / "vod.mp4")
    (view.dir / "sounds.json").write_text(
        json.dumps({"events": [{"type": "laugh", "start": 12.0, "end": 13.0, "peak": 0.8}]})
    )
    lm: np.ndarray[Any, Any] = np.load(view.dir / "loudness_m.npy")
    lm[45:48] = -16.0  # one word said 10 LU over the line
    np.save(view.dir / "loudness_m.npy", lm)
    pack, folder = load_pack("shorts_9x16")
    both = pack.model_copy(update={"zoom": pack.zoom.model_copy(update={"triggers": ["reaction", "emphasis_word"]})})
    got = triggers(_ctx(view, both, folder))
    assert any(why == "reaction laugh" for _, _, why in got)
    emph = emphasis_words(_ctx(view, both, folder))
    assert emph and all(s < 1.0 for _, s, _ in emph)  # they fill in; loud spikes still win
    assert all(abs(t - 4.6) < 0.5 or abs(t - 8.6) < 1.0 for t, _, _ in emph)


def test_plan_qc_finds_gaps_captions_off_frame_and_unsure_names(tmp_path: Path) -> None:
    view = make_index(tmp_path, tmp_path / "vod.mp4")
    pack, folder = load_pack("shorts_9x16")
    ir = build_short(view, pack, folder, (0.5, 19.5), job="j", deliverable="d")
    assert ck.qc_plan(ir) == []
    clips = [i for i in ir.items if i.kind == "clip" and getattr(i, "track", "") == "V1"]
    moved = clips[1].model_copy(
        update={"record": clips[1].record.model_copy(update={"start": clips[1].record.start + 30})}
    )
    gap = ir.model_copy(update={"items": [moved if i is clips[1] else i for i in ir.items]})
    assert any(q["code"] == "v1_gap" for q in ck.qc_plan(gap))
    cap = next(i for i in ir.items if isinstance(i, Caption))
    low = cap.model_copy(update={"style": cap.style.model_copy(update={"position_y": 0.99})})
    off = ir.model_copy(update={"items": [low if i is cap else i for i in ir.items]})
    assert any(q["code"] == "caption_off_frame" for q in ck.qc_plan(off))
    named = cap.model_copy(update={"words": [cap.words[0].model_copy(update={"text": "Zywoo"}), *cap.words[1:]]})
    t = json.loads((view.dir / "transcript.json").read_text())
    t["words"][0] = ["zywoo", *t["words"][0][1:3], 0.3]
    (view.dir / "transcript.json").write_text(json.dumps(t))
    from index.view import IndexView

    names = ir.model_copy(update={"items": [named if i is cap else i for i in ir.items]})
    qc = ck.qc_plan(names, IndexView(view.dir))
    assert any(q["code"] == "check_spelling" and q["words"] == ["Zywoo"] for q in qc)
    short = cap.model_copy(update={"words": [cap.words[0].model_copy(update={"text": "I"}), *cap.words[1:]]})
    t["words"][0] = ["i", *t["words"][0][1:3], 0.1]
    (view.dir / "transcript.json").write_text(json.dumps(t))
    qc_i = ck.qc_plan(
        ir.model_copy(update={"items": [short if i is cap else i for i in ir.items]}), IndexView(view.dir)
    )
    assert not any(q["code"] == "check_spelling" for q in qc_i)  # "I" isn't a name


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_output_qc_finds_black_and_frozen_frames(tmp_path: Path) -> None:
    v = tmp_path / "out.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=30:duration=2",
         "-f", "lavfi", "-i", "color=black:size=160x90:rate=30:duration=0.5",
         "-f", "lavfi", "-i", "color=gray:size=160x90:rate=30:duration=2.5",
         "-filter_complex", "[0][1][2]concat=n=3:v=1[v]", "-map", "[v]", str(v)],
        check=True,
    )  # fmt: skip
    pack, _ = load_pack("shorts_9x16")
    qc = ck.qc_output(v, {"audio": {"true_peak_db": -0.2}}, pack)
    codes = [q["code"] for q in qc]
    assert codes.count("black") == 1 and "frozen" in codes and "clipping" in codes
    black = next(q for q in qc if q["code"] == "black")
    assert abs(black["t"] - 2.0) < 0.1


def test_score_is_saved_on_the_preset_and_summarised_for_jobs(tmp_path: Path) -> None:
    store = PresetStore(tmp_path / "styles")
    store.create("Mine")
    metrics = [{"label": "Zooms per minute", "status": "low"}, {"label": "Loudness", "status": "in"}]
    out = {"score": 81, "metrics": metrics, "qc": [{"severity": "fail", "message": "Black for 0.5 s"}]}
    store.set_score("mine", out, "/r/x.mp4")
    got = store.get("mine")
    assert got["score"] == 81 and got["last_check"]["video"] == "/r/x.mp4"
    assert store.summary("mine")["score"] == 81
    s = style_summary({"score": 81, "metrics": [], "qc": [], "tries": [{}, {}], "output": out})
    assert s == {"score": 81, "measured": True, "off": ["Zooms per minute"], "issues": ["Black for 0.5 s"],
                 "warnings": [], "retries": 1}  # fmt: skip
    assert style_summary(None) is None


def test_layout_hint_comes_from_the_irs_facecam(tmp_path: Path) -> None:
    from edit_ir import Placement
    from styles.measure.layout import BANDS, bands

    view = make_index(tmp_path, tmp_path / "vod.mp4")
    pack, folder = load_pack("shorts_9x16")
    ir = build_short(view, pack, folder, (0.5, 19.5), job="j", deliverable="d")
    hint = ck.layout_hint(ir)
    assert hint is not None and hint["layout"] == "facecam_top" and 0 < hint["split"] < 1
    v2 = next(i for i in ir.items if i.kind == "clip" and getattr(i, "track", "") == "V2")
    pip = v2.model_copy(update={"placement": Placement(x=0.6, y=0.05, w=0.35, h=0.2)})
    hint2 = ck.layout_hint(ir.model_copy(update={"items": [pip if i is v2 else i for i in ir.items]}))
    assert hint2 == {"layout": "pip", "split": None, "box": [0.67, 0.09, 0.88, 0.21]}  # inset 20%
    assert bands({**(hint2 or {}), "faces": {}}) == [*BANDS, (0.67, 0.09, 0.88, 0.21)]
    found = {"share": 0.5, "center_x": 0.75, "center_y": 0.15, "height": 0.06}
    lay = {**(hint2 or {}), "faces": found, "width": 1080, "height": 1920}
    assert bands(lay)[-1] != (0.67, 0.09, 0.88, 0.21)  # a face box found in the footage wins
    no_cam = ir.model_copy(update={"items": [i for i in ir.items if getattr(i, "track", "") != "V2"]})
    assert ck.layout_hint(no_cam) is None


def test_busy_footage_stops_futile_retries_and_says_so(tmp_path: Path) -> None:
    from index.view import IndexView

    view = make_index(tmp_path, tmp_path / "vod.mp4")
    pack, folder = load_pack("shorts_9x16")
    ir = build_short(view, pack, folder, (0.5, 19.5), job="j", deliverable="d")
    v1 = [i for i in ir.items if i.kind == "clip" and getattr(i, "track", "") == "V1"]
    assert ck.source_cuts(ir, v1, view)[0] == 0  # one long source shot
    shots = [{"start": t, "end": t + 1} for t in (0, 3.3, 6.6, 9.9, 13.2)]
    (view.dir / "shots.json").write_text(json.dumps({"shots": shots}))
    busy = IndexView(view.dir)
    assert ck.source_cuts(ir, v1, busy)[0] >= 3
    learning = _learning(pacing__per_min=(1.0, 0.5, 1.5))
    check = ck.check_plan(ir, pack, learning, busy)
    assert check["source_cuts_per_min"] > 4 and any(q["code"] == "busy_footage" for q in check["qc"])
    high = [ck.Result("cuts_per_min", "Cuts", 30.0, 2.0, 0.0, 4.0, "", "high", 0.0, "references")]
    assert ck.adjust(pack, high, source_cuts_per_min=12.0) is None  # the footage cuts that much by itself
    assert ck.adjust(pack, high, source_cuts_per_min=1.0) is not None


def test_zoom_cap_on_a_short_clip_is_a_count() -> None:
    pack, _ = load_pack("shorts_9x16")
    high = [ck.Result("zooms_per_min", "Zooms", 5.1, 3.6, 2.3, 4.9, "", "high", 0.0, "references")]
    adj = ck.adjust(pack, high, duration_s=47.0)
    assert adj is not None and adj[0].zoom.max_per_min == 3.0 and "in this clip" in adj[1][0]
