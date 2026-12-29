# RangeTimeline

A read-only mini timeline of the selected range and a little context around it, used in Polish to show exactly what will change.

- Provide `start`/`end` (seconds shown), `range` [in, out] from Resolve's In/Out or the marker, `lanes` (`name`, `items` with `id`, `start`, `end`, `label`), optional `playhead`, `selectedIds`, `onItemClick`, `tickStep`.
- The range is a `range-soft` band with solid `range` In/Out edges, matching Resolve's In/Out convention. Items outside it are dimmed and disabled: that's the scope lock, made visible.
- Clicking an item toggles it as a polish target (same as its Chip).
- It mirrors the IR, not Resolve's pixels. It is not an editor: no dragging, no trimming. Editing happens in Resolve.
- Lane order follows the track map: Video, Facecam, Zoom, Media, Captions, Graphics, SFX, Music. Hide empty lanes.
