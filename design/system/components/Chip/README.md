# Chip

One edit item (a zoom, caption cards, a media insert, an SFX hit, music, a cut, an effect) or the selected range, used as a target in Polish.

- Provide `kind` (`zoom`, `caption`, `media`, `sfx`, `music`, `cut`, `effect`, `clip`, `range`) or `icon`, the item's short name as children, and optional `meta` (scale, count, dB; mono).
- Clickable when `onClick` is given: `selected` narrows the polish request to that item (`signal-soft` + `signal` border, `aria-pressed`).
- `locked` marks items outside the selected range: dimmed with a lock icon, not clickable.
- Names come from the IR id or the asset ("shocked cat"), never from internal paths.
