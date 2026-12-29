Content Automator is an on-device video editor for streamers. This system is its chat panel: a see-through grey panel with the chatbox at the bottom. It attaches to DaVinci Resolve when Resolve is open, and floats as a small window of its own when it isn't. You say what you want, it edits, you ask for changes. Everything else is a step away, in the plus menu or in Settings.

## Principles

- **Attached or free.** With Resolve open it's part of Resolve: full height, flush to its right edge, square corners, and it minimizes to a tab on that edge. With Resolve closed it's an ordinary small window: round, shorter, and put wherever you like. Same content in both.
- **A tool, not a phone.** Text starts at the left, rows are compact. Nothing is centered but the question in an empty panel.
- **The panel is the glass.** The window as a whole is see-through. Nothing inside it is glass of its own.
- **Chat at the bottom, always.** The Composer never moves.
- **Say it, don't set it.** If something can be said in the chat, it doesn't get a control on the main view.
- **The video is the color.** Grey panel, one mint accent, and the footage.
- **Speak up only when needed.** Connected, idle and fine are silent. Trouble gets one Banner above the Composer.

## Where everything lives

| It used to be | Now |
| --- | --- |
| New edit, three steps | The Composer |
| Footage step | The ContextStrip says what it will look through. Plus button, "Add footage", to be exact |
| Style step, Presets tab | The usual style is in Settings. The ContextStrip changes it for one edit |
| Reference videos | Plus button, "Copy a video's style" |
| Jobs tab | One WorkSteps line in the chat |
| Clips tab | Ask for clips; ClipCards appear in the reply |
| Polish tab | Ask for a change after an edit; a PlanPreview appears. Plus button, "Use the range in Resolve", limits it |
| Resolve connection badge | Settings. A Banner only when it's lost |
| More options, Fine-tune, More settings | Settings, "What edits include" |

## With and without Resolve

The same panel in both. Being closed is normal, not an error: no badge, no warning, no empty state.

| | Resolve open: attached | Resolve closed: free |
| --- | --- | --- |
| Where | On Resolve's right edge, moving with it | Anywhere. Drag it by the title bar |
| Size | Resolve's height, `panel-width` wide | `float-width` by `float-height` (420 by 560). Resize from any edge |
| Corners and shadow | None. A `line` on the left | `radius-window` and `shadow-window` |
| Getting it out of the way | Minimize to the edge, which leaves an EdgeTab | The window's own buttons |
| The finished edit's main button | "Open in Resolve" | "Play" |
| Plus button, third row | "Use the range in Resolve" | "Pick a part of this edit", once there is one |
| Several shorts done | "Your 2 shorts are open in Resolve." | "Your 2 shorts are ready in your Finished edits folder." |
| Resolve closes mid-edit | | It comes loose where it was, at the free size. One neutral Banner: "Resolve is closed. Your edit is saved as a video." |
| Theme | Dark | Follows the Mac |

While OBS is live, the working line says "Paused" and stops shimmering, under a neutral Banner: "Paused while you're live".

## With and without a style

- A style is optional. "No style" is the first choice in the ContextStrip and in Settings, and it means the edit just goes by what was said.
- With no style the editor says so once ("edited just the way you described it"), and the result has no match line.
- Questions are fine too. An answer is plain text with times, and offers one next step.

## Content

- Sentence case, no exclamation marks, no emoji. "You" is the user; the editor says "I".
- The editor says back what it understood before it works, then what it did after: "Done. Three moments fit, and I used the best one."
- Working lines say what a person would: "Finding where you lose to the bot". No internal names (index, segment, IR) anywhere.
- Buttons are verb first: "Open in Resolve", "Build 2 shorts", "Apply".
- Errors say what happened and what to do: "Can't reach Resolve. Open it, or I'll save a file instead."

## Glass

- `panel` is grey at 62% over whatever is behind the window, blurred by `glass-blur`. The markup is one empty `.ca-panel__glass` inside `.ca-panel`.
- What's behind is dimmed in dark and evened out in light (`glass-dim-dark`, `glass-lift-light`). Keep that: it's what holds text at 4.5:1 even over a white window.
- Inside the panel, surfaces are `fill`, a thin white or black wash, so the background keeps showing. Only menus are solid (`menu`).
- In the app, let the system do the blur. Open the window with `vibrancy: 'sidebar'` and a clear background in Electron, or `windowEffects` with a transparent window in Tauri, and set `data-window="vibrant"` on the root so the panel only adds its tint.
- Under Reduce Transparency the panel becomes `panel-solid`.

## Color

- `signal` (mint) is the only accent: the send button, the one main button, done, picked, connected. At most one filled button besides send.
- `range` (amber) is only the Resolve In and Out range. `danger` and `warn` always come with an icon and a word.
- `ink` for text, `ink-muted` for anything quieter. There is no third, fainter grey; it wouldn't stay readable on glass.
- Two themes. Over Resolve, always `dark`. Elsewhere, follow the Mac.

## Type

- Rubik, bundled in `fonts/` (SIL Open Font License), in three weights: 400 for everything, 500 for titles and buttons, 600 for rare emphasis.
- `display` is for the question and nothing else. `body` (14/20) does almost all the work.
- Times and durations are Rubik too, with tabular figures and no leading zeros: 0:58. `code` is for paths and logs.

## Shape and space

- Corners are small: buttons 8, messages and cards 10, the Composer 14. The free window 26, parallel to the Composer inside it. Attached, the panel has none.
- Everything stretches with the panel, from `panel-min` (320px) up.
- Rows are 32 to 40px tall. It sits next to a video editor, so it's compact.
- The editor's words sit straight on the panel. Yours sit in a full-width block, not a bubble on the right.

## Motion

- **Send** swaps its arrow for a stop square while working; the arrow leaves upward.
- **Your message** rises 8px into place. **The editor's words** fade in one after another, 24ms apart.
- **Working** is a sweep of light across one line of text. Each new step slides up to replace the last.
- **Moving between views** (edits, a chat, Settings) is an 8px slide from the right.
- **Minimizing** slides the panel off Resolve's edge and the tab in behind it. Clicking the tab reverses it.
- **The plus** turns into a close mark; its menu grows out of the button. **The Composer** grows upward as you type.
- Nothing else moves. Under Reduce Motion everything appears in its final state.

## Icons

- Rounded 1.75px strokes on a 24px grid, in the current text color. This is a stand-in set; ship Lucide under the same names.
- There is no logo. Don't draw one.

## Building with it

- Load `tokens.css` (with `fonts/` beside it), then `components/bundle.css`, then React 18 and `components/bundle.js`. Components are on `window.CA`; types are in `components/index.d.ts`.
- On a Design canvas, link the same three files after `support.js`, and bring `fonts/`.
- Add `is-attached` (and `is-minimized`) or `is-free` to `.ca-panel`. The app sizes and places the real window; the inline position in the mockup stands in for that.
- A panel is `.ca-panel` holding `.ca-panel__glass`, `.ca-panel__grip`, a PanelBar, one `.ca-panel__view`, and `.ca-panel__dock` with the ContextStrip and Composer.
- `Button`, `IconButton`, `Field`, `Toggle`, `Slider`, `Badge`, `Banner`, `Progress`, `MetricRow` and `VersionList` keep the props they had in the first system. `Composer`, `ChatMessage`, `PlanPreview`, `ClipCard` and `Chip` have new props.
