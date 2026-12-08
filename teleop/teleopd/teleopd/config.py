"""Every number the design fixes, in one place (spec: docs/superpowers/specs/2026-12-03-vr-teleop-quest-native-design.md)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class NeckConfig:
    pan_min: float = float(np.radians(-90))
    pan_max: float = float(np.radians(90))
    tilt_min: float = float(np.radians(-15))
    tilt_max: float = float(np.radians(30))
    max_rate: float = float(np.radians(300))


@dataclass(frozen=True)
class Workspace:
    """Where a gripper target may go, base_link frame (tune in the sim)."""
    x: tuple[float, float] = (0.05, 0.55)
    y: tuple[float, float] = (-0.45, 0.45)
    z: tuple[float, float] = (0.01, 0.40)
    body_radius: float = 0.17


@dataclass(frozen=True)
class GripConfig:
    open: float = 1.7
    closed: float = 0.6
    force_cap: float = 0.40


@dataclass(frozen=True)
class DriveConfig:
    max_v: float = 0.30
    max_w: float = 1.0
    deadzone: float = 0.12
    accel_v: float = 0.5
    accel_w: float = 2.0


@dataclass(frozen=True)
class EngageConfig:
    # Loose on purpose: the arm mapping is relative (both poses are snapshotted at engage), so the match is only
    # for comfort; 3 cm / 15 deg could not be found in the headset (2026-12-04).
    tol_m: float = 0.07
    tol_deg: float = 40.0
    still_s: float = 0.7
    still_speed: float = 0.08
    ramp_s: float = 3.0


@dataclass(frozen=True)
class Timing:
    link_timeout: float = 0.2
    hold_limit: float = 120.0
    hold_temp_c: float = 60.0
    low_battery_grace: float = 60.0
