"""Pass 3, layout/reframe: place the source into the output frame per the style's layout template.

full (16:9 long-form): the whole source frame, cropped only when the aspect differs.
facecam_top (9:16): facecam crop on top, the screen below; full-camera scenes are fitted with a blurred
fill. square_pip (1:1): the screen fills the frame with the facecam as a PiP in its own corner.
center_crop: a plain centered cover crop.
"""

from __future__ import annotations

from edit_ir import Clip, Crop, EditIR, IdAllocator, Item, Placement, Provenance, frames_to_seconds

from .context import PassContext, with_items

Rect = tuple[float, float, float, float]


def cover_crop(rect: Rect, src_w: int, src_h: int, aspect: float) -> Crop:
    """The largest crop inside `rect` (normalized) with pixel aspect `aspect` (w/h), centered on it."""
    x, y, w, h = rect
    pw, ph = w * src_w, h * src_h
    if pw / ph > aspect:
        nw = ph * aspect / src_w
        x, w = x + (w - nw) / 2, nw
    else:
        nh = pw / aspect / src_h
        y, h = y + (h - nh) / 2, nh
    x, y = max(0.0, min(1.0 - w, x)), max(0.0, min(1.0 - h, y))
    return Crop(x=round(x, 5), y=round(y, 5), w=round(min(w, 1.0), 5), h=round(min(h, 1.0), 5))


def screen_crop(facecam: Rect | None, src_w: int, src_h: int, aspect: float) -> Crop:
    """Full-height crop of the screen at `aspect`, shifted away from the facecam column when possible."""
    w = min(1.0, src_h * aspect / src_w)
    cx = 0.5
    if facecam is not None:
        fx, _, fw, _ = facecam
        if fx + fw / 2 >= 0.5:  # cam on the right: keep the crop left of it
            cx = min(0.5, fx - w / 2)
        else:
            cx = max(0.5, fx + fw + w / 2)
    cx = max(w / 2, min(1 - w / 2, cx))
    return Crop(x=round(cx - w / 2, 5), y=0.0, w=round(w, 5), h=1.0)


def layout(ir: EditIR, ctx: PassContext) -> EditIR:
    fmt = ctx.style.format
    W, H = fmt.width, fmt.height  # noqa: N806
    src_w, src_h = ctx.src_size
    fc = ctx.view.facecam
    ids = IdAllocator(i.id for i in ir.items)
    out: list[Item] = []
    for it in ir.items:
        if not (isinstance(it, Clip) and it.track == "V1"):
            out.append(it)
            continue
        mid_t = (
            frames_to_seconds(it.source_in, ctx.src_fps) + frames_to_seconds(it.record.duration, ir.timeline.fps) / 2
        )
        kind = ctx.view.layout_at(float(mid_t))
        prov = Provenance(
            pass_name="layout",
            rule=f"format.layout={fmt.layout}",
            style=ctx.style.slug,
            inputs={"scene": kind, "facecam": list(fc) if fc else None},
        )
        if fmt.layout == "full":
            # long-form: the whole frame, whatever the scene; crop only if the aspect differs
            same = abs(src_w / src_h - W / H) < 0.01
            crop = None if same else cover_crop((0.0, 0.0, 1.0, 1.0), src_w, src_h, W / H)
            out.append(it.model_copy(update={"crop": crop, "placement": Placement(), "provenance": prov}))
            continue
        if kind == "full_cam":
            out.append(
                it.model_copy(
                    update={
                        "crop": None,
                        "placement": Placement(),
                        "fit": "contain",
                        "background": "blur",
                        "provenance": prov,
                    }
                )
            )
            continue
        cam = fc if (kind == "corner_cam" and fc is not None) else None
        if fmt.layout == "facecam_top" and cam is not None:
            share = fmt.facecam_share
            top_aspect = W / (H * share)
            bottom_aspect = W / (H * (1 - share))
            out.append(
                it.model_copy(
                    update={
                        "crop": screen_crop(cam, src_w, src_h, bottom_aspect),
                        "placement": Placement(x=0, y=share, w=1, h=1 - share),
                        "provenance": prov,
                    }
                )
            )
            out.append(
                it.model_copy(
                    update={
                        "id": ids.new("clip"),
                        "track": "V2",
                        "audio": False,
                        "crop": cover_crop(cam, src_w, src_h, top_aspect),
                        "placement": Placement(x=0, y=0, w=1, h=share),
                        "provenance": prov,
                    }
                )
            )
        elif fmt.layout == "square_pip" and cam is not None:
            out.append(
                it.model_copy(
                    update={"crop": screen_crop(cam, src_w, src_h, W / H), "placement": Placement(), "provenance": prov}
                )
            )
            cam_aspect = (cam[2] * src_w) / (cam[3] * src_h)
            pw = 0.4
            ph = pw * W / cam_aspect / H
            right = cam[0] + cam[2] / 2 >= 0.5
            px = 1 - pw - 0.03 if right else 0.03
            out.append(
                it.model_copy(
                    update={
                        "id": ids.new("clip"),
                        "track": "V2",
                        "audio": False,
                        "crop": cover_crop(cam, src_w, src_h, cam_aspect),
                        "placement": Placement(x=round(px, 4), y=0.03, w=pw, h=round(ph, 4)),
                        "provenance": prov,
                    }
                )
            )
        else:
            out.append(
                it.model_copy(
                    update={"crop": screen_crop(cam, src_w, src_h, W / H), "placement": Placement(), "provenance": prov}
                )
            )
    return with_items(ir, out)
