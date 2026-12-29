# PresetCard

A saved style preset in the Presets list: format, how many references it learned from, how well recent output matches them.

- Provide `name`, `aspect` (`16:9`, `9:16`, `1:1`, `4:5`), `refs` (count), optional `learned` (short date), `score` (0–100 style match, omit until measured), `selected`, `onClick`.
- The aspect glyph is drawn to the real ratio. Never use a generic icon instead.
- Names are what the user called them. Don't append the aspect; the card shows it.
