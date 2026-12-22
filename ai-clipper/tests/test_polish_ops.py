"""Polish op vocabulary (M6.1): each op, plus property tests for the scope lock (master prompt §9)."""

from __future__ import annotations

from fractions import Fraction
from typing import Any

import pytest
from hypothesis import HealthCheck, event, given, settings
from hypothesis import strategies as st

from edit_ir import (
    BwParams,
    Caption,
    CaptionStyle,
    CaptionWord,
    Clip,
    EditIR,
    Effect,
    Item,
    MediaInsert,
    Music,
    Placement,
    Provenance,
    Range,
    SaturationParams,
    Sfx,
    Source,
    Span,
    TimelineSpec,
    Zoom,
    ZoomKey,
)
from polish.edit import hits, shift
from polish.ops import (
    Add,
    Extend,
    FoundMedia,
    Op,
    OpError,
    PolishEnv,
    Regenerate,
    Remove,
    ReplaceMedia,
    Retime,
    ScopeLockBroken,
    ScopeViolation,
    SetEffect,
    SetParam,
    SetVolume,
    Trim,
    apply_ops,
    check_scope,
)
from tests.strategies import edit_irs

P = Provenance(pass_name="test")
STYLE = CaptionStyle(font="Arial Black", size_px=80)
FPS = Fraction(60)


def _ir(items: list[Item], *, src_frames: int = 100_000) -> EditIR:
    src = Source(id="src_vod", path="/v.mp4", fps=FPS, duration_frames=src_frames, width=1920, height=1080)
    return EditIR(
        job="j",
        deliverable="short_a",
        version=1,
        timeline=TimelineSpec(name="short_a_v1", fps=FPS, width=1080, height=1920),
        sources={"src_vod": src},
        items=items,
    )


def _clip(i: int, start: int, dur: int, src_in: int, track: str = "V1") -> Clip:
    extra: dict[str, Any] = {}
    if track == "V2":
        extra = {"placement": Placement(y=0.0, h=0.3), "audio": False}
    return Clip(
        id=f"clip_{i:04d}",
        record=Range(start=start, duration=dur),
        provenance=P,
        source_id="src_vod",
        source_in=src_in,
        track=track,  # type: ignore[arg-type]
        **extra,
    )


def _cap(i: int, words: list[tuple[str, int, int]]) -> Caption:
    ws = [CaptionWord(text=t, start=a, end=b) for t, a, b in words]
    return Caption(
        id=f"cap_{i:04d}",
        record=Range(start=ws[0].start, duration=ws[-1].end - ws[0].start),
        provenance=P,
        text=" ".join(w.text for w in ws),
        words=ws,
        style=STYLE,
    )


def _base() -> EditIR:
    """Two V1 clips (0-300, 300-600) with paired V2 facecam, captions, a zoom, an sfx, an insert, music."""
    return _ir(
        [
            _clip(1, 0, 300, 1000),
            _clip(2, 0, 300, 1000, "V2"),
            _clip(3, 300, 300, 5000),
            _clip(4, 300, 300, 5000, "V2"),
            _cap(1, [("so", 10, 30), ("this", 30, 60)]),
            _cap(2, [("is", 100, 130), ("crazy", 130, 200)]),
            _cap(3, [("look", 400, 440), ("here", 440, 480)]),
            Zoom(
                id="zoom_0001",
                record=Range(start=120, duration=120),
                provenance=P,
                scale=1.3,
                in_frames=20,
                out_frames=20,
            ),
            Sfx(
                id="sfx_0001",
                record=Range(start=130, duration=30),
                provenance=P,
                asset="/sfx/boom.wav",
                trigger="zoom_0001",
            ),
            Sfx(id="sfx_0002", record=Range(start=500, duration=30), provenance=P, asset="/sfx/ding.wav"),
            MediaInsert(
                id="media_0001",
                record=Range(start=400, duration=90),
                provenance=P,
                asset="/m/cat.png",
                alternates=["/m/dog.png", "/m/owl.png"],
            ),
            Music(id="music_0001", record=Range(start=0, duration=600), provenance=P, asset="/mus/bed.m4a"),
        ]
    )


def _apply(ir: EditIR, a: int, b: int, *ops: Op, env: PolishEnv | None = None) -> EditIR:
    return apply_ops(ir, Span(a, b), list(ops), env).ir


# --------------------------------------------------------------------------------------------------- per op


def test_remove_zoom_takes_its_sound_and_nothing_outside() -> None:
    ir = _base()
    out = _apply(ir, 100, 260, Remove(item="zoom_0001"))
    ids = {i.id for i in out.items}
    assert "zoom_0001" not in ids and "sfx_0001" not in ids
    assert out.by_id("cap_0003") == ir.by_id("cap_0003")
    assert out.version == 2 and out.timeline.name == "short_a_v2"


def test_remove_crossing_zoom_keeps_the_outside_part_drawing_the_same_curve() -> None:
    ir = _base()
    out = _apply(ir, 180, 300, Remove(item="zoom_0001"))
    left = out.by_id("zoom_0001")
    assert isinstance(left, Zoom) and left.record.start == 120 and left.record.end == 180
    old = ir.by_id("zoom_0001")
    assert isinstance(old, Zoom)
    for off in range(0, 60):
        assert left.scale_at(off) == pytest.approx(old.scale_at(off), abs=0.01)


def test_set_param_caption_size_splits_a_crossing_card_at_its_words() -> None:
    ir = _base()
    out = _apply(ir, 120, 300, SetParam(item="cap_0002", key="size_px", value=100))
    caps = sorted((c for c in out.items if isinstance(c, Caption)), key=lambda c: c.record.start)
    sizes = {c.text: c.style.size_px for c in caps}
    assert sizes == {"so this": 80, "is": 80, "crazy": 100, "look here": 80}


def test_set_param_rejects_unknown_keys_and_bad_values() -> None:
    ir = _base()
    with pytest.raises(OpError, match="can't set"):
        _apply(ir, 100, 260, SetParam(item="zoom_0001", key="colour", value="red"))
    with pytest.raises(OpError, match="above 1.0"):
        _apply(ir, 100, 260, SetParam(item="zoom_0001", key="scale", value=0.9))


def test_target_outside_the_range_is_refused() -> None:
    with pytest.raises(ScopeViolation, match="outside the selected range"):
        _apply(_base(), 0, 100, Remove(item="cap_0003"))


def test_trim_ripples_later_items_and_shortens_the_edit() -> None:
    ir = _base()
    out = _apply(ir, 250, 350, Trim(start=260, end=340))
    assert out.duration == ir.duration - 80
    assert out.by_id("cap_0003") == shift(ir.by_id("cap_0003"), -80)
    v1 = [c for c in out.on_track("V1") if isinstance(c, Clip)]
    assert [(c.record.start, c.record.end, c.source_in) for c in v1] == [(0, 260, 1000), (260, 520, 5040)]
    v2 = [c for c in out.on_track("V2") if isinstance(c, Clip)]
    assert [(c.record.start, c.source_in) for c in v2] == [(c.record.start, c.source_in) for c in v1]


def test_remove_on_footage_is_a_trim() -> None:
    ir = _base()
    out = _apply(ir, 300, 600, Remove(item="clip_0003"))
    assert out.duration == 300
    assert {i.id for i in out.items if i.record.start >= 300} == set()


def test_extend_tail_pulls_more_source_and_ripples() -> None:
    ir = _base()
    out = _apply(ir, 250, 350, Extend(item="clip_0001", side="tail", frames=30))
    c1 = out.by_id("clip_0001")
    assert isinstance(c1, Clip) and c1.record.duration == 330 and c1.source_in == 1000
    assert out.by_id("clip_0003").record.start == 330
    assert out.by_id("clip_0002").record.duration == 330  # facecam grows with it
    assert out.duration == 630


def test_extend_head_needs_source_slack() -> None:
    ir = _base()
    out = _apply(ir, 250, 350, Extend(item="clip_0003", side="head", frames=60))
    c3 = out.by_id("clip_0003")
    assert isinstance(c3, Clip) and c3.source_in == 4940 and c3.record.start == 300
    with pytest.raises(OpError, match="only 1000 frames before"):
        _apply(ir, 0, 100, Extend(item="clip_0001", side="head", frames=2000))


def test_add_zoom_and_refuse_a_second_one_on_top() -> None:
    ir = _base()
    out = _apply(ir, 400, 500, Add(kind="zoom", start=410, end=470, params={"scale": 1.25}))
    z = [i for i in out.items if isinstance(i, Zoom) and i.record.start == 410]
    assert z and z[0].id == "zoom_0002"
    with pytest.raises(OpError, match="already a zoom"):
        _apply(ir, 100, 260, Add(kind="zoom", start=150, end=200))


def test_add_sfx_by_name_uses_the_library() -> None:
    env = PolishEnv(sfx=lambda name: ("/sfx/vine.wav", 40) if "vine" in name else None)
    out = _apply(_base(), 0, 100, Add(kind="sfx", start=40, end=41, params={"name": "vine boom"}), env=env)
    hit = [i for i in out.items if isinstance(i, Sfx) and i.asset == "/sfx/vine.wav"]
    assert hit and hit[0].record.duration == 40
    with pytest.raises(OpError, match="no sound called"):
        _apply(_base(), 0, 100, Add(kind="sfx", start=40, end=41, params={"name": "airhorn"}), env=env)


def test_new_ids_never_reuse_ids_from_older_versions() -> None:
    env = PolishEnv(known_ids=["zoom_0007"])
    out = _apply(_base(), 400, 500, Add(kind="zoom", start=410, end=470), env=env)
    assert any(i.id == "zoom_0008" for i in out.items)


def test_replace_media_rotates_alternates_or_searches() -> None:
    ir = _base()
    out = _apply(ir, 380, 500, ReplaceMedia(item="media_0001"))
    m = out.by_id("media_0001")
    assert isinstance(m, MediaInsert) and m.asset == "/m/dog.png" and m.alternates == ["/m/owl.png", "/m/cat.png"]
    env = PolishEnv(media=lambda q: FoundMedia(asset=f"/found/{q}.png", source="library") if q == "owl" else None)
    out = _apply(ir, 380, 500, ReplaceMedia(item="media_0001", query="owl"), env=env)
    m = out.by_id("media_0001")
    assert isinstance(m, MediaInsert) and m.asset == "/found/owl.png" and m.source == "library"
    with pytest.raises(OpError, match="nothing found"):
        _apply(ir, 380, 500, ReplaceMedia(item="media_0001", query="yeti"), env=env)


def test_set_effect_bw_replaces_saturation_only_inside() -> None:
    sat = Effect(id="fx_0001", record=Range(start=0, duration=600), provenance=P, params=SaturationParams(amount=1.2))
    ir = _ir([*_base().items, sat])
    out = _apply(ir, 100, 200, SetEffect(start=100, end=200, effect="bw"))
    fx = sorted((i for i in out.items if isinstance(i, Effect)), key=lambda e: e.record.start)
    assert [(e.record.start, e.record.end, e.params.type) for e in fx] == [
        (0, 100, "saturation"),
        (100, 200, "bw"),
        (200, 600, "saturation"),
    ]
    assert isinstance(fx[1].params, BwParams)


def test_set_volume_music_quieter_only_inside() -> None:
    out = _apply(_base(), 100, 200, SetVolume(track="A3", start=100, end=200, db=-6))
    mus = sorted((i for i in out.items if isinstance(i, Music)), key=lambda m: m.record.start)
    assert [(m.record.start, m.gain_db) for m in mus] == [(0, -18), (100, -24), (200, -18)]
    assert [m.source_in for m in mus] == [0, 100, 200]


def test_set_volume_voice_splits_both_clip_layers() -> None:
    out = _apply(_base(), 100, 200, SetVolume(track="A1", start=100, end=200, mute=True))
    v1 = [c for c in out.on_track("V1") if isinstance(c, Clip)]
    v2 = [c for c in out.on_track("V2") if isinstance(c, Clip)]
    assert [c.record.start for c in v1] == [c.record.start for c in v2] == [0, 100, 200, 300]
    assert [c.gain_db for c in v1] == [0, -96, 0, 0]


def test_retime_sfx_and_zoom_inside_only() -> None:
    ir = _base()
    out = _apply(ir, 100, 260, Retime(item="sfx_0001", d_start=10))
    assert out.by_id("sfx_0001").record.start == 140
    out = _apply(ir, 100, 260, Retime(item="zoom_0001", d_end=-30))
    assert out.by_id("zoom_0001").record.end == 210
    with pytest.raises(ScopeViolation):
        _apply(ir, 100, 260, Retime(item="zoom_0001", d_end=40))
    with pytest.raises(OpError, match="follow the words"):
        _apply(ir, 100, 260, Retime(item="cap_0002", d_start=5))


def test_regenerate_swaps_only_that_pass_inside_the_range() -> None:
    def regen(ir: EditIR, pass_name: str, span: Span, overrides: dict[str, Any]) -> list[Item]:
        assert pass_name == "zoom" and overrides == {"scale": 1.1}
        return [Zoom(id="zoom_x", record=Range(start=span.start, duration=30), provenance=P, scale=1.1)]

    out = _apply(
        _base(),
        100,
        260,
        Regenerate(pass_name="zoom", start=100, end=260, overrides={"scale": 1.1}),
        env=PolishEnv(regenerate=regen),
    )
    zs = [i for i in out.items if isinstance(i, Zoom)]
    assert [(z.record.start, z.scale) for z in zs] == [(100, 1.1)]


def test_keyed_zoom_scale_keeps_its_shape() -> None:
    z = Zoom(
        id="zoom_0001",
        record=Range(start=0, duration=60),
        provenance=P,
        scale=1.5,
        keys=[ZoomKey(frame=0, scale=1.0), ZoomKey(frame=30, scale=1.5), ZoomKey(frame=60, scale=1.25)],
    )
    ir = _ir([_clip(1, 0, 300, 0), z])
    out = _apply(ir, 0, 100, SetParam(item="zoom_0001", key="scale", value=2.0))
    zz = out.by_id("zoom_0001")
    assert isinstance(zz, Zoom) and [k.scale for k in zz.keys] == [1.0, 2.0, 1.5]


def test_check_scope_catches_a_changed_outside_item() -> None:
    ir = _base()
    bad = ir.model_copy(update={"items": [i if i.id != "cap_0003" else shift(i, 1) for i in ir.items]})
    with pytest.raises(ScopeLockBroken):
        check_scope(ir, bad, Span(0, 100), 0)


# --------------------------------------------------------------------------------------------------- property


@st.composite
def _cases(draw: st.DrawFn) -> tuple[EditIR, Span, list[Op]]:
    ir = draw(edit_irs())
    total = ir.duration
    extra: list[Item] = []
    if draw(st.booleans()):  # paired facecam layers
        extra += [
            c.model_copy(update={"id": c.id.replace("clip_", "clip_9"), "track": "V2", "audio": False})
            for c in ir.items
            if isinstance(c, Clip)
        ]
    if draw(st.booleans()):
        extra.append(Music(id="music_0001", record=Range(start=0, duration=total), provenance=P, asset="/m.m4a"))
    if draw(st.booleans()) and total > 20:
        ms = draw(st.integers(0, total - 10))
        extra.append(
            MediaInsert(
                id="media_0001",
                record=Range(start=ms, duration=draw(st.integers(5, total - ms))),
                provenance=P,
                asset="/a.png",
                alternates=["/b.png"],
            )
        )
    if extra:
        ir = EditIR.model_validate(
            {**ir.model_dump(), "items": [*ir.model_dump()["items"], *[e.model_dump() for e in extra]]}
        )
    a = draw(st.integers(0, max(0, total - 1)))
    b = draw(st.integers(a + 1, total))
    ops: list[Op] = []
    for _ in range(draw(st.integers(1, 3))):
        kind = draw(st.sampled_from(["remove", "set", "trim", "extend", "add", "fx", "vol", "retime", "swap"]))
        lo, hi = a, b
        x = draw(st.integers(lo, max(lo, hi - 1)))
        y = draw(st.integers(x + 1, max(x + 1, hi)))
        ids = [i.id for i in ir.items if hits(i, a, b)]
        pick = draw(st.sampled_from(ids)) if ids else "clip_0001"
        if kind == "remove":
            ops.append(Remove(item=pick))
        elif kind == "set":
            if pick.startswith("zoom"):
                ops.append(SetParam(item=pick, key="scale", value=draw(st.floats(1.05, 2.5))))
            elif pick.startswith("cap"):
                ops.append(SetParam(item=pick, key="size_px", value=draw(st.integers(20, 200))))
            else:
                ops.append(SetParam(item=pick, key="gain_db", value=draw(st.floats(-20, 6))))
        elif kind == "trim":
            ops.append(Trim(start=x, end=y))
        elif kind == "extend":
            ops.append(Extend(item=pick, side=draw(st.sampled_from(["head", "tail"])), frames=draw(st.integers(1, 90))))
        elif kind == "add":
            ops.append(Add(kind="zoom", start=x, end=y, params={"scale": 1.2}))
        elif kind == "fx":
            ops.append(SetEffect(start=x, end=y, effect=draw(st.sampled_from(["bw", "none"]))))
        elif kind == "vol":
            ops.append(SetVolume(track=draw(st.sampled_from(["A1", "A2", "A3"])), start=x, end=y, db=-6))
        elif kind == "swap":
            ops.append(ReplaceMedia(item=pick))
        else:
            ops.append(Retime(item=pick, d_start=draw(st.integers(-30, 30)), d_end=draw(st.integers(-30, 30))))
    return ir, Span(a, b), ops


@settings(max_examples=600, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(_cases())
def test_property_scope_lock_holds_for_any_ops(case: tuple[EditIR, Span, list[Op]]) -> None:
    ir, span, ops = case
    try:
        res = apply_ops(ir, span, ops)
    except ScopeLockBroken as err:  # a bug, never a refusal
        pytest.fail(f"scope lock broken: {err}")
    except OpError as err:
        event(f"refused: {type(err).__name__}")
        return
    event(f"applied {len(ops)} op(s), ripple {'yes' if res.ripple else 'no'}")
    new = res.ir
    after = {i.id: i for i in new.items}
    for it in ir.items:
        if it.record.end <= span.start:
            assert after[it.id] == it
        elif it.record.start >= span.end:
            assert after[it.id] == shift(it, res.ripple)
    assert new.duration == ir.duration + res.ripple
    for cap in (i for i in new.items if isinstance(i, Caption)):  # captions stay within their words
        assert all(cap.record.start <= w.start < w.end <= cap.record.end for w in cap.words)
    EditIR.model_validate(new.model_dump())  # no overlaps on single-item tracks, sources in range
