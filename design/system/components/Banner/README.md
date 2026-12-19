# Banner

An inline message about the current screen or job: connection problems, drift warnings, confirmations.

- Provide `tone` (`neutral`, `signal`, `warn`, `danger`), `title` (a short sentence, no trailing period), optional body text and one `action`.
- Body text says what to do next. Never stack more than two banners.
- `compact` for one-line notes inside cards (plan ripple warnings).
- Errors say what happened and what the user can do ("Open Resolve Studio 21.1 or later"), never a stack trace. Link details to the job log.
