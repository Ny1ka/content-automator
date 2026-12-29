# ADR 0041: One panel window, owned by the Mac app

**Status:** accepted, 2026-12-29 (phase 8, milestone 1)

## Context

The chat UI is one panel that sits on DaVinci Resolve's right edge while Resolve is open, and is a small
window of its own when it isn't (`docs/CHAT_UI_SPEC.md` §7 and §10). Resolve can't hold another app's
window in its layout, and its scripting API doesn't give its window's position. A plugin window closes with
Resolve, so it can't become the free one.

## Spike

`panel/src-tauri/examples/follow_probe.rs`, `follow_state.rs` and `follow_watch.rs`, against a stand-in app
(`CA_FOLLOW_OWNER`) on macOS 26.5 with one display. Resolve itself wasn't open.

| Question | Result |
| --- | --- |
| Does the window list need permission? | No. Frames, owners, layers and order come without Screen Recording. Window *titles* would need it, so we don't read them |
| Cost of a look | 1.2 ms for one window by id, 5.5 ms for all of them (debug build) |
| Lag while the window moves 200 pt in 1 s | At most 6 pt behind |
| Lag while it grows 150 pt in 0.8 s | At most 11 pt, over 8 pt twice in 90 steps |
| Minimized, hidden, full screen, another app in front, a dialog under the panel | All follow Resolve |

## Decision

1. **The Mac app owns the panel in both modes.** It is one window and one page, which is only moved, sized and
   restyled. The chat, the scroll and a half-typed message survive because nothing is recreated.
2. **It follows by polling Resolve's window**, 150 ms at rest and every frame while it moves. Mouse events in
   other apps wake it at once (macOS asks no permission for those, only for keys).
3. **Order:** while Resolve or the panel is in front, the panel floats, so clicking Resolve never covers it
   for a frame. When any other app is in front, or one of Resolve's dialogs is under the panel, it goes
   back to sitting directly on Resolve's window.
4. **Which window:** the largest normal one Resolve has. Titles aren't readable, so with two Resolve windows
   it can't know which has the timeline; it keeps the one it picked while that stays at least half the size.
5. **The plugin only hands over.** It runs `open -b com.contentautomator.menubar`, waits for the app to write
   `shell.json` in the data folder, and quits. Only a file newer than the request counts. Without the Mac app, or
   with one too old to write that file, the plugin shows the panel in a window of its own at the screen's right
   edge. If the app answers late, that window closes once nothing is half-typed in it.
6. **The glass is the system's** (`NSVisualEffectView`, sidebar, always active), cut to the corners by a mask.
   The page adds only its tint. This needs Tauri's `macos-private-api` for the clear web view, which rules out the
   Mac App Store. We ship a `.pkg`, so that costs nothing.
7. **The menu-bar popover is gone.** The icon opens the panel. "I'm streaming", Open at login and Quit are in
   its right-click menu.

## Consequences

- `objc2`, `objc2-app-kit`, `objc2-foundation` and `block2` are direct dependencies now. Tauri already
  brought them in.
- Following needs a person's eye over real Resolve: see `docs/HUMAN_TEST_PLAN.md`.
- On Windows the panel is a plain window for now.
