"""An in-memory emulation of the realtime firmware (teensy_microros/rt_link.ino) for tests: same frames, same
clamps, same 200 ms hold, servos that move at the commanded speed."""
from __future__ import annotations

from . import teensy_proto as TP

GROUP = ["R"] * 8 + ["L"] * 8 + ["N"] * 2
FLAG = {"R": TP.TF_TORQUE_R, "L": TP.TF_TORQUE_L, "N": TP.TF_NECK}
STATE_FLAG = {"R": TP.SF_TORQUE_R, "L": TP.SF_TORQUE_L, "N": TP.SF_NECK_TORQUE}
MAX_STEP = 60


def _wrap(d: float) -> float:
    return (d + 2048) % 4096 - 2048


class FakeTeensy:
    def __init__(self, neck_limits=None, arm_limits=None, start=2048):
        self.limits = {**(arm_limits or {}), **(neck_limits or {})}
        self.pos = {i: float(start) for i in TP.SERVO_IDS}
        self.torque = {"R": False, "L": False, "N": False}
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
        self._was_holding = True

    def write(self, data: bytes) -> None:
        if not self.connected:
            return
        for p in self.deframer.feed(data):
            try:
                self.targets = TP.TargetsFrame.parse(p)
                self.last_frame = self.t
            except TP.FrameError:
                pass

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
        self.targets, self.last_frame, self.hold, self.out = None, None, {}, bytearray()

    def advance(self, dt: float) -> None:
        self.t += dt
        self._acc += dt
        while self._acc >= 0.01 - 1e-9:
            self._acc -= 0.01
            self._tick()

    def _clamp(self, sid: int, goal: int) -> float:
        if sid not in self.limits:
            return self.pos[sid]
        lo, hi = self.limits[sid]
        g = max(lo, min(hi, goal))
        d = max(-MAX_STEP, min(MAX_STEP, _wrap(g - self.pos[sid])))
        return (self.pos[sid] + d) % 4096

    def _tick(self) -> None:
        holding = self.last_frame is None or self.t - self.last_frame > 0.2
        if holding and not self._was_holding:
            self.hold = dict(self.pos)
        self._was_holding = holding
        t = self.targets
        for g in ("R", "L", "N"):
            want = self.torque[g] if (holding or t is None) else bool(t.flags & FLAG[g])
            if want and not self.torque[g]:
                for i, sid in enumerate(TP.SERVO_IDS):
                    if GROUP[i] == g:
                        self.hold[sid] = self.pos[sid]
            self.torque[g] = want
        for i, sid in enumerate(TP.SERVO_IDS):
            g = GROUP[i]
            if not self.torque[g] or sid in self.present_missing:
                continue
            goal = self.hold.get(sid, self.pos[sid]) if holding or t is None else self._clamp(sid, t.goals[i])
            speed = (t.neck_speed if g == "N" else (t.grip_speed if i in (7, 15) else t.arm_speed)) if t else 400
            step = max(speed, 1) * 0.01
            self.pos[sid] = (self.pos[sid] + max(-step, min(step, _wrap(goal - self.pos[sid])))) % 4096
        self.flags = TP.SF_ACTIVE | (TP.SF_HOLDING if holding else 0)
        for g in ("R", "L", "N"):
            if self.torque[g]:
                self.flags |= STATE_FLAG[g]
        self.seq += 1
        st = TP.StateFrame(seq=self.seq, echo=t.seq if t else 0, flags=self.flags,
                           present=[TP.NO_REPLY if sid in self.present_missing else int(round(self.pos[sid])) % 4096
                                    for sid in TP.SERVO_IDS], temp=[35] * 18, volt_dv=121)
        if self.connected:
            self.out += TP.wrap(st.pack())
