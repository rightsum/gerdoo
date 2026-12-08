"""Video out on its own thread and socket, paced.

The 100 Hz loop only hands whole frames over; this thread sends them in bursts of CHUNK fragments with GAP_S between
bursts. Measured on the robot with the Brio at 1080p (2026-12-07): sending ~175 fragments per frame straight from
the loop stalled it (ticks up to 47 s late) and the Quest dropped more fragments than it received.

Per camera the newest frame wins: a frame already started is finished (the app drops partial frames, so cutting it
would waste what went out), and only the newest of any frames that queued behind it follows.
"""
from __future__ import annotations

import socket
import threading
import time
from collections import deque

from . import protocol as P


def split_video(out: list[tuple[bytes, tuple]]) -> tuple[list, dict]:
    """(everything that isn't video, {(cam, frame_id): (fragments, dest)}) from one tick's output, order kept."""
    rest, frames = [], {}
    for data, addr in out:
        if data[:4] != b"GDV1":
            rest.append((data, addr))
            continue
        f = P.parse_fragment(data)
        frames.setdefault((f.cam, f.frame_id), ([], addr))[0].append(data)
    return rest, frames


class VideoSender:
    CHUNK = 16        # fragments per burst
    GAP_S = 0.0015    # between bursts: at most ~10,000 fragments/s (~12 MB/s); 1080p needs ~4,200/s

    def __init__(self, sock=None, start: bool = True):
        self._own_sock = sock is None
        self.sock = sock or socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._cv = threading.Condition()
        self._pending: dict[int, tuple[list[bytes], tuple]] = {}
        self._order: deque[int] = deque()
        self._cur: list | None = None          # [fragments, dest, next index]
        self.running = True
        self.thread = threading.Thread(target=self._loop, name="video-send", daemon=True)
        if start:
            self.thread.start()

    def offer(self, cam: int, frags: list[bytes], dest: tuple) -> None:
        with self._cv:
            if cam not in self._pending:
                self._order.append(cam)
            self._pending[cam] = (list(frags), dest)
            self._cv.notify()

    def pump(self, budget: int) -> int:
        """Send up to `budget` fragments; returns how many went."""
        sent = 0
        while sent < budget:
            with self._cv:
                if self._cur is None:
                    if not self._order:
                        break
                    frags, dest = self._pending.pop(self._order.popleft())
                    self._cur = [frags, dest, 0]
                frags, dest, i = self._cur
                n = min(budget - sent, len(frags) - i)
                batch = frags[i:i + n]
                self._cur[2] = i + n
                if self._cur[2] >= len(frags):
                    self._cur = None
            for f in batch:
                try:
                    self.sock.sendto(f, dest)
                except OSError:
                    pass   # a full send buffer or a vanished route loses a fragment, never the loop
            sent += n
        return sent

    def _loop(self) -> None:
        while self.running:
            if self.pump(self.CHUNK):
                time.sleep(self.GAP_S)
                continue
            with self._cv:
                if self.running and self._cur is None and not self._order:
                    self._cv.wait(0.05)

    def close(self) -> None:
        with self._cv:
            self.running = False
            self._cv.notify()
        if self.thread.is_alive():
            self.thread.join(1.0)
        if self._own_sock:
            self.sock.close()
