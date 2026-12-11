"""The gripper's range, found by a slow powered sweep at low force (it can't be turned by hand: 1:345).

Through robot-face's arm API (it owns the Teensy console). TORQUE ON writes every joint's present position as its
goal, so the arm holds where it is; the gripper then steps toward each end until it stops following (the jaws at
an end stop), and the arm goes limp again whatever happens. The range is written with the panel's CALIBRATE (middle
-> 2048, limits stored) only if its span is near the URDF's (2.2 rad, 1436 steps).
"""
from __future__ import annotations

import json
import urllib.request

GRIP = 8
STRENGTH_PCT = 20         # stalled at an end stop at a fifth of the servo's torque: nothing bends
SPEED = 300               # steps/s
STEP = 25                 # steps per move
LAG_STOP = 90             # the goal this far ahead of the reading ...
STALL_READS = 3           # ... this many moves in a row: the jaws are at an end stop
MAX_TRAVEL = 2000         # steps from where a sweep starts (the full stroke is 1436)
OTHER_MAX = 60            # any other joint moving this far: stop (the arm is not holding)
URDF_SPAN = 1436
SPAN_TOL = 0.25


class SweepError(RuntimeError):
    pass


class HttpArm:
    def __init__(self, api: str, side: str):
        self.base = f"{api.rstrip('/')}/api/arm/{'right' if side == 'R' else 'left'}"

    def _call(self, path: str = "", body: dict | None = None) -> dict:
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method="POST" if body is not None else "GET",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.loads(r.read())

    def state(self) -> dict:
        return self._call()

    def torque(self, on: bool) -> None:
        self._call("/torque", {"on": on})

    def strength(self, pct: int) -> None:
        self._call("/strength", {"percent": pct})

    def speed(self, v: int) -> None:
        self._call("/speed", {"speed": v})

    def move(self, joint: int, pos: int) -> None:
        self._call("/move", {"joint": joint, "pos": pos})

    def calibrate(self, joint: int, mid: int, half: int) -> None:
        self._call("/calibrate", {"joint": joint, "mid": mid, "half_span": half})

    def wait(self, s: float) -> None:
        import time
        time.sleep(s)


def _find_end(arm, start: int, direction: int, others: list[int]) -> int:
    goal, lagging = start, 0
    while abs(goal - start) < MAX_TRAVEL:
        goal += direction * STEP
        if not 0 <= goal <= 4095:
            raise SweepError("the gripper's travel crosses the 0/4095 seam: calibrate it by hand instead")
        arm.move(GRIP, goal)
        arm.wait(0.12)
        pos = arm.state()["pos"]
        for j, p0 in enumerate(others):
            if abs(pos[j] - p0) > OTHER_MAX:
                raise SweepError(f"J{j + 1} moved {pos[j] - p0:+d} steps while the gripper swept: stopped")
        lagging = lagging + 1 if abs(goal - pos[GRIP - 1]) > LAG_STOP else 0
        if lagging >= STALL_READS:
            arm.move(GRIP, pos[GRIP - 1])   # stop pushing into the end stop
            return pos[GRIP - 1]
    raise SweepError(f"no end stop within {MAX_TRAVEL} steps")


def sweep(arm) -> tuple[int, int]:
    """(low end, high end) of the gripper in display steps. The arm is limp afterwards, also on an error."""
    st = arm.state()
    if st["torque"]:
        raise SweepError("the arm's torque is on: make it limp (and support it) first")
    others = st["pos"][:GRIP - 1]
    start = st["pos"][GRIP - 1]
    arm.strength(STRENGTH_PCT)
    arm.speed(SPEED)
    arm.torque(True)
    try:
        a = _find_end(arm, start, -1, others)
        b = _find_end(arm, a, +1, others)
        arm.move(GRIP, (a + b) // 2)
        arm.wait(1.0)
    finally:
        arm.torque(False)
    return min(a, b), max(a, b)


def calibrate_gripper(arm) -> tuple[int, int]:
    lo, hi = sweep(arm)
    span = hi - lo
    if abs(span / URDF_SPAN - 1) > SPAN_TOL:
        raise SweepError(f"span {span} steps vs the URDF's {URDF_SPAN}: not written (did a jaw catch on something?)")
    mid, half = (lo + hi) // 2, min(2047, span // 2)
    arm.calibrate(GRIP, mid, half)
    return mid, half
