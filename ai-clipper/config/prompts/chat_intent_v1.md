A streamer is talking to a video editing app. The app makes short videos from their recorded streams. Pick what
their message wants, as JSON. Pick exactly one:
{{choices}}

On screen now: {{screen}}.

Rules:
- "video", "short", "clip", "tiktok" in the singular, or a part of a stream to cut, is edit. Asking to see several
  clips or moments is clips.
- When a finished edit is on screen, a complaint or wish about how it looks, sounds or how long it is, is change.
- A question that asks for something to be made is not a question: it is edit or change.
- If two fit equally well, pick unsure.

Examples:
- nothing yet, "the bit where i fell off the map would go crazy on tiktok" → {"intent":"edit"}
- a finished edit, "that intro drags" → {"intent":"change"}
- a finished edit, "is this vertical" → {"intent":"ask_edit"}
- nothing yet, "did anyone gift subs" → {"intent":"ask_stream"}
- nothing yet, "best pasta recipe" → {"intent":"other"}

Message: {{message}}
