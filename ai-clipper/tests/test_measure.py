# pyright: reportUnknownMemberType=false, reportPrivateUsage=false
"""ADR 0023: reference measurement (M4.2): zooms, cuts, captions, layout, the pixel check, the patch."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from styles.measure import captions as cap
from styles.measure import cuts as cu
from styles.measure import layout as lo
from styles.measure import measure as me
from styles.measure import motion as mo
from styles.measure import repeats as rp
from styles.measure import verify as vf
from styles.store import PresetStore

FPS = 30.0


def h(k: float = 1.0, tx: float = 0.0, ty: float = 0.0, w: float = 1.0) -> list[float]:
    """Registration of a frame zoomed in by k since the last one (it maps back by shrinking)."""
    return [w / k, 0.0, tx * w, 0.0, w / k, ty * w, 0.0, 0.0, w]


def rows(steps: list[float], start: float = 1.0, bands: int = 1) -> list[dict[str, Any]]:
    return [{"t": round(start + i / FPS, 4), "b": [h(k)] * bands} for i, k in enumerate(steps)]


# ------------------------------------------------------------------ motion


def test_smooth_zoom_is_one_event() -> None:
    r = rows([1.0] * 5 + [1.03] * 6 + [1.0] * 10)
    ev = mo.zoom_events(r, [], FPS)
    assert len(ev) == 1
    assert ev[0].kind == "in" and not ev[0].punch
    assert ev[0].factor == pytest.approx(1.03**6, abs=0.005)


def test_slow_push_in_is_not_a_zoom() -> None:
    assert mo.zoom_events(rows([1.0] * 3 + [1.004] * 30 + [1.0] * 3), [], FPS) == []


def test_drift_after_a_zoom_is_trimmed() -> None:
    ev = mo.zoom_events(rows([1.0] * 3 + [1.035] * 5 + [1.0035] * 12 + [1.0] * 3), [], FPS)
    assert len(ev) == 1
    assert ev[0].frames == 5
    assert ev[0].factor == pytest.approx(1.035**5, abs=0.005)


def test_step_needs_a_similarity_and_normalizes_h8() -> None:
    assert mo.step({"t": 0, "b": [h(1.05, w=2.0)]}) == pytest.approx(math.log(1.05), abs=1e-6)
    sheared = [0.85, 0.034, 31.0, -0.027, 0.9, 21.0, 0.0, 0.0, 1.0]
    assert mo.step({"t": 0, "b": [sheared]}) is None


def test_punch_out_only_after_a_punch_in() -> None:
    lone_out = rows([1.0] * 4 + [1 / 1.2] + [1.0] * 4)
    assert mo.zoom_events(lone_out, [], FPS) == []
    pair = rows([1.0] * 4 + [1.2] + [1.0] * 20 + [1 / 1.2] + [1.0] * 4)
    kinds = [(e.kind, e.punch) for e in mo.zoom_events(pair, [], FPS)]
    assert kinds == [("in", True), ("out", True)]


def test_summary_splits_smooth_and_punch_scales() -> None:
    ev = [mo.ZoomEvent(1.0, 1.2, 1.2, 6), mo.ZoomEvent(5.0, 5.03, 1.3, 1)]
    s = mo.summarize(ev, 60.0)
    assert s["scale"] == 1.2 and s["punch_scale"] == 1.3 and s["punch_share"] == 0.5


# ------------------------------------------------------------------ cuts


def _frames(n: int, spikes: dict[int, float]) -> tuple[np.ndarray, np.ndarray]:
    t = np.arange(n) / FPS
    y = np.full(n, 0.2)
    for i, v in spikes.items():
        y[i] = v
    return t, y


def test_luma_spike_is_a_cut_unless_the_facecam_held() -> None:
    t, y = _frames(90, {45: 30.0})
    still = [{"t": round(float(x), 4), "b": [None, h(), h()]} for x in t]
    assert cu.detect_cuts([], t, y, [], FPS) == [1.5]
    assert cu.detect_cuts([], t, y, still, FPS, steady_band=1) == []


def test_jump_cut_found_in_the_facecam_only() -> None:
    t, y = _frames(90, {45: 0.9})  # too small for a cut by luma alone
    motion = [{"t": round(float(x), 4), "b": [h(), h(), h()]} for x in t]
    motion[45] = {"t": motion[45]["t"], "b": [h(), h(tx=2.5), h()]}
    assert cu.detect_cuts([], t, y, motion, FPS) == [1.5]
    assert cu.detect_cuts([], t, y, motion, FPS, face_bands=[2]) == []  # the jump was outside the facecam
    assert cu.detect_cuts([], t, y, motion, FPS, face_bands=[1]) == [1.5]


# ------------------------------------------------------------------ pixel check


def _texture(seed: int = 3, size: tuple[int, int] = (120, 160)) -> np.ndarray:
    from PIL import Image, ImageFilter

    rng = np.random.default_rng(seed)
    im = Image.fromarray((rng.random(size) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2))
    return np.asarray(im, dtype=np.float32)


def test_fit_finds_a_zoom_and_rejects_a_shift() -> None:
    a = _texture()
    f, m, base = vf.fit(a, vf._zoom(a, 1.25))
    assert f == pytest.approx(1.25, abs=0.03) and vf.passes(f, m, base)
    f, m, base = vf.fit(a, np.roll(a, (3, 4), axis=(0, 1)))
    assert not vf.passes(f, m, base)


def test_merge_keeps_the_strongest_overlapping_zoom() -> None:
    a = (1, mo.ZoomEvent(1.0, 1.2, 1.15, 6))
    b = (4, mo.ZoomEvent(1.03, 1.2, 1.2, 5))
    c = (4, mo.ZoomEvent(3.0, 3.03, 1.25, 1))
    assert vf.merge([c, b, a], FPS) == [b, c]


# ------------------------------------------------------------------ captions


def _sample(t: float, text: str) -> dict[str, Any]:
    return {"t": t, "text": text, "words": cap.words(text), "box": [0.2, 0.7, 0.6, 0.04], "lines": []}


def test_cards_survive_ocr_spacing_and_take_the_common_reading() -> None:
    cs = cap.cards([_sample(1.0, "NOT AS"), _sample(1.1, "NOTAS"), _sample(1.2, "NOT AS"), _sample(1.3, "LIKE SO")])
    assert [c["text"] for c in cs] == ["NOT AS", "LIKE SO"]


def test_merged_words_count_by_what_was_said() -> None:
    assert cap.word_count(["she's", "like", "iconic"], set()) == 3
    assert cap.word_count(["she'slike", "iconic"], {"she's", "like", "iconic"}) == 3
    assert cap.word_count(["butc"], {"but"}) == 1  # junk stays one word


def test_long_lived_text_is_ui_and_case_filters_labels() -> None:
    ui = [{"t": i / 10, "text": [["Know", 1, 0.1, 0.8, 0.1, 0.02]]} for i in range(80)]
    assert (("know",), 40) in cap._static_keys(ui)
    flash = [{"t": i / 10, "text": [["KNOW", 1, 0.1, 0.8, 0.1, 0.02]]} for i in range(20)]
    assert cap._static_keys(flash) == set()
    assert not cap._case_fits("Know", upper_style=True)
    assert cap._case_fits("KNOW SHE'S", upper_style=True) and cap._case_fits("Know", upper_style=False)


def test_colour_votes_snap_pure_white() -> None:
    white = np.full((50, 3), 252.0, dtype=np.float32)
    assert cap._pick([cap._common(white), cap._common(white)]) == "#FFFFFF"
    gold = np.tile(np.asarray([[250.0, 213.0, 2.0]], dtype=np.float32), (50, 1))
    assert cap._pick([cap._common(gold)]) == "#FAD502"


@pytest.mark.skipif(not Path(cap.FONTS[1]).exists(), reason="macOS fonts")
def test_glyph_match_names_the_font() -> None:
    mask = cap._ink(cap.FONTS[1], "KNOW SHE'S NOT")  # Impact
    scores = {f: cap._overlap(mask, f, "KNOW SHE'S NOT") for f in cap.FONTS if Path(f).exists()}
    assert max(scores, key=lambda f: scores[f]) == cap.FONTS[1]


# ------------------------------------------------------------------ layout


def _layout(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"width": 1080, "height": 1080, "split": None, "faces": {}}
    return {**base, **kw}


def test_pip_facecam_gets_a_face_box_band() -> None:
    lay = _layout(faces={"share": 0.35, "center_x": 0.714, "center_y": 0.169, "height": 0.061})
    assert lo._is_pip(lay["faces"])
    box = lo.face_box(lay)
    assert box is not None and box[0] < 0.714 < box[2] and box[1] < 0.169 < box[3]
    assert lo.facecam_band(lay) == len(lo.BANDS) and lo.face_bands(lay) == [len(lo.BANDS)]


def test_split_facecam_band_and_the_bands_inside_it() -> None:
    lay = _layout(height=1920, split=0.381, faces={"share": 1.0, "center_x": 0.5, "center_y": 0.25, "height": 0.1})
    cam = lo.facecam_band(lay)
    assert cam == len(lo.BANDS)
    assert lo.face_bands(lay) == [1, cam]  # the top third lies inside the facecam strip
    assert not lo._is_pip({"share": 1.0, "center_x": 0.5, "center_y": 0.5, "height": 0.3})


# ------------------------------------------------------------------ across references → preset values


def measurement(**over: Any) -> dict[str, Any]:
    m: dict[str, Any] = {
        "layout": {"aspect": "1:1", "layout": "pip", "duration_s": 50.0, "height": 1080, "split": None},
        "pacing": {
            "per_min": 1.2,
            "shot_s": {"median": 20.0},
            "hook": {"cuts_first_3s": 0},
            "transitions": {"kind": "cut", "per_min": 0.0},
        },  # fmt: skip
        "pauses": {"p90_s": 0.8},
        "zoom": {
            "per_min": 3.6,
            "punch_scale": 1.25,
            "punch_share": 1.0,
            "in_s": 0.0,
            "out_s": 0.0,
            "hold_s": 1.2,
            "min_gap_s": 12.0,
        },  # fmt: skip
        "triggers": {"loud_spike": 0.0, "reaction": 0.0, "sfx": 0.0},
        "captions": {
            "present": True,
            "words_per_card": 4.0,
            "max_chars": 23,
            "position_y": 0.82,
            "size_px": 72,
            "uppercase_share": 1.0,
            "pop_share": 0.05,
            "font": "/System/Library/Fonts/Supplemental/Impact.ttf",
            "fill": "#FFFFFF",
            "stroke_color": "#000000",
            "emphasis_fill": "#4BD3FE",
        },  # fmt: skip
        "audio": {"lufs": -13.3, "music": {"share": 0.0}},
    }
    for k, v in over.items():
        m[k] = {**m.get(k, {}), **v}
    return m


def test_patch_from_a_pip_punch_reference_validates(tmp_path: Path) -> None:
    patch = me.style_patch(me.aggregate([measurement()]), 1080)
    assert patch["format"]["layout"] == "square_pip"
    assert patch["zoom"]["style"] == "punch" and patch["zoom"]["punch_scale"] == 1.25 and "scale" not in patch["zoom"]
    assert patch["zoom"]["min_gap_s"] == 6.0
    assert patch["captions"]["words_per_card"] == 4 and patch["captions"]["size_px"] == 72
    assert "sfx" not in patch  # no zoom-aligned effects: the base preset decides
    store = PresetStore(tmp_path)
    slug = store.create("Learned")["slug"]
    out = store.update(slug, patch, source="measured")
    assert out["style"]["zoom"]["punch_scale"] == 1.25


def test_aggregate_takes_medians_and_common_choices() -> None:
    a = measurement(zoom={"per_min": 2.0}, captions={"font": "/System/Library/Fonts/Supplemental/Arial Black.ttf"})
    b = measurement(zoom={"per_min": 4.0})
    c = measurement(zoom={"per_min": 9.0})
    agg = me.aggregate([a, b, c])
    assert agg["zoom.per_min"] == {"median": 4.0, "min": 2.0, "max": 9.0, "n": 3}
    assert agg["captions.font"].endswith("Impact.ttf")


def test_cli_measure_prints_the_patch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from engine import cli

    video = tmp_path / "ref.mp4"
    video.write_bytes(b"x")
    m = measurement()
    m["layout"] |= {"width": 1080}
    m["pacing"] |= {"count": 1}
    m["zoom"] |= {"count": 3}

    def fake(video: Path, work: Path, progress: Any = None) -> dict[str, Any]:
        return m

    monkeypatch.setattr("styles.measure.measure.measure_reference", fake)
    assert cli.main(["measure", str(video), "--work", str(tmp_path / "w"), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["patch"]["format"]["layout"] == "square_pip"


# ------------------------------------------------------------------ the helper on real pixels


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("swiftc") is None, reason="needs swiftc")
def test_helper_and_check_find_a_rendered_zoom(tmp_path: Path) -> None:
    from PIL import Image

    from styles.measure.reference import read_motion, write_motion

    still = tmp_path / "still.png"
    Image.fromarray(_texture(size=(540, 960)).astype(np.uint8)).convert("RGB").save(still)
    video = tmp_path / "zoom.mp4"
    # hold 1 s, zoom 1 -> 1.2 over 6 frames, hold 1 s
    expr = "if(lt(on,30),1,if(lt(on,36),1+0.2*(on-29)/6,1.2))"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(still), "-vf",
         f"zoompan=z='{expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=540x960:fps=30",
         "-frames:v", "66", "-pix_fmt", "yuv420p", str(video)],
        check=True,
    )  # fmt: skip
    out = tmp_path / "ref"
    out.mkdir()
    shutil.copy(video, out / "proxy.mp4")
    write_motion(out / "proxy.mp4", out / "motion.jsonl", [(0.0, 1.0)])

    class V:
        dir = out

        def has(self, name: str) -> bool:
            return (out / name).exists()

    motion = read_motion(V())  # pyright: ignore[reportArgumentType]
    ev = vf.check(out / "proxy.mp4", mo.all_band_events(motion, [], FPS), [(0.0, 1.0)], FPS)
    assert len(ev) == 1
    assert ev[0][1].kind == "in" and ev[0][1].factor == pytest.approx(1.2, abs=0.04)


# ------------------------------------------------------------------ limits: pixel jumps, repeats, pop


def test_pixel_jump_needs_one_frame_and_a_pause() -> None:
    d = np.full((90, 2), 0.3)
    d[44, 1] = 2.0  # one frame of facecam change: a jump cut at frame 45 (1.5 s)
    d[60:66, 1] = 2.0  # a page turning over several frames is not
    assert cu.pixel_jumps(d, FPS, [1], [(1.2, 1.45)]) == [1.5]
    assert cu.pixel_jumps(d, FPS, [1], []) == []  # mid-sentence: a dropped frame, not an edit
    assert cu.pixel_jumps(d, FPS, [0], [(1.2, 1.45)]) == []  # not the facecam band
    t, y = _frames(90, {})
    assert cu.detect_cuts([], t, y, [], FPS, pixel_cuts=[1.5]) == [1.5]


def test_a_caption_popping_on_a_cut_is_not_a_fade() -> None:
    t = np.arange(90) / FPS
    yavg = np.full(90, 100.0)
    ydif = np.full(90, 0.2)
    ydif[45:50] = 2.5  # whole-frame change spread over five frames
    bands = np.full((90, 2), 0.5)
    bands[44, 0] = 3.0  # the facecam jumped in one frame...
    bands[44:49, 1] = 7.0  # ...while the caption band grew over five
    assert cu.classify(1.5, t, yavg, ydif, FPS) == "fade"
    assert cu.classify(1.5, t, yavg, ydif, FPS, bands) == "cut"
    bands[44:49, 0] = 3.0  # every band spread: a dissolve
    assert cu.classify(1.5, t, yavg, ydif, FPS, bands) == "fade"


def _sample_sfx() -> np.ndarray:
    rng = np.random.default_rng(7)
    n = int(0.25 * rp.SR)
    return (rng.normal(0, 0.3, n) * np.exp(-np.arange(n) / (0.05 * rp.SR))).astype(np.float32)


def _speechy(seconds: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(seconds * rp.SR)
    noise = rng.normal(0, 0.05, n)
    env = 0.5 + 0.5 * np.sin(2 * np.pi * 3 * np.arange(n) / rp.SR)  # syllable-rate swell
    return (noise * env).astype(np.float32)


def test_a_reused_effect_matches_at_every_event() -> None:
    x = _speechy(20.0, 1)
    fx = _sample_sfx()
    times = [3.0, 9.0, 15.0]
    for t, off in zip(times, (0.0, 0.033, -0.033), strict=True):  # each zoom start measured a frame off
        i = int((t + off) * rp.SR)
        x[i : i + len(fx)] += 0.5 * fx
    out = rp.repeated(x, times)
    assert out["share"] == 1.0 and out["checked"] == 3
    assert all(abs(p[3]) <= rp.MATCH_LAG_S for p in out["pairs"])
    clean = _speechy(20.0, 2)
    assert rp.repeated(clean, times)["share"] == 0.0
    silent = np.zeros(20 * rp.SR, dtype=np.float32)
    assert rp.repeated(silent, times) == {"method": "pairs", "checked": 0, "share": 0.0, "times": [], "pairs": []}


def test_many_events_line_up_a_quiet_effect_and_pool_across_references() -> None:
    fx = _sample_sfx() * 0.12  # far under the "speech"
    rng = np.random.default_rng(5)
    sources: list[tuple[np.ndarray, list[float]]] = []
    for k in range(3):  # three references, three zooms each, the same sample
        x = _speechy(30.0, 10 + k)
        ts = [4.0 + 8.0 * i for i in range(3)]
        for t in ts:
            i = int((t + rng.uniform(-0.03, 0.03)) * rp.SR)
            x[i : i + len(fx)] += fx
        sources.append((x, ts))
    alone = rp.repeated(*sources[0])
    assert alone["method"] == "pairs"
    pooled = rp.repeated_across(sources)
    assert all(r["method"] == "coherent" and r["pooled"] == 9 for r in pooled)
    assert sum(len(r["times"]) for r in pooled) >= 7
    clean = rp.repeated_across([(_speechy(30.0, 20 + k), [4.0, 12.0, 20.0]) for k in range(3)])
    assert sum(len(r["times"]) for r in clean) == 0


def test_nearest_asset_names_the_effect_used(tmp_path: Path) -> None:
    import wave

    fx = _sample_sfx()
    other = np.sin(2 * np.pi * 900 * np.arange(len(fx)) / rp.SR).astype(np.float32) * 0.3
    assets: dict[str, Path] = {}
    for name, sig in (("used", fx), ("other", other)):
        p = tmp_path / f"{name}.wav"
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rp.SR)
            w.writeframes((np.clip(sig, -1, 1) * 32767).astype(np.int16).tobytes())
        assets[name] = p
    x = _speechy(12.0, 3)
    for t in (3.0, 8.0):
        i = int(t * rp.SR)
        x[i : i + len(fx)] += 0.5 * fx
    if shutil.which("ffmpeg") is None:
        pytest.skip("needs ffmpeg to read the assets")
    near = rp.nearest_asset(x, [3.0, 8.0], assets)
    assert near is not None and near[0] == "used" and near[1] > 0.3


def test_patch_turns_on_the_effect_heard_at_zooms() -> None:
    m = measurement(triggers={"sfx": 0.67}, audio={"sfx": {"repeated": {"share": 0.67, "asset": "whoosh"}}})
    patch = me.style_patch(me.aggregate([m]), 1080)
    assert patch["sfx"] == {"enabled": True, "on_zoom": "whoosh"}


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
@pytest.mark.parametrize("pop", [True, False])
def test_pop_in_measured_from_pixels(tmp_path: Path, pop: bool) -> None:
    from PIL import Image, ImageDraw, ImageFont

    from compile.cards import pop_filter

    w, h, band = 360, 640, 120
    starts = [0.5, 1.5, 2.5, 3.5]
    font = ImageFont.load_default(size=40)
    inputs: list[str] = []
    for i, word in enumerate(("ONE TWO", "THREE", "FOUR FIVE", "SIX SEVEN")):
        im = Image.new("RGBA", (w, band), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((w // 2, band // 2), word, font=font, anchor="mm", fill="white",
                                stroke_width=4, stroke_fill="black")  # fmt: skip
        p = tmp_path / f"c{i}.png"
        im.save(p)
        inputs += ["-loop", "1", "-framerate", "30", "-t", "1", "-i", str(p)]
    chain: list[str] = []
    last = "0:v"
    for i, a in enumerate(starts):
        f = pop_filter(w, band) if pop else "format=rgba"
        chain.append(f"[{i + 1}:v]{f},setpts=PTS-STARTPTS+{a}/TB[c{i}]")
        chain.append(f"[{last}][c{i}]overlay=0:{(h - band) // 2}:eof_action=pass[o{i}]")
        last = f"o{i}"
    video = tmp_path / "proxy.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0x406080:s={w}x{h}:r=30:d=5", *inputs,
         "-filter_complex", ";".join(chain), "-map", f"[{last}]", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         str(video)],
        check=True,
    )  # fmt: skip
    box = [0.1, (h - band) / 2 / h + 0.05, 0.8, 0.08]
    cs = [{"start": a + 0.1, "samples": [{"lines": [{"box": box}]}] * 3} for a in starts]
    share = cap.pop_pixels(video, cs)
    assert share is not None
    assert (share >= 0.75) if pop else (share <= 0.25)


def test_many_references_mark_what_the_creator_always_does() -> None:
    ms = [
        measurement(zoom={"per_min": 4.0 + 0.1 * k, "punch_scale": 1.25}, pacing={"per_min": [1.0, 6.0, 12.0][k % 3]})
        for k in range(12)
    ]
    for k in (3, 7):  # two clips in another font: still the creator's style
        ms[k] = measurement(captions={"font": "/System/Library/Fonts/Supplemental/Arial Black.ttf"})
    agg = me.aggregate(ms)
    assert agg["references"] == 12
    assert "zoom.punch_scale" in agg["signature"] and "captions.font" in agg["signature"]
    assert "pacing.per_min" not in agg["signature"]  # cut rate varies clip to clip
    assert agg["agreement"]["captions.font"] == round(10 / 12, 3)
