"""The real robot's LiDAR: scan_bridge.py sends each scan as JSON over UDP; teleopd turns it into 360 bearings."""
import dataclasses
import json
import math
import socket

import numpy as np
import pytest

from teleopd import protocol as P
from teleopd.lidar import LidarListener, scan_to_bearings


def scan(points: dict[float, float | None], n: int = 720) -> dict:
    """A scan_bridge payload: angle_min -pi, n points, the given (angle deg -> metres) set, the rest no return."""
    inc = 2 * math.pi / n
    ranges = [None] * n
    for deg, r in points.items():
        ranges[int(round((math.radians(deg) + math.pi) / inc)) % n] = r
    return {"angle_min": -math.pi, "angle_increment": inc, "range_min": 0.05, "range_max": 12.0, "count": n,
            "stamp": 0.0, "ranges": ranges}


def test_bearings_in_mm_ccw_from_forward():
    b = scan_to_bearings(scan({0.0: 1.234, 90.0: 0.5, -90.0: 2.0}))
    assert b.shape == (360,) and b[0] == 1234 and b[90] == 500 and b[270] == 2000
    assert b[45] == 0                                   # no return


def test_nearest_point_wins_a_bearing():
    b = scan_to_bearings(scan({10.0: 1.0, 10.25: 0.8}))
    assert b[10] == 800


def test_mounting_offset_rotates_the_scan():
    b = scan_to_bearings(scan({0.0: 1.0}), offset_deg=180.0)   # the LiDAR's zero points backwards
    assert b[180] == 1000 and b[0] == 0


def _send(port: int, payload) -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.sendto(payload if isinstance(payload, bytes) else json.dumps(payload).encode(), ("127.0.0.1", port))
    s.close()


def _poll_until(listener, now, tries=50):
    for _ in range(tries):
        out = listener.poll(now)
        if out is not None:
            return out
        import time
        time.sleep(0.01)
    return None


def test_listener_takes_the_newest_scan_and_goes_stale():
    li = LidarListener(port=0)
    try:
        _send(li.port, b"not json")
        _send(li.port, scan({0.0: 3.0}))
        _send(li.port, scan({0.0: 1.5}))
        import time
        time.sleep(0.05)
        out = _poll_until(li, now=10.0)
        assert out is not None and out[0] == 1500
        assert li.poll(10.4) is not None          # still fresh
        assert li.poll(10.6) is None              # nothing new for over 0.5 s: never trusted as clear
    finally:
        li.close()


class NoLidar:
    """A backend (like the real robot) that has no LiDAR of its own."""

    def __init__(self, robot):
        self.robot = robot

    def apply(self, t, dt):
        self.robot.apply(t, dt)

    def state(self):
        return dataclasses.replace(self.robot.state(), lidar_mm=None)


class FixedLidar:
    def __init__(self, arr):
        self.arr = arr

    def poll(self, now):
        return self.arr


@pytest.fixture(scope="module")
def rig():
    from teleopd.kinematics import Rig
    return Rig.load()


def test_core_uses_the_listener_when_the_robot_has_no_lidar(rig):
    from tests.test_server import KEY, Sim
    from teleopd.server import ServerConfig, TeleopCore
    from teleopd.sim_robot import SimWorld
    s = Sim(rig, SimWorld.load())
    arr = np.zeros(360, dtype=np.int32)
    arr[0] = 777
    s.core = TeleopCore(ServerConfig(), NoLidar(s.robot), rig, KEY, lidar=FixedLidar(arr))
    s.run(0.5)
    assert s.lidar and s.lidar[-1].ranges_mm[0] == 777
