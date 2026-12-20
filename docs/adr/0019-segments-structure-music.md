# ADR 0019: Segments mode, structure (pass 2) and music (pass 8) (M3.4)

- Status: accepted (2026-12-20)
- Code: `ai-clipper/engine/segments.py`, `passes/{structure,music,beats}.py`, `passes/layout.py` ("full"),
  `compile/ffmpeg.py` (music mix, chunked renders), `compile/resolve.py` (A3), `styles/builtin/longform_16x9/`,
  `panel/src/clips/Segments*`

## Decisions

- **Segments have four sources and one shape:** `{id, start, end, title, activity, source}`.
  - **Detected:** the merged activities from ADR 0017. The title is the game, else the longest
    segment's title.
  - **Markers:** Twitch stream markers. Each one runs to the next marker or to the end. Stretches under
    60 s are skipped.
  - **Timestamps:** pasted chapter lines in YouTube style (`0:00 Intro`, `[12:30] - Ranked`,
    `1:05:12 R6`). Times past the end of the VOD are dropped.
  - **Find:** a description ranked against the 20 s context windows by tf-idf word overlap (speech
    plus on-screen text), smoothed over ±2 windows, then grown to its enclosing segment.
- **Find runs in code; there is no model call.** On the ranking VOD, "door dash wrapped" and
  "duke versus toast fight" return the right segment first. A model only helps with paraphrases.
  That waits for the M3.5 eval: an embedding search would need a new model, which Nyika must approve.
- **Long-form uses the build path shorts use.** `longform_16x9` is a style pack:
  - 1920×1080 60 fps, layout `full`
  - rare zooms: loud spikes only, ≤ 1.5/min, ≥ 20 s apart
  - no captions and no SFX
  - drops `break`/`setup` stretches of 20 s or more
  - music at −24 dB with −10 dB ducking

  It isn't a `default_preset` choice (that stays shorts-only); `build.submit` accepts it. Builds
  take `title` and `kind`. `kind` (a clip type or segment activity) picks the music mood.
- **Pass 2 (structure)** runs after trim and before layout, and edits only V1:
  - Long-form: subtract the dropped activity ranges, then repack the clips end to end.
  - Shorts (`hook_first`, off in the built-in packs): a cold open. The transcript line the label's
    hook came from plays first, up to `hook_max_s`, then the clip from its start. No matching line
    means no cold open.
- **Pass 8 (music):**
  - Tracks come from `<Library>/music/**`. Moods come from a sidecar `<track>.json` `{"mood": …}`,
    else from words in the filename.
  - The pack maps the clip type to the moods it wants. Matching tracks are preferred, then untagged
    ones. The pick is a stable hash of the deliverable name, so re-builds keep the same track.
  - The bed loops back to back over the whole edit: fade-in on the first loop, fade-out on the last.
  - One `DuckParams` effect on A3 is keyed on A1.
  - No library, or no matching track: no music. That isn't an error, and it is logged.
- **Beat sync is opt-in (`music.beat_sync`, off by default).**
  - The beat tracker is in-house numpy: an onset-flux envelope, autocorrelation tempo with a
    log-Gaussian prior at 120 BPM, and a phase pick. It needs no new dependency (librosa pulls numba
    and llvmlite, about 80 MB).
  - Cuts may only move *later*, by ≤ `max_shift_frames`. The extra frames come from the pause trim
    already removed, so no speech is cut and none repeats.
  - On a synthetic 128 BPM click track the median period is within 1.5 hops.
- **FFmpeg:**
  - The music is mixed as `atrim → afade → volume → adelay`. Beds go into one `amix`. The voice is
    `asplit` into a `sidechaincompress` key (ratio = |duck_db|, clamped to 2–20), then loudnorm.
  - **Edits with more than 40 V1 clips render in chunks.** Each part has no music and no loudnorm,
    with PCM audio. Parts are cut at V1 boundaries that no other item spans. A concat-demuxer pass
    copies the video and mixes, ducks and normalizes the whole audio once. One giant filter graph
    for a 2-hour edit would hit FFmpeg's input and graph limits and couldn't be retried part by part.
  - Live result: a forced 4-part chunked render of the 6.3 min segment matched the one-pass render.
    Both came out at 1920×1080 60 fps, 378.9 s, −14.2 LUFS; the chunked one took 128 s versus 110 s.
- **Resolve:**
  - Beds go on A3 in bin `Music`. Source frames are converted to the file's own rate. The out point
    is floored, so a bed never lengthens the timeline; at most one source frame is lost, under the
    fade-out.
  - Gain, fades and ducking have no scripting API. They're reported as warnings that tell the user to
    use the A3 fader and Fairlight's sidechain. They're never silently dropped.
  - Live, in spike project `content-automator-spike-m34`: 10 beds tiled A3 with no gaps, ending
    2 frames before the video.

## Consequences

- Long-form edits of any length are possible from the panel or `engine build --preset longform_16x9`.
- Music is entirely local. Built-in packs ship none, and the user's library supplies it. The test
  track was a synthetic tone, labelled as such.
- Hook-first and beat sync exist but are off until Phase 4's learned styles turn them on per pack.
