"""MobileCLIP S0 text–image embeddings, on-device (ADR 0027; Nyika approved the model 2026-12-22).

The weights are Apple's MobileCLIP S0 (v1), under Apple's sample-code licence for weights
(apple/ml-mobileclip LICENSE_weights_data), in the ONNX export `Xenova/mobileclip_s0`. MobileCLIP2 is
research-only (apple-amlr), so it isn't used. fp16 text and vision models: 110 MB, the same zero-shot
top-1 as fp32 on the macOS sample pictures (95%), where the int8 text model dropped to 81%
(eval/results/m51_library.md).

Nothing is downloaded unless `download()` is called (first run's optional model step, or
`engine models get clip`). Without the model, search falls back to names, OCR and Vision labels.
"""

from __future__ import annotations

import hashlib
import threading
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import numpy as np
import numpy.typing as npt

from common import https
from index.paths import data_root

F32 = npt.NDArray[np.float32]

REPO = "Xenova/mobileclip_s0"
REVISION = "757d59c9c6870a76a4b0306f05f5061bca15c39f"
SIZE = 256  # input side; resize the short edge, centre-crop, scale to 0–1 (no mean/std)
CONTEXT = 77
DIM = 512


@dataclass(frozen=True)
class ModelFile:
    name: str
    remote: str
    sha256: str
    size: int


FILES = (
    ModelFile(
        "vision_model_fp16.onnx", "onnx/vision_model_fp16.onnx",
        "22b1d36ecc6837e8205aee05003440a25e1c1ee0c7e2945dbb9dd597211c59dc", 22876479,
    ),
    ModelFile(
        "text_model_fp16.onnx", "onnx/text_model_fp16.onnx",
        "2f74b7b3abd9f3a70dcc60115f627bbadb9534606ac841400f9841f49bf980cc", 84971030,
    ),
    ModelFile(
        "tokenizer.json", "tokenizer.json",
        "72ed5c96db5729294468543e4bc75fce14ca63f58e37300290189ba1c1e52b85", 2224081,
    ),
)  # fmt: skip
TOTAL_BYTES = sum(f.size for f in FILES)


def model_dir(root: Path | None = None) -> Path:
    return (root or data_root()) / "components" / "mobileclip_s0"


def installed(root: Path | None = None) -> bool:
    d = model_dir(root)
    return all((d / f.name).is_file() and (d / f.name).stat().st_size == f.size for f in FILES)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(progress: Callable[[float, str], None] | None = None, root: Path | None = None) -> Path:
    """Fetch the pinned files from Hugging Face, checking each one's SHA-256. A network call: only on the
    user's request."""
    d = model_dir(root)
    d.mkdir(parents=True, exist_ok=True)
    done = 0
    for f in FILES:
        dest = d / f.name
        if dest.is_file() and dest.stat().st_size == f.size and _sha256(dest) == f.sha256:
            done += f.size
            continue
        url = f"https://huggingface.co/{REPO}/resolve/{REVISION}/{f.remote}"
        tmp = dest.with_suffix(".part")
        req = urllib.request.Request(url, headers={"User-Agent": "content-automator/0.5"})
        with https.urlopen(req, timeout=60) as resp, open(tmp, "wb") as out:  # noqa: S310 (pinned https)
            while block := resp.read(1 << 20):
                out.write(block)
                done += len(block)
                if progress:
                    progress(min(1.0, done / TOTAL_BYTES), f"{done // 1_000_000} of {TOTAL_BYTES // 1_000_000} MB")
        if _sha256(tmp) != f.sha256:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"{f.name}: checksum mismatch; nothing was installed")
        tmp.replace(dest)
    return d


def preprocess(path: Path) -> F32:
    """CLIP preprocessing for one image file: 3×256×256 floats in 0–1."""
    from PIL import Image

    with Image.open(path) as im0:
        im = im0.convert("RGB")
    w, h = im.size
    s = SIZE / min(w, h)
    im = im.resize((max(SIZE, round(w * s)), max(SIZE, round(h * s))), Image.Resampling.BICUBIC)
    w, h = im.size
    left, top = (w - SIZE) // 2, (h - SIZE) // 2
    im = im.crop((left, top, left + SIZE, top + SIZE))
    return (np.asarray(im, dtype=np.float32) / 255.0).transpose(2, 0, 1)


def _norm(x: npt.NDArray[Any]) -> F32:
    y: F32 = x.astype(np.float32)
    n: F32 = np.linalg.norm(y, axis=1, keepdims=True)  # pyright: ignore[reportUnknownMemberType]
    return cast(F32, y / np.maximum(n, 1e-8))


class Clip:
    """Lazy, thread-safe embedder. `Clip.load()` returns None when the model isn't installed."""

    _shared: Clip | None = None
    _lock = threading.Lock()

    def __init__(self, folder: Path) -> None:
        import onnxruntime as ort  # pyright: ignore[reportMissingTypeStubs]
        from tokenizers import Tokenizer

        rt: Any = ort
        opts: Any = rt.SessionOptions()
        opts.log_severity_level = 3
        prov = ["CPUExecutionProvider"]
        self._vision: Any = rt.InferenceSession(str(folder / FILES[0].name), opts, providers=prov)
        self._text: Any = rt.InferenceSession(str(folder / FILES[1].name), opts, providers=prov)
        self._tok = Tokenizer.from_file(str(folder / FILES[2].name))
        self._run = threading.Lock()

    @classmethod
    def load(cls, root: Path | None = None) -> Clip | None:
        if not installed(root):
            return None
        with cls._lock:
            if cls._shared is None:
                cls._shared = Clip(model_dir(root))
            return cls._shared

    def images(self, paths: Sequence[Path], batch: int = 16) -> F32:
        out: list[F32] = []
        for i in range(0, len(paths), batch):
            px: F32 = np.stack([preprocess(p) for p in paths[i : i + batch]])  # pyright: ignore[reportUnknownMemberType]
            with self._run:
                res: Any = self._vision.run(None, {"pixel_values": px})[0]
            out.append(_norm(np.asarray(res)))
        if not out:
            return np.zeros((0, DIM), np.float32)
        return np.concatenate(out)  # pyright: ignore[reportUnknownMemberType]

    def texts(self, texts: Sequence[str]) -> F32:
        if not texts:
            return np.zeros((0, DIM), np.float32)
        ids = np.zeros((len(texts), CONTEXT), dtype=np.int64)
        for i, t in enumerate(texts):
            enc = list(self._tok.encode(t.lower()).ids)
            if len(enc) > CONTEXT:  # keep the end-of-text token: the model pools at it
                enc = [*enc[: CONTEXT - 1], enc[-1]]
            ids[i, : len(enc)] = enc
        with self._run:
            res: Any = self._text.run(None, {"input_ids": ids})[0]
        return _norm(np.asarray(res))
