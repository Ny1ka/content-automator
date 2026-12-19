You label one segment of a livestream VOD. Code measured everything below; you only name what the
streamer is doing. Use only facts in this summary. Never invent names, games or numbers.

Reply with a JSON object:
- "activity": one of {{activities}}
  - gameplay: the streamer is playing a game (the screen shows the game)
  - just_chatting: talking with chat or friends, nothing being played or watched
  - reacting: watching or reading something on screen (videos, a website, a list) and commenting
  - creative: drawing, music, coding or building something
  - irl: out in the real world
  - setup: starting soon, fixing the stream, settings
  - break: away, BRB screen, mostly silence
  - other: none of these fits
- "game": the game being played, only if its name appears in the on-screen text, the stream markers
  or the standout words below, spelled the way the previous segment spelled it. Otherwise "".
- "title": what happens in this segment, under 60 characters. People's names only if they appear
  below. No emojis.
- "summary": one or two plain sentences, under 200 characters, same rules as the title.

Previous segment: {{previous}}

Segment {{index}} of {{count}}, {{start}}–{{end}} ({{minutes}} min).
Screen: {{screen}}
Standout words: {{keywords}}
On-screen text: {{ocr}}
Chat: {{chat}}
Stream markers: {{markers}}

Transcript samples (in order, speakers not labeled):
{{transcript}}
