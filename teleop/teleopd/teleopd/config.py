"""Every number the design fixes, in one place (spec: docs/superpowers/specs/2026-12-03-vr-teleop-quest-native-design.md)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class NeckConfig:
    pan_min: float = float(np.radians(-90))
    pan_max: float = float(np.radians(90))
    tilt_min: float = float(np.radians(-21))   # limp, the head reached 22 deg down (log 080)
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
    """Index trigger -> gripper (2026-12-10): held closes fully, released opens fully."""
    open: float = 2.05          # near the jaws' open end stop (2.2-2.3 rad); 1.7 opened them to 78 % (log 080)
    closed: float = 0.6
    force_cap: float = 0.40     # the menu's grip force (default): the torque limit while the jaws move
    trigger_on: float = 0.6     # pulled past this: close
    trigger_off: float = 0.35   # eased under this: open (between the two: no change)
    close_speed: float = 2.0    # rad/s: the full stroke (1.45 rad) in about 0.7 s
    open_speed: float = 2.5     # rad/s
    hold_force: float = 0.25    # torque limit once closed and settled: keeps the hold, less heat in the servo
    settle_s: float = 0.4       # this long at the closed target before the force drops to hold_force


@dataclass(frozen=True)
class Gear:
    max_v: float   # m/s at full stick
    max_w: float   # rad/s at full stick


# Gears 1, 2, 3 (right squeeze click or the menu; every session starts in gear 1). Gear 3 stays under the
# firmware's caps (450 mm/s, 1600 mrad/s): the 36GP-555 motors run ~555 mm/s free at 12 V on these wheels.
GEARS = (Gear(0.20, 0.8), Gear(0.33, 1.2), Gear(0.45, 1.6))


@dataclass(frozen=True)
class DriveConfig:
    max_v: float = GEARS[0].max_v
    max_w: float = GEARS[0].max_w
    deadzone: float = 0.20      # the right stick rests at up to +0.16 (logs 079, 080); also "centred"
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
