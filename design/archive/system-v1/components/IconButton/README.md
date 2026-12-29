# IconButton

Square icon-only button. `label` is required: it becomes `aria-label` and the tooltip.

- `variant`: none (ghost, default), `secondary`, or `primary` (the chat send button only).
- `active` marks a toggled state (an approved clip) with `signal-soft` and sets `aria-pressed`.
- `size`: `md` 28px, `sm` 24px in dense rows.
- Use only when the icon is unambiguous (send, close, settings, approve/reject). Otherwise use a text Button.
