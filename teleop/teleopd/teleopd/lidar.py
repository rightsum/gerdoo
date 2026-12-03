"""The real robot's LiDAR for teleopd: robot-face/scan_bridge.py sends every scan as JSON in one UDP datagram to
127.0.0.1:47120; LidarListener keeps the newest one as 360 ranges in mm by bearing (degrees CCW from forward,
0 = no return). A scan older than MAX_AGE_S is never used (the drive assist then treats the LiDAR as unknown)."""
from __future__ import annotations

import json
import math
import socket

import numpy as np

PORT = 47120
MAX_AGE_S = 0.5


def scan_to_bearings(payload: dict, offset_deg: float = 0.0) -> np.ndarray:
    """ROS LaserScan angles (CCW from the LiDAR's zero) plus the mounting offset; the nearest point wins a bearing."""
    out = np.zeros(360, dtype=np.int32)
    a0, inc = float(payload["angle_min"]), float(payload["angle_increment"])
    for i, r in enumerate(payload["ranges"]):
        if r is None or not r > 0:
            continue
        mm = int(round(float(r) * 1000))
        b = int(round(math.degrees(a0 + i * inc) + offset_deg)) % 360
        if out[b] == 0 or mm < out[b]:
            out[b] = mm
    return out


class LidarListener:
    def __init__(self, port: int = PORT, offset_deg: float = 0.0, bind: str = "127.0.0.1"):
        self.offset_deg = offset_deg
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((bind, port))
        self.sock.setblocking(False)
        self.port = self.sock.getsockname()[1]
        self.latest: np.ndarray | None = None
        self.t_latest = -1e9

    def poll(self, now: float) -> np.ndarray | None:
        """Drain the socket, keep the newest good scan (stamped with `now`), return it while fresh."""
        newest = None
        while True:
            try:
                data = self.sock.recv(65535)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                break
            try:
                newest = scan_to_bearings(json.loads(data), self.offset_deg)
            except (ValueError, KeyError, TypeError):
                continue
        if newest is not None:
            self.latest, self.t_latest = newest, now
        return self.latest if now - self.t_latest <= MAX_AGE_S else None

    def close(self) -> None:
        self.sock.close()
