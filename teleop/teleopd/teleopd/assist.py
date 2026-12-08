"""Drive assist from the 4 ultrasonic sensors and the LiDAR (spec 6.6). The 15 cm stop is always on."""
from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class AssistSetting(IntEnum):
    OFF = 0
    WARN = 1
    WARN_SLOW = 2


class AssistLevel(IntEnum):
    CLEAR = 0
    AMBER = 1
    RED = 2
    STOP = 3


SIDE = {"FL": 1, "FR": 2, "BL": 3, "BR": 4, "lidar": 5}
CLEAR_M, RED_M, STOP_M, SLOW_V = 0.60, 0.30, 0.15, 0.05


@dataclass
class AssistResult:
    level: AssistLevel
    side: int
    nearest_m: float | None
    v_cap: float
    v: float
    w: float


def _level(d: float | None) -> AssistLevel:
    if d is None or d > CLEAR_M:
        return AssistLevel.CLEAR
    if d > RED_M:
        return AssistLevel.AMBER
    if d > STOP_M:
        return AssistLevel.RED
    return AssistLevel.STOP


def drive_assist(v: float, w: float, sonar_m: dict, lidar_front_m: float | None, lidar_back_m: float | None,
                 setting: AssistSetting, max_v: float) -> AssistResult:
    if v == 0 and w == 0:  # warnings only while the wheels are commanded (spec 6.6)
        return AssistResult(AssistLevel.CLEAR, 0, None, max_v, 0.0, 0.0)
    if v > 0:
        names, lidar = ("FL", "FR"), lidar_front_m
    elif v < 0:
        names, lidar = ("BL", "BR"), lidar_back_m
    else:
        names = ("FL", "FR", "BL", "BR")
        lidar = min((d for d in (lidar_front_m, lidar_back_m) if d is not None), default=None)
    readings = [(sonar_m.get(n), SIDE[n]) for n in names] + [(lidar, SIDE["lidar"])]
    readings = [(d, s) for d, s in readings if d is not None]
    nearest, side = min(readings, default=(None, 0))
    level = _level(nearest)
    if level == AssistLevel.STOP:
        cap = 0.0
    elif setting == AssistSetting.WARN_SLOW and level != AssistLevel.CLEAR:
        cap = SLOW_V + (nearest - STOP_M) / (CLEAR_M - STOP_M) * (max_v - SLOW_V)
    else:
        cap = max_v
    if setting == AssistSetting.OFF and level != AssistLevel.STOP:
        level, side = AssistLevel.CLEAR, 0
    if level == AssistLevel.CLEAR:
        side = 0
    v_out = v if v == 0 else (min(abs(v), cap) * (1 if v > 0 else -1))
    return AssistResult(level, side, nearest, cap, v_out, w)
