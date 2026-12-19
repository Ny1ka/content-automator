"""Build a keep_ranges decision JSON for one VOD window, per the mechanical
(non-LLM) silence-cutting spec in cutting/keep_ranges.py.

    python -m cli.build_keep_ranges_cli <vod_path> <transcript_json> <start_sec> <end_sec> <output_json>

Caches the fine-grained audio-energy silence pass (-40dB/2s) to
eval/cache/energy_silences_<vod_hash>.json since it's a full-VOD ffmpeg decode
pass and re-running it per segment/window would be wasteful.

--pause-mode tighten switches to pause *compression* (see cutting/keep_ranges.py)
and uses a voice-bandpassed activity pass instead, cached the same way.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cutting.keep_ranges import (  # noqa: E402
    TIGHTEN_MAX_GAP,
    TIGHTEN_MIN_GAP,
    TIGHTEN_PAD,
    TIGHTEN_VOICE_RUN,
    build_keep_ranges,
)
from transcription.silence import (  # noqa: E402
    VOICE_HIGHPASS_HZ,
    VOICE_LOWPASS_HZ,
    VOICE_MIN_SILENCE,
    VOICE_NOISE_DB,
    detect_silences,
    detect_voice_silences,
)

CACHE_DIR = Path(__file__).resolve().parent.parent / "eval" / "cache"


def _energy_cache_path(vod_path: str) -> Path:
    key = hashlib.sha256(vod_path.encode()).hexdigest()[:16]
    return CACHE_DIR / f"energy_silences_{key}.json"


def get_energy_silences(vod_path: str) -> list[dict]:
    cache_path = _energy_cache_path(vod_path)
    if cache_path.exists():
        print(f"[build_keep_ranges_cli] using cached energy silences: {cache_path}")
        return json.loads(cache_path.read_text())
    print("[build_keep_ranges_cli] running fine-grained audio-energy pass (-40dB/2.0s)... this decodes the full VOD")
    silences = detect_silences(vod_path, noise_db=-40.0, min_duration=2.0)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(silences, indent=2))
    print(f"[build_keep_ranges_cli] cached {len(silences)} energy silences to {cache_path}")
    return silences


def get_voice_silences(
    vod_path: str,
    noise_db: float,
    min_silence: float,
    highpass_hz: float,
    lowpass_hz: float,
    audio_stream: int,
) -> list[dict]:
    """Cached voice-band activity pass. The detection parameters are part of
    the cache key — retuning the threshold has to invalidate the cache, or
    you'd silently keep scoring gaps against the old one."""
    params = f"{vod_path}:{noise_db}:{min_silence}:{highpass_hz}:{lowpass_hz}:{audio_stream}"
    key = hashlib.sha256(params.encode()).hexdigest()[:16]
    cache_path = CACHE_DIR / f"voice_silences_{key}.json"
    if cache_path.exists():
        print(f"[build_keep_ranges_cli] using cached voice-activity pass: {cache_path}")
        return json.loads(cache_path.read_text())
    print(
        f"[build_keep_ranges_cli] running voice-band activity pass "
        f"({highpass_hz:.0f}-{lowpass_hz:.0f}Hz, {noise_db}dB/{min_silence}s)... this decodes the full VOD"
    )
    silences = detect_voice_silences(
        vod_path, noise_db=noise_db, min_duration=min_silence,
        highpass_hz=highpass_hz, lowpass_hz=lowpass_hz, audio_stream=audio_stream,
    )
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(silences, indent=2))
    print(f"[build_keep_ranges_cli] cached {len(silences)} voice-band silences to {cache_path}")
    return silences


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("vod_path", type=lambda p: str(Path(p).resolve()))
    parser.add_argument("transcript_json")
    parser.add_argument("start_sec", type=float)
    parser.add_argument("end_sec", type=float)
    parser.add_argument("output_json")
    parser.add_argument("--fps", type=float, default=None, help="defaults to probing the VOD with ffprobe")

    g = parser.add_argument_group(
        "pause tightening (opt-in)",
        "Only used with --pause-mode tighten. Default mode and its output are unchanged.",
    )
    g.add_argument(
        "--pause-mode", choices=["silence", "tighten"], default="silence",
        help="silence (default) = remove dead air; tighten = compress short/medium pauses and keep long beats",
    )
    g.add_argument("--tighten-min-gap", type=float, default=TIGHTEN_MIN_GAP, help=f"gaps below this are left alone (default {TIGHTEN_MIN_GAP})")
    g.add_argument("--tighten-max-gap", type=float, default=TIGHTEN_MAX_GAP, help=f"gaps at/above this are kept in full as intentional beats (default {TIGHTEN_MAX_GAP})")
    g.add_argument("--tighten-pad", type=float, default=TIGHTEN_PAD, help=f"silence kept each side of a compressed gap; total pause = 2x this (default {TIGHTEN_PAD})")
    g.add_argument(
        "--dead-air-gap", type=float, default=None,
        help="OFF by default. Gaps at/above this are cut out (padded) instead of kept as beats — "
             "an escape hatch for genuinely dead stretches, since the beat rule otherwise keeps "
             "every gap over --tighten-max-gap in full. Try 8-10 if the edit still drags.",
    )
    g.add_argument("--min-cut", type=float, default=None, help="don't bother cutting less than this (mode-specific default)")
    g.add_argument("--min-keep", type=float, default=None, help="merge away keep-ranges shorter than this (mode-specific default)")
    g.add_argument("--no-voice-guard", action="store_true", help="compress gaps even when the voice track has sound in them (NOT recommended — this is what protects laughter and reactions)")
    g.add_argument("--voice-run", type=float, default=TIGHTEN_VOICE_RUN, help=f"sustained voice-band sound this long in a gap blocks compression (default {TIGHTEN_VOICE_RUN})")
    g.add_argument("--voice-noise-db", type=float, default=VOICE_NOISE_DB, help=f"voice-band silence threshold in dB (default {VOICE_NOISE_DB})")
    g.add_argument("--voice-min-silence", type=float, default=VOICE_MIN_SILENCE, help=f"shortest silence the voice pass resolves (default {VOICE_MIN_SILENCE})")
    g.add_argument("--voice-highpass", type=float, default=VOICE_HIGHPASS_HZ, help=f"voice band low edge in Hz (default {VOICE_HIGHPASS_HZ})")
    g.add_argument("--voice-lowpass", type=float, default=VOICE_LOWPASS_HZ, help=f"voice band high edge in Hz (default {VOICE_LOWPASS_HZ})")
    g.add_argument("--audio-stream", type=int, default=0, help="which audio stream holds the voice, for multi-track recordings (default 0)")
    args = parser.parse_args()

    transcript = json.loads(Path(args.transcript_json).read_text())
    fps = args.fps or _probe_fps(args.vod_path)

    energy_silences = None
    voice_silences = None
    voice_guard = not args.no_voice_guard
    if args.pause_mode == "tighten":
        if voice_guard:
            voice_silences = get_voice_silences(
                args.vod_path, args.voice_noise_db, args.voice_min_silence,
                args.voice_highpass, args.voice_lowpass, args.audio_stream,
            )
    else:
        energy_silences = get_energy_silences(args.vod_path)

    result = build_keep_ranges(
        transcript["segments"],
        args.vod_path,
        args.start_sec,
        args.end_sec,
        fps=fps,
        min_cut=args.min_cut,
        min_keep=args.min_keep,
        energy_silences=energy_silences,
        pause_mode=args.pause_mode,
        tighten_min_gap=args.tighten_min_gap,
        tighten_max_gap=args.tighten_max_gap,
        tighten_pad=args.tighten_pad,
        tighten_voice_run=args.voice_run,
        dead_air_gap=args.dead_air_gap,
        voice_silences=voice_silences,
        voice_guard=voice_guard,
    )

    diagnostics = result.pop("_diagnostics")
    if args.pause_mode == "tighten":
        # build_decision_cli reads these to write the trim/beat counts into the
        # report. Attached only in tighten mode so default-mode output keeps
        # exactly the keys it always had.
        result["diagnostics"] = diagnostics
    print(f"[build_keep_ranges_cli] {diagnostics['cuts_applied']} cuts applied")
    if args.pause_mode == "tighten":
        print(
            f"[build_keep_ranges_cli] tighten: {diagnostics['pause_trims']} pauses trimmed "
            f"({diagnostics['removed_sec']:.1f}s removed), "
            f"{len(diagnostics['beats_kept'])} long gaps kept as beats, "
            f"{len(diagnostics['blocked_by_voice'])} gaps blocked by voice activity"
            + (f", {len(diagnostics['dead_air_cuts'])} dead-air stretches cut" if diagnostics["dead_air_cuts"] else "")
        )
        if not diagnostics["voice_guard"]:
            print("[build_keep_ranges_cli] WARNING: voice guard disabled — laughter and reactions in word gaps will be compressed")
    elif diagnostics["too_short_after_padding"]:
        print(f"[build_keep_ranges_cli] {len(diagnostics['too_short_after_padding'])} gaps were too short to cut after padding (left as KEEP):")
        for g_ in diagnostics["too_short_after_padding"]:
            print(f"    {g_['start']:.2f}-{g_['end']:.2f}s")

    kept = sum(r["end"] - r["start"] for r in result["keep_ranges"])
    total = args.end_sec - args.start_sec
    print(f"[build_keep_ranges_cli] kept {kept:.1f}s of {total:.1f}s ({kept / total:.1%}), {len(result['keep_ranges'])} ranges")

    Path(args.output_json).write_text(json.dumps(result, indent=2))
    print(f"[build_keep_ranges_cli] wrote {args.output_json}")


def _probe_fps(vod_path: str) -> float:
    import subprocess

    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0", vod_path],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    num, den = out.split("/")
    return float(num) / float(den)


if __name__ == "__main__":
    main()
