# Gap check before Phase 4 (2026-12-21)

Question (Nyika): can the tool edit accurately in the style of any reference video (YouTube, TikTok,
Instagram, other) without much AI use or time, and without an AI subscription? Is anything missing
from the master prompt that other tools have, or that would make it more accurate or faster?

## Verdict

The core approach holds: **code measures, a small local model only labels.** That is what keeps it
fast, free and repeatable. Tools that copy a reference's style (OpusClip AI Producer, invideo, VIDIO,
Captions AI Edit) do the same kind of analysis, but in the cloud and on a subscription.

Two things limit accuracy today, and neither is a style problem:
1. **Clip picking.** M3.5 measured Detect Clips precision at 27%, against 82% for the old cloud Mode B.
   The cause is that there are no labels to tune against.
2. **No audio events.** Laughs, shouts and screams are the strongest "something happened" signal in a
   stream, and the index doesn't detect them.

## Not adopted: learning from Nyika's own past edits

The check found Nyika's CapCut projects on this Mac (113 drafts, readable JSON). Using them as a style
source or as clip-picking labels was considered and **rejected by Nyika (2026-12-21)**. The tool must
not be based on past content. The style comes only from the reference videos the user gives a preset,
and it adapts to whatever is given. Nothing here reads those projects.

## Proposals that need Nyika's approval (new model, dependency or download)

| # | Proposal | Why | Cost |
|---|---|---|---|
| B | Apple **SoundAnalysis** built-in classifier (300+ sounds incl. laughter, shouting, screaming, applause) | Adds audio events to the index and to Detect Clips; also finds SFX hits in references | Ships with macOS, no download; needs `pyobjc-framework-SoundAnalysis` (small) or a Swift helper. A new model in the spec's terms |
| C | **parakeet-mlx** ASR beside faster-whisper | Reported ~50× real time on Apple Silicon, with word timestamps; cuts indexing time | ~600 MB model download. English only for v2; v3 covers 25 languages |
| D | **TransNetV2** for reference shot detection | Handles gradual transitions better than histogram cuts (87% vs 65% in one study) | PyTorch/TF weights; start with ffmpeg/PySceneDetect-style cuts and add this only if the eval shows misses |
| E | **sherpa-onnx** speaker diarization | Multi-person streams and podcasts: who is talking, for layout and captions | onnxruntime is already installed; models are tens of MB; RTF ~0.12 |

## Added to Phase 4 scope (no approval needed)

- **Caption style:** font family match against installed fonts, animation type (pop, slide, typewriter),
  colour per emphasised word, and timing against word timestamps.
- **Transition types** and how often they happen.
- **Trigger timing:** zoom, SFX and insert onsets relative to emphasised words, loudness spikes and laughs.
- **Pacing curve:** cut rate per section, including hook density in the first 3 s.
- **Beat-cut alignment rate:** cuts that land within ±2 frames of a music beat.
- **Segment-label stability:** label each segment on its own, or vote across runs (M3.5 known limit).

## Later phases (noted, not scheduled)

- Chat overlay for stream clips. TwitchDownloader renders chat from a VOD's chat JSON; a native
  renderer would need Twitch chat replay data.
- Title, thumbnail and filler-word suggestions.

## Sources

- Reference-style copying: [OpusClip guide](https://www.opus.pro/blog/best-ai-tools-that-copy-a-videos-editing-style),
  [invideo FAQ](https://invideo.io/faq/can-an-ai-editing-agent-match-the-pacing-and-style-of-a-reference-video/),
  [VIDIO](https://www.vidio.ai/tools/edit-video-like-reference),
  [Captions AI Edit styles](https://captions.ai/help/guides/advanced/ai-edit-styles)
- Stream clippers: [Eklipse comparison](https://eklipse.gg/compare/best-ai-gaming-video-editor/),
  [Product Hunt thread](https://www.producthunt.com/p/clipzula/what-is-the-best-ai-clipping-tool-for-twitch-and-kick-streams-in-2026)
- Resolve: [20.2 New Features Guide](https://documents.blackmagicdesign.com/SupportNotes/DaVinci_Resolve_20.2_New_Features_Guide.pdf),
  [Engadget on IntelliScript](https://www.engadget.com/apps/davinci-resolve-20s-latest-ai-feature-can-create-an-entire-timeline-based-on-a-script-120009351.html)
- Research: [Automatic Non-Linear Video Editing Transfer](https://ar5iv.arxiv.org/html/2105.06988),
  [Google Research page](https://research.google/pubs/automatic-style-transfer-for-non-linear-video-editing/),
  [ESA shot assembly](https://arxiv.org/html/2511.02505v1)
- ASR: [parakeet-mlx](https://pypi.org/project/parakeet-mlx/),
  [Parakeet vs Whisper on Apple Silicon](https://alphasignal.ai/model/nvidia-s-parakeet-beats-whisper-on-apple-silicon-at-50x-real-time-speed),
  [mac-whisper-speedtest](https://github.com/anvanvan/mac-whisper-speedtest)
- Sound classification: [SoundAnalysis docs](https://developer.apple.com/documentation/soundanalysis.md),
  [WWDC21 10036](https://developer.apple.com/wwdc21/10036),
  [built-in classifier list](https://zenn.dev/shu223/articles/soundanalysis-builtin)
- Shot detection: [TransNet V2](https://arxiv.org/abs/2008.04838), [CineTrans comparison](https://arxiv.org/pdf/2508.11484)
- Diarization: [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), [FluidAudio](https://github.com/FluidInference/FluidAudio)
- Chat render: [TwitchDownloader](https://github.com/ScrubN/TwitchDownloader)
