Content Automator is an on-device video editor that lives as a panel inside DaVinci Resolve Studio. It turns stream VODs into long-form videos and shorts in styles learned from reference videos, and lets the user polish any selected range by chat. The UI's job is to stay out of the way of the video, show exactly what the engine did and why, and never surprise the user.

## Principles

- **The video is the hero.** The panel sits beside Resolve's viewer and timeline. Keep it dark, neutral and quiet. Color is reserved for meaning: `signal` for the one action and for "done", `range` for the selected time range, `danger`/`warn` for problems.
- **Show the scope.** Every change is shown as a plan before it happens (PlanPreview), scoped to a visible range (RangeTimeline), and saved as a new version (VersionList). Nothing outside the range ever looks touched.
- **Explain every pick.** Detected clips show their evidence (chat spike, laughter, viewer clips). Style checks show measured numbers against the references. No unexplained scores.
- **Dense, not cramped.** The panel can be as narrow as `panel-min` (360px). Use the 4px grid, 28px controls, 13px body text. Fit one idea per row.
- **Local and honest.** Say "on this Mac" where it reassures (detection, polish). Never imply cloud processing, and never promise something the engine can't verify.

## Content

- Sentence case everywhere: tabs, buttons, titles, badges. No Title Case, no ALL CAPS, no exclamation marks, no emoji.
- Buttons are verb first, two or three words: "Build in Resolve", "Apply as v4", "Re-learn", "Open in Resolve". The primary button names its result ("Build 2", not "Submit").
- Address the user as "you", the tool's chat voice as "Editor". The editor speaks briefly and concretely: "Two changes, both inside the range. Nothing else in the short moves."
- Use Resolve's own words for Resolve things: timeline, In and Out points, markers, render, Media Pool. Use ours only for ours: preset, polish, style check, references, job.
- Errors say what happened and what to do next, in plain words: "Can't reach DaVinci Resolve. Open Resolve Studio 21.1 or later, or keep going headless." Never show stack traces in the panel; link to the job log.
- Numbers: timecodes in `timecode` style (`HH:MM:SS:FF` on Resolve timelines, `MM:SS` for durations), units always shown ("1.25×", "−18 dB", "6 min left").
- Clip titles are hooks written the way a viewer would describe the moment: "Guesses Peru from one bollard".

## Color

- Two themes: `dark` (default; the Resolve panel always uses it) and `light` (for the standalone app later). Set `data-theme` on the root; never hard-code a hex value in components — always a token.
- Surfaces step up in lightness: `bg-0` (inputs, timeline well) < `bg-1` (panel) < `bg-2` (cards) < `bg-3` (controls at rest) < `bg-4` (hover). Separate surfaces with `line` hairlines, not shadows.
- Text: `ink` for primary, `ink-muted` for secondary, `ink-faint` for placeholders and lane labels (not on `bg-4`). All three meet 4.5:1 on every surface in both themes.
- `signal` is the only accent: the primary button, the active tab rule, selected items, success. Text on a `signal` fill is `on-signal`, never white.
- `range` is used only for the selected time range (Polish band, In/Out timecodes, range badge). It mirrors Resolve's In/Out convention. It is never a button or a status.
- `danger` and `warn` always come with an icon and a word. Success (`signal`, teal) and danger (`danger`, coral) differ along the blue–orange axis, so they stay distinct for red-green color blindness.
- `video` and `on-video` are fixed for thumbnails in both themes.
- Keyboard focus is a solid 2px `focus` ring with a 2px offset, at least 3:1 on every surface.

## Type

- One system sans stack (`--font-sans`: SF Pro on macOS, Segoe UI Variable on Windows) and one mono (`--font-mono`: SF Mono). No web fonts to download; this keeps the plugin light and native.
- Styles: `display` 22/28 (one headline number per view), `title` 15/20, `heading` 13/18 semibold, `body` 13/20, `caption` 12/16, `label` 11/14 (lane labels and stage labels only), `timecode` 12/16 mono, `code` 12/18 mono.
- All timecodes, durations, scores and IR ids use the mono styles with tabular figures.
- Two weights carry hierarchy: 400 and 600 (500 for controls and labels). Never bold mid-sentence.

## Spacing and layout

- 4px grid: `space-1` 4, `space-2` 8, `space-3` 12, `space-4` 16, `space-5` 20, `space-6` 24, `space-8` 32.
- Panel structure, top to bottom: PanelHeader (40px, never scrolls), Tabs (Jobs, Clips, Presets, Polish), then the screen body with `space-3` side gutters and `space-4` between sections. Polish pins the Composer to the bottom.
- Cards pad `space-3`; list cards stack at `space-2`. Control heights: `control-sm` 24, `control-md` 28 (default), `control-lg` 36 (tabs, composer, first-run).
- Every screen must work at `panel-min` (360px) and stretch gracefully to 600px+. Beyond ~600px, cap content at 560px and center it rather than stretching rows.

## Shape and elevation

- Radii: `radius-sm` 4 (chips, timeline items, thumbnails), `radius-md` 6 (buttons, inputs, banners), `radius-lg` 10 (cards, chat bubbles, popovers), `radius-full` (badges, toggles, progress).
- Only floating things (menus, popovers, toasts) get `shadow-pop`. Everything else is flat with `line` borders.
- No gradients, no glows, no colored left-border cards, no glassmorphism.

## Iconography

- Stroke icons on a 24px grid at 1.75px stroke, drawn in `currentColor`: 16px in controls, 14px in chips, 12px in badges. The bundle's `Icon` set is a hand-drawn stand-in. In production use Lucide (ISC license) at the same stroke and sizes, keeping these names: check, x, plus, play, pause, send, undo, clock, alert, info, sliders, film, search, zoom, type, sfx, image, music, scissors, lock, layers, chat, refresh, trash, contrast, list, download, messages, laugh, flag.
- Edit item kinds have fixed icons: zoom → zoom, caption → type, media insert → image, SFX → sfx, music → music, cut → scissors, effect → contrast, range → flag.
- No logo exists yet. Set the product name in `heading` type; don't draw a mark.

## Motion

- Functional only: hover and press `dur-fast` (120ms), selection and panels `dur-base` (180ms), always `ease-standard`.
- Progress bars and spinners are the only looping motion. Under `prefers-reduced-motion: reduce` every transition and loop stops and components rest in their final state.
- Never animate timeline items or chat text in.

## States

- Hover: `bg-3` → `bg-4`, ghost → `bg-3`. Pressed and selected: `signal-soft` fill with a `signal` border. Disabled: 45% opacity and `not-allowed`.
- Loading: spinner in place of the button icon with `aria-busy`; long work becomes a job with a Progress bar, never a blocking spinner.
- Locked (outside the polish range): 50% opacity, a lock icon, not clickable.
- Empty: EmptyState teaches the next step in Resolve's terms ("Set In and Out points…").
- Offline: PanelHeader shows "Resolve not found" in `danger` with Retry; jobs that can run headless keep going.

## Components

- Shell and navigation: PanelHeader, Tabs, SegmentedControl.
- Actions: Button, IconButton.
- Forms: Field (with TextField, TextArea), Toggle, Slider.
- Status: Badge (and StatusBadge), Progress, Banner, EmptyState.
- Editing: Chip, Timecode, RangeTimeline.
- Cards: JobRow (with Stages), ClipCard (with Thumb), PresetCard.
- Polish: ChatMessage, Composer, PlanPreview, VersionList.
- Quality: MetricRow, StyleScore.
- Screens (layout references, not exports): ScreenJobs, ScreenClips, ScreenPresets, ScreenPolish.

## Building with this system

- Load `project/tokens.css` then `project/components/bundle.css`; components in `project/components/bundle.js` attach to `window.CA` and need React 18 on the page. Prop types are in `project/components/index.d.ts`.
- The production panel (a DaVinci Resolve Workflow Integration plugin, React + TypeScript) re-implements these components as typed modules with the same names, props, `ca-` class names and CSS variables. Copy `tokens.css` and `bundle.css` into the panel, and generate `tokens.css` from `tokens.json` in the build so values live in one place.
- Each component's README lists what the consumer provides and its do's and don'ts; the Screen mockups fix the layout of each tab.
