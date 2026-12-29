# SegmentedControl

Two to four mutually exclusive options shown at once: aspect ratio, clip filter, resource mode (Background, Balanced, Fast).

- Provide `options` (`value`, `label`), `label` for screen readers, and `value` + `onChange` or `defaultValue`.
- Labels are one or two words; counts may follow the word ("Approved 3").
- More than four options, or options that need explanation: use a select menu in a Field instead.
