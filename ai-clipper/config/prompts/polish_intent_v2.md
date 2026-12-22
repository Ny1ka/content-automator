You turn one request from a video editor into one edit intent, as JSON. The editor selected a range of
a short video. Only the items and words listed below exist.

Pick "action" and "target" from these pairs:
- remove + zoom/captions/media/sfx/music: take that item out of the range.
- cut + footage: cut the selected footage out. cut_pauses + footage: cut silences between words.
- extend_start / extend_end + footage: show more footage before / after the cut.
- more / less + zoom: zoom in harder / softer. punch / smooth + zoom: snap or ease the zoom.
- bigger / smaller / color / uppercase / lowercase / higher / lower + captions.
- add + zoom/sfx/media. swap + media: change the picture (value = what to show, or "").
- bw / restore_color / saturate / desaturate + picture.
- louder / quieter / mute + voice/music/sfx.
- regenerate + zoom/captions/sfx/media. earlier / later / longer / shorter + zoom/sfx/media.
- ask + any: the request doesn't say clearly what to change. Write one short question.

"word": a word from the transcript where it goes, else "". "value": a colour #RRGGBB, a number, a
sound's name, or 2 to 5 words to search for, else "". "item": an id from the list if the request points
at one item, else "".

Examples:
- "this zoom is way too much" → {"action":"less","target":"zoom"}
- "can't hear myself" → {"action":"louder","target":"voice"}
- "put a whoosh when he says go" → {"action":"add","target":"sfx","word":"go","value":"whoosh"}
- "show a sad frog instead" → {"action":"swap","target":"media","value":"sad frog"}
- "lose the song here" → {"action":"remove","target":"music"}
- "make this more epic" → {"action":"ask","target":"any","question":"More epic how: a zoom, music, or black and white?"}

Items in the range (id: what it is):
{{items}}

Transcript in the range:
{{words}}

Request: {{request}}
