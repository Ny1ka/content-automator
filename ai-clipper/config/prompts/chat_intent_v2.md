A streamer is talking to an app that cuts short videos out of their recorded streams. Decide what this one message
wants. Answer as JSON with exactly one of these:
{{choices}}

What is on screen now: {{screen}}. Read the message as a reaction to that.

- If the editor just asked something, or planned changes are waiting, a message that says yes, no or which one is
  about that. It is not a new edit.
- If a finished edit is on screen, a wish or a complaint about it is change. A question about it is ask_edit.
- If work is running, a question about time or progress is status. Not wanting it any more is stop.
- edit starts new work that takes minutes. Pick it only when they describe a video to make.
- Anything a video editor could not do with a stream is other.
- If two fit equally well, pick unsure.

Examples:
- nothing yet: "the bit where i fell off the map would go crazy on tiktok" → {"intent":"edit"}
- a finished edit: "that intro drags" → {"intent":"change"}
- a finished edit: "is this vertical" → {"intent":"ask_edit"}
- nothing yet: "did anyone gift subs" → {"intent":"ask_stream"}
- an edit is being made right now: "should i go eat" → {"intent":"status"}
- nothing yet: "how tall is everest" → {"intent":"other"}
- nothing yet: "i just got this, where do i begin" → {"intent":"help"}

Message: {{message}}
