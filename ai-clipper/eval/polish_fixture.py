"""The polish eval's fixture short: a 20 s, 60 fps edit with every kind of item, and its words.

Synthetic on purpose (no real person's footage): three A-roll clips with paired facecam, caption cards
built from the words, two zooms, two sounds (one triggered by a zoom), a meme with alternates, an open
slot, music and a whole-edit saturation. Pauses sit at 3.6-4.4 s and 14.3-14.8 s.
"""

from __future__ import annotations

from fractions import Fraction

from edit_ir import (
    Caption,
    CaptionStyle,
    CaptionWord,
    Clip,
    Crop,
    EditIR,
    Effect,
    Item,
    MediaInsert,
    Music,
    Placement,
    Provenance,
    Range,
    SaturationParams,
    Sfx,
    Source,
    TimelineSpec,
    Zoom,
)
from polish.context import Word

FPS = Fraction(60)
P = Provenance(pass_name="fixture", style="commentary")
STYLE = CaptionStyle(font="Arial Black", size_px=80)

# (text, start s, end s)
WORDS: list[tuple[str, float, float]] = [
    ("okay", 0.30, 0.60),
    ("so", 0.62, 0.80),
    ("we're", 0.82, 1.05),
    ("ranking", 1.08, 1.50),
    ("every", 1.52, 1.80),
    ("map", 1.82, 2.10),
    ("today", 2.12, 2.60),
    ("what", 2.70, 3.00),
    ("was", 3.02, 3.20),
    ("that", 3.22, 3.60),
    # pause 3.60-4.40
    ("and", 4.40, 4.55),
    ("honestly", 4.57, 5.00),
    ("this", 5.02, 5.20),
    ("one", 5.22, 5.40),
    ("is", 5.42, 5.55),
    ("the", 5.57, 5.65),
    ("worst", 5.67, 6.10),
    ("look", 6.40, 6.70),
    ("at", 6.72, 6.80),
    ("this", 6.82, 7.05),
    ("guy", 7.07, 7.40),
    ("he", 7.60, 7.70),
    ("just", 7.72, 7.95),
    ("walked", 7.97, 8.30),
    ("into", 8.32, 8.50),
    ("the", 8.52, 8.60),
    ("wall", 8.62, 9.00),
    ("bro", 9.20, 9.50),
    ("that's", 9.70, 9.95),
    ("insane", 9.97, 10.50),
    ("anyway", 11.00, 11.50),
    ("next", 11.60, 11.90),
    ("one", 11.92, 12.20),
    ("is", 12.30, 12.45),
    ("way", 12.47, 12.70),
    ("better", 12.72, 13.10),
    ("trust", 13.30, 13.60),
    ("me", 13.62, 14.30),
    # pause 14.30-14.80
    ("neymar", 14.80, 15.40),
    ("would", 15.45, 15.70),
    ("love", 15.72, 16.00),
    ("this", 16.02, 16.40),
    ("map", 16.50, 16.90),
    ("no", 17.20, 17.40),
    ("way", 17.42, 17.80),
    ("he", 18.00, 18.10),
    ("plays", 18.12, 18.50),
    ("here", 18.52, 19.20),
]


def f(seconds: float) -> int:
    return round(seconds * 60)


def words() -> list[Word]:
    return [Word(t, f(a), f(b)) for t, a, b in WORDS]


def _cards() -> list[Caption]:
    out: list[Caption] = []
    group: list[tuple[str, float, float]] = []
    n = 0
    for w in WORDS:
        if group and (len(group) == 3 or w[1] - group[-1][2] > 0.35):
            n += 1
            out.append(_card(n, group))
            group = []
        group.append(w)
    out.append(_card(n + 1, group))
    return out


def _card(n: int, group: list[tuple[str, float, float]]) -> Caption:
    ws = [CaptionWord(text=t, start=f(a), end=f(b), emphasis=t in ("worst", "insane", "neymar")) for t, a, b in group]
    return Caption(
        id=f"cap_{n:04d}",
        record=Range(start=ws[0].start, duration=ws[-1].end - ws[0].start),
        provenance=P,
        text=" ".join(w.text for w in ws),
        words=ws,
        style=STYLE,
    )


def ir() -> EditIR:
    src = Source(id="src_vod", path="/vods/ranking.mp4", fps=FPS, duration_frames=f(3600), width=1920, height=1080)
    cam = {"crop": Crop(x=0.0, y=0.0, w=0.3, h=0.3), "placement": Placement(y=0.0, h=0.35), "audio": False}
    items: list[Item] = []
    for i, (a, b, src_s) in enumerate([(0, 6, 100), (6, 12, 200), (12, 20, 300)]):
        rec = Range(start=f(a), duration=f(b - a))
        items.append(Clip(id=f"clip_{i + 1:04d}", record=rec, provenance=P, source_id="src_vod", source_in=f(src_s)))
        items.append(
            Clip(
                id=f"clip_{i + 4:04d}",
                record=rec,
                provenance=P,
                source_id="src_vod",
                source_in=f(src_s),
                track="V2",
                **cam,
            )  # type: ignore[arg-type]
        )
    items += _cards()
    items += [
        Zoom(
            id="zoom_0001",
            record=Range(start=f(2.6), duration=f(1.4)),
            provenance=P,
            scale=1.25,
            in_frames=10,
            out_frames=10,
        ),
        Zoom(id="zoom_0002", record=Range(start=f(15.0), duration=f(1.5)), provenance=P, scale=1.4, style="punch"),
        Sfx(
            id="sfx_0001",
            record=Range(start=f(2.6), duration=f(0.5)),
            provenance=P,
            asset="/sfx/whoosh.wav",
            trigger="zoom_0001",
        ),
        Sfx(id="sfx_0002", record=Range(start=f(9.97), duration=f(0.8)), provenance=P, asset="/sfx/vine_boom.wav"),
        MediaInsert(
            id="media_0001",
            record=Range(start=f(6.4), duration=f(2.0)),
            provenance=P,
            asset="/lib/reactions/shocked_cat.png",
            query="shocked cat",
            alternates=["/lib/reactions/surprised_owl.png", "/lib/memes/wall_fail.gif"],
            role="reaction",
            confidence=0.72,
            source="library",
            fit="contain",
        ),
        MediaInsert(
            id="media_0002",
            record=Range(start=f(14.8), duration=f(1.6)),
            provenance=P,
            query="Neymar",
            line="neymar would love this map",
            role="referential",
            slot=True,
        ),
        Music(id="music_0001", record=Range(start=0, duration=f(20)), provenance=P, asset="/lib/music/lofi_bed.m4a"),
        Effect(id="fx_0001", record=Range(start=0, duration=f(20)), provenance=P, params=SaturationParams(amount=1.1)),
    ]
    return EditIR(
        job="job_polish_eval",
        deliverable="short_ranking",
        version=1,
        timeline=TimelineSpec(name="short_ranking_v1", fps=FPS, width=1080, height=1920),
        sources={"src_vod": src},
        items=items,
        style="commentary",
    )


SFX_LIBRARY: dict[str, tuple[str, int]] = {
    "vine boom": ("/lib/sfx/vine_boom.wav", 48),
    "boom": ("/lib/sfx/vine_boom.wav", 48),
    "whoosh": ("/lib/sfx/whoosh.wav", 30),
    "ding": ("/lib/sfx/ding.wav", 40),
    "bruh": ("/lib/sfx/bruh.wav", 50),
    "record scratch": ("/lib/sfx/record_scratch.wav", 45),
}


def sfx_lookup(name: str) -> tuple[str, int] | None:
    return SFX_LIBRARY.get(name.lower().strip())
