# Progress

A 4px bar for downloads in Settings and first run. In the chat, use `WorkSteps`. Determinate when `value` (0–100) is known, indeterminate otherwise.

- Provide `label` (the current stage, as a gerund: "Transcribing"), `value`, and `detail` (ETA or percent; mono).
- `tone="danger"` for a failed stage; keep the last value so the user sees where it stopped.
- Show the ETA once it's stable (after ~10% of a stage); before that, show nothing rather than a jumping number.
- Indeterminate motion stops under Reduce Motion (static 35% bar).
