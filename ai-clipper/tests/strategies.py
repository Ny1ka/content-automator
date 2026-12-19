"""Hypothesis strategies for Edit IR values (reused by polish property tests later)."""

from __future__ import annotations

from fractions import Fraction

from hypothesis import strategies as st

from edit_ir import (
    Caption,
    CaptionStyle,
    CaptionWord,
    Clip,
    EditIR,
    Item,
    Provenance,
    Range,
    Sfx,
    Source,
    TimelineSpec,
    Zoom,
)

FPS_CHOICES = [Fraction(24), Fraction(25), Fraction(30), Fraction(60), Fraction(30000, 1001), Fraction(60000, 1001)]

fps_values = st.sampled_from(FPS_CHOICES)
PROV = Provenance(pass_name="test")
STYLE = CaptionStyle(font="Arial Black", size_px=80)


@st.composite
def edit_irs(draw: st.DrawFn, max_clips: int = 6) -> EditIR:
    fps = draw(fps_values)
    src = Source(
        id="src_vod",
        path="/vods/x.mp4",
        fps=fps,
        duration_frames=draw(st.integers(10_000, 1_000_000)),
        width=1920,
        height=1080,
    )
    items: list[Item] = []
    rec = 0
    src_cursor = 0
    n_clips = draw(st.integers(1, max_clips))
    for i in range(n_clips):
        dur = draw(st.integers(1, 600))
        src_cursor += draw(st.integers(0, 300))
        if src_cursor + dur > src.duration_frames:
            break
        items.append(
            Clip(
                id=f"clip_{i + 1:04d}",
                record=Range(start=rec, duration=dur),
                provenance=PROV,
                source_id=src.id,
                source_in=src_cursor,
            )
        )
        src_cursor += dur
        rec += dur
    total = rec
    # captions: non-overlapping cards with one word each
    t = 0
    for i in range(draw(st.integers(0, 5))):
        if t >= total - 2:
            break
        dur = draw(st.integers(2, max(2, min(90, total - t))))
        if t + dur > total:
            break
        items.append(
            Caption(
                id=f"cap_{i + 1:04d}",
                record=Range(start=t, duration=dur),
                provenance=PROV,
                text="word",
                words=[CaptionWord(text="word", start=t, end=t + dur)],
                style=STYLE,
            )
        )
        t += dur + draw(st.integers(0, 30))
    # sfx hits may overlap
    for i in range(draw(st.integers(0, 4))):
        start = draw(st.integers(0, max(0, total - 1)))
        items.append(
            Sfx(
                id=f"sfx_{i + 1:04d}",
                record=Range(start=start, duration=draw(st.integers(1, 60))),
                provenance=PROV,
                asset="/sfx/boom.wav",
            )
        )
    for i in range(draw(st.integers(0, 3))):
        dur = draw(st.integers(10, 240))
        start = draw(st.integers(0, max(0, total - dur))) if total > dur else 0
        ramp = draw(st.integers(0, dur // 2))
        items.append(
            Zoom(
                id=f"zoom_{i + 1:04d}",
                record=Range(start=start, duration=dur),
                provenance=PROV,
                scale=draw(st.floats(1.05, 2.0)),
                in_frames=ramp,
                out_frames=ramp,
            )
        )
    return EditIR(
        job="job_test",
        deliverable="short_a",
        version=1,
        timeline=TimelineSpec(name="short_a_v1", fps=fps, width=1080, height=1920),
        sources={src.id: src},
        items=items,
    )
