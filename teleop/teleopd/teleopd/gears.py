"""Drive gears: a right-squeeze click (the side grip button) cycles 1 -> 2 -> 3 -> 1; the menu can set one.

teleopd owns the gear (the app only shows it), so a click works with any app build. Every session starts in gear 1.
"""
from __future__ import annotations

from .config import GEARS, Gear

PRESS, RELEASE = 0.8, 0.3   # a click: rises above PRESS; it re-arms only once the squeeze drops below RELEASE


class GearShift:
    def __init__(self):
        self.gear = 1
        self.armed = True

    def reset(self) -> None:
        """Gear 1; a squeeze still held from before does not count until it is let go."""
        self.gear = 1
        self.armed = False

    def update(self, squeeze: float) -> bool:
        """One squeeze reading; True when it shifted."""
        if squeeze < RELEASE:
            self.armed = True
            return False
        if self.armed and squeeze > PRESS:
            self.armed = False
            self.gear = self.gear % len(GEARS) + 1
            return True
        return False

    def set(self, n: int) -> bool:
        if not 1 <= n <= len(GEARS):
            raise ValueError(f"gear {n}: there are gears 1-{len(GEARS)}")
        changed = n != self.gear
        self.gear = n
        return changed

    def limits(self) -> Gear:
        return GEARS[self.gear - 1]
