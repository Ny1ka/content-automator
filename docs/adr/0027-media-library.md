# ADR 0027: The media library and picture search

- Status: accepted (2026-12-22).
- Code: `ai-clipper/media/` (`library.py`, `search.py`, `clip.py`, `generate.py`), `engine/media_api.py`,
  `engine library …`, `engine models get clip`, the Vision helper's `--images` mode.
- Plan: `docs/research/external-media-plan.md` (approved 2026-12-21/22). Eval: `ai-clipper/eval/results/m51_library.md`.

## Context

Spec §7.6: the user's media folders are indexed with visual and audio embeddings plus filename tags,
and searched locally. Pass 6 (M5.3) needs that search to find the media an insert asks for.

## Decision

**The library is a folder the user owns.** It's Settings › Folders › Media library, with `memes`,
`reactions`, `images`, `clips`, `sfx` and `music` made on first scan, plus a README.
- Each file is indexed once:
  - its kind (image, video or audio), size and length;
  - tags from its name and folders;
  - for pictures and video keyframes: Vision labels, OCR text and faces (the `ca-vision` helper's new
    `--images` mode), and a MobileCLIP vector when the model is installed.
- The database (`library.sqlite`) is a cache:
  - a scan re-reads only files whose size or modified time changed;
  - a file's provenance lives in a sidecar next to it (`<file>.ca.json`: source, url, license, credit,
    tags), so it survives a rebuilt cache;
  - a file without one is the user's own.

**Search** scores each file twice (`media/search.py`):
- **text:** the share of query words in the name and tags, the OCR text, or the Vision labels;
- **clip:** the text–image cosine, mapped between two constants from the eval.

The combined score favours agreement. A file with no picture vector scores by text alone.

**The model: MobileCLIP S0, fp16 ONNX, 110 MB** (Nyika approved MobileCLIP, 2026-12-22).
- It runs on onnxruntime and tokenizers, which faster-whisper already installs, so there's no new
  Python dependency.
- **Weights licence:** S0 (v1) weights are under Apple's sample-code licence for weights. MobileCLIP2
  is research-only (`apple-amlr`), so it isn't used.
- **Precision:** fp16 matches fp32 on the eval (95.3% zero-shot top-1). int8 drops to 81.4%.
- **Download:** files are pinned by revision and SHA-256, and fetched only when the user asks
  (`engine models get clip`, or the panel's `media.installClip` job).
- **Without the model,** search still works on names, OCR and labels. Labels alone find 46.5% of
  unnamed pictures, so the model is what makes unnamed media findable.

**Media the app makes itself** (`media/generate.py`): text cards (a dimmed layer over the A-roll with
the preset's caption font, never a black frame), chat cards, emoji stickers, and the Resolve slot
placeholder. They're rights-clean and cached by content.

## Consequences

- Pictures named for what's in them are found by name. Unnamed pictures need the model.
- Search covers pictures and video keyframes. Audio files are found by name only, so a sound
  classifier for the library's SFX is deferred.
- Flags in chat cards don't render: this Pillow has no complex text shaping (libraqm).
