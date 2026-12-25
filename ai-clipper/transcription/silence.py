import re
import subprocess

from .types import Silence

SILENCE_START_RE = re.compile(r"silence_start:\s*([0-9.]+)")
SILENCE_END_RE = re.compile(r"silence_end:\s*([0-9.]+)")

# Judgment call, tuned against a real 2h8m stream VOD on 2026-07-21: -30dB
# noise floor held up fine (confirmed by ear), but 1.5s min duration caught
# ordinary speech pauses instead of real dead air (568 silences, median 2.35s,
# 379 under 3s). Raised to 6s so only genuine dead-air stretches (the
# streamer confirmed 5 real ones in the 10-30s range) get flagged. Revisit if
# a future VOD has meaningfully different pacing.
DEFAULT_NOISE_DB = -30
DEFAULT_MIN_DURATION = 6.0

# --- Voice-band activity pass (opt-in; used by the pause-tightening mode in
# cutting/keep_ranges.py) ---
#
# Why this exists separately from detect_silences(): the transcript only knows
# about *words*, so laughter, "ooooh", a sharp inhale, or a reaction noise all
# sit inside what looks like an empty word-gap. Compressing those gaps would
# cut the reaction off mid-laugh. This pass answers "was a human making noise
# in this gap?" at a granularity fine enough for sub-second gaps.
#
# Two differences from the coarse pass:
#   1. min_duration is ~0.1s, not 2-6s — a 0.4s gap can't be judged by a
#      detector whose smallest unit is 2s.
#   2. The audio is bandpassed to the voice range first. This VOD (and the
#      rest of this streamer's) has a single mixed stereo track with game
#      audio and music under everything, which is exactly what defeated the
#      raw -40dB pass in keep_ranges.py's docstring. Filtering to 200-3000Hz
#      cuts music bass and most game SFX while keeping speech/laughter, so the
#      threshold is reacting to a person rather than to the mix.
VOICE_HIGHPASS_HZ = 200.0
VOICE_LOWPASS_HZ = 3000.0
VOICE_NOISE_DB = -34.0
VOICE_MIN_SILENCE = 0.1


def detect_voice_silences(
    vod_path: str,
    noise_db: float = VOICE_NOISE_DB,
    min_duration: float = VOICE_MIN_SILENCE,
    highpass_hz: float = VOICE_HIGHPASS_HZ,
    lowpass_hz: float = VOICE_LOWPASS_HZ,
    audio_stream: int = 0,
) -> list[Silence]:
    """Fine-grained silence intervals over a voice-bandpassed copy of the audio.

    Returns the *silent* intervals (same shape as detect_silences). Anything
    not covered by a returned interval is voice-band sound. `audio_stream` is
    the index among the file's audio streams, for VODs recorded with a
    separate mic track (OBS multi-track) — stream 0 is the only one present
    on a standard single-track Twitch/OBS export.
    """
    af = f"highpass=f={highpass_hz},lowpass=f={lowpass_hz},silencedetect=noise={noise_db}dB:d={min_duration}"
    proc = subprocess.run(
        ["ffmpeg", "-i", vod_path, "-map", f"0:a:{audio_stream}", "-af", af, "-f", "null", "-"],
        capture_output=True, text=True,
    )
    return _parse_silencedetect(proc.stderr)


def detect_silences(
    vod_path: str,
    noise_db: float = DEFAULT_NOISE_DB,
    min_duration: float = DEFAULT_MIN_DURATION,
) -> list[Silence]:
    proc = subprocess.run(
        [
            "ffmpeg", "-i", vod_path, "-vn", "-af",  # -vn: audio only (same result, no video decode)
            f"silencedetect=noise={noise_db}dB:d={min_duration}",
            "-f", "null", "-",
        ],
        capture_output=True, text=True,
    )
    return _parse_silencedetect(proc.stderr)


def _parse_silencedetect(log: str) -> list[Silence]:
    silences: list[Silence] = []
    pending_start: float | None = None
    for line in log.splitlines():
        start_match = SILENCE_START_RE.search(line)
        if start_match:
            pending_start = float(start_match.group(1))
            continue
        end_match = SILENCE_END_RE.search(line)
        if end_match and pending_start is not None:
            silences.append({"start": pending_start, "end": float(end_match.group(1))})
            pending_start = None

    return silences
