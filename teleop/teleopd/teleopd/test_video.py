"""A test-pattern JPEG camera for the UDP video path, and a delay line that emulates camera + network latency."""
from __future__ import annotations

import io
from collections import deque

import numpy as np
from PIL import Image, ImageDraw


class TestPatternCamera:
    __test__ = False  # not a pytest class

    def __init__(self, size=(1280, 720)):
        self.size = size
        w, h = size
        yy, xx = np.mgrid[0:h, 0:w]
        grid = ((xx // 80 + yy // 80) % 2).astype(np.uint8)
        base = np.stack([40 + 30 * grid, 50 + 30 * grid, 60 + 40 * grid], axis=-1).astype(np.uint8)
        self.base = Image.fromarray(base)

    def frame(self, frame_id: int, pan: float, tilt: float) -> bytes:
        img = self.base.copy()
        d = ImageDraw.Draw(img)
        d.text((40, 40), f"GERDOO TEST PATTERN  frame {frame_id}", fill=(255, 220, 120))
        d.text((40, 70), f"pan {np.degrees(pan):+.1f} deg  tilt {np.degrees(tilt):+.1f} deg", fill=(120, 220, 255))
        w, h = self.size
        d.line([(w // 2 - 20, h // 2), (w // 2 + 20, h // 2)], fill=(255, 255, 255), width=2)
        d.line([(w // 2, h // 2 - 20), (w // 2, h // 2 + 20)], fill=(255, 255, 255), width=2)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=80)
        return buf.getvalue()


class DelayLine:
    def __init__(self, delay_s: float):
        self.delay_s = delay_s
        self.q: deque = deque()

    def push(self, t: float, item) -> None:
        self.q.append((t, item))

    def pop_ready(self, t: float) -> list:
        out = []
        while self.q and t - self.q[0][0] >= self.delay_s - 1e-9:
            out.append(self.q.popleft()[1])
        return out
