"""Arm / neck / drive mode state machine (spec 6.4, 6.10; phase 1 plan Task 5).

Button inputs (x, a, l_click, r_click) are press edges for this tick. tracked_L / tracked_R are True for an arm the
robot does not have, so only the controllers that drive an arm matter.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, IntEnum

from .config import EngageConfig, Timing


class Mode(IntEnum):
    LIMP = 0
    UNFOLDING = 1
    MATCHING = 2
    RAMPING = 3
    FOLLOWING = 4
    FOLDING = 5
    HOLD = 6
    LOCKED = 7


class ArmCmd(Enum):
    LIMP = "limp"
    GOTO_READY = "ready"
    GOTO_FOLD = "fold"
    HOLD = "hold"
    FOLLOW = "follow"


class NeckCmd(Enum):
    HOLD = "hold"
    FOLLOW = "follow"
    FORWARD = "forward"


class Battery(IntEnum):
    UNKNOWN = 0
    NORMAL = 1
    LOW = 2
    CHARGING_LOCKED = 3
    CHARGING_IN_PLACE = 4
    STRANDED = 5


LOCKED_BATTERY = (Battery.CHARGING_LOCKED, Battery.STRANDED)
ARMS_OUT = (Mode.UNFOLDING, Mode.MATCHING, Mode.RAMPING, Mode.FOLLOWING, Mode.HOLD)


@dataclass(frozen=True)
class Note:
    id: int
    text: str


N_PRESS_A = Note(1, "Press A to let the neck follow your head")
N_HOLD_LINK = Note(2, "Link lost. Arms holding; they fold in 2 min.")
N_HOLD_HEADSET = Note(3, "Headset off. Arms holding; they fold in 2 min.")
N_HOLD_TRACKING = Note(4, "Controller lost. Arms holding; X to start again.")
N_EMERGENCY = Note(5, "Emergency hold. Arms and wheels stopped; X to start again.")
N_HOLD_TIMEOUT = Note(6, "Nobody for 2 min: arms folding.")
N_HOT = Note(7, "A servo reached 60 °C: arms folding.")
N_LOW = Note(8, "Battery low: put things down. Arms fold in 60 s.")
N_LOW_FOLD = Note(9, "Battery low: arms folding.")
N_X_BLOCKED = Note(10, "Arms are locked until the battery is charged.")
N_CHARGING = Note(11, "Charging: driving is off.")
N_LOCKED = Note(12, "Battery: nothing can move.")
N_STOPPED = Note(13, "Stopped on the robot. Someone must release it on the robot's screen.")
N_RELEASED = Note(14, "Released on the robot: press X for the arms, A for the neck.")


@dataclass(frozen=True)
class Inputs:
    t: float
    link_ok: bool
    focused: bool
    tracked_L: bool
    tracked_R: bool
    x: bool
    a: bool
    l_click: bool
    r_click: bool
    sticks_centered: bool
    hands_matched: bool
    hands_still: bool
    arms_at_target: bool
    max_servo_temp_c: float
    battery: Battery
    fold: bool = False  # the menu's "Fold now": fold from any arms-out mode
    stopped: bool = False  # the robot's touchscreen hold-to-stop (the Teensy is already limp and latched)


@dataclass
class Outputs:
    mode: Mode
    arm: ArmCmd
    gain: float
    neck: NeckCmd
    neck_follow: bool
    drive_allowed: bool
    x_blocked: bool
    recenter: bool
    progress: float
    notes: list[Note] = field(default_factory=list)


class ModeMachine:
    def __init__(self, engage: EngageConfig, timing: Timing, start_mode: Mode = Mode.LIMP):
        self.e, self.tm = engage, timing
        self.mode = start_mode
        self.neck_follow = False
        self.match_since: float | None = None
        self.ramp_since = 0.0
        self.hold_since: float | None = 0.0 if start_mode != Mode.HOLD else None
        self.low_since: float | None = None
        self.locked_since: float | None = None
        self.locked_arm = ArmCmd.LIMP
        self.drive_block = False
        self.started = False
        self.charging_noted = False
        self.was_stopped = False

    def new_session(self) -> None:
        """A different headset session took over: nothing it does may inherit the old one's state."""
        self.neck_follow = False
        self.drive_block = True
        self.started = False  # repeats "Press A to let the neck follow your head"

    def _go(self, mode: Mode, t: float) -> None:
        self.mode = mode
        if mode == Mode.HOLD:
            self.hold_since = t
        if mode == Mode.RAMPING:
            self.ramp_since = t
        if mode != Mode.MATCHING:
            self.match_since = None

    def step(self, i: Inputs) -> Outputs:
        notes: list[Note] = []
        recenter = False
        t = i.t
        if self.hold_since is None:
            self.hold_since = t
        if not self.started:
            self.started = True
            notes.append(N_PRESS_A)

        # the robot's touchscreen stop: everything limp and still until it is released there
        if i.stopped:
            if self.mode != Mode.LIMP:
                self._go(Mode.LIMP, t)
            self.neck_follow = False
            self.drive_block = True
            if not self.was_stopped:
                notes.append(N_STOPPED)
            self.was_stopped = True
            return Outputs(Mode.LIMP, ArmCmd.LIMP, 0.0, NeckCmd.HOLD, False, False, True, False, 0.0, notes)
        if self.was_stopped:
            self.was_stopped = False
            notes.append(N_RELEASED)

        locked = i.battery in LOCKED_BATTERY
        low = i.battery == Battery.LOW
        x_blocked = low or locked

        # battery lock: nothing new moves
        if locked and self.mode != Mode.LOCKED:
            self.locked_arm = ArmCmd.LIMP if self.mode == Mode.LIMP else ArmCmd.HOLD  # mid-fold arms are out
            self.locked_since = t
            self.mode = Mode.LOCKED
            notes.append(N_LOCKED)
        elif not locked and self.mode == Mode.LOCKED:
            self._go(Mode.LIMP if self.locked_arm == ArmCmd.LIMP else Mode.HOLD, t)

        # emergency hold (left stick press)
        if i.l_click:
            self.drive_block = True
            self.neck_follow = False
            notes.append(N_EMERGENCY)
            if self.mode in (Mode.UNFOLDING, Mode.MATCHING, Mode.RAMPING, Mode.FOLLOWING, Mode.FOLDING):
                self._go(Mode.HOLD, t)
        if self.drive_block and i.sticks_centered and not i.l_click:
            self.drive_block = False

        if i.r_click:
            recenter = True
        if i.a and i.link_ok and i.focused and not locked:
            self.neck_follow = not self.neck_follow

        # link, headset and tracking
        if self.mode in (Mode.UNFOLDING, Mode.MATCHING, Mode.RAMPING, Mode.FOLLOWING):
            if not i.link_ok:
                self._go(Mode.HOLD, t)
                notes.append(N_HOLD_LINK)
            elif not i.focused:
                self._go(Mode.HOLD, t)
                notes.append(N_HOLD_HEADSET)
            elif self.mode in (Mode.RAMPING, Mode.FOLLOWING) and not (i.tracked_L and i.tracked_R):
                self._go(Mode.HOLD, t)
                notes.append(N_HOLD_TRACKING)

        # fold request (menu) and X; both only from an operator who can see (link up, headset on)
        if i.fold and i.link_ok and i.focused and self.mode in ARMS_OUT:
            self._go(Mode.FOLDING, t)
        elif i.x and i.link_ok and i.focused and self.mode != Mode.LOCKED:
            if self.mode in (Mode.LIMP, Mode.HOLD) and x_blocked:
                notes.append(N_X_BLOCKED)
            elif self.mode == Mode.LIMP or self.mode == Mode.FOLDING:
                self._go(Mode.UNFOLDING, t)
                recenter = True
            elif self.mode == Mode.HOLD:
                self._go(Mode.MATCHING, t)
                recenter = True
            else:
                self._go(Mode.FOLDING, t)

        # progress through engage
        if self.mode == Mode.UNFOLDING and i.arms_at_target and not i.x:
            self._go(Mode.MATCHING, t)
        elif self.mode == Mode.MATCHING:
            if i.hands_matched and i.hands_still:
                if self.match_since is None:
                    self.match_since = t
                if t - self.match_since >= self.e.still_s - 1e-9:
                    self._go(Mode.RAMPING, t)
            else:
                self.match_since = None
        if self.mode == Mode.RAMPING and t - self.ramp_since >= self.e.ramp_s - 1e-9:
            self._go(Mode.FOLLOWING, t)
        if self.mode == Mode.FOLDING and i.arms_at_target and not i.x:
            self._go(Mode.LIMP, t)

        # unattended hold
        if self.mode == Mode.HOLD:
            if i.max_servo_temp_c >= self.tm.hold_temp_c:
                self._go(Mode.FOLDING, t)
                notes.append(N_HOT)
            elif t - self.hold_since >= self.tm.hold_limit - 1e-9:
                self._go(Mode.FOLDING, t)
                notes.append(N_HOLD_TIMEOUT)

        # low battery grace
        if low and self.mode in ARMS_OUT:
            if self.low_since is None:
                self.low_since = t
                notes.append(N_LOW)
            elif t - self.low_since >= self.tm.low_battery_grace - 1e-9:
                self._go(Mode.FOLDING, t)
                notes.append(N_LOW_FOLD)
        if not low:
            self.low_since = None

        # locked: hold, then limp (never fold)
        arm = {Mode.LIMP: ArmCmd.LIMP, Mode.UNFOLDING: ArmCmd.GOTO_READY, Mode.MATCHING: ArmCmd.HOLD,
               Mode.RAMPING: ArmCmd.FOLLOW, Mode.FOLLOWING: ArmCmd.FOLLOW, Mode.FOLDING: ArmCmd.GOTO_FOLD,
               Mode.HOLD: ArmCmd.HOLD}.get(self.mode)
        if self.mode == Mode.LOCKED:
            if self.locked_arm == ArmCmd.HOLD and t - self.locked_since >= self.tm.hold_limit - 1e-9:
                self.locked_arm = ArmCmd.LIMP
            arm = self.locked_arm

        gain = 0.0
        if self.mode == Mode.RAMPING:
            gain = min(1.0, (t - self.ramp_since) / self.e.ramp_s)
        elif self.mode == Mode.FOLLOWING:
            gain = 1.0

        progress = 0.0
        if self.mode == Mode.MATCHING and self.match_since is not None:
            progress = min(1.0, (t - self.match_since) / self.e.still_s)
        elif self.mode == Mode.RAMPING:
            progress = gain
        elif self.mode == Mode.HOLD:
            progress = max(0.0, self.tm.hold_limit - (t - self.hold_since))
        if self.low_since is not None and self.mode in ARMS_OUT:
            progress = max(0.0, self.tm.low_battery_grace - (t - self.low_since))

        if locked:
            neck = NeckCmd.HOLD
        elif low:
            neck = NeckCmd.FORWARD
        elif self.neck_follow and i.link_ok and i.focused:
            neck = NeckCmd.FOLLOW
        else:
            neck = NeckCmd.HOLD

        drive_allowed = (i.link_ok and i.focused and not self.drive_block
                         and i.battery not in (Battery.CHARGING_IN_PLACE, *LOCKED_BATTERY))
        if i.battery == Battery.CHARGING_IN_PLACE and not self.charging_noted:
            notes.append(N_CHARGING)
            self.charging_noted = True
        if i.battery != Battery.CHARGING_IN_PLACE:
            self.charging_noted = False

        return Outputs(self.mode, arm, gain, neck, self.neck_follow, drive_allowed, x_blocked, recenter, progress,
                       notes)
