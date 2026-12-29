# Badge

A one- or two-word label for status or category. `StatusBadge` maps job states to tone, icon and word.

- `Badge` props: `tone` (`neutral` default, `signal`, `range`, `danger`, `warn`), `icon`, `dot` (false hides the dot).
- `StatusBadge` props: `status` = `queued`, `running`, `done`, `review`, `failed`, `paused`.
- Status is never color alone: every non-neutral badge carries a word, and danger/warn also carry the alert icon.
- Clip types (Funny, Crazy, Cool, Wholesome, Informational, Trend edit) are neutral badges without a dot. Never color-code categories.
- `range` tone only for time-range labels.
