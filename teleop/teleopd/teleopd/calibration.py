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


class Calibration:
    def __init__(self, joints: list[JointCal] | None = None):
        self.joints = {j.joint: j for j in (joints or [])}

    @classmethod
    def load(cls, path: Path = CAL_PATH) -> "Calibration":
        p = Path(path)
        if not p.exists():
            return cls()
        return cls([JointCal(**j) for j in json.loads(p.read_text())["joints"]])

    def save(self, path: Path = CAL_PATH) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"joints": [asdict(j) for j in self.joints.values()]}, indent=1) + "\n")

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
