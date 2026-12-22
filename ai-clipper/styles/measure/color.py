"""Picture stats of a reference (M4.2), from per-frame signalstats: brightness, contrast, saturation."""

# pyright: reportUnknownMemberType=false
from __future__ import annotations

from typing import Any

import numpy as np
import numpy.typing as npt

F64 = npt.NDArray[np.float64]


def measure_color(stats: dict[str, F64]) -> dict[str, Any]:
    if not len(stats.get("yavg", [])):
        return {}
    return {
        "brightness": round(float(np.median(stats["yavg"])), 1),
        "contrast": round(float(np.median(stats["yhigh"] - stats["ylow"])), 1),
        "saturation": round(float(np.median(stats["satavg"])), 1),
    }
