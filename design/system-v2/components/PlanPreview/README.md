# PlanPreview

What a change will do, before it happens. Appears after the user asks for a change to a finished edit.

- Provide `ops` (`kind` for the icon, `label` in plain words, optional `detail`), `version`, `status`, and `onApply`, `onDiscard`, `onUndo`.
- `label` says the outcome, "Bigger captions". `detail` holds the numbers.
- After Apply the card stays, says "Applied as v2", and offers Undo. Every change is a new version.
