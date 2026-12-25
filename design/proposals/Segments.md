# Segments view (M3.4): mockup and decisions

§7.10 lists Segments as a screen with no mockup, so here is one: `mockups/Segments.html`
(screenshot `mockups/screens/Segments.png`). It is built only from `design/system` components.

Decided (Claude, per the checkpoint policy; Nyika reviews in the final test):

- **Where:** inside Clips, a `SegmentedControl` "View: Clips | Segments" at the top of the tab. Clips keeps
  the Detect Clips review exactly as in `ScreenClips`.
- **VOD:** the one from the latest Detect Clips run, else the most recent indexed VOD. "Change VOD"
  lists indexed VODs, as the empty Clips state already does.
- **Sources:** a second `SegmentedControl`: Detected, Markers, Timestamps, Find. It fits in 360 px.
  Timestamps shows a `TextArea` and "Use timestamps"; Find shows a `TextField` and "Find".
- **Rows:** a card per segment with the title, the activity as a neutral `Badge` (text, not color),
  the `timecode` range and length, a preset `SegmentedControl` (Long-form, 9:16, 1:1, default
  Long-form), and a verb-first "Build". After building, the row shows a "Building" badge and the
  banner links to Jobs.
- **No new component.** A segment row is a card composed from existing parts, so no proposal is
  needed. If it gets reused (for example in Presets), promote it to `SegmentRow` then.
