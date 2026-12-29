# Field

Label + control + hint or error. Wraps `TextField`, `TextArea`, `Slider`, `SegmentedControl` or a select.

- Provide `id` (matching the control's `id`), `label`, and optionally `hint` or `error`. An error replaces the hint and is announced (`role="alert"`).
- Labels are nouns in sentence case, no colons. Hints say what's allowed, not what the field is.
- `TextField` takes `mono` for timecodes, paths and IDs, and `invalid` to mark errors.
- Inputs sit on `bg-0` with a `line-strong` border; focus turns the border `signal` and shows the focus ring.
