# Toggle

An on/off setting that applies immediately. The label says what "on" means.

- Provide `label`, and `checked` + `onChange` or `defaultChecked`. Renders `role="switch"`.
- Off is an outline with a muted thumb; on is a `signal` track with an `on-signal` thumb.
- Use for settings, not for actions that need confirming. Cloud and network options default to off.
