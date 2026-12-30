# Chat UI: rework the app into one chat panel

This is a build spec for the coding agent working in `Ny1ka/content-automator`. It was written on 2026-12-29 against commit `6868e62`.

**The goal in one line:** the app should feel like ChatGPT, tailored for video editing. You open one panel, type what you want, watch it work, and ask for changes. The panel attaches to DaVinci Resolve when Resolve is open, and is a small free window when it isn't. Every feature that exists today keeps working, and it moves into that chat.

**How to use this file (for Nyika):** unzip at the repo root. It adds these, and overwrites nothing:

| Path | What |
| --- | --- |
| `docs/CHAT_UI_SPEC.md` | This file |
| `design/system-v2/` | The new design system: README, tokens, fonts, components, previews |
| `design/proposals/mockups/chat/prototype.html` | The clickable prototype. Opens in any browser, offline |
| `design/proposals/mockups/chat/screens/` | A picture of every state |

Then tell Claude Code: *"Read docs/CHAT_UI_SPEC.md in full, then build milestone 1."*

**How to read it (for the agent):** the prototype shows how it looks and moves, and this file says how it behaves. Where they disagree, this file wins. `CLAUDE.md` still applies in full, including Orchestratr task claims and its "Ask Nyika before" list. Nyika asked for this rework, so it is the go-ahead to replace the panel's look and layout. It is not a go-ahead to delete functionality.

## 1. What exists today

There is no chat feature. There are two boxes that take a sentence:

| Today | Where | What it can't do |
| --- | --- | --- |
| The guidance box in New edit | `EditScreen.tsx`, `edit.understand`, `engine/edit.py` | One sentence, one job. No reply, no follow-up before the edit is done |
| The change box, after an edit and in Polish | `EditScreen.tsx` `Changes`, `PolishScreen.tsx`, `polish.request` | Changes one finished edit. Messages live in React state, so they're gone on reload |

Four gaps follow from that:

1. **An edit needs a style.** `validate()` in `engine/edit.py` raises "pick a style, or add reference videos". You can't just say what you want.
2. **Nothing routes a message.** The user picks the tab, and so picks the feature. "Find my best clips" typed into New edit is read as guidance for one edit.
3. **Nothing is remembered.** There are jobs and edit versions, but no conversation that ties them together.
4. **You can't ask anything.** "What happened last night?" has no answer, though the index holds one.

What's already good, and must be reused:

- `understand()` reads format, length, count, which part, and style changes, with no AI.
- The polish grammar turns change requests into plans. With one on-device model call for the rest, it gets 94% on held-out cases (ADR 0032).
- The `edit` job already chains learn, index, find, build, restyle and check.
- `polish.request` works without Resolve when given a job, deliverable and range.
- The daemon keeps jobs running with every window closed.

## 2. What it should feel like

**Like ChatGPT:**

- One box, always at the bottom. One question when it's empty: "What do you want to edit?"
- Any sentence works. The user never picks a mode.
- It answers right away, then works. You can stop it.
- You can follow up with "shorter", "the second one", "undo that".
- Past chats are a list, and each one picks up where it was.

**Tailored for video:**

- The answer is usually a video you can play, not text.
- It knows your streams. "Last night", "the bot part" and "where chat went crazy" mean something.
- It shows what a change will do before doing it, and every change can be undone.
- Work takes minutes, so it says how long, keeps going when closed, and notifies you.
- It runs on the Mac, for free. No account, no upload.

**Not like ChatGPT:** it isn't a general assistant, and it must not pretend to be. On-device models alone get 42% to 48% on change requests (ADR 0032). So code understands the message, code writes the reply from facts, and the model only fills small gaps. Asked something off topic, it says so in one line: "I can only help with your streams and edits."

## 3. The panel

Look: `design/system-v2/README.md`. Prototype: `prototype.html`.

Top to bottom:

1. **PanelBar.** "Edits" at home, the edit's name in a chat. Settings and New edit on the right, plus Minimize when attached to Resolve.
2. **The view.** Home (three past edits, "View all", the question), a chat, all edits, or Settings.
3. **A Banner,** only when something needs saying.
4. **ContextStrip.** What the next message will use: the footage on the left, the style on the right.
5. **Composer.** Plus button bottom left, send bottom right, nothing else.

Sending from Home or from the full list starts a new chat. Sending in a chat continues it.

**The plus button** has up to three rows:

| Row | Does |
| --- | --- |
| Add footage | Picks videos or a folder. Dropping files anywhere on the panel does the same |
| Copy a video's style | Takes a file or a pasted link, and learns a style from it as part of this edit |
| Use the range in Resolve, or Pick a part of this edit | Limits the next change to a range. See section 7 |

Pasting a YouTube, TikTok or Instagram link into the box offers it as a style to copy. Pasting a Twitch VOD link offers it as chat data for the footage, as `index.submit` accepts today. Pasting a Twitch clip link downloads the clip and edits it. Whole streams are never downloaded (ADR 0049).

**Never add** tabs, a status badge, a mode switch, suggestion cards, or a third thing in the Composer's bar. If something can be said, it doesn't need a control. If it's a preference, it goes in Settings.

## 4. Styles are optional

The same message must work in all of these cases:

| The user has | What happens | The reply says |
| --- | --- | --- |
| Picked "No style" | Built-in defaults for the format they asked for. Their words decide the rest | "A 60-second vertical short of where you lose to the bot, edited just the way you described it." |
| A usual style in Settings | Uses it | "… in your Funny short style." |
| Picked another style in the strip | Uses it for this chat only | "… in your Square short style." |
| Named a style in the message ("in my funny style") | Uses that one, over the strip | Names it |
| Added a reference video | Learns the style first, inside the same job, then edits | "I'll learn the style of that video first, then make …" |

**Order of precedence:** a style named in the message, then a reference added to the message, then the strip, then the chat's own style, then the usual style in Settings.

**How "No style" works in the engine:**

- `edit.start` accepts `style: null` with no `refs`. `validate()` must stop raising.
- The base comes from the words, through `FORMAT_PRESET`: short, square or long. With no format in the words, use `shorts_9x16`.
- With no style, the words win on aspect. Point 4 of ADR 0040 ("the style's aspect wins") still holds when a style is picked.
- The style check still runs, to catch broken output, but there's no match line and no score, because there's nothing to match.
- The result carries `style: null`. The panel must not show "Matches Vertical short" for a base the user never picked.

`default_preset` in Settings gains `"none"` as a value and shows as "No style". New installs start there. Existing users keep what they have.

**Naming a learned style:** don't ask first. Name it from the video's title or creator, say the name in the reply, and offer Rename. `edit.start` requires `style_name` today, so the chat layer fills it in.

## 5. Understanding a message

Each message gets exactly one intent. Try these in order and stop at the first confident answer. Steps 1 to 3 use no AI.

1. **Answering a question the editor just asked.** If the last editor message has options, match the reply to them: by text, by position ("the second one"), or yes and no.
2. **Rules**, for the intents in the table below.
3. **The existing parsers.** `edit.understand` for a new edit, the polish grammar for a change.
4. **One on-device model call** through the Model Router. It picks one intent from a fixed list with guided generation, and nothing else. It never writes the reply, a time or a file name.
5. **Ask.** One short question with two or three options. Never guess at something that starts a long job.

| Intent | Sounds like | Runs | Comes back as |
| --- | --- | --- | --- |
| `edit` | "a 60 second short of where I lose to the bot, big captions" | `edit.start` | A sentence saying what it understood, WorkSteps, then EditResult |
| `clips` | "find my best clips from last night" | `clips.detect` | Up to four ClipCards with the top two picked, and "Build 2 shorts" |
| `build` | "build the first two", or the button | `build.submit` for each | WorkSteps, then an EditResult for each |
| `change` | "bigger captions", "make it shorter", "no zoom at 0:08" | `polish.request` | PlanPreview |
| `pick_other` | "use the other one", "the one at 48 minutes" | `edit.start` with `window` | WorkSteps, then EditResult |
| `undo` | "undo that", "go back to the first version" | `polish.revert` | One line: "Back to version 1." |
| `ask_stream` | "what happened last night?", "when did I talk about Riot?" | The index. See section 6 | Text with times |
| `ask_edit` | "how long is it?", "why this part?", "which style is this?" | The edit's own data | One or two sentences |
| `style` | "copy the style of this", "make my usual style more zoomy" | `presets.learn`, `presets.update` | WorkSteps, or a line saying what changed, with Undo |
| `open` | "open it in Resolve", "show me the file" | `edit.resolve`, `files.reveal` | One line |
| `status` | "how long left?", "what are you doing?" | The job | One line |
| `help` | "what can you do?" | Nothing | Three example requests, as text |
| `other` | "write me an essay" | Nothing | "I can only help with your streams and edits." |

**What decides between them:**

- **A finished edit is open in the chat:** a message with a style word and no new footage or part is a `change`. "Another one", "now the Door Dash part" or added footage is a new `edit` in the same chat.
- **No finished edit in the chat:** a message with a style word is guidance for a new `edit`, never a `change`.
- **"Clips", "moments" or "highlights" in the plural, with no part named,** is `clips`. With a number ("3 shorts of my best moments") it's an `edit` with that count, because they asked for the finished thing.
- **"Best clip" or "funniest moment" in the singular** is an `edit` of the best moment.
- **A question mark or a question word** is a question, unless it asks for something to be made ("can you make a short of that?").

**Words that point at something:**

- "It", "that" and "this one" mean the last edit or moment shown in this chat.
- "The first one" and "the second one" mean the last numbered or listed set.
- "The start" is the first 3 seconds of the edit, and "the end" the last 3. "At 0:08" is a time in the edit when one is open, and a time in the stream otherwise.
- "Last night", "Tuesday's stream" and "my last 3 streams" pick footage by the recording's date. "Last night" covers streams that ended after midnight.

**Which footage:** what was added to this message, then what this chat already uses, then dates in the words, then the newest three videos in the recordings folder. The strip always shows which, so it's never a surprise. With one video use the full index, and with several use the light read, exactly as `run_edit` does now.

**Parts it didn't understand** get said, not dropped: "I didn't get 'make it bussin', so I left that out." This is `Understanding.unread` in a sentence.

## 6. Answering

**Before a long job,** say back what it understood in one or two sentences: the format, the length, the part, the style, and where it will look. The user can press Stop or correct it. A correction while the job runs ("no, the other bot game") cancels it and starts again with both messages combined.

**While it works,** show one line with the current step and the time left, from the job's `stage` and `eta_s`. Clicking opens every step. Use words a person would use:

| Stage | Says |
| --- | --- |
| `edit:learn` | "Learning the style of that video" |
| `edit:index` | "Reading your last 3 streams" |
| `edit:find` | "Finding where you lose to the bot" |
| `edit:build` | "Editing in your Funny short style", or "Editing it the way you asked" |
| `edit:build:check` | "Checking it matches the style", or "Checking the cuts and sound" |

Say so when it will be slow. The first read of a stream takes about 10 minutes for each hour of footage, so: "This is the first time I've seen this stream, so it'll take about 25 minutes. I'll let you know." Show no time left until the estimate is steady.

**When it's done,** say what it did in one or two sentences, then show the video: "Done. Three moments fit, and I used the best one." Offer the others in words, and accept "use the second one".

**When the user asks about a stream,** answer only from the index:

- "What happened" and "best parts" come from the context timeline, the segments and `find.candidates`. Give at most five lines, each with a time, what happened, and why it stood out (chat, laughter, viewer clips).
- "When did I…" comes from `segments.find_many`. Give the time and a short quote from the transcript.
- Templates write the sentences. Reading a segment's title or summary aloud is fine. Making up what happened is not.
- If nothing matches: "I couldn't find that in your last 3 streams. Want me to look further back?"
- If the stream hasn't been read yet, offer to read it and say how long that takes. Don't start on your own.
- End with one next step at most: "Want a short of one of them?"

**When something fails,** say what happened, what's safe, and what to do: "I couldn't read 2026-12-20 stream.mp4, so I used the other two." No error codes and no stack traces.

**Voice:** "I" and "you". Sentence case, no exclamation marks, no emoji. Never say index, segment, IR, polish, tier, candidate or preset in the chat.

## 7. With and without Resolve

Closed is a normal way to use the app, not an error. Everything in this spec has to work with Resolve closed, never opened, or not installed. Show no badge and no warning for it.

| | Resolve open | Resolve closed |
| --- | --- | --- |
| The window | Attached to Resolve's right edge, full height, square corners | Free: 420 by 560, round corners, dragged anywhere |
| Getting it out of the way | Minimizes to a tab on Resolve's edge | The Mac's own close and minimize |
| Opening it | The tab, or Resolve's Workspace menu | The menu-bar icon |
| Building | In the open project, as `target: auto` does now | A video file, through FFmpeg |
| Main button on a result | "Open in Resolve" | "Play" |
| Second button | "Show in Finder" | "Show in Finder" |
| Plus button, third row | "Use the range in Resolve" (In and Out, or a marker with a note) | "Pick a part of this edit", once there is one |
| Asked to "open it in Resolve" | Runs `edit.resolve` | "Resolve is closed. Open it and ask me again, or I can save a timeline file you can import." |
| Theme | Always dark | Follows the Mac |

- **Pick a part of this edit** opens the video in the chat with a start and an end handle. It sends `in_s` and `out_s` to `polish.request` with the job and deliverable, which already works without Resolve. Times in words ("from 0:04 to 0:19") do the same with no picker.
- **The timeline file** is the OpenTimelineIO export (ADR 0037). It needs a daemon method, because only the CLI has it today.
- **Resolve closes while an edit is open:** the panel comes loose and becomes the free window, in the same chat. The main button changes to "Play", and one Banner says "Resolve is closed. Your edit is saved as a video. Open Resolve to see it on a timeline." It goes away when Resolve is back or the user sends something.
- **Resolve closes in the middle of a build:** finish through FFmpeg if the timeline isn't done, and say so in the reply. Don't fail the job.
- **"Build in Resolve anyway"** in Settings is `target: resolve`, which launches Resolve in the background. It's off by default, because it was much slower in ADR 0015 (110 s against 12 s for one short).
- **While OBS is live:** jobs hold as they do now. The working line says "Paused", without the shimmer, and a Banner says "Paused while you're live. It picks up again when you stop streaming." Questions about streams that have already been read still get answers.
- **The panel is closed when an edit finishes:** the notification opens that chat, not just the app.

## 8. Where every feature goes

Nothing gets deleted. This is the checklist for "done": each row has to work in the new UI before its old screen is removed.

Checked row by row on 2026-12-29 (milestone 7, ADR 0051), and the old screens are gone. The last column names the test that
would fail if a row broke. What needs a person or a real Resolve is in `HUMAN_TEST_PLAN.md`.

| Before | In the chat UI | Checked by |
| --- | --- | --- |
| New edit: style, footage, guidance | The Composer, the strip, the plus button | `Chat.test`: footage, style, plus button |
| New edit: "Understood" chips | The first sentence of the reply | `test_chat_answer`, `test_chat_service` |
| New edit: how many, and where it goes | Said in words. Settings, "DaVinci Resolve" | `test_chat_service`, `test_chat_opening` |
| New edit: "Use 48:12 instead" | Said in words, plus small buttons under the reply | `test_use_another_moment` |
| Jobs: progress, stages, time left | WorkSteps in the chat | `test_the_steps_use_plain_words…` |
| Jobs: Cancel | The stop button, or "stop" | `test_stop_ends_the_running_job…` |
| Jobs: Try again | A "Try again" button under the failure message | `test_a_failure_is_plain_and_can_be_tried_again` |
| Jobs: the queue | Each chat shows its own. A waiting one says "Waiting for another edit to finish" | `test_a_second_long_request_waits_its_turn` |
| Jobs: index a VOD, with a Twitch link | "read last night's stream", or added footage with no other request | `test_reading_help_status…`, `test_chat_replay`. **Gap found:** the saved Twitch chat file. Added |
| Clips: list, reasons, approve, reject, build | ClipCards in a reply. "More" shows the next four | `test_chat_clips` |
| Clips: J, K, A, R and Space keys | Up and Down move, Space picks, Enter builds | `Chat.test`: works by keyboard |
| Clips: preview in Resolve | Clicking the thumbnail plays it: in Resolve when open, in the panel when closed | `Chat.test`: plays a clip, both ways |
| Segments: detected, markers, pasted times, described | "what did I do last night?", "use my markers", pasted times, "the Riot part" | `test_chat_clips`: what happened, markers |
| Presets: list, default, new, duplicate, rename, delete, import, export | Settings, "Usual style", then a style's page | `SettingsView.test`, `test_chat_styles` |
| Presets: references, learn, re-learn, style report, measurements | The same style page | `SettingsView.test` |
| Presets: what it does, Fine-tune | "What edits include" for the usual on and off switches. The style page for the rest | `SettingsView.test` |
| Polish: range, plan, apply, discard | A `change` in the chat, with PlanPreview | `test_chat_changes` |
| Polish: choosing items in the range | Said in words. If two things fit, it asks | `test_chat_changes` |
| Polish: versions and revert | "undo that", Undo on the applied plan, and the edit's version list behind its title | `test_undo_and_back_to_a_version` |
| Polish: review notes from Resolve markers | "do my notes" plans each marker and shows one PlanPreview per note | `test_notes_from_the_timeline`, as one plan (ADR 0043) |
| Polish: slots to fill | Said in the reply: "I left one spot empty at 0:34. What should go there?" | `test_an_empty_spot_is_asked_about_and_filled` |
| Polish: suggested preset updates | One line after the third repeat: "You've made zooms smaller three times. Want that in Funny short?" | `test_the_third_same_change_is_offered_once` |
| Polish: hand edits found in Resolve | One line before the plan: "You changed this by hand, so I'll start from your version." | `test_what_happened_to_hand_edits_is_said` |
| Settings: folders, Twitch, media sources, keys, storage | The same rows, grouped as in the prototype | `App.test`, `SettingsView.test` |
| Settings: AI models, resource mode, cloud key | Settings, "This Mac" | `SettingsView.test`. **Gap found:** a download's progress and Stop. Added |
| Settings: Pause while I'm live | A switch on the first page | `SettingsView.test` |
| Menu bar: Now, Ready, New edit, Review clips, Index a VOD | Clicking the icon opens the panel, which has all of it | ADR 0041 |
| Menu bar: I'm streaming, Open at login, Quit | The icon's right-click menu | The Mac app's menu. By hand: human test |
| First run | The same steps, as the first chat. It must be skippable | `App.test`: first run |
| Edits with pictures: who to give credit to | The reply names them, and a text file next to the video | `test_chat_replay`. **Gap found:** the names were only on the old Jobs screen. Added |

## 9. Engine work

New package `ai-clipper/chat/`, plus `engine/chat_api.py`. Add it to pyright's `include`.

| File | Does |
| --- | --- |
| `chat/store.py` | Threads and messages in SQLite, next to `jobs.sqlite` |
| `chat/route.py` | A message and its context, to an intent (section 5). Pure functions |
| `chat/refer.py` | "It", "the second one", "last night", "at 0:08" |
| `chat/answer.py` | Facts to sentences. Templates only |
| `chat/service.py` | Runs the intent, follows its jobs, and writes the editor's messages |
| `config/prompts/chat_intent_v1.md` | The one model call |

**Data:**

```
thread:  id, title, created_at, updated_at, style (slug | null), footage [paths],
         current {job, deliverable, version} | null
message: id, thread_id, role (user | editor), created_at, parts [part]
```

A message is a list of parts, so the panel only draws what it's given:

| Part | Carries |
| --- | --- |
| `text` | `text`, optional `options` |
| `files` | Footage and references added by the user |
| `work` | `job_id`. The panel follows the live job |
| `result` | `job`, `deliverable`, `version`. The panel reads the rest live |
| `clips` | `vod`, clip `ids`. Picks go through `clips.review` |
| `plan` | `plan_id`, `lines`, `version`, `status` (open, applied, discarded, expired) |

**Methods**, in the daemon's existing JSON-RPC style:

| Method | Params | Returns |
| --- | --- | --- |
| `chat.list` | `limit`, `query` | Threads, newest first, with `working` |
| `chat.get` | `id` | The thread and its messages |
| `chat.send` | `thread` or null, `text`, `footage`, `refs`, `style`, `range` | The thread id and the user message, at once |
| `chat.act` | `message`, `action`, `args` | For buttons: apply, discard, undo, build, try again |
| `chat.stop` | `thread` | Cancels its running job |
| `chat.rename`, `chat.delete` | `id` | Deleting a chat keeps its edits and videos |
| `export.timeline` | `job`, `deliverable` | The OpenTimelineIO export, as a job |

Replies arrive as `chat.event` notifications, next to `job.event`, so two open windows stay in step.

**Rules:**

- **The daemon owns the conversation.** The service listens to its own jobs and writes the reply when one ends. With every window closed, the chat still fills in.
- **Restarts are safe.** On start, reattach threads to their jobs. Plans live in memory today (`PolishService._plans`), so after a restart mark open ones expired: "This plan is out of date. Ask again and I'll redo it."
- **One long job per chat.** A second long request waits, and the reply says so. Questions and plans are answered straight away.
- **Titles:** the first request, shortened, until the first result. Then the edit's own title. Never rename one the user renamed.
- **Existing edits:** on first start, make a thread for each finished `edit` job, with its guidance as the user's message.
- **Limits:** a message is at most 500 characters, like `MAX_GUIDANCE`. At most one model call to route it, plus the one polish already allows.
- **Zero network AI calls** in the default setup. With AI off, everything still works through rules and questions.
- **Private:** message text stays in the local database. Logs get the intent and the source, not the text.

## 10. Panel work

1. Replace `design/system/` with `design/system-v2/`, and keep the old one under `design/archive/system-v1/`. Update the paths in `CLAUDE.md` and `tokenGuard.test.ts`.
2. Port the new components into `panel/src/ui/` with the same names, props, `ca-` classes and variables. The reference CSS has no raw colors, but some pixel sizes match a token and will trip the guard. Swap those for the variable; don't loosen the guard.
3. Don't port `Scene`, `Backdrop` or their drawings. They're stand-ins for mockups.
4. Bundle the three Rubik files. The app's CSP already allows `font-src 'self'`.
5. New screens: `panel/src/chat/` (home, chat, all edits). Rework `settings/` into pages.
6. Remove `Tabs`, `PanelHeader` and the old screens only when their rows in section 8 work.
7. Stream only new replies, word by word. The whole text is already there, so this is only how it appears. History never animates. Under Reduce Motion nothing does.
8. Keep the scroll at the bottom while a reply arrives, unless the user has scrolled up.

### The window

One panel, two ways to sit on screen. The content is the same in both, and moving between them never loses the chat, the text being typed, or a running job.

| | Attached (Resolve open) | Free (Resolve closed) |
| --- | --- | --- |
| Place | Resolve's right edge, inside its window frame | Wherever it was last left. Centered the first time |
| Size | Resolve's height. 380 px wide, 320 to 560 | 420 by 560. At least 320 by 420 |
| Look | Square, a hairline on the left, no shadow | Corners of 26 (`radius-window`), a normal window shadow |
| Moves | With Resolve | By its title bar |
| Minimize | A button in the PanelBar slides it off the edge and leaves the EdgeTab | The Mac's yellow button |

**Attaching, exactly:**

- It follows Resolve's window: moving, resizing, changing display, and full screen. When Resolve is minimized or hidden, the panel goes with it. When another app is in front, it sits behind that app, like Resolve does. It never floats over other apps.
- **Minimized** leaves a 36 px tab, low on Resolve's right edge. The tab shows a spinner while an edit is being made, and a mint dot when one is ready. Clicking it brings the panel back to the same chat. Work never stops because the panel is minimized.
- Remember whether it was minimized, and its width. Remember the free window's place and size separately.
- **Resolve opens** while the free window is showing: it slides over and attaches. If the user is typing, wait until they send or stop for a few seconds.
- **Resolve closes:** the panel comes loose where it was, at its free size. If it was minimized, it stays out of the way and can be opened from the menu-bar icon.
- Only one panel shows at a time, whichever shell is running it.

**Do a spike and an ADR before building this.** Resolve has no way for another window to live inside its layout, and its scripting API doesn't give the window's position. So "attached" means a separate window that follows Resolve's:

- Read Resolve's window frame from macOS (`CGWindowListCopyWindowInfo`, matched on the owning app). Check that it needs no Screen Recording or Accessibility permission for the frame alone. Don't ship something that asks for either without asking Nyika.
- Follow it closely enough that it doesn't visibly lag when Resolve is dragged. If it does, fade the panel out during the drag and back in at the end.
- Decide which shell owns the attached panel. The plugin's `BrowserWindow` closes with Resolve, so it can't become the free window. The Mac app can be both, which is simpler: then the plugin only tells the Mac app that Resolve is open. If the Mac app isn't installed, the plugin shows the attached panel itself.
- Test Resolve in macOS full screen, on a second display, and with two Resolve windows (dual-screen layout). Attach to the one with the timeline.
- If following turns out to be unreliable, fall back to a normal window placed at Resolve's right edge when it opens, and tell Nyika.

**Seeing through it:**

- **Resolve plugin** (`panel/plugin/main.js`): use `vibrancy: 'sidebar'`, `visualEffectState: 'active'` and `backgroundColor: '#00000000'` in place of the solid color. Without `active`, macOS flattens the glass whenever Resolve has focus.
- **Mac app** (`panel/src-tauri`): a transparent window with the sidebar window effect. On macOS this needs Tauri's private API flag in the config and in Cargo. Check the current Tauri 2 docs for the exact names.
- Set `data-window="vibrant"` on the root in both, so the panel adds only its tint and doesn't blur twice.
- Free, the system draws the shadow and the three window buttons, over the space `windowed` leaves in the PanelBar. The effect has to be cut to the 26 px corners too, or square corners show behind the round ones.
- If the effect isn't available, or Reduce Transparency is on, use `panel-solid`.
- Light and dark both have to stay readable over a white window and a black one.

## 11. Milestones

Each one is a branch, tests, an ADR where a decision was made, and a `CHANGELOG.md` entry. The app must work at the end of each.

1. **Look and window.** The window spike and its ADR first. Then new tokens and components, the attached and free windows, minimizing, and the old screens still inside it. Mock data for the chat.
2. **Chat core.** Store, methods, events. `edit`, `status`, stop, and past edits. "No style" in the engine.
3. **Changes.** `change`, `undo`, `pick_other`, `ask_edit`, and picking a part.
4. **Without Resolve.** Every row of section 7, including the timeline export, and moving between attached and free mid-chat.
5. **Clips and questions.** `clips`, `build`, `ask_stream`.
6. **Styles by chat, and Settings.** `style`, the style page, and suggestions, notes and slots.
7. **Clean up.** Go through section 8 row by row, then remove the old screens. Update the README, its screenshots and `docs/MASTER_PROMPT.md` §7.10.

## 12. How to know it works

**Routing eval:** `eval/chat_cases.yaml`, at least 80 messages with their context (nothing open, an edit open, clips shown, a question just asked) and the right intent. Add 25 held-out ones, written before any tuning and never tuned on. Report rules alone, and rules plus each model, the way `m67_polish.md` does.

- Target: 95% on the main set and 90% held out.
- A wrong intent that starts a long job counts double. Asking when unsure counts as right.
- Include typos, no punctuation, slang, and two asks in one message.

**Must pass:**

- With no style set, no references and Resolve not installed, "make a short of my best moment" ends in a video that plays.
- The same message works with a usual style, a style picked in the strip, and a reference video.
- Close every window mid-edit. The notification arrives, and the chat holds the finished edit.
- Restart the daemon mid-edit. The chat picks the job up again.
- Quit Resolve mid-build. The edit still finishes, as a video, and the panel becomes a free window in the same chat.
- Open Resolve with half a sentence typed. The panel attaches and the sentence is still there.
- Minimize during an edit. The tab shows it working, then ready, and opens on the result.
- With AI off, every example in section 5 is either understood or answered with a question.
- A question about a stream never states something the index doesn't hold.
- A change never moves anything outside its range (the scope lock tests stay green).
- Every screen works at 320 by 420, with the keyboard only, with VoiceOver, and under Reduce Motion and Reduce Transparency.
- First reply within 300 ms when rules handle the message, and within 2.5 s with a model call.

**For Nyika** (add to `docs/HUMAN_TEST_PLAN.md`): the glass over real Resolve, how well it follows Resolve's window, focus and typing with Resolve in front, full screen, a second display, dropping files from Finder, and whether the replies sound right.

## 13. Not in this rework

- Voice input, image generation, and a general chatbot.
- Accounts, syncing, or sharing chats.
- Cloud models by default. They stay opt-in, as in `CLAUDE.md`.
- Windows and a Premiere panel. Don't build anything that blocks them.
- Changing how edits are made. The passes, the grammar and the tuned constants stay as they are.
