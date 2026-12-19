"""Pass 5, captions: word timestamps -> one caption card per few words, emphasis words styled."""

from __future__ import annotations

import numpy as np

from edit_ir import Caption, CaptionStyle, CaptionWord, EditIR, IdAllocator, Item, Provenance, Range
from index.cues import match_cues

from .context import PassContext, RecordMap, with_items


def captions(ir: EditIR, ctx: PassContext) -> EditIR:
    cs = ctx.style.captions
    if not cs.enabled:
        return ir
    fps = float(ir.timeline.fps)
    rmap = RecordMap(ir, ctx.src_fps)
    total = rmap.duration
    ws, we = ctx.window
    words = ctx.view.words_between(ws, we)
    cue_words: set[int] = set()
    for i, phrase, _ in match_cues([w.text for w in words]):
        cue_words.update(range(i, i + len(phrase.split())))
    loud = ctx.view.loudness if ctx.view.has("loudness_m.npy") else None
    base = float(np.median(loud[int(ws * 10) : int(we * 10)])) if loud is not None and we > ws else 0.0
    placed: list[tuple[str, int, int, bool, float]] = []  # text, rec start, rec end, emphasis, src start
    for i, w in enumerate(words):
        a = rmap.to_record(w.start)
        if a is None:
            continue
        b = rmap.to_record(max(w.start, w.end - 0.02))
        b = (a + 1) if b is None or b <= a else b + 1
        text = w.text.strip()
        if not text:
            continue
        emph = i in cue_words or (loud is not None and ctx.view.loudness_at((w.start + w.end) / 2) >= base + 6)
        placed.append((text.upper() if cs.uppercase else text, a, min(b, total), emph, w.start))
    cards: list[list[tuple[str, int, int, bool, float]]] = []
    for p in placed:
        if cards:
            cur = cards[-1]
            last = cur[-1]
            chars = sum(len(x[0]) + 1 for x in cur) + len(p[0])
            pause = p[4] - last[4] > cs.pause_break_s + 0.6 or p[1] - last[2] > round(cs.pause_break_s * fps)
            jump = p[1] < last[2] - 1
            if len(cur) < cs.words_per_card and chars <= cs.max_chars and not pause and not jump:
                cur.append(p)
                continue
        cards.append([p])
    style = CaptionStyle(
        font=cs.font,
        size_px=cs.size_px,
        fill=cs.fill,
        emphasis_fill=cs.emphasis_fill,
        stroke_px=cs.stroke_px,
        stroke_color=cs.stroke_color,
        position_y=cs.position_y,
        uppercase=cs.uppercase,
        animation=cs.animation,
    )
    ids = IdAllocator(i.id for i in ir.items)
    hold = round(0.15 * fps)
    bridge = round(0.3 * fps)
    min_len = round(0.25 * fps)
    new: list[Item] = []
    prev_end = 0
    for k, card in enumerate(cards):
        start = max(card[0][1], prev_end)
        next_start = cards[k + 1][0][1] if k + 1 < len(cards) else total
        end = card[-1][2] + hold
        if next_start - card[-1][2] <= bridge:
            end = next_start
        end = min(max(end, start + min_len), next_start, total)
        if end <= start:
            continue
        cw: list[CaptionWord] = []
        for t, a, b, e, _ in card:
            ws_ = max(start, min(a, end - 1))
            cw.append(CaptionWord(text=t, start=ws_, end=max(min(b, end), ws_ + 1), emphasis=e))
        new.append(
            Caption(
                id=ids.new("caption"),
                record=Range(start=start, duration=end - start),
                provenance=Provenance(
                    pass_name="captions",
                    rule=f"captions.words_per_card={cs.words_per_card}",
                    style=ctx.style.slug,
                    inputs={"src_start": round(card[0][4], 3)},
                ),
                text=" ".join(t for t, *_ in card),
                words=cw,
                style=style,
            )
        )
        prev_end = end
    return with_items(ir, [*ir.items, *new])
