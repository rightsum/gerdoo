"""Measure how far the head really turns: the neck goes limp over the realtime link, someone moves the head by hand,
and the lowest and highest readings of pan and tilt are kept (log 080).

The Teensy's hard stop (RT STOP) also makes the neck limp, but it ends realtime and with it the readings, so this
keeps realtime running with the neck's torque flag clear and checks the state frames say so (SF_NECK_TORQUE).
`suggest` turns the extremes into the Teensy's NECK RANGE and teleopd's cal-set lines, a margin inside what the
hand reached; a cable can be the real limit (log 074), so the operator decides what to store.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from . import teensy_proto as TP
from .calibration import Calibration
from .watch import idle_targets

PAN, TILT = 16, 17                    # their places in a state frame's `present`
STEPS_PER_DEG = 4096 / 360


@dataclass
class NeckRange:
    pan: tuple[int, int] | None = None
    tilt: tuple[int, int] | None = None

    def update(self, s: TP.StateFrame) -> None:
        for name, i in (("pan", PAN), ("tilt", TILT)):
            v = s.present[i]
            if v == TP.NO_REPLY:
                continue
            old = getattr(self, name)
            setattr(self, name, (v, v) if old is None else (min(old[0], v), max(old[1], v)))

    def line(self, s: TP.StateFrame) -> str:
        torque = "ON" if s.flags & TP.SF_NECK_TORQUE else "off"
        span = lambda r: "-" if r is None else f"{r[0]}..{r[1]}"   # noqa: E731
        return (f"pan {s.present[PAN]} tilt {s.present[TILT]} neck torque {torque} | "
                f"pan {span(self.pan)} tilt {span(self.tilt)}")

    def summary(self, cal: Calibration) -> list[str]:
        out = []
        for name, joint, pos_word, neg_word, centre_word in (
                ("tilt", "neck_tilt", "up", "down", "level"),
                ("pan", "neck_pan", "robot's left", "robot's right", "ahead")):
            r, c = getattr(self, name), cal.joints.get(joint)
            if r is None or c is None:
                continue
            ends = sorted(c.sign * (v - c.center) / STEPS_PER_DEG for v in r)   # degrees, + = up / robot's left
            out.append(f"{name}: {neg_word} {-ends[0]:.1f} deg, {pos_word} {ends[1]:.1f} deg "
                       f"(readings {r[0]}..{r[1]}, {centre_word} {c.center})")
        return out

    def suggest(self, cal: Calibration, margin_deg: float = 1.0) -> list[str]:
        m = round(margin_deg * STEPS_PER_DEG)
        cmds = []
        for name, joint, sid in (("tilt", "neck_tilt", 22), ("pan", "neck_pan", 21)):
            r, c = getattr(self, name), cal.joints.get(joint)
            if r is None or c is None or r[1] - r[0] <= 2 * m:
                continue
            lo, hi = r[0] + m, r[1] - m
            cmds.append(f"NECK RANGE {name} {lo} {hi}")
            cmds.append(f"cal-set {joint} --id {sid} --center {c.center} --sign {c.sign} --lo {lo} --hi {hi}")
        return cmds


def measure(robot, rng: NeckRange, seconds: float, clock=time.monotonic, sleep=time.sleep, report=print,
            every: float = 0.5, dt: float = 0.01) -> None:
    """Keep the realtime link up with every torque flag clear (neck, arms, wheels) and record the neck's extremes."""
    end, last = clock() + seconds, None
    while clock() < end:
        robot.apply(idle_targets(), dt)
        sleep(dt)
        s = robot.last
        if s is None:
            continue
        rng.update(s)
        if last is None or clock() - last >= every:
            last = clock()
            report(rng.line(s))
