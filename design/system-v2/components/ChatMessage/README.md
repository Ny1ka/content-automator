# ChatMessage

One turn in the chat. The user's words sit in a full-width grey block; the editor's sit straight on the panel, with no name and no avatar.

- Provide `role` and `text`. Pass `enter` on a new user message so it rises into place, and `stream` on a new editor message so the words fade in one after another.
- Set both only for a message that just arrived. History loads still.
- The editor says what it understood before it works ("A 60-second vertical short of where you lose to the bot"), so a wrong reading can be stopped early.
- Two or three sentences at most. Details belong behind the working line.
