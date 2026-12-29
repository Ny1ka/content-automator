# IconButton

Icon-only button. `label` is required: it becomes `aria-label` and the tooltip.

- `variant`: none (ghost, default), `secondary`, or `primary` (the chat send button only).
- `active` marks a toggled state with `fill-hover` and sets `aria-pressed`.
- `size`: `md` 30px, `sm` 26px in rows.
- Use only when the icon is unambiguous (send, close, settings, approve/reject). Otherwise use a text Button.
