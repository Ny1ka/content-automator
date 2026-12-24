# ADR 0037: OpenTimelineIO export

- Status: accepted (2026-12-23). M7.3 of the master prompt.
- Code: `ai-clipper/compile/otio.py`, `engine export otio`, `MediaPool.import_timeline_file`.
- Tests: `ai-clipper/tests/test_compile_otio.py`. Its last test imports the export into real Resolve.

## Context

Free Resolve has no scripting API, and Premiere isn't supported yet (UXP comes later). Both can import
OpenTimelineIO. So an edit built from the same IR can reach them as a file. The `opentimelineio` wheel
(0.18.1) is 3.4 MB, with no network and no model.

## Decision

**What goes in.** `compile_otio(ir, out, work_dir=…)` writes one timeline:

| Tracks | What |
| --- | --- |
| V1–V2 | the cut |
| V3 | inserts |
| V4 | captions, as alpha ProRes cards (ADR 0005) |
| A1 | V1's audio |
| A2 | sound effects |
| A3 | music |

Also:
- Slots become red markers.
- Overlapping items go on extra lanes ("A2 (2)") rather than being dropped.
- Source ranges use each source's own rate. The timeline starts at frame 0.

**The picture is baked when it has to be.** OTIO has no standard for crops, transforms or keyframed zooms.
A vertical short needs all three. When an edit has any zoom, crop, placement or facecam, the FFmpeg compiler
renders the picture alone to `<timeline>_picture.mp4` on V1. That picture covers the layout, zooms and
V1/V2 colour, from the same IR.

These stay separate tracks, so they can still be edited:
- captions;
- inserts;
- every audio clip.

`bake=False` exports the raw cut instead. The flat cut of `m45_new/c0_truth` left every clip to crop and
position by hand. Baked, it leaves only two volume notes.

**Everything else is listed for a person.** This covers:
- gains;
- non-picture effects;
- insert sizes;
- missing files.

Each goes into `metadata["content_automator"]` and into `OtioResult.manual`, which the CLI prints as a
"redo by hand" list.

**The export is one folder.** `Renders/<job>/<timeline>_otio/` holds `<timeline>.otio` and `media/`:
- **Media:** symlinks to every file it uses, or copies with `--copy-media` (to move it to another
  machine). The references point into `media/`.
- **Names:** plain ASCII.
- **Missing files:** keep their original path and are listed to relink.

Re-exporting clears the old links, never real files.

## What the Resolve spike found (Studio 21.0.3, headless)

- **`ImportTimelineFromFile` with `importSourceClips: True` looks for media only in the .otio's folder.**
  It searches that folder recursively and ignores absolute paths outside it.
  - A clip outside that folder made the import return None. One example: a sound effect in Application
    Support.
  - A folder with a big tree under it blocked the call while Resolve walked it. In the spike, that tree
    was an unpacked installer.
  - Putting the media in `media/` next to the file fixed both.
- **Encoded parentheses break the import.** A URL like `RANKING%20STREAMERS%28pre-edit%29.mp4` fails;
  the same path unencoded works. Plain `%20` alone works. So the media names are made safe, and no URL
  needs encoding.
- **With `importSourceClips: False`, clips come in offline**, at the right frames but with no media pool
  item. Pre-importing into a bin and passing `sourceClipsFolders: [bin]` links them. The engine's own
  import (`import_timeline_file(path, name=, media=)`) does that. It doesn't depend on where the file sits.
- **Checked against real Resolve:**
  - the real export of `m45_new/c0_truth` imports both ways, with 51 of 51 items linked and V1 at 0–2802;
  - the test's flat cut lands frame-exact on V1 and V4.

## Consequences

- Free Resolve users import the `.otio` from its folder with File › Import › Timeline.
- **Not verified here:**
  - the free Resolve app;
  - Premiere's OTIO import (Premiere isn't installed).

  Both are in `docs/HUMAN_TEST_PLAN.md`.
- **Not built yet:**
  - a panel button for the export (the panel runs only in Studio, which has the native build). The menu-bar
    app is the natural place.
  - an FCP XML route for Premiere versions without OTIO import. OTIO's adapters can write one later.
