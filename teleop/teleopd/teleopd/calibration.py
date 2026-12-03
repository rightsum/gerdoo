"""Joint calibration: radians (URDF) <-> servo display steps (0-4095, the firmware's mod-4096 reading).

display = center + sign * rad * 4096 / 2pi, clamped to the joint's [lo, hi]. `center` is the display reading at the
URDF zero, measured per joint in phase 3 (and for the neck in phase 2). Lives on the robot in
~/.config/gerdoo/joint_cal.json, not in the repo.
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

STEPS_PER_RAD = 4096 / (2 * math.pi)
CAL_PATH = Path.home() / ".config" / "gerdoo" / "joint_cal.json"
JOINT_FOR_ID = {**{i: f"R_j{i}" for i in range(1, 8)}, 8: "R_gripper",
                **{10 + i: f"L_j{i}" for i in range(1, 8)}, 18: "L_gripper", 21: "neck_pan", 22: "neck_tilt"}


@dataclass
class JointCal:
    servo_id: int
    joint: str
    center: int
    sign: int
    lo: int
    hi: int


@dataclass
class DriveCal:
    counts_per_rev: int
    radius_m: float = 0.03315   # the URDF's wheel
    track_m: float = 0.2913
    dir_l: int = 1              # raw encoder counts -> forward (check on blocks)
    dir_r: int = 1


class Calibration:
    def __init__(self, joints: list[JointCal] | None = None, drive: DriveCal | None = None):
        self.joints = {j.joint: j for j in (joints or [])}
        self.drive = drive

    @classmethod
    def load(cls, path: Path = CAL_PATH) -> "Calibration":
        p = Path(path)
        if not p.exists():
            return cls()
        data = json.loads(p.read_text())
        drive = DriveCal(**data["drive"]) if data.get("drive") else None
        return cls([JointCal(**j) for j in data.get("joints", [])], drive)

    def save(self, path: Path = CAL_PATH) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        data = {"joints": [asdict(j) for j in self.joints.values()]}
        if self.drive:
            data["drive"] = asdict(self.drive)
        p.write_text(json.dumps(data, indent=1) + "\n")

    def has(self, joint: str) -> bool:
        return joint in self.joints

    def to_display(self, joint: str, rad: float) -> int | None:
        j = self.joints.get(joint)
        if j is None:
            return None
        d = round(j.center + j.sign * rad * STEPS_PER_RAD)
        return max(j.lo, min(j.hi, d))

    def to_rad(self, joint: str, display: int) -> float | None:
        j = self.joints.get(joint)
        if j is None:
            return None
        return j.sign * (display - j.center) / STEPS_PER_RAD


MARGIN = 30  # the firmware keeps stored limits this many steps inside the recorded end stops (log 028)
SPAN_TOLERANCE = 0.1  # rad


def arm_calibration(state, rig, signs: list[int]) -> tuple[list[JointCal], list[str]]:
    """One arm's calibration from its stored end-stop ranges (centred on 2048 by the panel's Calibrate) and the
    URDF limits, assuming the URDF range spans the end stops: display 2048 <-> (lower + upper) / 2."""
    if len(signs) != 8 or any(s not in (1, -1) for s in signs):
        raise ValueError("need 8 signs, each +1 or -1 (joints 1-7, then the gripper)")
    side = state.side
    first = 1 if side == "R" else 11
    names = [f"{side}_j{k}" for k in range(1, 8)] + [f"{side}_gripper"]
    cals, report = [], []
    for i, name in enumerate(names):
        lo, hi = state.min[i], state.max[i]
        if (lo, hi) == (0, 4095) or lo >= hi:
            raise ValueError(f"{name} is not calibrated (run the panel's Calibrate first)")
        j = rig.by_name[name]
        mid = (j.lower + j.upper) / 2
        center = round(2048 - signs[i] * mid * STEPS_PER_RAD)
        cals.append(JointCal(first + i, name, center, signs[i], lo, hi))
        measured = (hi - lo + 2 * MARGIN) / STEPS_PER_RAD
        diff = measured - (j.upper - j.lower)
        verdict = "OK" if abs(diff) <= SPAN_TOLERANCE else f"MISMATCH {diff:+.2f} rad"
        report.append(f"{name}: span {measured:.2f} rad vs URDF {j.upper - j.lower:.2f} -> {verdict}; "
                      f"center {center}, sign {signs[i]:+d}")
    return cals, report
