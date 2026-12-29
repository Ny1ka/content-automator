# PlanPreview

What a polish request will do, in plain language, before anything touches the timeline. The trust surface of the product.

- Provide `ops` (`verb`: Remove, Set, Add, Swap, Trim, Extend, Regenerate, Mute; `target`: item ids and the change, mono; `detail`: plain-language consequence), `range`, `version` (the new timeline version), optional `warning` (ripple, drift), `status` (`pending` default, `applied`), `onApply`, `onDiscard`.
- Every op names its target. If an op would touch anything outside the range, it can't appear here; the engine must reject it first.
- Ripple and other side effects always get the `warning` line.
- Apply creates a new timeline version; the footer says which one.
