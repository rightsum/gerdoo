"""Which way each arm joint's reading runs against the URDF (its calibration sign), found with the arm in hand.

Two independent sources, both with the servos limp:
- the fold: with the arm folded by hand, each joint's reading sits about (fold - middle of its URDF range) away
  from 2048 (the panel's Calibrate centres every range there), on the side its sign puts it; joints that fold close
  to their middle can't tell (j4: 9 deg);
- a guided move: from the fold, the person moves one joint the way `plus_hint` describes (the URDF's + direction)
  and the reading's biggest excursion gives the sign.
The gripper can't be turned by hand (1:345): its sign comes from whether it is open or closed right now.
"""
from __future__ import annotations

import math

import numpy as np

from .calibration import STEPS_PER_RAD
from .kinematics import FOLD_L, FOLD_R, Rig

FOLD_MIN_DEG = 25.0      # a joint must fold at least this far from its middle for the fold to tell its sign
FOLD_TOL_DEG = 25.0      # how far a folded reading may sit from where the fold puts it (a hand fold is rough)
MOVE_MIN_STEPS = 60      # about 5 deg: a smaller excursion is a bump, not the asked-for move


def plus_hint(rig: Rig, side: str, k: int) -> str:
    """What moving joint k (0-based) the URDF's + way does, seen by a person, starting from the fold."""
    fold = FOLD_R if side == "R" else FOLD_L
    ch = rig.arm(side)
    a = ch.fk(fold)
    q = np.array(fold, dtype=float)
    q[k] += 0.2
    b = ch.fk(q)
    axis = a.axes[k]
    d = b.tcp - a.tcp
    if abs(axis @ a.approach) > 0.9 and np.linalg.norm(d) < 0.005:
        # + about +approach looks clockwise when you look along the fingers from the wrist
        way = "clockwise" if axis @ a.approach > 0 else "counterclockwise"
        return f"roll the gripper {way} as you look along its fingers from the wrist"
    if abs(axis[2]) > 0.9:
        way = "counterclockwise" if axis[2] > 0 else "clockwise"
        return f"turn it {way} seen from above"
    i = int(np.argmax(np.abs(d)))
    words = {0: ("forward", "back"), 1: ("toward the robot's left", "toward the robot's right"), 2: ("up", "down")}
    return f"move the gripper {words[i][0] if d[i] > 0 else words[i][1]}"


def fold_guess(rig: Rig, side: str, pos: list[int]) -> list[int | None]:
    """Signs of j1..j7 from readings taken with the arm folded by hand; None where the fold can't tell."""
    fold = FOLD_R if side == "R" else FOLD_L
    out: list[int | None] = []
    for k in range(7):
        j = rig.by_name[f"{side}_j{k + 1}"]
        need = fold[k] - (j.lower + j.upper) / 2
        off = (pos[k] - 2048) / STEPS_PER_RAD
        if abs(need) < math.radians(FOLD_MIN_DEG):
            out.append(None)
            continue
        fits = [s for s in (1, -1) if abs(off - s * need) <= math.radians(FOLD_TOL_DEG)]
        out.append(fits[0] if len(fits) == 1 else None)
    return out


def excursion(samples: list[int], start: int, min_steps: int = MOVE_MIN_STEPS) -> int:
    """+1 / -1: which way the reading went furthest from where it started; 0 if never past min_steps."""
    if not samples:
        return 0
    far = max(samples, key=lambda p: abs(p - start))
    if abs(far - start) < min_steps:
        return 0
    return 1 if far > start else -1


def gripper_sign(pos: int, lo: int, hi: int, is_open: bool) -> int | None:
    """The gripper's URDF value is bigger when open (open 2.05 rad, closed 0.6). At an end of its range, whether it
    is open says which way its reading runs; in the middle third it can't tell."""
    frac = (pos - lo) / (hi - lo) if hi > lo else 0.5
    if 0.3 <= frac <= 0.7:
        return None
    high_end = frac > 0.7
    return 1 if high_end == is_open else -1
