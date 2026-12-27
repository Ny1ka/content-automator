# New edit: mockup and decisions

Nyika's flow (2026-12-26): "download the tool, open it up, drop in my reference videos, then give it my
footage, give it a bit of guidance with words of how I want to edit the video, and then it edits my video
in the style. It should not be complicated." Every step existed, but across four tabs. This screen puts
them on one: `mockups/NewEdit.html`, screenshot `mockups/screens/NewEdit.png`.

## Where

- **First tab, and the default:** "New edit", before Jobs, Clips, Presets and Polish. That holds in the
  Resolve panel and in the menu-bar app's window.
- **The popover:** its main button becomes "New edit" (it was "Index a VOD"). It opens the window on
  this tab.
- **The other tabs stay** for review and fine control: Clips for picking among many, Presets for editing
  values, Polish for range edits. Nothing here needs them.

## The three steps

1. **Style.**
   - Saved styles are listed as `PresetCard`s; pick one.
   - Or drop reference videos, or paste links. They're listed as files, with a "Save the style as" name
     (a suggestion you can edit). The style is learned as part of the edit, then kept in Presets.
   - One or two similar videos, or many clips of one creator. The learner already handles both.
2. **Footage.** Drop a video or choose a file. If it's already indexed, it says so ("Indexed").
3. **How should it be edited?** A plain text box.
   - As you type, the guidance is read back as chips under "Understood": format, length, which part,
     style changes. A wrong reading gets fixed by rewording, before a 20-minute run, not after it.
   - Empty guidance is fine: it uses the style's format and picks the best moment.

"Edit video" (primary, verb-first) starts one job. "More options" (folded) holds how many edits, the
format, Resolve or file, and media inserts.

## Running and done

- **Running:** one job, with plain-language stages: Learn the style (only for new references), Read the
  footage, Find {the part}, Edit, Check it matches the style. It also shows in Jobs and the menu bar, and
  the window can close.
- **Done:**
  - **The result:** the edit as a 9:16 or 16:9 thumbnail, its title, the stream timecodes, and a
    `StyleScore` for the style match.
  - **Actions:** Play, Open in Resolve (when connected), Show in Finder.
  - **Other moments:** when the guidance matched more than one, the editor says so and offers them as
    buttons. It never asks before starting: it picks the strongest match, then offers the others.
  - **Changes:** a `Composer` for whole-edit changes in words ("make it shorter", "no zoom at the
    start"). Each change is a new version, through the Polish engine with the whole edit as its range.

## How guidance is read (engine)

It's the same two-step approach as Polish (ADR 0032): grammar first, then at most one on-device model
call for what's left.

| Part | Examples | Becomes |
|---|---|---|
| Format | "short", "TikTok", "long-form", "YouTube video", "square" | the preset (or its aspect twin) |
| Length | "60-second", "under a minute", "about 10 minutes" | target length |
| Which part | "where I lose to the bot", "the Door Dash part" | segments `find` (long-form) or a clip query (shorts) |
| How many | "3 shorts", "the best two moments" | number of edits |
| Style changes | "big captions", "no music", "more zooms", "no memes" | polish ops on the plan before it renders |

New engine pieces:
- **`edit.understand`:** an RPC, fast and with no job, that returns the chips.
- **The `edit` job:** learn if needed, index, find, then build with the overrides, check, and return the
  alternatives.

## New component

The drop zone has no design-system component; see `DropZone.md`. Everything else is an existing
component: `PresetCard`, `TextArea`, `Chip`, `Progress`, `Stages`, `Thumb`, `StyleScore`, `ChatMessage`,
`Composer`, `Button`, `Banner`.

## Footage from a folder (2026-12-26, Nyika)

Nyika wants New edit to "pull from multiple VODs": pick a folder and let it find the right video.

- **Footage step:** the drop zone takes videos or a folder. Its actions are Choose file, Choose folder
  (menu-bar app and Resolve) and a path field. Under it is one button, "Use your recordings folder (…)",
  for the folder set in Settings.
- **The list:** a chosen folder shows as "Movies · 12 videos · 4 indexed", with Clear. The newest four
  rows show, each removable, with "Show all 12" and "Add a video" below.
- **The caption** says how many new videos it will read first.
- **Alternatives** name the video they're in: "Use 2026-12-20 stream.mp4 at 48:12 instead".

