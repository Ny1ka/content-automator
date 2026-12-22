# A simpler panel: main actions first, fine settings folded away (Phase 5)

**Status: built (2026-12-22) after Nyika's note that the panel looked complex. Review at CHECKPOINT 5.**

Nyika: "All major features should be accessible, but I shouldn't be overwhelmed by the UI out of the
gate (maybe put some finer adjustment settings in hidden menus, put major actions first, etc.)"

## What changed

| Screen | Before | After |
|---|---|---|
| Jobs | Every index row listed 9 engine stages, even queued and finished jobs | Running and failed jobs show 4 plain steps (Prepare, Listen, Watch, Understand), and the line under them says what's happening ("Finding cuts"). Queued and finished jobs are one line plus their actions, as the JobRow README already asked |
| Presets | 3,300 px at 360 px wide. The style check listed every metric, every slider was open, and the learned values came before the main actions | 1. Style check: the score with only the out-of-range metrics, and "All N measurements" folded. 2. References and Learn style (the main actions). 3. "What it learned", folded. 4. **What it does**: 5 on/off switches. 5. **Fine-tune**, folded: the name, zoom size and speed, caption look, pauses, transitions, loudness |
| Settings | 7 sections. AI models came first, then a key field for Twitch | Folders (VODs, renders, media library), While you're live, Media, Twitch. The Client ID field appears only after you click Connect. **More settings**, folded: AI models, speed, presets folder, cloud key, storage |

About half the scrolling at 360 px. Everything is still one click away, and nothing was removed.

## New component: `Disclosure`

`panel/src/ui/Disclosure.tsx` takes `title`, `hint?`, `defaultOpen?` and `children`. It's built on native
`<details>`/`<summary>`:
- **Accessibility:** the open/closed state is announced, and Enter and Space work with no script.
- **Look:**
  - the title uses the same `heading` style as a SettingsSection;
  - the hint is a muted caption that stays visible when closed, so you know what's inside;
  - a chevron turns 90° on open (`--dur-fast`), with no motion under Reduce Motion;
  - existing tokens only.

**Proposed for `design/system`:** add Disclosure to the system, with this rule: *fold settings most
people never change, never actions, and never status.*

## Rules this follows (for future screens)

- **Main action first.** Each screen opens with what you came to do: index, review, learn, build.
- **On/off before amounts.** Switches stay in view. Sliders and segmented controls for amounts go under
  "Fine-tune".
- **Show what's wrong; fold what's fine.** Out-of-range metrics, failures and warnings are never folded.
- **Ask for setup at the moment it's needed.** The Twitch Client ID, source keys and model downloads
  appear only when you turn the feature on.
- **A folded section says what it holds** in its hint, so nothing is hidden by surprise.

## Not changed (yet)

- **Clips** was already compact: one card per moment, with review keys.
- **The tabs** (Jobs, Clips, Presets, Polish) stay. A guided "make shorts from this VOD" flow that indexes,
  detects and opens Clips in one go would cut a step. That's a candidate for Phase 6, together with Polish.
