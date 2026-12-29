# ADR 0047: Clips to pick from, and questions about a stream

**Status:** accepted, 2026-12-29 (phase 8, milestone 5).

## Decision

1. **Finding clips is a job, like an edit** (`engine/moments.py`, `clips.find`). It reads streams that haven't been read,
   then ranks across all of them. With a description it uses the search of milestone 2, but stricter: most of what was
   asked has to be there. Without one it uses the signals (laughs, chat, volume), and a moment with none isn't offered.
2. **Nothing found is said,** with what was searched. It never fills the list with the next best.
3. **Building the picked ones is one job,** not one for each as the spec has it. The streams are opened once, there's one
   progress line and one Stop, and a clip that fails is named without losing the others. At most 12 at a time.
4. **A clip plays without Resolve:** a small copy of just that part is made next to the stream's index and kept
   (`clips.video`). With Resolve open it plays on a timeline there, as before.
5. **Questions are answered from what was read** (`chat/stream.py`), without a language model: how long, what was said at
   a time, how often, where a topic came up, which games, what stood out. Answers give times and quotes. If it can't
   find something it says so. A stream that hasn't been read is offered for reading, and then the question is answered.
6. **A Twitch link finds the recording on this Mac** that was made at the same time, and uses the VOD's chat. It doesn't
   download the VOD: that's several GB and a new network call, which is Nyika's to decide.
7. **"The second one"** means a clip while clips are on show, and a finished video when several were made.

## Consequences

- A Twitch link without a recording on the Mac gets a plain answer and nothing else.
- Several videos in one edit request use the same path, so "three shorts from last night" works too.
