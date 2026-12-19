# ADR 0003: Reading In/Out and markers; mapping IR items to timeline items (spikes b, §6.2-3)

- Status: **proposed**. API surface confirmed from the installed docs; behavior pending a live run.
- Date: 2026-12-19 · Probe: `ai-clipper/spikes/resolve_probe.py` (steps `b_mark_in_out_and_markers`, `mapping_item_ids`), `--read-current`

## Context

Polish reads a range from the user's In/Out points or from duration markers with notes. Patching and
drift detection need a stable link from each IR item (`clip_…`, `cap_…`) to its Resolve timeline item.

## Evidence (installed `README.txt`, Resolve 21.0.3 docs)

- `Timeline.GetMarkInOut()` returns `{'video': {'in','out'}, 'audio': {...}}`; there are also
  `SetMarkInOut`/`ClearMarkInOut`.
- `Timeline.GetMarkers()` returns `{frameId: {color, duration, note, name, customData}}`. Also present:
  `GetMarkerByCustomData`, `UpdateMarkerCustomData`, `DeleteMarkerByCustomData`. A marker `frameId` is
  relative to the timeline start. `01_cut_segments.py` already found that some installs need
  `GetStartFrame()` added. The probe records both.
- `TimelineItem` has `GetUniqueId`, `AddMarker(..., customData)`, `GetSourceStartFrame/EndFrame`,
  `GetStart/GetEnd`. `Timeline.DuplicateTimeline(name)` exists, which supports "patch on a duplicated
  timeline".

The probe measures: the in/out frame base (absolute vs. relative), round-trip of a marker note, whether
item `customData` markers and unique ids **survive `DuplicateTimeline`**, and what survives a manual
trim (human step).

## Decision (proposed)

- **The range source** is `GetMarkInOut()['video']`, falling back to duration markers. Frames are
  normalized against `GetStartFrame()` once, inside `resolve_api/`.
- **Mapping:** a sidecar map `edits/<job>/<deliverable>/v{n}.map.json` keyed by (track, record range,
  source path, source in/out) → IR id. That is the primary key, because it is computable without Resolve.
  Item markers with `customData = <ir id>` are the secondary key, for drift detection after the user
  moves items. If the probe shows unique ids survive duplication, store them too as a fast path.
- Drift is checked against the sidecar. A mismatch triggers reconcile or a fresh version (§7.7).

## Pending

The live run, plus a human check: trim one item by hand, re-run `--read-current`, and see which keys
still match.
