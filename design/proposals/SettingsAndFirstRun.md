# Settings and first-run (M2.4, for CHECKPOINT 2a)

**Status: approved by Nyika at CHECKPOINT 2a (2026-12-19), with the defaults below. Built in M2.5 (ADR 0014).**

**Replaced in phase 8.** Settings are pages now (ADR 0048), and first run is the first chat (ADR 0051). Kept as a record.

Static mockups of the two screens §7.10 lists as unmocked. They're built only from `design/system`
(tokens.css, bundle.css, bundle.js). Open them in a browser, no server needed:

- `mockups/Settings.html` (screenshot: `mockups/screens/Settings.png`)
- `mockups/FirstRun.html` (screenshot: `mockups/screens/FirstRun.png`)

`mockups/vendor/` holds React 18.3.1 UMD (MIT), the version `bundle.js` expects as `window.React`.
`mockups/mock.css` only lays the frames side by side and stands in for the proposed pieces below.

## Settings

A full-height sheet opened from the header's sliders button. It replaces the tabs, and Back returns
to the tab you were on. Changes apply at once; there's no Save button. Sections, top to bottom:

1. **AI models:** numbered in the order the router tries them (Rules, Apple on-device, Qwen3.5 2B,
   Cloud), each with a status line and an on/off switch. Rules can't be turned off. Cloud stays "Off"
   until a key is set.
2. **Resources:** Background / Balanced / Fast, with one line saying what the choice does, and
   "Pause while I'm live" (pauses jobs while OBS is streaming or recording).
3. **Folders:** VODs, media library, renders. Each has a read-only path and a Choose button that opens
   the macOS folder picker.
4. **Twitch:** connect or disconnect. It says that clip detection still works without it.
5. **Media sources:** Wikimedia Commons, Pexels, Freesound. Each is off by default and carries a
   one-line license note.
6. **Cloud key:** a "Never required" banner, then a switch that's off by default. The key field appears
   only when the switch is on, and the key is stored in the macOS Keychain.
7. **Storage:** cache sizes (the real numbers on this Mac today), plus "Clear 1.1 GB". It says what
   clearing doesn't touch: VODs, renders and Resolve projects.

## First run

Shown once, in place of the tabs. Three steps with a step counter (the existing `Stages` component),
then a preset to start from. Buttons are `control-lg`.

1. **Resolve:** shows the connected version and the open project. When Resolve isn't found, it explains
   the scripting setting and offers "Check again" or "Keep going headless".
2. **Folders:** the same fields as Settings. The VODs folder shows how many recordings it found.
3. **On-device model:** says first whether the Apple model is available. Qwen3.5 2B is offered at
   2.4 GB (1.6 GB of model weights plus the 0.8 GB runtime, ADR 0007): a one-time download that stays
   on this Mac. "Skip for now" is always offered. While it downloads, it shows progress and a time
   left, and "Continue in background" moves on (the download shows up in Jobs).
4. **First preset:** pick a built-in preset (Shorts 9:16 or 1:1), learn one from videos, or import one.

## Proposed additions to the system (needed to build these)

- **`chevron-left` icon and `PanelHeader` `onBack`.** When set, PanelHeader shows a Back IconButton
  before the title and hides the connection badge. The mockup fakes this with a mirrored
  chevron-right.
- **`SettingRow`** (`label`, `hint?`, `control`): the label and muted hint on the left, the control on
  the right; rows inside a `ca-card` are separated by `line` hairlines. Its label names the control
  through `aria-labelledby`, so **`Toggle` gains a `labelledBy` prop**. Today a Toggle without
  `label` has no accessible name, and one with `label` repeats the row's text and crowds 360 px.
- **`SettingsSection`** (`title`, `hint?`, children): a `heading` plus an optional caption above the
  card. It could stay a plain layout class instead of a component.

These use only existing tokens and existing colour pairs.

## Questions for Nyika (answered: use the defaults)

1. **Tier order:** is a fixed order with on/off switches enough for now, or do you want the order
   itself to be editable (drag or move up/down)? The mockup shows a fixed order.
2. **First run:** the spec says "3 short steps" and also lists the preset step. I made the preset step
   the payoff after the 3 steps rather than step 4. Is that OK?
3. **Media sources:** Commons, Pexels and Freesound to start? A GIF source waits until its terms are
   checked (§7.6).
4. **Render presets** (§7.11): leave them out of Settings until Phase 3, when render settings live in
   presets?
