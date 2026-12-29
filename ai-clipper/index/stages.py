# numpy's overloaded stubs report Unknown members under strict mode; types are checked at the edges.
# pyright: reportUnknownMemberType=false
"""Index stages (master prompt §7.1). Each writes into `index/<vod_hash>/` and returns a summary.

Implemented with FFmpeg, numpy, Apple Vision and Apple SoundAnalysis (built-in classifier, ADR 0022): no
downloaded models, no network. Stages that need a model the user has not approved yet (CLIP-class
text-image embeddings) are listed in `DEFERRED` with the reason. The Twitch stage (M3.1) is the only one that may
use the network, and only when the user connected their own Twitch account and gave a VOD id.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import shutil
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import numpy as np
import numpy.typing as npt

from .paths import bin_dir, data_root
from .runner import StageContext, StageSkipped
from .vod import keyframe_interval

F32 = npt.NDArray[np.float32]

DEFERRED: dict[str, str] = {
    "text_image_embeddings": "CLIP/SigLIP-class model for text search: new model, needs Nyika's OK",
}


def _ffmpeg(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-y", *args], check=True, capture_output=True, text=True
    )


def _write_json(path: Path, data: Any) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")))
    tmp.replace(path)


def _count_frames(path: Path) -> int:
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-count_packets",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=nb_read_packets",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return int(out) if out.isdigit() else -1


# ------------------------------------------------------------------ proxy (360p @ 2 fps)


def stage_proxy(ctx: StageContext) -> dict[str, Any]:
    """Proxy video for vision. Segments run in parallel and resume individually; then concat."""
    fps = int(ctx.params["proxy_fps"])
    height = int(ctx.params["proxy_height"])
    seg_s = int(ctx.params["proxy_segment_s"])
    jobs = int(ctx.params["jobs"])
    dur = ctx.vod.duration_s
    seg_dir = ctx.path("proxy_segments")
    seg_dir.mkdir(exist_ok=True)
    # Decoding keyframes only is ~2x faster and enough when keyframes are at least as dense as the proxy fps.
    kfi = keyframe_interval(ctx.vod.path, start=min(60.0, dur / 2), span=20.0)
    keyonly = kfi <= 1.0 / fps + 1e-6
    n_segs = max(1, math.ceil(dur / seg_s))
    total_frames = math.floor(dur * fps)

    def seg_frames(i: int) -> int:
        return min(seg_s * fps, total_frames - i * seg_s * fps)

    def run_seg(i: int) -> None:
        out = seg_dir / f"seg_{i:05d}.mp4"
        want = seg_frames(i)
        if out.exists() and abs(_count_frames(out) - want) <= 1:
            return
        tmp = seg_dir / f"seg_{i:05d}.tmp.mp4"
        pre = ["-skip_frame", "nokey"] if keyonly else []
        _ffmpeg(
            "-v",
            "error",
            *pre,
            "-ss",
            str(i * seg_s),
            "-t",
            str(seg_s + 2),
            "-i",
            ctx.vod.path,
            "-an",
            "-vf",
            f"fps={fps},scale=-2:{height}",
            "-frames:v",
            str(want),
            "-c:v",
            "h264_videotoolbox",
            "-b:v",
            "500k",
            "-g",
            str(fps * 10),
            str(tmp),
        )
        tmp.replace(out)

    done = 0
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for _ in pool.map(run_seg, range(n_segs)):
            done += 1
            ctx.progress(done / (n_segs + 1), f"segment {done}/{n_segs}")
    listing = ctx.path("proxy_segments.txt")
    # Pin every segment's duration so a segment that came out a frame short cannot shift later timestamps.
    listing.write_text(
        "".join(
            f"file '{seg_dir / f'seg_{i:05d}.mp4'}'\n" + (f"duration {seg_s}\n" if i < n_segs - 1 else "")
            for i in range(n_segs)
        )
    )
    tmp = ctx.path("proxy.tmp.mp4")
    _ffmpeg("-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(tmp))
    tmp.replace(ctx.path("proxy.mp4"))
    frames = _count_frames(ctx.path("proxy.mp4"))
    shutil.rmtree(seg_dir)
    listing.unlink()
    return {"frames": frames, "expected_frames": total_frames, "fps": fps, "keyframes_only": keyonly, "kfi_s": kfi}


# ------------------------------------------------------------------ audio (16 kHz mono wav)


def stage_audio(ctx: StageContext) -> dict[str, Any]:
    if not ctx.vod.has_audio:
        raise StageSkipped("VOD has no audio")
    tmp = ctx.path("audio.tmp.wav")
    _ffmpeg("-v", "error", "-i", ctx.vod.path, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(tmp))
    tmp.replace(ctx.path("audio.wav"))
    return {"sample_rate": 16000}


# ------------------------------------------------------------------ transcript (legacy faster-whisper)


def _legacy_to_index(raw: dict[str, Any], source: str) -> dict[str, Any]:
    words: list[list[Any]] = []
    segments: list[list[Any]] = []
    for seg in cast(list[dict[str, Any]], raw.get("segments", [])):
        segments.append([round(float(seg["start"]), 3), round(float(seg["end"]), 3), str(seg.get("text", "")).strip()])
        for w in cast(list[dict[str, Any]], seg.get("words", [])):
            text = str(w.get("word", "")).strip()
            if text:
                words.append(
                    [
                        text,
                        round(float(w["start"]), 3),
                        round(float(w["end"]), 3),
                        round(float(w.get("confidence", w.get("probability", 1.0))), 3),
                    ]
                )
    words.sort(key=lambda w: (w[1], w[2]))
    return {
        "source": source,
        "model": raw.get("model_size"),
        "duration": raw.get("duration"),
        "words": words,
        "segments": segments,
    }


_MODEL_RANK = {"tiny": 0, "base": 1, "small": 2, "medium": 3, "large": 4, "large-v2": 4, "large-v3": 5, "turbo": 4}


def find_legacy_transcript(
    vod_path: str, duration_s: float, cache_dir: Path | None = None
) -> tuple[Path, dict[str, Any]] | None:
    """A legacy transcript of this VOD whose size/mtime key no longer matches (the file was touched or copied).

    Matches on file name and duration (to 0.5 s); prefers the largest Whisper model.
    """
    from transcription.cache import DEFAULT_CACHE_DIR

    best: tuple[int, Path, dict[str, Any]] | None = None
    for f in sorted((cache_dir or DEFAULT_CACHE_DIR).glob("*.json")):
        try:
            data: Any = json.loads(f.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict) or "segments" not in data or "vod_path" not in data:
            continue
        d = cast(dict[str, Any], data)
        if Path(str(d["vod_path"])).name != Path(vod_path).name:
            continue
        if abs(float(d.get("duration") or -1) - duration_s) > 0.5:
            continue
        rank = _MODEL_RANK.get(str(d.get("model_size")), -1)
        if best is None or rank > best[0]:
            best = (rank, f, d)
    return (best[1], best[2]) if best else None


def stage_transcript(ctx: StageContext) -> dict[str, Any]:
    """Reuse an existing transcript (explicit file or the legacy cache); transcribe only if none exists."""
    from transcription import cache as legacy_cache  # legacy layer, untyped

    raw: dict[str, Any] | None = None
    source = ""
    explicit = ctx.params.get("transcript_path")
    if explicit:
        raw = json.loads(Path(str(explicit)).read_text())
        source = f"file:{explicit}"
    else:
        for model in dict.fromkeys([str(ctx.params["whisper_model"]), "medium", "small"]):
            cached = cast(dict[str, Any] | None, legacy_cache.load_cached(ctx.vod.path, model))  # pyright: ignore[reportUnknownMemberType]
            if cached is not None:
                raw, source = cached, f"legacy-cache:{model}"
                break
    if raw is None:
        found = find_legacy_transcript(ctx.vod.path, ctx.vod.duration_s)
        if found is not None:
            raw, source = found[1], f"legacy-match:{found[0].name}"
    if raw is None:
        from transcription.transcribe import transcribe

        ctx.progress(0.01, f"transcribing with faster-whisper {ctx.params['whisper_model']}")
        raw = cast(dict[str, Any], transcribe(ctx.vod.path, model_size=str(ctx.params["whisper_model"])))
        source = f"whisper:{ctx.params['whisper_model']}"
    dur = raw.get("duration")
    if isinstance(dur, int | float) and abs(float(dur) - ctx.vod.duration_s) > 2.0:
        raise ValueError(f"transcript duration {dur} does not match the VOD ({ctx.vod.duration_s:.1f}s)")
    data = _legacy_to_index(raw, source)
    _write_json(ctx.path("transcript.json"), data)
    return {"source": source, "words": len(data["words"]), "segments": len(data["segments"])}


# ------------------------------------------------------------------ silences (legacy detectors, unchanged)


def stage_silences(ctx: StageContext) -> dict[str, Any]:
    """Legacy voice-band and energy silences, computed exactly as `cutting.keep_ranges` would (on the
    source file, with the tuned constants), so Pass 1 can reuse them instead of re-decoding the VOD."""
    from cutting.keep_ranges import ENERGY_MIN_DURATION, ENERGY_NOISE_DB
    from transcription.silence import detect_silences, detect_voice_silences

    if not ctx.vod.has_audio:
        raise StageSkipped("VOD has no audio")
    with ThreadPoolExecutor(max_workers=2) as pool:
        voice_f = pool.submit(detect_voice_silences, ctx.vod.path)
        energy_f = pool.submit(
            detect_silences, ctx.vod.path, noise_db=ENERGY_NOISE_DB, min_duration=ENERGY_MIN_DURATION
        )
        voice, energy = voice_f.result(), energy_f.result()
    _write_json(ctx.path("silences.json"), {"voice": voice, "energy": energy})
    return {"voice": len(voice), "energy": len(energy)}


# ------------------------------------------------------------------ loudness + audio events + onsets

_EBUR = re.compile(r"t:\s*([\d.]+)\s+TARGET.*?M:\s*(-?[\d.]+)")


def parse_ebur128(log: str) -> F32:
    """Momentary loudness (LUFS) every 100 ms from ffmpeg's ebur128 verbose framelog."""
    vals = [float(m.group(2)) for m in _EBUR.finditer(log)]
    return np.asarray(vals, dtype=np.float32)


def rolling_median(x: F32, win: int) -> F32:
    if len(x) == 0:
        return x
    half = win // 2
    # Reflect, not edge: edge padding repeats the first sample (often near-silence at a stream's start),
    # which made everything in the first window look "loud".
    mode = "reflect" if len(x) > win else "edge"
    padded = np.pad(x, (half, win - half - 1), mode=mode)
    view = np.lib.stride_tricks.sliding_window_view(padded, win)
    return np.median(view, axis=1).astype(np.float32)


def loud_events(
    m: F32,
    *,
    hz: float = 10.0,
    delta_lu: float = 8.0,
    floor_lufs: float = -32.0,
    min_s: float = 0.3,
    merge_s: float = 0.5,
    baseline_s: float = 30.0,
) -> list[dict[str, Any]]:
    """Moments much louder than their surroundings (screams, hype, laughter bursts). Tier 0 heuristic."""
    if len(m) == 0:
        return []
    base = rolling_median(m, max(3, int(baseline_s * hz)))
    hot = (m - base >= delta_lu) & (m >= floor_lufs)
    events: list[dict[str, Any]] = []
    i, n = 0, len(m)
    while i < n:
        if not hot[i]:
            i += 1
            continue
        j = i
        while j < n and (hot[j] or (j + 1 < n and hot[j + 1 : min(n, j + 1 + int(merge_s * hz))].any())):
            j += 1
        if (j - i) / hz >= min_s:
            seg = slice(i, j)
            events.append(
                {
                    "type": "loud_spike",
                    "start": round(i / hz, 2),
                    "end": round(j / hz, 2),
                    "peak_lufs": round(float(m[seg].max()), 1),
                    "delta_lu": round(float((m[seg] - base[seg]).max()), 1),
                }
            )
        i = j + 1
    return events


def wav_data_offset(path: Path) -> tuple[int, int]:
    """(offset, n_bytes) of the PCM `data` chunk in a RIFF/WAVE file."""
    with open(path, "rb") as f:
        head = f.read(12)
        if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
            raise ValueError(f"{path} is not a WAV file")
        while True:
            hdr = f.read(8)
            if len(hdr) < 8:
                raise ValueError(f"{path} has no data chunk")
            cid, size = hdr[:4], int.from_bytes(hdr[4:], "little")
            if cid == b"data":
                return f.tell(), size
            f.seek(size + (size & 1), 1)


def onset_times(
    wav: Path, *, hop: int = 160, n_fft: int = 512, k: float = 3.0, rel_floor: float = 0.15, min_gap_s: float = 0.1
) -> list[float]:
    """Spectral-flux onsets (100 Hz frame rate at 16 kHz), adaptive threshold. Used for SFX/beat work."""
    off, nbytes = wav_data_offset(wav)
    data = np.memmap(wav, dtype=np.int16, mode="r", offset=off, shape=(nbytes // 2,))
    sr = 16000
    chunk = sr * 60
    window = np.hanning(n_fft).astype(np.float32)
    flux_parts: list[F32] = []
    prev: F32 | None = None
    for start in range(0, len(data), chunk):
        x = np.asarray(data[start : start + chunk + n_fft], dtype=np.float32) / 32768.0
        if len(x) < n_fft:
            break
        frames = np.lib.stride_tricks.sliding_window_view(x, n_fft)[::hop][: chunk // hop]
        mag = np.log1p(np.abs(np.fft.rfft(frames * window, axis=1)).astype(np.float32) * 10)
        if prev is not None:
            mag_prev = np.vstack([prev[None, :], mag[:-1]])
        else:
            mag_prev = np.vstack([mag[:1], mag[:-1]])
        flux_parts.append(np.maximum(mag - mag_prev, 0).sum(axis=1).astype(np.float32))
        prev = mag[-1]
    if not flux_parts:
        return []
    flux = np.concatenate(flux_parts)
    med = rolling_median(flux, 101)
    mad = rolling_median(np.abs(flux - med).astype(np.float32), 101) + 1e-6
    floor = rel_floor * float(np.percentile(flux, 99.5))
    thresh = np.maximum(med + k * mad * 1.4826, floor)
    peaks = (flux > thresh) & (flux >= np.roll(flux, 1)) & (flux > np.roll(flux, -1))
    idx = np.flatnonzero(peaks)
    gap = max(1, round(min_gap_s * sr / hop))
    keep: list[int] = []
    for i in idx.tolist():
        if not keep or i - keep[-1] >= gap:
            keep.append(int(i))
    return [round(i * hop / sr, 3) for i in keep]


def stage_loudness(ctx: StageContext) -> dict[str, Any]:
    wav = ctx.path("audio.wav")
    log = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-nostats",
            "-v",
            "verbose",
            "-i",
            str(wav),
            "-af",
            "ebur128=framelog=verbose",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stderr
    m = parse_ebur128(log)
    np.save(ctx.path("loudness_m.npy"), m)
    ctx.progress(0.4, "loudness")
    events = loud_events(m)
    ctx.progress(0.5, "onsets")
    onsets = onset_times(wav)
    _write_json(
        ctx.path("audio_events.json"),
        {"hz": 10, "events": events, "onsets": onsets},
    )
    integrated = re.search(r"I:\s*(-?[\d.]+) LUFS\s*\n\s*Threshold", log)
    return {
        "samples": len(m),
        "integrated_lufs": float(integrated.group(1)) if integrated else None,
        "loud_spikes": len(events),
        "onsets": len(onsets),
    }


# ------------------------------------------------------------------ shots (scdet on the proxy)

_SCD = re.compile(r"lavfi\.scd\.score:\s*([\d.]+),\s*lavfi\.scd\.time:\s*([\d.]+)")


def parse_scdet(log: str) -> list[tuple[float, float]]:
    return [(float(t), float(s)) for s, t in _SCD.findall(log)]


def stage_shots(ctx: StageContext) -> dict[str, Any]:
    thr = float(ctx.params["scdet_threshold"])
    log = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-nostats",
            "-i",
            str(ctx.path("proxy.mp4")),
            "-vf",
            f"scdet=threshold={thr}",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stderr
    cuts = parse_scdet(log)
    bounds = [0.0, *[t for t, _ in cuts], ctx.vod.duration_s]
    scores = [0.0, *[s for _, s in cuts]]
    shots = [
        {"start": round(a, 3), "end": round(b, 3), "cut_score": round(sc, 2)}
        for a, b, sc in zip(bounds, bounds[1:], scores, strict=False)
        if b > a
    ]
    _write_json(ctx.path("shots.json"), {"threshold": thr, "shots": shots})
    return {"shots": len(shots)}


# ------------------------------------------------------------------ vision (Apple Vision helper)

VISION_SRC = Path(__file__).parent / "vision_helper" / "main.swift"
SOUND_SRC = Path(__file__).parent / "sound_helper" / "main.swift"


def swift_helper(src_path: Path, name: str, what: str) -> Path:
    """Compile a Swift helper once per source version (needs swiftc from Xcode/CLT)."""
    src = src_path.read_bytes()
    exe = bin_dir() / f"{name}-{hashlib.sha256(src).hexdigest()[:10]}"
    if exe.exists():
        return exe
    swiftc = shutil.which("swiftc")
    if swiftc is None:
        raise StageSkipped(f"swiftc not found: install Xcode command line tools for {what}")
    tmp = exe.with_suffix(".tmp")
    subprocess.run([swiftc, "-O", "-o", str(tmp), str(src_path)], check=True, capture_output=True, text=True)
    tmp.replace(exe)
    return exe


def vision_helper() -> Path:
    return swift_helper(VISION_SRC, "ca-vision", "OCR/faces/embeddings")


def sound_helper() -> Path:
    return swift_helper(SOUND_SRC, "ca-sound", "laugh/scream detection")


# ------------------------------------------------------------------ sounds (Apple SoundAnalysis, ADR 0022)


def stage_sounds(ctx: StageContext) -> dict[str, Any]:
    from . import sounds as snd

    exe = sound_helper()
    wav = ctx.path("audio.wav")
    cmd = [str(exe), str(wav), "--window", str(snd.HELPER_WINDOW_S), "--overlap", str(snd.HELPER_OVERLAP)]
    cmd += ["--min", str(snd.HELPER_MIN)]
    rows: list[dict[str, Any]] = []
    dur = max(1.0, ctx.vod.duration_s)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
        assert proc.stdout is not None
        for n, line in enumerate(proc.stdout, start=1):
            r = json.loads(line)
            rows.append(r)
            if n % 600 == 0:
                ctx.progress(min(0.99, float(r["t"]) / dur), "sounds")
        err = proc.stderr.read() if proc.stderr else ""
        if proc.wait() != 0:
            raise RuntimeError(f"ca-sound failed: {err.strip()[-500:]}")
    series = snd.per_second(rows, dur)
    np.save(ctx.path("sounds.npy"), series.astype(np.float16))
    evs = snd.events(rows)
    _write_json(
        ctx.path("sounds.json"),
        {
            "classifier": snd.CLASSIFIER,
            "hz": 1,
            "kinds": list(snd.KIND_ORDER),
            "thresholds": snd.THRESHOLD,
            "events": evs,
        },
    )
    counts = {k: sum(1 for e in evs if e["type"] == k) for k in snd.KIND_ORDER}
    return {"windows": len(rows), **counts}


def _contiguous_prefix(indices: set[int]) -> int:
    n = 0
    while n in indices:
        n += 1
    return n


def stage_vision(ctx: StageContext) -> dict[str, Any]:
    exe = vision_helper()
    proxy = ctx.path("proxy.mp4")
    raw = ctx.path("vision.raw.jsonl")
    p = ctx.params
    rows: dict[int, dict[str, Any]] = {}
    if raw.exists():  # resume after an interrupt
        for line in raw.read_text().splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue  # torn last line
            rows[int(r["i"])] = r
    skip = _contiguous_prefix(set(rows))
    expected = max(1, _count_frames(proxy))
    if skip < expected:
        # Every frame gets faces (every=1), so every analyzed frame emits a row.
        with open(raw, "a") as out:
            proc = subprocess.Popen(
                [
                    str(exe),
                    str(proxy),
                    "--faces",
                    str(p["vision_faces_every"]),
                    "--ocr",
                    str(p["vision_ocr_every"]),
                    "--print",
                    str(p["vision_print_every"]),
                    "--classify",
                    str(p["vision_classify_every"]),
                    "--jobs",
                    str(p["jobs"]),
                    "--skip-until",
                    str(skip),
                    *(["--accurate", "1"] if p.get("vision_ocr_accurate") else []),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            assert proc.stdout is not None
            for n, line in enumerate(proc.stdout, start=1):
                out.write(line)
                r = json.loads(line)
                rows[int(r["i"])] = r
                if n % 200 == 0:
                    out.flush()
                    ctx.progress(len(rows) / expected, f"{len(rows)}/{expected} frames")
            err = proc.stderr.read() if proc.stderr else ""
            if proc.wait() != 0:
                raise RuntimeError(f"ca-vision failed: {err.strip()[-500:]}")
    ordered = [rows[i] for i in sorted(rows)]
    fps_rows = [r for r in ordered if "fp" in r]
    if fps_rows:
        emb = np.stack([np.frombuffer(base64.b64decode(r["fp"]), dtype=np.float32) for r in fps_rows])
        np.save(ctx.path("embeddings.npy"), emb.astype(np.float16))
        np.save(ctx.path("embeddings_t.npy"), np.asarray([r["t"] for r in fps_rows], dtype=np.float32))
    with open(ctx.path("vision.jsonl.tmp"), "w") as f:
        for r in ordered:
            f.write(json.dumps({k: v for k, v in r.items() if k != "fp"}, separators=(",", ":")) + "\n")
    ctx.path("vision.jsonl.tmp").replace(ctx.path("vision.jsonl"))
    raw.unlink()
    errors = sum(1 for r in ordered if "error" in r)
    labels: Counter[str] = Counter()
    for r in ordered:
        for lab in cast(list[list[Any]], r.get("labels", [])):
            labels[str(lab[0])] += 1
    return {
        "frames": len(ordered),
        "expected_frames": expected,
        "embeddings": len(fps_rows),
        "errors": errors,
        "top_labels": labels.most_common(10),
        "deferred": {"text_image_embeddings": DEFERRED["text_image_embeddings"]},
    }


# ------------------------------------------------------------------ layout (facecam / full cam / screen)

Box = tuple[float, float, float, float]  # x, y, w, h normalized, top-left origin


def facecam_zone(faces: list[tuple[float, Box]], *, grid: int = 20, small_h: float = 0.15) -> Box | None:
    """Where the corner facecam sits: the densest region of small, persistent faces.

    `faces` is (t, box) for every detected face. Returns an expanded rectangle snapped to frame edges.
    """
    small = [b for _, b in faces if b[3] < small_h]
    if len(small) < 10:
        return None
    hist: Counter[tuple[int, int]] = Counter()
    for x, y, w, h in small:
        hist[(min(grid - 1, int((x + w / 2) * grid)), min(grid - 1, int((y + h / 2) * grid)))] += 1
    (top_cell, top_n) = hist.most_common(1)[0]
    zone = {top_cell}
    frontier = [top_cell]
    while frontier:
        cx, cy = frontier.pop()
        # Radius 3 cells: two people side by side in one facecam are a few cells apart.
        for dx in range(-3, 4):
            for dy in range(-3, 4):
                c = (cx + dx, cy + dy)
                if c not in zone and hist.get(c, 0) >= 0.15 * top_n:
                    zone.add(c)
                    frontier.append(c)
    members = [
        b
        for b in small
        if (min(grid - 1, int((b[0] + b[2] / 2) * grid)), min(grid - 1, int((b[1] + b[3] / 2) * grid))) in zone
    ]
    if len(members) < 10:
        return None
    arr = np.asarray(members, dtype=np.float64)
    x0 = float(np.percentile(arr[:, 0], 5))
    y0 = float(np.percentile(arr[:, 1], 5))
    x1 = float(np.percentile(arr[:, 0] + arr[:, 2], 95))
    y1 = float(np.percentile(arr[:, 1] + arr[:, 3], 95))
    mh = float(np.median(arr[:, 3]))
    # Margins in face heights. Below the faces is usually shoulders, then the stream overlay (sub/follow
    # counters) that sits under a facecam, so the bottom margin is the tightest.
    x0, y0, x1, y1 = x0 - 1.1 * mh, y0 - 1.0 * mh, x1 + 1.1 * mh, y1 + 0.7 * mh
    snap = 0.06
    x0 = 0.0 if x0 < snap else x0
    y0 = 0.0 if y0 < snap else y0
    x1 = 1.0 if x1 > 1 - snap else x1
    y1 = 1.0 if y1 > 1 - snap else y1
    x0, y0, x1, y1 = max(0.0, x0), max(0.0, y0), min(1.0, x1), min(1.0, y1)
    return (round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4))


def _inside(b: Box, zone: Box) -> bool:
    cx, cy = b[0] + b[2] / 2, b[1] + b[3] / 2
    return zone[0] <= cx <= zone[0] + zone[2] and zone[1] <= cy <= zone[1] + zone[3]


def classify_frames(
    rows: list[dict[str, Any]], zone: Box | None, *, big_h: float = 0.15, min_conf: float = 0.6
) -> list[str]:
    kinds: list[str] = []
    for r in rows:
        boxes = [cast(Box, tuple(f[:4])) for f in cast(list[list[float]], r.get("faces", [])) if f[4] >= min_conf]
        if any(b[3] >= big_h for b in boxes):
            kinds.append("full_cam")
        elif zone is not None and any(_inside(b, zone) for b in boxes):
            kinds.append("corner_cam")
        else:
            kinds.append("screen")
    return kinds


def smooth_runs(
    times: list[float], kinds: list[str], *, window: int = 9, min_s: float = 2.0, end: float | None = None
) -> list[dict[str, Any]]:
    """Majority-vote smoothing, then runs shorter than `min_s` merge into their neighbour."""
    if not kinds:
        return []
    half = window // 2
    sm = [Counter(kinds[max(0, i - half) : i + half + 1]).most_common(1)[0][0] for i in range(len(kinds))]
    runs: list[dict[str, Any]] = []
    for t, k in zip(times, sm, strict=True):
        if runs and runs[-1]["kind"] == k:
            continue
        if runs:
            runs[-1]["end"] = t
        runs.append({"start": t, "end": t, "kind": k})
    runs[-1]["end"] = end if end is not None else times[-1]
    merged: list[dict[str, Any]] = []
    for r in runs:
        if merged and (r["end"] - r["start"] < min_s or merged[-1]["kind"] == r["kind"]):
            merged[-1]["end"] = r["end"]
        else:
            merged.append(dict(r))
    if len(merged) > 1 and merged[0]["end"] - merged[0]["start"] < min_s:
        merged[1]["start"] = merged[0]["start"]
        merged.pop(0)
    return merged


def stage_layout(ctx: StageContext) -> dict[str, Any]:
    rows = [json.loads(line) for line in ctx.path("vision.jsonl").read_text().splitlines()]
    faces: list[tuple[float, Box]] = [
        (float(r["t"]), cast(Box, tuple(f[:4])))
        for r in rows
        for f in cast(list[list[float]], r.get("faces", []))
        if f[4] >= 0.6
    ]
    zone = facecam_zone(faces)
    kinds = classify_frames(rows, zone)
    times = [float(r["t"]) for r in rows]
    runs = smooth_runs(times, kinds, end=ctx.vod.duration_s)
    counts = Counter(kinds)
    _write_json(ctx.path("layout.json"), {"facecam": zone, "runs": runs, "frame_kinds": dict(counts)})
    return {"facecam": zone, "runs": len(runs), "frame_kinds": dict(counts)}


# ------------------------------------------------------------------ twitch (M3.1)


def stage_twitch(ctx: StageContext) -> dict[str, Any]:
    """Chat replay signals from a chat export file, and viewer clips + markers from Helix."""
    vod_id = ctx.params.get("twitch_vod")
    chat_path = ctx.params.get("chat_path")
    if not vod_id and not chat_path:
        raise StageSkipped("no Twitch VOD id or chat file given")
    out: dict[str, Any] = {"vod_id": vod_id, "chat": False, "clips": [], "markers": [], "warnings": [], "offset_s": 0.0}
    late, failed = 0.0, None
    if vod_id:
        try:
            out.update(_twitch_api(str(vod_id), out["warnings"]))
            late = _line_up(ctx, out)
        except Exception as err:  # noqa: BLE001 - the chat file doesn't need Twitch: it's kept, then this is reported
            failed = err
    if chat_path:
        from twitch.chat import chat_signals, parse_chat

        msgs = parse_chat(Path(str(chat_path)))
        if late:
            msgs = [replace(m, t=m.t + late) for m in msgs if 0 <= m.t + late <= ctx.vod.duration_s]
        _write_json(ctx.path("chat.json"), chat_signals(msgs, ctx.vod.duration_s))
        # the messages themselves, for chat-card callbacks in pass 6 (M5.4); kept on this Mac only
        rows = (json.dumps({"t": round(m.t, 2), "user": m.user, "text": m.text}, ensure_ascii=False) for m in msgs)
        tmp = ctx.path("chat_messages.jsonl.tmp")
        tmp.write_text("\n".join(rows) + ("\n" if msgs else ""))
        tmp.replace(ctx.path("chat_messages.jsonl"))
        out["chat"] = True
        out["chat_messages"] = len(msgs)
        ctx.progress(0.4, f"{len(msgs)} chat messages")
    if failed is not None:
        raise failed
    _write_json(ctx.path("twitch.json"), out)
    return {
        "chat": out["chat"],
        "clips": len(out["clips"]),
        "markers": len(out["markers"]),
        "warnings": out["warnings"],
    }


def _line_up(ctx: StageContext, out: dict[str, Any]) -> float:
    """Twitch counts from when the stream started, and OBS may have started before or after that. Puts clips and
    markers in this recording's own time, and returns how far they moved."""
    from twitch.helix import _ts, parse_duration  # pyright: ignore[reportPrivateUsage]

    from .recorded import behind, recording

    video: dict[str, Any] = out.get("video") or {}
    try:
        started, length = _ts(str(video["created_at"])).timestamp(), parse_duration(str(video["duration"]))
        modified = Path(ctx.vod.path).stat().st_mtime
    except (KeyError, ValueError, OSError):
        return 0.0
    end = ctx.vod.duration_s
    late = behind(recording(ctx.vod.path, modified, end), end, started, length)
    if late:
        for name, at in (("clips", "vod_offset"), ("markers", "t")):
            before: list[dict[str, Any]] = out.get(name) or []
            rows = [{**r, at: round(float(r[at]) + late, 2)} for r in before]
            out[name] = [r for r in rows if 0 <= float(r[at]) < end]
    out["offset_s"] = late
    return late


def _twitch_api(vod_id: str, warnings: list[str]) -> dict[str, Any]:
    from engine.settings import Settings
    from twitch.auth import Keychain, valid_token
    from twitch.helix import Helix, TwitchError

    from .paths import data_root

    client_id = str(Settings(data_root()).get()["twitch"]["client_id"])
    token = valid_token(client_id, Keychain()) if client_id else None
    if not token:
        warnings.append("Twitch isn't connected, so viewer clips and markers were skipped")
        return {}
    api = Helix(client_id, token)
    video = api.video(vod_id)
    res: dict[str, Any] = {
        "video": {k: video.get(k) for k in ("id", "title", "created_at", "duration", "user_login", "user_id")},
        "clips": api.clips_for_video(video),
    }
    try:
        res["markers"] = api.markers(vod_id)
    except TwitchError as e:  # markers are broadcaster-only
        warnings.append(f"stream markers unavailable: {e}")
    return res


# ------------------------------------------------------------------ context (M3.2)


def stage_context(ctx: StageContext) -> dict[str, Any]:
    """`context/timeline.json` (windows measured by code) and `context/segments.json` (labeled segments)."""
    from collections import Counter

    from context.label import label_segments
    from context.segments import segment_bounds, window_means
    from context.timeline import build_timeline

    from .view import IndexView

    view = IndexView(ctx.dir)
    window_s = float(ctx.params.get("context_window_s") or 20.0)
    timeline = build_timeline(view, window_s=window_s)
    out = ctx.path("context")
    out.mkdir(exist_ok=True)
    _write_json(out / "timeline.json", timeline)
    ctx.progress(0.1, "timeline")
    bounds = segment_bounds(view, timeline, window_means(view, window_s))
    result = label_segments(
        timeline, bounds, _context_router(ctx.params.get("ai_tiers")), progress=lambda f: ctx.progress(0.1 + 0.9 * f)
    )
    _write_json(out / "segments.json", result)
    tiers = Counter(str(sg["tier"]) for sg in result["segments"])
    return {
        "windows": len(timeline["windows"]),
        "segments": len(result["segments"]),
        "activities": len(result["activities"]),
        "tiers": dict(tiers),
    }


def _context_router(tiers: Any) -> Any:
    if not tiers:
        return None
    from ai.router import AIConfig, Router
    from ai.task import Tier

    known: dict[str, Tier] = {"tier1": "tier1", "tier2": "tier2", "tier3": "tier3"}
    order: list[Tier] = [known[t] for t in tiers if t in known]
    if not order:
        return None
    return Router(AIConfig(order=(*order, "tier0"), cache_path=data_root() / "ai_cache.sqlite"))
