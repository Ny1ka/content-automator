# ADR 0044: The chat without Resolve, and notifications that open their chat

**Status:** accepted, 2026-12-29 (phase 8, milestone 4)

## Context

`docs/CHAT_UI_SPEC.md` §7: closed is a normal way to use the app. An edit has to finish, play and be handed over with
Resolve closed, never opened or not installed, and nothing may break when it closes halfway.

## Decision

1. **Resolve closing during a build never fails the job.** When the timeline step stops and Resolve is no longer
   there, the same edit is rendered with FFmpeg, and the reply says so. An error while Resolve is still open stays an
   error, because hiding it would hide a bug, or that External scripting is turned off.
2. **Only "Build in Resolve anyway" starts Resolve.** The automatic way used to be able to bring it back in the
   background, right after the user had quit it.
3. **An edit plays in the panel,** under its card. If the panel can't play it, the Mac's own player opens it. It stops
   when the panel is minimized or out of sight, and when another one starts.
4. **A version that only has a timeline gets a video when it's asked for.** Changes made with Resolve open aren't
   rendered, so Play, or "where's the file?", makes the video first (`edit.render`).
5. **"Open it in Resolve" with Resolve closed offers a timeline file,** through `export.timeline` (ADR 0037). The reply
   says what doesn't travel in it, and that the .xml next to it is for Premiere (ADR 0039). Asked for Final Cut or
   Avid, it says it has nothing for those.
6. **One line when Resolve closes under an open edit,** until it's back or something is sent. Nothing at all when it
   was closed from the start.
7. **The Mac app shows the notifications when macOS allows it,** and a click opens that chat. The page tells the engine
   it's there (`notify.here`), for as long as it's connected. Otherwise the engine shows its plain ones as before, so
   there's always one and never two. If permission is taken away later, the engine takes over again. macOS is asked the first time an edit starts, not when the app opens.
8. **The chat that's on screen gets no notification** about itself.

## Where this differs from the spec

- **The line says something else when there's no video yet:** "Your edit is safe. Press Play to make a video of it."

## Consequences

- The app is signed "ad hoc" when it's built. macOS ties the notification permission to the signature, so it may ask
  again after an update, until there's a real Developer ID.
- Clicking a notification, and macOS's question, can only be checked by a person.
