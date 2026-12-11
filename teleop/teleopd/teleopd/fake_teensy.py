"""An in-memory emulation of the realtime firmware (teensy_microros/rt_link.ino) for tests: same frames, same
clamps, same 200 ms hold, same per-group torque rule (src/rt/rt_logic.h), servos that move at the commanded speed.
Silent until the first TARGETS frame starts realtime mode (rtStart), like the firmware."""
from __future__ import annotations

from . import teensy_proto as TP

GROUP = ["R"] * 8 + ["L"] * 8 + ["N"] * 2
FLAG = {"R": TP.TF_TORQUE_R, "L": TP.TF_TORQUE_L, "N": TP.TF_NECK}
KEEP = {"R": TP.TF_KEEP_R, "L": TP.TF_KEEP_L, "N": TP.TF_KEEP_N}
STATE_FLAG = {"R": TP.SF_TORQUE_R, "L": TP.SF_TORQUE_L, "N": TP.SF_NECK_TORQUE}
MAX_STEP = 60


def _wrap(d: float) -> float:
    return (d + 2048) % 4096 - 2048


def torque_limit_to_write(requested: int, sent: int) -> int:
    """rt_logic.h: 0 means unchanged (keep frames), floor 10 %; -1 = nothing to write."""
    if requested == 0 or requested == sent:
        return -1
    return max(100, min(1000, requested))


def decide_group(g: dict, req: bool, keep: bool, holding: bool) -> tuple[bool, bool, bool]:
    """rt_logic.h decide_group: (torque, use_hold, capture); updates g (applied, host_owned, held)."""
    torque, use_hold = g["applied"], False
    if holding or keep:
        use_hold = True
    elif req:
        torque, g["host_owned"] = True, True
    elif g["applied"] and not g["host_owned"]:
        use_hold = True
    else:
        torque = False
    capture = (use_hold and not g["held"]) or (torque and not g["applied"])
    g["held"], g["applied"] = use_hold, torque
    return torque, use_hold, capture


class FakeTeensy:
    def __init__(self, neck_limits=None, arm_limits=None, start=2048, drive_cpr=0, torque=None):
        self.limits = {**(arm_limits or {}), **(neck_limits or {})}
        self.pos = {i: float(start) for i in TP.SERVO_IDS}
        self.torque = {"R": False, "L": False, "N": False, **(torque or {})}  # torque from the console before realtime
        self.active = False
        self.groups: dict[str, dict] = {}
        self.seen: set[int] = set()                   # servos read since realtime started
        self.torque_limit = {"arm": None, "grip": None}   # in the servos' RAM: survives a Teensy reboot
        self._limit_sent = {"arm": 0, "grip": 0}
        self.deframer = TP.Deframer()
        self.out = bytearray()
        self.targets: TP.TargetsFrame | None = None
        self.t = 0.0
        self.last_frame: float | None = None
        self.connected = True
        self.present_missing: set[int] = set()
        self.flags = 0
        self.seq = 0
        self.hold: dict[int, float] = {}
        self._acc = 0.0
        self.drive_cpr = drive_cpr
        self.enc = [0, 0]
        self._enc_f = [0.0, 0.0]
        self._enc_written = [0, 0]
        self.wheel_v, self.wheel_w = 0.0, 0.0
        self.sonar = [0xFFFF] * 4

    def write(self, data: bytes) -> None:
        if not self.connected:
            return
        for p in self.deframer.feed(data):
            try:
                self.targets = TP.TargetsFrame.parse(p)
                self.last_frame = self.t
            except TP.FrameError:
                continue
            if not self.active:   # rtStart: console arm torque is inherited, held, never owned by the host
                self.active = True
                self.groups = {g: {"applied": self.torque[g] and g != "N", "host_owned": False, "held": False}
                               for g in ("R", "L", "N")}
                self.torque["N"] = False
                self.seen, self._limit_sent = set(), {"arm": 0, "grip": 0}

    def read(self) -> bytes:
        if not self.connected:
            return b""
        out = bytes(self.out)
        self.out.clear()
        return out

    def disconnect(self) -> None:
        self.connected = False
        self.deframer = TP.Deframer()

    def reconnect(self) -> None:
        self.connected = True

    def reboot(self) -> None:
        self.torque = {"R": False, "L": False, "N": False}
        self.active, self.groups = False, {}
        self.targets, self.last_frame, self.hold, self.out = None, None, {}, bytearray()
        self.seq, self.enc, self._enc_f, self._enc_written = 0, [0, 0], [0.0, 0.0], [0, 0]
        self.wheel_v = self.wheel_w = 0.0

    def advance(self, dt: float) -> None:
        self.t += dt
        self._acc += dt
        while self._acc >= 0.01 - 1e-9:
            self._acc -= 0.01
            self._tick()

    def _clamp(self, sid: int, goal: int) -> float:
        """safety.h clamp_goal: a known range is a wall at both ends; step linearly through it (never round the back)."""
        if sid not in self.limits:
            return self.pos[sid]
        lo, hi = self.limits[sid]
        g = max(lo, min(hi, goal))
        return self.pos[sid] + max(-MAX_STEP, min(MAX_STEP, g - self.pos[sid]))

    def _drive(self, t, holding) -> int:
        """The firmware's wheels: caps 450 mm/s and 1600 mrad/s, ramp, the stop at 15 cm + 0.3 s of travel, diff
        drive; stop at once when not allowed."""
        if self.enc != self._enc_written:   # encoders were reset from outside (ENC ZERO, a reboot)
            self._enc_f = [float(e) for e in self.enc]
            self._enc_written = list(self.enc)
        if holding or t is None or not t.flags & TP.TF_DRIVE or self.drive_cpr <= 0:
            self.wheel_v = self.wheel_w = 0.0
            return 0
        step = lambda cur, tgt, m: cur + max(-m, min(m, tgt - cur))  # noqa: E731
        self.wheel_v = step(self.wheel_v, max(-450, min(450, t.drive_v)), 5)
        self.wheel_w = step(self.wheel_w, max(-1600, min(1600, t.drive_w)), 20)
        flags, v = 0, self.wheel_v
        pair = (0, 1) if v > 0 else (2, 3)
        if v != 0 and any(self.sonar[k] != 0xFFFF and 100 * self.sonar[k] <= 1500 + 3 * abs(v) for k in pair):
            flags = TP.SF_STOP_FRONT if v > 0 else TP.SF_STOP_BACK
            v = self.wheel_v = 0.0
        d = self.wheel_w / 1000.0 * 291.3 / 2
        for k, wheel in enumerate((v - d, v + d)):
            self._enc_f[k] += wheel * 0.01 / (2 * 3.14159265 * 33.15) * self.drive_cpr
            self.enc[k] = int(round(self._enc_f[k]))
        self._enc_written = list(self.enc)
        return flags

    def _hold_goal(self, sid: int) -> float:
        g = self.hold[sid]
        if sid in self.limits:
            lo, hi = self.limits[sid]
            g = max(lo, min(hi, g))
        return self.pos[sid] + max(-MAX_STEP, min(MAX_STEP, g - self.pos[sid]))

    def _tick(self) -> None:
        if not self.active:
            return
        self.seen |= {sid for sid in TP.SERVO_IDS if sid not in self.present_missing}   # rtReadAll
        holding = self.last_frame is None or self.t - self.last_frame > 0.2
        t = self.targets
        if not holding:                                    # rtWriteTorqueLimits
            for key, req in (("arm", t.arm_torque), ("grip", t.grip_torque)):
                w = torque_limit_to_write(req, self._limit_sent[key])
                if w >= 0:
                    self.torque_limit[key], self._limit_sent[key] = w, req
        use_hold = {}
        for g in ("R", "L", "N"):
            torque, use_hold[g], capture = decide_group(self.groups[g], bool(t.flags & FLAG[g]),
                                                         bool(t.flags & KEEP[g]), holding)
            for i, sid in enumerate(TP.SERVO_IDS):
                if GROUP[i] != g:
                    continue
                if capture:                       # rt_logic.h capture_hold: only servos read since start
                    if sid in self.seen:
                        self.hold[sid] = self.pos[sid]
                    else:
                        self.hold.pop(sid, None)
                elif sid not in self.hold and sid in self.seen:   # fill_hold: a late first reply
                    self.hold[sid] = self.pos[sid]
            self.torque[g] = torque
        for i, sid in enumerate(TP.SERVO_IDS):
            g = GROUP[i]
            if not self.torque[g] or sid in self.present_missing:
                continue
            hold = use_hold[g] or sid not in self.limits   # a joint without a stored range only ever holds
            if hold and sid not in self.hold:              # never a made-up hold target
                continue
            goal = self._hold_goal(sid) if hold else self._clamp(sid, t.goals[i])
            speed = t.neck_speed if g == "N" else (t.grip_speed if i in (7, 15) else t.arm_speed)
            step = max(speed, 1) * 0.01
            self.pos[sid] = (self.pos[sid] + max(-step, min(step, _wrap(goal - self.pos[sid])))) % 4096
        stop_flags = self._drive(t, holding)
        self.flags = TP.SF_ACTIVE | (TP.SF_HOLDING if holding else 0) | stop_flags
        for g in ("R", "L", "N"):
            if self.torque[g]:
                self.flags |= STATE_FLAG[g]
        self.seq += 1
        st = TP.StateFrame(seq=self.seq, echo=t.seq, flags=self.flags,
                           present=[TP.NO_REPLY if sid in self.present_missing else int(round(self.pos[sid])) % 4096
                                    for sid in TP.SERVO_IDS], enc=list(self.enc), sonar_cm=list(self.sonar),
                           temp=[35] * 18, volt_dv=121)
        if self.connected:
            self.out += TP.wrap(st.pack())
