# ADR 0003: Reading In/Out and markers; mapping IR items to timeline items (spike b, §6.2-3)

- Status: **accepted** (measured headless 2026-12-19). One human check remains: what survives a manual trim.
- Probe: `ai-clipper/spikes/resolve_probe.py` (steps `b_mark_in_out_and_markers`, `mapping_item_ids`), `--read-current`

## Evidence

- `Timeline.GetMarkInOut()` returns **absolute** record frames: start frame 86400, set 86520/86700, read
  back `{'video': {'in': 86520, 'out': 86700}, 'audio': {...}}`.
- `Timeline.AddMarker(200, …, duration 90, customData "req_001")`: `GetMarkers()` keys are
  **relative** to the timeline start (`200`). Name, note, duration and customData all round-trip, and
  `GetMarkerByCustomData` works.
- Item markers with `customData = clip_0000…` were written on all 3 items.
- **`DuplicateTimeline`: item `GetUniqueId()` values change; item `customData` markers survive.**

## Decision

- **Range source:** `GetMarkInOut()['video']` (absolute) minus `GetStartFrame()`, normalized once inside
  `resolve_api/`. Duration markers with notes are the batch-review source (frame relative).
- **Mapping:** sidecar `v{n}.map.json` keyed by (track, record range, source path, source in/out) → IR id,
  plus a `customData` item marker carrying the IR id. That marker is what follows an item through
  duplication and moves. Unique ids are **not** stored (they don't survive duplication).
- Polish patches a `DuplicateTimeline` copy and re-identifies items by customData.

## Pending

A human check (Phase 6): trim and move items by hand, then `--read-current`, to record which keys survive
manual edits.
