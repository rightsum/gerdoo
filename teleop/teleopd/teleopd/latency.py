"""Latency numbers for spec 6.12: rolling percentiles of the newest samples (milliseconds)."""
from __future__ import annotations

from collections import deque

import numpy as np


class Percentiles:
    def __init__(self, maxlen: int = 1000):
        self.v: deque = deque(maxlen=maxlen)

    def add(self, x: float) -> None:
        self.v.append(float(x))

    def summary(self) -> dict:
        if not self.v:
            return {"p50": None, "p95": None, "max": None, "n": 0}
        a = np.fromiter(self.v, float)
        return {"p50": float(np.percentile(a, 50)), "p95": float(np.percentile(a, 95)), "max": float(a.max()),
                "n": len(a)}

    def text(self, name: str) -> str:
        s = self.summary()
        if not s["n"]:
            return f"{name} -"
        return f"{name} p50 {s['p50']:.1f} p95 {s['p95']:.1f} max {s['max']:.1f} ms"
