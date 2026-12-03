"""`teleopd watch`: measured joint angles and the gripper tip, torque never requested. Move an arm by hand and
compare with the twin in the headset (or the numbers) to check a calibration before any motion."""
from __future__ import annotations

import math
import time

import numpy as np

from . import teensy_proto as TP
from .backend import Targets


def idle_targets() -> Targets:
    return Targets(arm_q={"L": None, "R": None}, grip={"L": 1.7, "R": 1.7}, torque={"L": False, "R": False},
                   neck=None, drive=(0.0, 0.0), max_joint_speed=0.5, grip_force_cap=0.4, strength=0.6)


def describe(robot, rig) -> list[str]:
    out = []
    for side in ("R", "L"):
        names = [f"{side}_j{k}" for k in range(1, 8)]
        if not all(n in robot.rad for n in names):
            out.append(f"{side}  uncalibrated" if not any(n in robot.rad for n in names) else
                       f"{side}  partly calibrated: " + " ".join(n for n in names if n not in robot.rad))
            continue
        q = np.array([robot.rad[n] for n in names])
        tip = rig.arm(side).fk(q).tcp * 100
        degs = " ".join(f"j{k + 1} {math.degrees(v):+6.1f}" for k, v in enumerate(q))
        flag = TP.SF_TORQUE_R if side == "R" else TP.SF_TORQUE_L
        held = robot.last is not None and robot.last.flags & flag
        out.append(f"{side}  {degs}  tip ({tip[0]:.1f}, {tip[1]:.1f}, {tip[2]:.1f}) cm"
                   + ("  [torque on: held by the Teensy; RT STOP, RT RESUME to release]" if held else ""))
    return out


def watch_lines(robot, rig, ticks: int, dt: float, every: int = 20, advance=None) -> list[str]:
    lines = []
    advance = advance or time.sleep
    for k in range(ticks):
        robot.apply(idle_targets(), dt)
        advance(dt)
        if (k + 1) % every == 0:
            lines += describe(robot, rig)
    return lines
