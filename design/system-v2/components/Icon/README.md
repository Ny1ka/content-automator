# Icon

Stroke icons at 1.75px on a 24px grid, drawn in `currentColor`. Render at 16px in controls, 14px in chips and small buttons, 12px in badges and signal lists.

- Provide `name` (see `CA.ICON_NAMES`) and, only when the icon stands alone without text, a `label` for screen readers.
- Color comes from the parent's `color`: `ink-muted` at rest, `ink` on hover, `signal`/`danger`/`warn` only when the icon carries that status.
- Do not use icons as decoration in headings or empty paragraphs. Every status icon sits next to a word.
- Production: swap this stand-in set for Lucide (ISC license) at the same 1.75 stroke and sizes; keep the same names where Lucide has them.
