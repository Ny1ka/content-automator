from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from edit_ir import (
    Clip,
    EditIR,
    IdAllocator,
    Provenance,
    Range,
    Span,
    VersionStore,
    Zoom,
    dump,
    format_fps,
    frames_to_seconds,
    parse_fps,
    rescale,
    seconds_to_frames,
    timecode,
)
from tests.strategies import FPS_CHOICES, edit_irs, fps_values

PROV = Provenance(pass_name="test")


# ---------------------------------------------------------------- time math


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        (60, Fraction(60)),
        ("60/1", Fraction(60)),
        ("59.94", Fraction(60000, 1001)),
        (59.94, Fraction(60000, 1001)),
        (29.97, Fraction(30000, 1001)),
        ("23.976", Fraction(24000, 1001)),
        ("30000/1001", Fraction(30000, 1001)),
        (25.0, Fraction(25)),
    ],
)
def test_parse_fps(raw: object, want: Fraction) -> None:
    assert parse_fps(raw) == want


@pytest.mark.parametrize("bad", [0, -24, "0/1", True, None])
def test_parse_fps_rejects(bad: object) -> None:
    with pytest.raises((ValueError, ZeroDivisionError)):
        parse_fps(bad)


def test_seconds_to_frames_uses_decimal_meaning_of_floats() -> None:
    # 0.1 * 30 = 3 exactly as a decimal; binary float would give 3.0000000000000004
    assert seconds_to_frames(0.1, Fraction(30)) == 3
    assert seconds_to_frames(Fraction(1, 120), Fraction(60)) == 1  # exactly half a frame rounds up
    assert seconds_to_frames(Fraction(1, 121), Fraction(60)) == 0


@given(st.integers(0, 10_000_000), fps_values)
def test_frames_seconds_round_trip_exact(frames: int, fps: Fraction) -> None:
    assert seconds_to_frames(frames_to_seconds(frames, fps), fps) == frames


@given(st.floats(0, 36_000, allow_nan=False), fps_values)
def test_seconds_to_frames_within_half_frame(sec: float, fps: Fraction) -> None:
    f = seconds_to_frames(sec, fps)
    assert abs(frames_to_seconds(f, fps) - Fraction(repr(sec))) <= Fraction(1, 2) / fps


@given(st.lists(st.integers(1, 5000), min_size=1, max_size=200), fps_values)
def test_summed_durations_do_not_drift(durs: list[int], fps: Fraction) -> None:
    # The float way accumulates error; integer frames never do.
    total_frames = sum(durs)
    total_seconds = sum((frames_to_seconds(d, fps) for d in durs), Fraction(0))
    assert seconds_to_frames(total_seconds, fps) == total_frames


@given(st.integers(0, 1_000_000), fps_values, fps_values)
def test_rescale_within_one_target_frame(frames: int, a: Fraction, b: Fraction) -> None:
    out = rescale(frames, a, b)
    assert abs(frames_to_seconds(out, b) - frames_to_seconds(frames, a)) <= Fraction(1, 2) / b


def test_timecode() -> None:
    assert timecode(0, Fraction(60)) == "00:00:00:00"
    assert timecode(60 * 3661 + 7, Fraction(60)) == "01:01:01:07"
    assert timecode(30, Fraction(30000, 1001)) == "00:00:01:00"


def test_span_math() -> None:
    a, b = Span(0, 10), Span(5, 20)
    assert a.overlaps(b) and a.intersect(b) == Span(5, 10)
    assert not Span(0, 5).overlaps(Span(5, 9))  # half-open
    assert Span(0, 20).contains(Span(5, 10))
    with pytest.raises(ValueError):
        Span(5, 4)


# ---------------------------------------------------------------- model


@given(edit_irs())
def test_ir_json_round_trip(ir: EditIR) -> None:
    text = dump(ir)
    back = EditIR.model_validate_json(text)
    assert back == ir
    assert dump(back) == text  # canonical


@given(edit_irs())
def test_fps_serialized_as_exact_fraction(ir: EditIR) -> None:
    data = json.loads(dump(ir))
    assert data["timeline"]["fps"] == format_fps(ir.timeline.fps)
    assert parse_fps(data["timeline"]["fps"]) in FPS_CHOICES


def _ir(items: list[object]) -> EditIR:
    return EditIR.model_validate(
        {
            "job": "j",
            "deliverable": "d",
            "version": 1,
            "timeline": {"name": "t", "fps": "60/1", "width": 1080, "height": 1920},
            "sources": {
                "src_vod": {
                    "id": "src_vod",
                    "path": "/x.mp4",
                    "fps": "60/1",
                    "duration_frames": 1000,
                    "width": 1920,
                    "height": 1080,
                }
            },
            "items": items,
        }
    )


def _clip(cid: str, start: int, dur: int, src_in: int = 0) -> dict[str, object]:
    return {
        "kind": "clip",
        "id": cid,
        "record": {"start": start, "duration": dur},
        "provenance": {"pass_name": "t"},
        "source_id": "src_vod",
        "source_in": src_in,
    }


def test_rejects_overlap_on_v1() -> None:
    with pytest.raises(ValidationError, match="overlap on V1"):
        _ir([_clip("clip_0001", 0, 100), _clip("clip_0002", 50, 100)])


def test_rejects_duplicate_ids_and_bad_prefix() -> None:
    with pytest.raises(ValidationError, match="duplicate"):
        _ir([_clip("clip_0001", 0, 10), _clip("clip_0001", 10, 10)])
    with pytest.raises(ValidationError, match="must start with"):
        _ir([_clip("cap_0001", 0, 10)])


def test_rejects_source_overrun_and_unknown_source() -> None:
    with pytest.raises(ValidationError, match="past the end"):
        _ir([_clip("clip_0001", 0, 100, src_in=950)])
    bad = _clip("clip_0001", 0, 10)
    bad["source_id"] = "src_nope"
    with pytest.raises(ValidationError, match="unknown source"):
        _ir([bad])


def test_rejects_caption_words_outside_card_and_bad_zoom() -> None:
    with pytest.raises(ValidationError, match="outside the card"):
        _ir(
            [
                {
                    "kind": "caption",
                    "id": "cap_0001",
                    "record": {"start": 0, "duration": 10},
                    "provenance": {"pass_name": "t"},
                    "text": "hi",
                    "words": [{"text": "hi", "start": 5, "end": 20}],
                    "style": {"font": "f", "size_px": 10},
                }
            ]
        )
    with pytest.raises(ValidationError, match="ramps exceed"):
        Zoom(id="zoom_0001", record=Range(start=0, duration=10), provenance=PROV, scale=1.2, in_frames=6, out_frames=6)


def test_sfx_may_overlap_on_a2() -> None:
    sfx = [
        {
            "kind": "sfx",
            "id": f"sfx_000{i}",
            "record": {"start": 0, "duration": 30},
            "provenance": {"pass_name": "t"},
            "asset": "/boom.wav",
        }
        for i in (1, 2)
    ]
    assert len(_ir([_clip("clip_0001", 0, 100), *sfx]).items) == 3


def test_duration_and_queries() -> None:
    ir = _ir([_clip("clip_0001", 0, 100), _clip("clip_0002", 100, 50, src_in=200)])
    assert ir.duration == 150
    assert [i.id for i in ir.overlapping(Span(90, 110))] == ["clip_0001", "clip_0002"]
    assert isinstance(ir.by_id("clip_0002"), Clip)


def test_items_are_immutable() -> None:
    ir = _ir([_clip("clip_0001", 0, 100)])
    with pytest.raises(ValidationError):
        ir.items[0].record.start = 5  # type: ignore[misc]


def test_id_allocator_never_reuses() -> None:
    alloc = IdAllocator(["clip_0001", "clip_0007", "cap_0002"])
    assert alloc.new("clip") == "clip_0008"
    assert alloc.new("caption") == "cap_0003"
    assert alloc.new("zoom") == "zoom_0001"


def test_version_store(tmp_path: Path) -> None:
    store = VersionStore(tmp_path)
    ir = _ir([_clip("clip_0001", 0, 100)])
    store.save(ir, {"request": "initial build"})
    with pytest.raises(FileExistsError):
        store.save(ir)
    v2 = ir.model_copy(update={"version": 2})
    store.save(v2, {"request": "no zoom here", "ops": []})
    assert store.versions("j", "d") == [1, 2]
    latest = store.latest("j", "d")
    assert latest is not None and latest.version == 2
    log = (tmp_path / "j" / "d" / "changes.log.jsonl").read_text().splitlines()
    assert [json.loads(line)["version"] for line in log] == [1, 2]


# ---------------------------------------------------------------- effects, zoom keys, diff


def test_typed_effects_validate_target() -> None:
    from edit_ir import BwParams, DuckParams, Effect, VolumeKey, VolumeParams

    Effect(id="fx_0001", record=Range(start=0, duration=60), provenance=PROV, target="V1", params=BwParams())
    Effect(id="fx_0002", record=Range(start=0, duration=60), provenance=PROV, target="A3", params=DuckParams())
    with pytest.raises(ValidationError, match="cannot target"):
        Effect(id="fx_0003", record=Range(start=0, duration=60), provenance=PROV, target="V1", params=DuckParams())
    with pytest.raises(ValidationError, match="increasing"):
        Effect(
            id="fx_0004",
            record=Range(start=0, duration=60),
            provenance=PROV,
            target="A1",
            params=VolumeParams(keys=[VolumeKey(frame=30, gain_db=0), VolumeKey(frame=10, gain_db=-6)]),
        )


def test_zoom_keyframes_from_ramps() -> None:
    z = Zoom(
        id="zoom_0001", record=Range(start=100, duration=60), provenance=PROV, scale=1.25, in_frames=10, out_frames=10
    )
    assert [(k.frame, k.scale) for k in z.keyframes()] == [(0, 1.0), (10, 1.25), (50, 1.25), (60, 1.0)]
    p = Zoom(id="zoom_0002", record=Range(start=0, duration=30), provenance=PROV, scale=1.5, style="punch")
    assert [(k.frame, k.scale) for k in p.keyframes()] == [(0, 1.5), (30, 1.5)]
    full = Zoom(
        id="zoom_0003", record=Range(start=0, duration=60), provenance=PROV, scale=1.2, in_frames=30, out_frames=30
    )
    assert [k.frame for k in full.keyframes()] == [0, 30, 60]


@given(edit_irs())
def test_diff_identity_and_removal(ir: EditIR) -> None:
    from edit_ir import diff

    assert diff(ir, ir).empty
    victim = ir.items[-1]
    smaller = EditIR.model_validate({**ir.model_dump(), "items": [i.model_dump() for i in ir.items[:-1]]})
    d = diff(ir, smaller)
    assert d.removed == [victim.id] and not d.added and not d.changed


def test_diff_reports_changed_fields() -> None:
    from edit_ir import diff

    ir = _ir([_clip("clip_0001", 0, 100)])
    moved = _ir([_clip("clip_0001", 0, 100, src_in=10)])
    assert diff(ir, moved).changed == {"clip_0001": ["source_in"]}


def test_committed_json_schema_is_current() -> None:
    from edit_ir.schema_gen import SCHEMA_PATH, render

    assert SCHEMA_PATH.read_text() == render(), "run: uv run python -m edit_ir.schema_gen"
