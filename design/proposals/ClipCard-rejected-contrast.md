# Proposal: ClipCard rejected state keeps readable text

- Status: proposed (needs Nyika's call)
- Found by: the panel's axe check (M2.3), WCAG 2.1 AA `color-contrast`

## Problem

`.ca-clip.is-rejected { opacity: .55 }` dims the whole card. At 55% opacity the type badge and the
timecode range fall to about 3:1 on `bg-2` (they need 4.5:1). Rejected clips stay on screen to be
reviewed again, so their text is still content, not disabled UI.

## Proposal

- Dim only the thumbnail: `.ca-clip.is-rejected .ca-thumb { opacity: .45 }`.
- Keep title, range and signals at full opacity, but use `ink-muted` for the title.
- Show the state as a word: replace the type badge with `Badge tone="neutral" icon="x"` "Rejected".
  This also stops status being shown only by dimming.
- No new tokens or colour pairs: `ink-muted` on `bg-2` is already verified.

## Until decided

The panel port keeps the reference behaviour (opacity .55). The axe test excludes rejected clip cards
and points to this file.
