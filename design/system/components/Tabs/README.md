# Tabs

The panel's primary navigation: Jobs, Clips, Presets, Polish. One row, under the PanelHeader.

- Provide `items` (`id`, `label`, optional `count`, optional `icon`) and either `value` + `onChange` (controlled) or `defaultValue`.
- `count` shows pending work (running jobs, clips awaiting review). Hide it at zero.
- The active tab is `ink` with a 2px `signal` underline; inactive tabs are `ink-muted`.
- Four tabs fit at the 360px minimum width. Do not add a fifth; Settings opens from the header.
