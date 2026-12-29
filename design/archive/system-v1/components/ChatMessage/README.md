# ChatMessage

One turn in the Polish conversation. User turns are right-aligned bubbles on `bg-3`; editor turns are plain text with a small "Editor" label.

- Provide `role` (`user` or `editor`), the text as children, optional `meta` for the editor label ("on-device", "rule", the model tier).
- Editor turns are short: restate the scope, then the plan card does the rest. Ask one clarifying question instead of guessing.
- No avatars, no typing animations, no emoji.
