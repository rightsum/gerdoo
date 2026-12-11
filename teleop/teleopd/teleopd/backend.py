"""What teleopd sends to a robot and what it reads back. SimRobot (phase 1) and the real Teensy link (phase 2)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from .modes import Battery


@dataclass
class Targets:
    arm_q: dict            # side -> np.ndarray(7) | None (None: keep the last target)
    grip: dict             # side -> gripper joint, rad
    torque: dict           # side -> bool (False: limp)
    neck: tuple | None     # (pan, tilt) rad, or None to hold
    drive: tuple           # (v m/s, w rad/s)
    max_joint_speed: float  # rad/s
    grip_force_cap: float   # 0..1 torque limit of the gripper servo
    strength: float         # 0..1 torque limit of the arm servos
    neck_speed: float = 4.7  # rad/s
    rearm_arms: bool = False  # X just pressed: arm torque may come back after a robot link loss
    rearm_neck: bool = False  # A just pressed: neck torque may come back after a robot link loss
    grip_speed: float | None = None  # rad/s for the gripper servos; None: max_joint_speed


@dataclass
class RobotState:
    t: float
    arm_q: dict            # side -> np.ndarray(7), measured
    grip: dict             # side -> gripper joint, rad, measured
    torque: dict           # side -> bool
    neck: tuple            # (pan, tilt) measured
    drive: tuple           # (v, w) measured
    base_pose: tuple       # (x, y, yaw) odometry / sim pose
    max_servo_temp_c: float
    sonar_m: dict          # FL, FR, BL, BR -> metres or None
    lidar_mm: np.ndarray | None  # 360 ranges, index = bearing in degrees CCW from forward, 0 = no return
    battery_pct: int | None
    battery: Battery
    known: dict = field(default_factory=lambda: {"L": True, "R": True, "N": True})  # every joint read at least once


class RobotBackend(Protocol):
    def apply(self, targets: Targets, dt: float) -> None: ...

    def state(self) -> RobotState: ...
