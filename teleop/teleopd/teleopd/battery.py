"""The battery for teleopd: the motor pack's percent and the battery-rules mode, from the battery bridge's status
file (docs/superpowers/specs/2026-12-02-motor-pack-bms-bluetooth-and-battery-rules-design.md). Missing, unreadable
or older than 60 s: unknown (motion allowed, as that design says). Read at most once a second."""
from __future__ import annotations

import json
import time
from pathlib import Path

from .modes import Battery

STATUS_FILE = "/tmp/battery_status.json"
MODES = {"normal": Battery.NORMAL, "low": Battery.LOW, "charging_locked": Battery.CHARGING_LOCKED,
         "charging_in_place": Battery.CHARGING_IN_PLACE, "stranded": Battery.STRANDED}


class BatteryReader:
    def __init__(self, path=STATUS_FILE, max_age_s: float = 60.0, clock=time.time, every_s: float = 1.0):
        self.path, self.max_age_s, self.clock, self.every_s = Path(path), max_age_s, clock, every_s
        self._at = -1e18
        self._value: tuple = (None, Battery.UNKNOWN)

    def read(self) -> tuple:
        now = self.clock()
        if now - self._at < self.every_s:
            return self._value
        self._at = now
        self._value = (None, Battery.UNKNOWN)
        try:
            d = json.loads(self.path.read_text())
            updated = float(d.get("updated", self.path.stat().st_mtime))
        except (OSError, ValueError, TypeError, AttributeError):
            return self._value
        if now - updated > self.max_age_s:
            return self._value
        main = d.get("main_battery") or {}
        pct = main.get("percent")
        policy = d.get("policy") or {}
        self._value = (int(round(pct)) if isinstance(pct, (int, float)) else None,
                       MODES.get(policy.get("mode"), Battery.UNKNOWN))
        return self._value
