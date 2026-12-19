"""Mechanical (non-LLM) silence-cutting per the VOD Highlight Cutter spec, §2-3/6-7.

DEVIATION from the spec as literally written: §2 describes the audio-energy
pass as ground truth that gates whether a transcript gap becomes a cut. In
practice that gated on amplitude, not speech — game audio/music playing under
a pause kept transcript-confirmed silences from ever clearing -40dB, so real
"streamer isn't talking" gaps were being rejected wholesale (13 cuts instead
of the expected much-higher count). Per explicit correction: the streamer
talking is what defines a highlight-worthy moment, not ambient loudness, so
transcript word-gaps are now the PRIMARY signal and are accepted on their own.
The audio-energy pass is downgraded to an optional boundary-refinement nudge
(snap the pad anchor to the energy-silence edge when one overlaps and
disagrees by more than `boundary_tolerance`) — it can no longer veto a cut.

Content-level (LLM) cutting from spec §4 is NOT implemented here — this module
only does the mechanical layer (§2, §3, §6, §7). §4 belongs with Layer 2
(analysis/), which already exists separately and would emit its own
content_cut candidates to be merged with this module's keep_ranges upstream of
Resolve, not inside this module.

TWO PAUSE MODES (`pause_mode`):

  "silence" (default, unchanged) — the behavior described above and scored by
      the existing evals. Only gaps >= gap_threshold (2.0s) are considered,
      each is padded generously, and the whole gap is removed. Built for
      "cut the dead air out of a VOD".

  "tighten" (opt-in) — pause *compression* rather than dead-air removal, for
      a full-length YouTube edit where the point is pacing, not length. Every
      short-to-medium word gap is squeezed to a fixed small pad; long gaps are
      left completely alone because at that length a pause is a deliberate
      beat, not slack. Nothing about "silence" mode changes when this is on,
      and it is never selected by default.
"""
import bisect
from dataclasses import dataclass, field

from transcription.silence import detect_silences, detect_voice_silences
from transcription.types import Silence

# Judgment calls — all taken directly from the spec's stated defaults, not
# re-guessed. Flagging because these are exactly the "your taste, not mine"
# knobs the spec calls out:
GAP_THRESHOLD = 2.0          # spec §2: min transcript word-gap to even consider a cut
BOUNDARY_TOLERANCE = 0.3     # spec §2: disagreement with audio-energy beyond this snaps to audio-energy
TRAILING_PAD = 1.0           # spec §3: silence kept after the last word, default of the 0.8-1.2s range
LEADING_PAD = 0.4            # spec §3: silence kept before the next word, default of the 0.3-0.5s range
MIN_PAD = 0.2                # spec §3: floor when padding gets scaled down for a short gap
MIN_CUT = 1.5                # spec §3: don't bother cutting if less than this much is actually removed
MIN_KEEP = 1.0                # spec §6: reject/merge keep-ranges shorter than this (flicker-cut guard)
ENERGY_NOISE_DB = -40.0      # spec §2: "-40dB floor" for the audio-energy ground-truth pass
ENERGY_MIN_DURATION = 2.0    # spec §2: "sustained for 2s"
MAX_REMOVED_FRACTION = 0.40  # spec §7: flag rather than silently accept if more than this is cut

# --- pause_mode="tighten" knobs (all overridable from build_keep_ranges_cli) ---
# These are the requested thresholds, not re-derived ones:
TIGHTEN_MIN_GAP = 0.4        # gaps shorter than this are natural speech rhythm — left alone
TIGHTEN_MAX_GAP = 2.5        # gaps this long or longer are intentional beats — kept in full
TIGHTEN_PAD = 0.1            # silence kept on each side of a compressed gap (0.2s total)
# Deliberately an order of magnitude below the silence-mode floors: a compressed
# 0.4s gap only removes 0.2s, and the kept run between two compressed gaps can be
# a single short word. The silence-mode floors (1.5s/1.0s) would merge every one
# of these trims away and the mode would be a no-op.
TIGHTEN_MIN_CUT = 0.05
TIGHTEN_MIN_KEEP = 0.1
# Sustained voice-band sound this long inside a gap blocks compression — the gap
# isn't empty, it just has no *words* in it (laughter, reactions, "ohhhh").
TIGHTEN_VOICE_RUN = 0.25


@dataclass
class CutCandidate:
    gap_start: float   # last_word.end
    gap_end: float     # next_word.start
    audio_start: float
    audio_end: float


def _flatten_words(transcript_segments, window_start: float, window_end: float) -> list[dict]:
    words = []
    for seg in transcript_segments:
        for w in seg.get("words", []):
            if w["end"] <= window_start or w["start"] >= window_end:
                continue
            words.append(w)
    words.sort(key=lambda w: w["start"])
    return words


def _find_overlapping_silence(gap_start: float, gap_end: float, silences: list[Silence]) -> Silence | None:
    best = None
    best_overlap = 0.0
    for s in silences:
        overlap = min(gap_end, s["end"]) - max(gap_start, s["start"])
        if overlap > best_overlap:
            best_overlap = overlap
            best = s
    return best if best_overlap > 0 else None


def _reconcile_anchor(word_boundary: float, audio_boundary: float, tolerance: float) -> float:
    return audio_boundary if abs(audio_boundary - word_boundary) > tolerance else word_boundary


def build_keep_ranges(
    transcript_segments: list[dict],
    vod_path: str,
    window_start: float,
    window_end: float,
    fps: float,
    gap_threshold: float = GAP_THRESHOLD,
    boundary_tolerance: float = BOUNDARY_TOLERANCE,
    trailing_pad: float = TRAILING_PAD,
    leading_pad: float = LEADING_PAD,
    min_pad: float = MIN_PAD,
    min_cut: float | None = None,
    min_keep: float | None = None,
    energy_silences: list[Silence] | None = None,
    pause_mode: str = "silence",
    tighten_min_gap: float = TIGHTEN_MIN_GAP,
    tighten_max_gap: float = TIGHTEN_MAX_GAP,
    tighten_pad: float = TIGHTEN_PAD,
    tighten_voice_run: float = TIGHTEN_VOICE_RUN,
    dead_air_gap: float | None = None,
    voice_silences: list[Silence] | None = None,
    voice_guard: bool = True,
) -> dict:
    if pause_mode not in ("silence", "tighten"):
        raise ValueError(f"pause_mode must be 'silence' or 'tighten', got {pause_mode!r}")

    if min_cut is None:
        min_cut = TIGHTEN_MIN_CUT if pause_mode == "tighten" else MIN_CUT
    if min_keep is None:
        min_keep = TIGHTEN_MIN_KEEP if pause_mode == "tighten" else MIN_KEEP

    words = _flatten_words(transcript_segments, window_start, window_end)

    if pause_mode == "tighten":
        if voice_guard and voice_silences is None:
            voice_silences = detect_voice_silences(vod_path)
        accepted_cuts, diagnostics = _cuts_tighten_mode(
            words,
            voice_silences if voice_guard else None,
            min_gap=tighten_min_gap,
            max_gap=tighten_max_gap,
            pad=tighten_pad,
            min_cut=min_cut,
            voice_run=tighten_voice_run,
            dead_air_gap=dead_air_gap,
            trailing_pad=trailing_pad,
            leading_pad=leading_pad,
        )
    else:
        if energy_silences is None:
            energy_silences = detect_silences(vod_path, noise_db=ENERGY_NOISE_DB, min_duration=ENERGY_MIN_DURATION)
        energy_silences = [s for s in energy_silences if s["end"] > window_start and s["start"] < window_end]
        accepted_cuts, diagnostics = _cuts_silence_mode(
            words,
            energy_silences,
            gap_threshold=gap_threshold,
            boundary_tolerance=boundary_tolerance,
            trailing_pad=trailing_pad,
            leading_pad=leading_pad,
            min_pad=min_pad,
            min_cut=min_cut,
        )

    accepted_cuts.sort()

    keep_ranges = []
    cursor = window_start
    for cut_out, cut_in in accepted_cuts:
        if cut_out > cursor:
            keep_ranges.append({"start": round(cursor, 3), "end": round(cut_out, 3)})
        cursor = max(cursor, cut_in)
    if window_end > cursor:
        keep_ranges.append({"start": round(cursor, 3), "end": round(window_end, 3)})

    keep_ranges = _merge_short_ranges(keep_ranges, min_keep)
    _validate(keep_ranges, window_start, window_end)

    diagnostics["cuts_applied"] = len(accepted_cuts)
    diagnostics["pause_mode"] = pause_mode
    diagnostics["removed_sec"] = round(sum(b - a for a, b in accepted_cuts), 3)

    result = {
        "source_file": vod_path,
        "fps": fps,
        "keep_ranges": keep_ranges,
        "flagged_for_review": [],
        "_diagnostics": diagnostics,
    }
    # Only tagged when the opt-in mode is used, so a default-mode decision
    # file stays byte-identical to what this module produced before.
    if pause_mode != "silence":
        result["pause_mode"] = pause_mode
    return result


def _cuts_silence_mode(
    words: list[dict],
    energy_silences: list[Silence],
    gap_threshold: float,
    boundary_tolerance: float,
    trailing_pad: float,
    leading_pad: float,
    min_pad: float,
    min_cut: float,
) -> tuple[list[tuple[float, float]], dict]:
    """Original dead-air removal (spec §2/§3). Behavior unchanged."""
    accepted_cuts: list[tuple[float, float]] = []
    too_short_after_padding: list[dict] = []

    for i in range(len(words) - 1):
        last_word, next_word = words[i], words[i + 1]
        gap = next_word["start"] - last_word["end"]
        if gap < gap_threshold:
            continue

        # Audio-energy is a refinement, not a gate: a transcript gap is
        # cuttable on its own (the streamer isn't talking), regardless of
        # whether game audio/music keeps the track above the energy floor.
        silence = _find_overlapping_silence(last_word["end"], next_word["start"], energy_silences)
        if silence is not None:
            anchor_out = _reconcile_anchor(last_word["end"], silence["start"], boundary_tolerance)
            anchor_in = _reconcile_anchor(next_word["start"], silence["end"], boundary_tolerance)
        else:
            anchor_out = last_word["end"]
            anchor_in = next_word["start"]

        cut_out = anchor_out + trailing_pad
        cut_in = anchor_in - leading_pad
        available = anchor_in - anchor_out

        if cut_in <= cut_out:
            # padding would overlap or exceed the gap — scale both pads down proportionally
            if available <= 2 * min_pad:
                too_short_after_padding.append({"start": round(anchor_out, 3), "end": round(anchor_in, 3)})
                continue  # not even enough room for the floor padding on both sides
            scale = (available - 2 * min_pad) / (trailing_pad + leading_pad) if (trailing_pad + leading_pad) > 0 else 0
            scaled_trailing = min_pad + trailing_pad * scale
            scaled_leading = min_pad + leading_pad * scale
            cut_out = anchor_out + scaled_trailing
            cut_in = anchor_in - scaled_leading

        if cut_in - cut_out < min_cut:
            too_short_after_padding.append({"start": round(anchor_out, 3), "end": round(anchor_in, 3)})
            continue

        accepted_cuts.append((cut_out, cut_in))

    return accepted_cuts, {"too_short_after_padding": too_short_after_padding}


def _cuts_tighten_mode(
    words: list[dict],
    voice_silences: list[Silence] | None,
    min_gap: float,
    max_gap: float,
    pad: float,
    min_cut: float,
    voice_run: float,
    dead_air_gap: float | None = None,
    trailing_pad: float = TRAILING_PAD,
    leading_pad: float = LEADING_PAD,
) -> tuple[list[tuple[float, float]], dict]:
    """Compress mid-length word gaps to a fixed `2 * pad` and leave the rest alone.

    No audio-energy anchor reconciliation here (unlike silence mode): the
    whole point is an exact, predictable squeeze measured from the word
    boundaries themselves, so nudging the anchors would make the resulting
    pause length inconsistent from cut to cut — which is audible as uneven
    pacing in a way a single long dead-air cut is not.
    """
    voice_starts = None
    if voice_silences is not None:
        voice_silences = sorted(voice_silences, key=lambda s: s["start"])
        voice_starts = [s["start"] for s in voice_silences]

    accepted_cuts: list[tuple[float, float]] = []
    blocked_by_voice: list[dict] = []
    beats_kept: list[dict] = []
    dead_air_cuts: list[dict] = []
    below_min_cut = 0

    for i in range(len(words) - 1):
        gap_start, gap_end = words[i]["end"], words[i + 1]["start"]
        gap = gap_end - gap_start

        if gap < min_gap:
            continue  # natural speech rhythm, leave alone

        is_dead_air = dead_air_gap is not None and gap >= dead_air_gap
        if gap >= max_gap and not is_dead_air:
            beats_kept.append({"start": round(gap_start, 3), "end": round(gap_end, 3), "gap": round(gap, 3)})
            continue  # intentional beat, keep in full

        # The voice guard applies to dead-air cuts too, not just compressions:
        # a 10s "gap" with someone laughing through it is not dead air, and
        # removing it would be a worse mistake than leaving a long pause in.
        if voice_silences is not None:
            sound = _longest_sound_run(gap_start, gap_end, voice_silences, voice_starts)
            if sound >= voice_run:
                blocked_by_voice.append({
                    "start": round(gap_start, 3),
                    "end": round(gap_end, 3),
                    "gap": round(gap, 3),
                    "sound_run": round(sound, 3),
                })
                continue  # not empty — laughter/reaction lives here

        if is_dead_air:
            # Padded like silence mode rather than squeezed to `pad`: at this
            # length the cut is removing a stretch of nothing, and landing
            # hard on the words either side of it sounds clipped.
            cut_out = gap_start + trailing_pad
            cut_in = gap_end - leading_pad
        else:
            cut_out = gap_start + pad
            cut_in = gap_end - pad

        if cut_in - cut_out < min_cut:
            below_min_cut += 1
            continue

        accepted_cuts.append((cut_out, cut_in))
        if is_dead_air:
            dead_air_cuts.append({"start": round(gap_start, 3), "end": round(gap_end, 3), "gap": round(gap, 3)})

    return accepted_cuts, {
        "pause_trims": len(accepted_cuts) - len(dead_air_cuts),
        "dead_air_cuts": dead_air_cuts,
        "beats_kept": beats_kept,
        "blocked_by_voice": blocked_by_voice,
        "below_min_cut": below_min_cut,
        "voice_guard": voice_silences is not None,
    }


def _longest_sound_run(
    gap_start: float,
    gap_end: float,
    silences: list[Silence],
    starts: list[float],
) -> float:
    """Longest contiguous stretch inside [gap_start, gap_end] not covered by `silences`.

    "Sustained" rather than "any" sound on purpose: a single ffmpeg analysis
    frame poking above the threshold is noise in the measurement, whereas a
    quarter-second of continuous voice-band sound is a person.
    """
    i = max(bisect.bisect_right(starts, gap_start) - 1, 0)
    cursor = gap_start
    longest = 0.0
    while i < len(silences) and silences[i]["start"] < gap_end:
        s = silences[i]
        if s["end"] > gap_start:
            longest = max(longest, min(s["start"], gap_end) - cursor)
            cursor = max(cursor, min(s["end"], gap_end))
        i += 1
    return max(longest, gap_end - cursor)


def _merge_short_ranges(keep_ranges: list[dict], min_keep: float) -> list[dict]:
    if not keep_ranges:
        return keep_ranges
    merged = [dict(keep_ranges[0])]
    for r in keep_ranges[1:]:
        if r["end"] - r["start"] < min_keep:
            merged[-1]["end"] = r["end"]  # absorb the short range into the previous one (undoes the cut before it)
        else:
            merged.append(dict(r))
    if merged[-1]["end"] - merged[-1]["start"] < min_keep and len(merged) > 1:
        last = merged.pop()
        merged[-1]["end"] = last["end"]
    return merged


def _validate(keep_ranges: list[dict], window_start: float, window_end: float) -> None:
    prev_end = window_start
    for r in keep_ranges:
        if r["end"] <= r["start"]:
            raise ValueError(f"invalid range: {r}")
        if r["start"] < prev_end:
            raise ValueError(f"ranges overlap or are out of order: {r} after end={prev_end}")
        prev_end = r["end"]

    total = window_end - window_start
    kept = sum(r["end"] - r["start"] for r in keep_ranges)
    removed_fraction = 1 - (kept / total) if total > 0 else 0
    if removed_fraction > MAX_REMOVED_FRACTION:
        print(
            f"[keep_ranges] WARNING: removed {removed_fraction:.0%} of the window "
            f"(> {MAX_REMOVED_FRACTION:.0%} threshold) — thresholds may be too aggressive, sanity check before using"
        )
