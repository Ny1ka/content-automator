"""Pass 6, media inserts (§7.5; external-media plan §3; M5.3, ADR 0029).

1. **Lines.** The transcript inside the kept footage, split at pauses and sentence ends, each with the
   triggers measured in references (ADR 0024): names, a reaction sound, a loud moment, a pause before,
   and words that point at something ("this is", "look").
2. **Score.** Each line's triggers against the preset's learned rules: how often that trigger came
   before an insert in the references, and which kind of media it got.
3. **Choose.** The on-device model picks which lines get an insert and writes each a search query
   (INSERT_PLAN). The rules fallback takes the top lines with their keywords. The budget is the
   preset's inserts per minute.
4. **Find.** The role decides where to look (`media.finder`). Under the role's confidence bar, the
   safe fallback applies (§3.6):
   - **non-essential:** dropped, and the next-best line is tried instead;
   - **essential** (something named and pointed at: "this is Lisbon"): an open slot. It's a self-made
     text card if the preset uses text cards, otherwise nothing that renders.
5. **Callbacks** (M5.4, `media.callbacks`) come from the VOD itself: a chat card when a line reads out
   or answers a chat message (presets that use screenshots or text cards), and an instant replay of
   what a reaction was to (presets that use clips). They're never essential: under the bar, no callback.

An insert never moves a cut, a caption or the A-roll. Zooms under a large insert are removed (§7.5
step 4: emphasis never overlaps an insert).
"""

from __future__ import annotations

import functools
import logging
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from edit_ir import EditIR, IdAllocator, Item, MediaInsert, Placement, Provenance, Range, Zoom
from index.view import Word
from media.callbacks import ChatCallback, ReplayCallback, chat_callback, content_words, replay_callback
from media.finder import BAR, Found, Want

from .context import PassContext, RecordMap, with_items

log = logging.getLogger("passes.inserts")

LINE_GAP_S = 0.5  # a pause this long ends a line (ADR 0024's "line before")
MAX_LINE_WORDS = 14
NAME_CONF = 0.5  # a name the transcriber wasn't sure of isn't searched for
REACTION_NEAR_S = 1.0
HOOK_S = 1.0  # no insert over the first second (the hook)
MIN_GAP_S = 1.5  # between one insert's end and the next one's start
ATTEMPTS = 3  # lines tried per insert in the budget, before giving up

POINTING = re.compile(
    r"\b(this is|that'?s|here'?s|look at|look|check (this|it) out|see this|this guy|this one)\b", re.I
)
TIME_PHRASE = re.compile(
    r"\b((\d+|a few|few|two|three|four|five|ten|twenty|several|many) (seconds?|minutes?|hours?|days?|weeks?|"
    r"months?|years?|games?|rounds?) later|meanwhile|the next (day|morning|game|round)|later that (day|night))\b",
    re.I,
)
_COMMON = frozenset(
    "i i'm im i've i'll i'd oh okay ok yeah yes no the and but so what that this like just well wait bro dude "
    "guys chat hey hi let's lets we you he she they it is was are a an my our your his her its there here "
    "god jesus lord man mate sir hello thank thanks please why how when where who now then".split()
)
_STOP = _COMMON | frozenset(
    "about after again all also am any as at be because been before being both by can could did do does doing "
    "down for from get got had has have having if in into just me more most much must not of off on once only "
    "or other out over own same should some such than their them these those through to too under until up "
    "very want was way were will with would really gonna wanna kinda actually literally thing things stuff "
    "know think going something anything everything right good bad".split()
)
REACTIONS = {
    "laugh": "laughing", "lol": "laughing", "lmao": "laughing", "haha": "laughing", "scream": "screaming shocked",
    "gasp": "shocked surprised", "what the": "shocked", "no way": "shocked", "oh my god": "shocked", "omg": "shocked",
    "bruh": "unimpressed", "cheer": "celebrating", "let's go": "celebrating", "lets go": "celebrating",
}  # fmt: skip
DEFAULT_RULES: dict[str, tuple[str, float]] = {  # trigger -> (media, share) when the preset has no rules
    "names": ("photo", 0.6), "reaction": ("meme", 0.5), "says_what_it_shows": ("photo", 0.5),
    "loud": ("meme", 0.3), "pause": ("meme", 0.2), "line": ("meme", 0.1),
}  # fmt: skip


@dataclass
class Line:
    id: str
    words: list[Word]
    start: int  # record frames
    end: int
    triggers: set[str] = field(default_factory=lambda: set[str]())
    names: list[tuple[str, int]] = field(default_factory=lambda: list[tuple[str, int]]())  # (name, record frame)
    pointing: bool = False
    score: float = 0.0
    media: str = "meme"
    sound: str = ""  # the reaction sound near it, if any
    chat: ChatCallback | None = None  # the chat message it reads out or answers (M5.4)
    replay: ReplayCallback | None = None  # what its reaction was to, to show again (M5.4)

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words).strip()


@dataclass
class Pick:
    line: Line
    role: str
    query: str
    name: str = ""
    essential: bool = False
    card: str = ""  # text for a self-made text card
    callback: str = ""  # "chat" | "replay": made from the VOD, nothing to find
    kinds: tuple[str, ...] = ("image", "video")


def _clean(t: str) -> str:
    return re.sub(r"^[^\w']+|[^\w']+$", "", t)


@functools.cache
def _lower_words(index_dir: str) -> frozenset[str]:
    """Words the transcript also has in lower case: "Above" mid-sentence is still "above", not a name."""
    from index.view import IndexView

    view = IndexView(Path(index_dir))
    seen: dict[str, int] = {}
    for w in view.words:
        t = _clean(w.text)
        if t and t[0].islower():
            seen[t] = seen.get(t, 0) + 1
    return frozenset(k for k, n in seen.items() if n >= 2)


def _is_name(w: Word, first: bool, ordinary: frozenset[str] = frozenset()) -> bool:
    t = _clean(w.text)
    if len(t) < 3 or w.conf < NAME_CONF or t.lower() in _COMMON or t.lower() in ordinary:
        return False
    if not t[0].isupper() or (t.isupper() and len(t) > 4):  # shouting isn't a name
        return False
    return not first


def lines_in(ctx: PassContext, rm: RecordMap) -> list[Line]:
    a, b = ctx.window
    words = [w for w in ctx.view.words_between(a, b) if w.text.strip()]
    out: list[Line] = []
    cur: list[tuple[Word, int]] = []

    def flush() -> None:
        if cur:
            fps = float(rm.tl_fps)
            last, last_rec = cur[-1]
            end = last_rec + max(1, round((last.end - last.start) * fps))
            out.append(Line(f"L{len(out) + 1}", [w for w, _ in cur], cur[0][1], end))
            cur.clear()

    prev: Word | None = None
    prev_rec = -1
    for w in words:
        rec = rm.to_record(w.start)
        if rec is None:
            flush()
            prev = None
            continue
        gap = (w.start - prev.end) if prev else 0.0
        jump = prev is not None and rec < prev_rec  # (never, but keep lines in record order)
        cut = prev is not None and rm.clip_at(rec) is not rm.clip_at(prev_rec)
        if cur and (gap >= LINE_GAP_S or jump or len(cur) >= MAX_LINE_WORDS or (cut and gap > 0.15)):
            flush()
        cur.append((w, rec))
        if re.search(r"[.!?]$", w.text) and len(cur) >= 3:
            flush()
        prev, prev_rec = w, rec
    flush()
    return out


def mark_triggers(lines: list[Line], ctx: PassContext) -> None:
    sounds = [e for e in ctx.view.sound_events if e.get("type") in ("laugh", "scream", "gasp", "cheer")]
    loud = ctx.view.loudness if ctx.view.has("loudness_m.npy") else None
    base = float(sorted(loud.tolist())[len(loud) // 2]) if loud is not None and len(loud) else 0.0
    ordinary = _lower_words(str(ctx.view.dir))
    for k, ln in enumerate(lines):
        t0, t1 = ln.words[0].start, ln.words[-1].end
        ln.triggers.add("line")
        prev_end = lines[k - 1].words[-1].end if k else None
        if prev_end is None or t0 - prev_end >= LINE_GAP_S:
            ln.triggers.add("pause")
        name_words: list[tuple[str, int]] = []
        run: list[str] = []
        run_rec = 0
        for i, w in enumerate(ln.words):
            if _is_name(w, first=(i == 0), ordinary=ordinary):
                if not run:
                    run_rec = ln.start + _offset(ln, i, ctx)
                run.append(re.sub(r"['’]s$", "", _clean(w.text)))
            elif run:
                name_words.append((" ".join(run), run_rec))
                run = []
        if run:
            name_words.append((" ".join(run), run_rec))
        ln.names = name_words
        if name_words:
            ln.triggers.update({"names", "says_what_it_shows"})
        ln.pointing = bool(POINTING.search(ln.text))
        if ln.pointing and name_words:
            ln.triggers.add("says_what_it_shows")
        near = [e for e in sounds if t1 - REACTION_NEAR_S <= float(e["start"]) <= t1 + REACTION_NEAR_S]
        if near:
            ln.triggers.add("reaction")
            ln.sound = str(near[0]["type"])
        if loud is not None and ctx.view.loudness_at(t1) >= base + 6:
            ln.triggers.add("loud")
        if ctx.view.chat_messages:
            ln.chat = chat_callback(ctx.view, ln.text, t0, t1)
        if "reaction" in ln.triggers:
            spec = ctx.style.inserts
            ln.replay = replay_callback(ctx.view, ln.text, t1, (spec.min_s + spec.max_s) / 2, sounds=sounds)


def _offset(ln: Line, i: int, ctx: PassContext) -> int:
    return round((ln.words[i].start - ln.words[0].start) * float(ctx.timeline_fps))


def score_lines(lines: list[Line], ctx: PassContext, total: int) -> None:
    rules = ctx.style.inserts.rules
    fps = float(ctx.timeline_fps)
    if rules:
        counts: dict[str, int] = {}
        for r in rules:
            counts[r.trigger] = counts.get(r.trigger, 0) + max(1, r.count)
        all_n = max(1, sum(counts.values()))
        table = {(r.trigger, r.media): (counts[r.trigger] / all_n) * r.share for r in rules}
    else:
        table = {(t, m): s for t, (m, s) in DEFAULT_RULES.items()}
    uses_cards = _uses(ctx, "text_card")
    for ln in lines:
        best, media = 0.0, "meme"
        for (trig, med), w in table.items():
            if trig not in ln.triggers:
                continue
            if med == "text_card" and not TIME_PHRASE.search(ln.text):
                continue  # a text card needs something worth putting on one
            if med in ("photo", "screenshot") and trig == "says_what_it_shows" and not ln.names:
                continue
            if med == "meme" and not (ln.sound or _reaction_word(ln.text)):
                continue  # a meme answers a reaction: loudness or a pause alone put one on random lines (M5.3)
            if w > best:
                best, media = w, med
        if uses_cards and TIME_PHRASE.search(ln.text):
            best, media = max(best, 0.5), "text_card"
        bar = BAR["callback"]
        if ln.chat is not None and ln.chat.confidence >= bar:
            # a card of what chat said stands in for the references' screenshots and cards
            w = max((v for (_, m), v in table.items() if m in ("screenshot", "text_card")), default=0.0)
            if w > 0 and w + 0.2 > best:
                best, media = w + 0.2, "chat_card"
        if ln.replay is not None and ln.replay.confidence >= bar:
            w = max((v for (t, m), v in table.items() if m == "clip" and t in ln.triggers), default=0.0)
            if w > 0 and w + 0.1 > best:
                best, media = w + 0.1, "replay"
        best += 0.2 if (ln.pointing and ln.names) else 0.0
        if ln.start < HOOK_S * fps or ln.end > total - fps:
            best *= 0.3
        ln.score, ln.media = round(best, 4), media


def _uses(ctx: PassContext, media: str) -> bool:
    return any(r.media == media for r in ctx.style.inserts.rules)


def keywords(text: str, n: int = 4) -> str:
    ws = [_clean(w).lower() for w in text.split()]
    keep = [w for w in ws if len(w) >= 4 and w not in _STOP and not w.isdigit()]
    return " ".join(list(dict.fromkeys(keep))[:n])


def _reaction_word(text: str) -> str:
    low = text.lower()
    return next((k for k in REACTIONS if re.search(rf"\b{re.escape(k)}\b", low)), "")


def reaction_query(ln: Line) -> str:
    if ln.sound in REACTIONS:
        return REACTIONS[ln.sound]
    low = ln.text.lower()
    for k, q in REACTIONS.items():
        if re.search(rf"\b{re.escape(k)}\b", low):
            return q
    return "shocked reaction"


def to_pick(ln: Line, query: str | None = None) -> Pick | None:
    if ln.media == "chat_card" and ln.chat is not None:
        return Pick(ln, "callback", f"chat: {ln.chat.user}", callback="chat")
    if ln.media == "replay" and ln.replay is not None:
        return Pick(ln, "callback", f"replay: the {ln.replay.sound}", callback="replay")
    if ln.media == "text_card":
        m = TIME_PHRASE.search(ln.text)
        card = (m.group(0) if m else "").strip()
        return Pick(ln, "illustrative", card, card=card[:1].upper() + card[1:]) if card else None
    if ln.media in ("photo", "screenshot") and ln.names:
        name = ln.names[0][0]
        return Pick(ln, "referential", name, name=name, essential=ln.pointing, kinds=("image",))
    if ln.media == "meme":
        return Pick(ln, "reaction", query or reaction_query(ln))
    q = query or keywords(ln.text)
    if not q:
        return None
    kinds = ("video",) if ln.media == "clip" else ("image", "video")
    return Pick(ln, "illustrative", q, kinds=kinds)


def choose(lines: list[Line], n: int, ctx: PassContext) -> list[Pick]:
    """Lines to try, in order: the model's picks first (when a router is set), then the rest by score."""
    ranked = sorted((ln for ln in lines if ln.score > 0), key=lambda ln: (-ln.score, ln.start))
    offered = ranked[: max(4, 3 * n)]
    queries: dict[str, str] = {}
    order: list[str] = []
    if ctx.router is not None and offered:
        from ai.router import Budget
        from ai.tasks import INSERT_PLAN

        inputs = {
            "count": n,
            "line_ids": [ln.id for ln in offered],
            "lines": "\n".join(
                f"{ln.id}: “{ln.text}” ({', '.join(sorted(ln.triggers - {'line'})) or 'plain'};"
                f" {ln.media.replace('_', ' ')})"
                for ln in offered
            ),  # fmt: skip
        }
        res = ctx.router.run(INSERT_PLAN, inputs, budget=Budget.short())
        for p in res.value.picks:
            if p.line not in order:
                order.append(p.line)
                queries[p.line] = p.query
    by_id = {ln.id: ln for ln in offered}
    seq = [by_id[i] for i in order if i in by_id] + [ln for ln in ranked if ln.id not in order]
    picks: list[Pick] = []
    for ln in seq:
        own = ln.media in ("photo", "screenshot", "chat_card", "replay")
        p = to_pick(ln, queries.get(ln.id) if not own else None)
        if p is not None:
            picks.append(p)
    return picks


def _band(ir: EditIR, placement: str) -> Placement:
    W, H = ir.timeline.width, ir.timeline.height  # noqa: N806
    if placement == "full":
        return Placement()
    if placement == "band":
        cam = next((c for c in ir.items if c.kind == "clip" and c.track == "V2"), None)
        if cam is not None and cam.placement.y + cam.placement.h <= 0.6:  # pyright: ignore[reportAttributeAccessIssue]
            top = cam.placement.y + cam.placement.h  # pyright: ignore[reportAttributeAccessIssue]
            return Placement(x=0, y=round(top, 4), w=1, h=round(1 - top, 4))
        return Placement(x=0, y=0.2, w=1, h=0.6)
    if H > W:  # a box over the upper middle of a vertical frame
        return Placement(x=0.1, y=0.12, w=0.8, h=0.4)
    return Placement(x=0.25, y=0.15, w=0.5, h=0.5)


STICKER_BOX = 0.6  # a cut-out (transparent) picture takes this share of the box, centred (M5.3 eval)


def _cutout(path: str) -> bool:
    """A sticker or cut-out: a still whose edges are see-through. Cropping one to fill the box cuts it up."""
    if not path.lower().endswith((".png", ".webp", ".gif")):
        return False
    try:
        from PIL import Image

        with Image.open(path) as im:
            if "A" not in im.getbands() and "transparency" not in im.info:
                return False
            a = im.convert("RGBA").getchannel("A")
            w, h = a.size
            corners = [a.getpixel((0, 0)), a.getpixel((w - 1, 0)), a.getpixel((0, h - 1)), a.getpixel((w - 1, h - 1))]
            return sum(1 for c in corners if isinstance(c, int) and c < 32) >= 2
    except OSError:
        return False


def _sticker_box(box: Placement) -> Placement:
    w, h = box.w * STICKER_BOX, box.h * STICKER_BOX
    return Placement(
        x=round(box.x + (box.w - w) / 2, 4), y=round(box.y + (box.h - h) / 2, 4), w=round(w, 4), h=round(h, 4)
    )


def _fit(f: Found, box: Placement, ir: EditIR) -> Literal["cover", "contain"]:
    if not f.width or not f.height:
        return "cover"
    want = (box.w * ir.timeline.width) / (box.h * ir.timeline.height)
    return "cover" if abs(math.log((f.width / f.height) / want)) <= math.log(1.35) else "contain"


def inserts(ir: EditIR, ctx: PassContext) -> EditIR:
    spec = ctx.style.inserts
    if not spec.enabled or spec.per_min <= 0:
        return ir
    fps = float(ir.timeline.fps)
    rm = RecordMap(ir, ctx.src_fps)
    total = rm.duration
    if total <= 0:
        return ir
    minutes = total / fps / 60
    n = int(spec.per_min * minutes + 0.5) or (1 if spec.per_min * minutes >= 0.35 else 0)
    report: dict[str, Any] = {"budget": n, "placed": 0, "slots": 0, "dropped": [], "tried": 0}
    ctx.report["inserts"] = report
    if n == 0:
        return ir
    lines = lines_in(ctx, rm)
    mark_triggers(lines, ctx)
    score_lines(lines, ctx, total)
    picks = choose(lines, n, ctx)
    box = _band(ir, spec.placement)
    lo, hi = round(spec.min_s * fps), round(spec.max_s * fps)
    dur = max(lo, min(hi, round((spec.min_s + spec.max_s) / 2 * fps)))
    gap = round(MIN_GAP_S * fps)
    ids = IdAllocator(i.id for i in ir.items)
    taken: list[tuple[int, int]] = []
    used: set[str] = set()
    new: list[MediaInsert] = []
    uses_cards = _uses(ctx, "text_card")
    finder = ctx.media
    for pick in picks:
        if len(new) >= n or report["tried"] >= ATTEMPTS * n:
            break
        ln = pick.line
        start = pick.line.names[0][1] if pick.role == "referential" and ln.names else ln.end
        if pick.callback == "chat" and ln.chat is not None:
            start = _chat_start(ln, ln.chat, ctx)  # up from the first word that reads or names it
        start = max(round(HOOK_S * fps), min(start, total - lo))
        length = min(dur, total - start)
        if length < lo or any(start < b + gap and a < start + length + gap for a, b in taken):
            continue
        report["tried"] += 1
        found: list[Found] = []
        if pick.card or pick.callback:
            found = []  # self-made, or from the VOD: nothing to find
        elif finder is not None:
            aspect = (box.w * ir.timeline.width) / (box.h * ir.timeline.height)
            found = finder.find(Want(pick.role, pick.query, pick.name, pick.kinds, aspect, length / fps))
        seen_before = bool(found)
        found = [f for f in found if f.ref not in used]  # one short doesn't show the same file twice
        best = found[0] if found else None
        chosen: Found | None = None
        failed: str | None = None
        dup = seen_before and not found  # everything it found is already in this short
        if not (pick.card or pick.callback) and finder is not None:
            for cand in found:
                if cand.confidence < BAR[pick.role]:
                    break
                pre = cand.ref
                try:
                    cand = finder.materialize(cand)
                except Exception as e:  # noqa: BLE001 (a failed download is a miss, not a failed build)
                    failed = f"download failed: {str(e)[:80]}"
                    continue
                if cand.path in used:
                    used.add(pre)
                    dup = True
                    continue
                used.add(pre)  # "source:id" before download, the file after: the same picture
                chosen = cand
                break
        rule = f"inserts.rules:{','.join(sorted(ln.triggers))}"
        inputs = {"line": ln.id, "score": ln.score, "media": ln.media}
        base: dict[str, Any] = {
            "id": ids.new("media"), "record": Range(start=start, duration=length), "placement": box,
            "query": pick.query, "role": pick.role, "line": ln.text[:200],
            "provenance": Provenance(pass_name="inserts", rule=rule, style=ctx.style.slug, inputs=inputs),
        }  # fmt: skip
        over: dict[str, Any] | None
        if pick.callback:
            over = _callback(ctx, ir, rm, pick, box)
            if over is None:
                report["dropped"].append({"line": ln.text[:80], "role": "callback", "query": pick.query,
                                          "why": "no source footage"})  # fmt: skip
                continue
        elif pick.card:
            card = _card(ctx, ir, pick.card)
            over = {"asset": str(card), "source": "generated", "license": "own", "confidence": 1.0,
                                    "placement": Placement()}  # fmt: skip
        elif chosen is not None:
            best = chosen
            over = {
                "asset": best.path, "fit": _fit(best, box, ir), "confidence": best.confidence, "source": best.source,
                "license": best.license, "credit": best.credit or None,
                "alternates": [f.ref for f in found[1:6] if f.ref],
            }  # fmt: skip
            if _cutout(best.path):  # shown whole, smaller, with the footage around it
                over |= {"fit": "contain", "background": "none", "placement": _sticker_box(box)}
        elif pick.essential and not dup:  # the thing was already shown: no slot to fill
            card = _card(ctx, ir, pick.name or pick.query) if uses_cards else None
            over = {
                "placement": Placement() if card else box, "asset": str(card or ""), "slot": True,
                "confidence": best.confidence if best else 0.0, "source": "generated" if card else None,
                "alternates": [f.ref for f in found[:6] if f.ref],
            }  # fmt: skip
            report["slots"] += 1
        else:
            why = (
                failed
                or (
                    f"best {best.confidence:.2f} < {BAR[pick.role]}"
                    if best and best.confidence < BAR[pick.role]
                    else ""
                )
                or ("already shown in this short" if dup else "nothing found")
            )
            report["dropped"].append({"line": ln.text[:80], "role": pick.role, "query": pick.query, "why": why})
            continue
        new.append(MediaInsert.model_validate({**base, **over}))
        taken.append((start, start + length))
        if best is not None and over.get("asset") == best.path:
            used.add(best.ref)
    report["placed"] = sum(1 for m in new if not m.slot)
    if finder is not None:
        report["source_errors"] = finder.errors[-3:]
    big = [m for m in new if m.asset and m.placement.w * m.placement.h >= 0.5]
    keep: list[Item] = [
        i for i in ir.items if not (isinstance(i, Zoom) and any(i.record.span.overlaps(m.record.span) for m in big))
    ]
    report["zooms_removed"] = len(ir.items) - len(keep)
    log.info("inserts", extra={k: v for k, v in report.items() if k != "dropped"})
    return with_items(ir, [*keep, *new])


def _card(ctx: PassContext, ir: EditIR, text: str) -> Any:
    """A self-made text card in the preset's caption font (cached by content in the data folder)."""
    from index.paths import data_root
    from media.generate import text_card

    cs = ctx.style.captions
    out = data_root() / "media_cache" / "cards"
    return text_card(text, ir.timeline.width, ir.timeline.height, out, font=cs.font, uppercase=cs.uppercase,
                     fill=cs.fill, stroke=cs.stroke_color, stroke_px=max(4, cs.stroke_px))  # fmt: skip


CHAT_CARD_W = 0.8  # of the frame's width


def _chat_start(ln: Line, chat: ChatCallback, ctx: PassContext) -> int:
    msg = content_words(chat.text)
    handle = re.sub(r"[^a-z]", "", chat.user.lower())
    for i, w in enumerate(ln.words):
        t = re.sub(r"[^a-z0-9']", "", w.text.lower())
        if len(t) >= 3 and (t in msg or t in handle):
            return ln.start + _offset(ln, i, ctx)
    return ln.start


def _callback(ctx: PassContext, ir: EditIR, rm: RecordMap, pick: Pick, box: Placement) -> dict[str, Any] | None:
    """The IR fields for a callback from the VOD: a chat card, or a replay of the gameplay."""
    from fractions import Fraction

    from PIL import Image

    from edit_ir.timebase import seconds_to_frames
    from index.paths import data_root
    from media.generate import chat_card

    ln = pick.line
    W, H = ir.timeline.width, ir.timeline.height  # noqa: N806
    if pick.callback == "chat" and ln.chat is not None:
        png = chat_card(ln.chat.user, ln.chat.text, round(W * CHAT_CARD_W), data_root() / "media_cache" / "cards")
        with Image.open(png) as im:
            ch = im.height / H
        y = min(max(box.y + 0.04, 0.0), 1 - ch)
        return {
            "asset": str(png), "placement": Placement(x=round((1 - CHAT_CARD_W) / 2, 4), y=round(y, 4), w=CHAT_CARD_W,
                                                      h=round(ch, 4)),
            "fit": "contain", "background": "none", "source": "chat", "license": "own",
            "confidence": ln.chat.confidence, "query": f"chat: {ln.chat.user}: {ln.chat.text[:120]}",
        }  # fmt: skip
    if pick.callback == "replay" and ln.replay is not None:
        clip = rm.clip_at(max(0, ln.end - 1))
        src = ir.sources.get(clip.source_id) if clip is not None else None
        if clip is None or src is None:
            return None
        fps = Fraction(ir.timeline.fps)
        return {
            "asset": src.path, "source_in": seconds_to_frames(ln.replay.src_start, fps), "crop": clip.crop,
            "fit": "cover", "source": "vod", "license": "own", "confidence": ln.replay.confidence,
            "query": f"replay: {ln.replay.why}",
        }  # fmt: skip
    return None
