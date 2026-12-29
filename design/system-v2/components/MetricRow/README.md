# MetricRow

For a style's page in Settings: one style-check measurement against the preset's references: the value, the reference range, and whether it's in range.

- Provide `label`, `value`, `min`/`max` (reference tolerance), optional `unit`, `scaleMin`/`scaleMax`.
- The bar shows the reference band (`line-strong`) and a marker (`ink` in range, `danger` out of range). The badge always says In range, Low or High, so color is never the only cue.
- Show the metrics that failed first, then the rest.
