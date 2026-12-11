"""RealRobot: the RobotBackend over the Teensy's realtime link (TARGETS out, STATE in, 100 Hz).

Nothing this side sends may drop or jump a servo group it does not know the state of. A group is sent "keep" (the
Teensy changes nothing and holds its captured pose) when:
- no STATE has arrived yet (a teleopd restart: the Teensy may be holding arms out);
- the link was lost: masked until the operator re-arms with the link up (X: arms, A: neck), because a rebooted Teensy
  reports torque off and turning it back on at a pose from before the drop would jump, and a fold that was masked
  must not end in a limp drop either;
- the Teensy reports the group torqued but this teleopd never asked for it (console torque, or a previous teleopd);
- not every servo of the group has answered yet (its pose is unknown, so no target can be trusted).
After a link loss a group the Teensy still reports torqued (a USB gap, no reboot) keeps following requests, so the
folds and the limp after them still happen; a group it reports off (a reboot) stays off until the operator re-arms.
"""
from __future__ import annotations

import time
from collections import deque

import numpy as np

from . import teensy_proto as TP
from .backend import RobotState, Targets
from .calibration import JOINT_FOR_ID, STEPS_PER_RAD, Calibration
from .kinematics import FOLD_L, FOLD_R
from .config import GripConfig
from .latency import Percentiles
from .modes import Battery

GROUP = ["R"] * 8 + ["L"] * 8 + ["N"] * 2
LINK_TIMEOUT = 0.1
GRIP_OPEN = GripConfig().open


class SerialTransport:
    """pyserial, non-blocking; reopens the port after a USB drop."""

    def __init__(self, port: str, baud: int = 115200):
        self.port, self.baud, self.s = port, baud, None
        self._next_try = 0.0

    def _ensure(self) -> bool:
        if self.s is not None:
            return True
        if time.monotonic() < self._next_try:
            return False
        try:
            import serial
            self.s = serial.Serial(self.port, self.baud, timeout=0, write_timeout=0, exclusive=True)
        except Exception:
            self._next_try = time.monotonic() + 0.5
            self.s = None
        return self.s is not None

    def write(self, data: bytes) -> None:
        if self._ensure():
            try:
                self.s.write(data)
            except Exception:
                self.s = None

    def read(self) -> bytes:
        if not self._ensure():
            return b""
        try:
            return self.s.read(self.s.in_waiting or 0)
        except Exception:
            self.s = None
            return b""


class RealRobot:
    is_sim = False

    def __init__(self, transport, calibration: Calibration, arms=(), neck: bool = True, clock=time.monotonic,
                 drive: bool = False, battery=None):
        self.tx, self.cal, self.arms, self.neck, self.clock = transport, calibration, tuple(arms), neck, clock
        self.battery = battery   # battery.BatteryReader (None: unknown)
        self.drive = drive and calibration.drive is not None
        self.v = self.w = 0.0
        self.pose = [0.0, 0.0, 0.0]
        self._prev_enc: tuple | None = None
        self.deframer = TP.Deframer()
        self.last: TP.StateFrame | None = None
        self.t_last = -1e9
        self.neck_hist: deque = deque(maxlen=400)
        self.allowed = {"R": True, "L": True, "N": True}
        self.owned = {"R": False, "L": False, "N": False}
        self.seen: set[int] = set()   # servo indices that have answered at least once
        self.teensy_rtt = Percentiles()   # ms from a TARGETS frame to the STATE that echoes it (spec 6.12)
        self._sent_at: dict[int, float] = {}
        self.goals: list[int | None] = [None] * 18
        self.rad: dict[str, float] = {}
        self.seq = 0
        self._had_link = False

    @property
    def link_ok(self) -> bool:
        return self.clock() - self.t_last < LINK_TIMEOUT

    @property
    def ready(self) -> bool:
        return self.last is not None

    def wait_ready(self, timeout: float, sleep=time.sleep) -> bool:
        """Send keep-everything frames until the first STATE arrives (it starts the Teensy's realtime mode)."""
        t_end = self.clock() + timeout
        while not self.ready and self.clock() < t_end:
            self._send_keep_all()
            sleep(0.01)
            self._poll()
        return self.ready

    def _send_keep_all(self) -> None:
        self.seq = (self.seq + 1) & 0xFFFF
        frame = TP.TargetsFrame(seq=self.seq, flags=TP.TF_KEEP_R | TP.TF_KEEP_L | TP.TF_KEEP_N,
                                goals=[2048 if g is None else int(g) for g in self.goals], arm_speed=1, grip_speed=1,
                                neck_speed=1, arm_torque=0, grip_torque=0, drive_v=0, drive_w=0)
        self.tx.write(TP.wrap(frame.pack()))

    def _poll(self) -> None:
        for p in self.deframer.feed(self.tx.read()):
            try:
                s = TP.StateFrame.parse(p)
            except TP.FrameError:
                continue
            now = self.clock()
            sent = self._sent_at.pop(s.echo, None)
            if sent is not None:
                self.teensy_rtt.add((now - sent) * 1000.0)
            self.seen |= {i for i, p in enumerate(s.present) if p != TP.NO_REPLY}
            self._odometry(s, self.last)
            self.last, self.t_last = s, now
            for i, sid in enumerate(TP.SERVO_IDS):
                if s.present[i] != TP.NO_REPLY:
                    r = self.cal.to_rad(JOINT_FOR_ID[sid], s.present[i])
                    if r is not None:
                        self.rad[JOINT_FOR_ID[sid]] = r
            if self.neck and TP.NO_REPLY not in (s.present[16], s.present[17]):
                pan = self.cal.to_rad("neck_pan", s.present[16])
                tilt = self.cal.to_rad("neck_tilt", s.present[17])
                if pan is not None and tilt is not None:
                    self.neck_hist.append((now, pan, tilt))

    def _odometry(self, s: TP.StateFrame, prev: TP.StateFrame | None) -> None:
        d = self.cal.drive
        if d is None or prev is None:
            return
        dt = ((s.seq - prev.seq) & 0xFFFF) * 0.01
        if dt <= 0 or dt > 0.1:   # seq jumped (a reboot restarts it at 1) or STATE frames were lost: new baseline
            return
        k = 2 * np.pi * d.radius_m / d.counts_per_rev
        dl = d.dir_l * (s.enc[0] - prev.enc[0]) * k
        dr = d.dir_r * (s.enc[1] - prev.enc[1]) * k
        if max(abs(dl), abs(dr)) > max(0.02, 1.0 * dt):  # faster than 1 m/s: an encoder reset or reboot, not motion
            return
        ds, dth = (dl + dr) / 2, (dr - dl) / d.track_m
        self.v, self.w = ds / dt, dth / dt
        x, y, th = self.pose
        self.pose = [x + ds * np.cos(th + dth / 2), y + ds * np.sin(th + dth / 2), th + dth]

    def known(self, group: str) -> bool:
        return all(i in self.seen for i in range(18) if GROUP[i] == group)

    def arm_limits(self, side: str) -> tuple[np.ndarray, np.ndarray] | None:
        """The arm's calibrated joint ranges in radians (the robot clamps every command to them), or None."""
        names = [f"{side}_j{k}" for k in range(1, 8)]
        if not all(self.cal.has(n) for n in names):
            return None
        ends = np.array([[self.cal.to_rad(n, self.cal.joints[n].lo), self.cal.to_rad(n, self.cal.joints[n].hi)]
                         for n in names])
        return ends.min(axis=1), ends.max(axis=1)

    def _calibrated(self, group: str) -> bool:
        return all(self.cal.has(JOINT_FOR_ID[sid]) for i, sid in enumerate(TP.SERVO_IDS) if GROUP[i] == group)

    def apply(self, t: Targets, dt: float) -> None:
        self._poll()
        if not self.ready:
            self._send_keep_all()
            return
        link = self.link_ok
        if self._had_link and not link:
            self.allowed = {"R": False, "L": False, "N": False}
        self._had_link = link
        if link and t.rearm_arms:
            self.allowed["R"] = self.allowed["L"] = True
        if link and t.rearm_neck:
            self.allowed["N"] = True
        request = {g: bool(g in self.arms and t.torque.get(g) and self._calibrated(g)) for g in ("R", "L")}
        request["N"] = bool(self.neck and t.neck is not None and self._calibrated("N"))
        for i, sid in enumerate(TP.SERVO_IDS):
            joint, g = JOINT_FOR_ID[sid], GROUP[i]
            rad = None
            if g in ("R", "L") and g in self.arms:
                if joint.endswith("gripper"):
                    rad = t.grip.get(g)
                elif t.arm_q.get(g) is not None:
                    rad = float(t.arm_q[g][int(joint[-1]) - 1])
            elif g == "N" and self.neck and t.neck is not None:
                rad = t.neck[0 if joint == "neck_pan" else 1]
            d = self.cal.to_display(joint, rad) if rad is not None else None
            if d is not None:
                self.goals[i] = d
            elif self.goals[i] is None and self.last and self.last.present[i] != TP.NO_REPLY:
                self.goals[i] = self.last.present[i]   # unread servos keep no goal (their group is kept meanwhile)
        flags = 0
        reported = self.last.flags
        for g, f, keep, sf in (("R", TP.TF_TORQUE_R, TP.TF_KEEP_R, TP.SF_TORQUE_R),
                               ("L", TP.TF_TORQUE_L, TP.TF_KEEP_L, TP.SF_TORQUE_L),
                               ("N", TP.TF_NECK, TP.TF_KEEP_N, TP.SF_NECK_TORQUE)):
            on = bool(reported & sf)
            if (not self.allowed[g] and not (on and link)) or (not self.owned[g] and not request[g] and on) or \
                    (request[g] and not self.known(g)):
                flags |= keep
            elif request[g]:
                flags |= f
                self.owned[g] = True
        if self.drive:
            flags |= TP.TF_DRIVE

        def steps(rad_s: float) -> int:
            return int(max(1, min(4000, rad_s * STEPS_PER_RAD)))

        self.seq = (self.seq + 1) & 0xFFFF
        frame = TP.TargetsFrame(seq=self.seq, flags=flags, goals=[2048 if g is None else int(g) for g in self.goals],
                                arm_speed=steps(t.max_joint_speed), grip_speed=steps(t.max_joint_speed if t.grip_speed is None else t.grip_speed),
                                neck_speed=steps(t.neck_speed), arm_torque=int(t.strength * 1000),
                                grip_torque=int(t.grip_force_cap * 1000), drive_v=int(t.drive[0] * 1000),
                                drive_w=int(t.drive[1] * 1000))
        self.tx.write(TP.wrap(frame.pack()))
        self._sent_at[self.seq] = self.clock()
        if len(self._sent_at) > 256:
            self._sent_at.pop(next(iter(self._sent_at)))

    def state(self) -> RobotState:
        self._poll()   # frames that arrived while the loop was busy count: a late tick is not a link loss
        s = self.last
        fold = {"L": FOLD_L, "R": FOLD_R}
        arm_q = {g: np.array([self.rad.get(f"{g}_j{k}", fold[g][k - 1]) for k in range(1, 8)]) for g in ("L", "R")}
        grip = {g: self.rad.get(f"{g}_gripper", GRIP_OPEN) for g in ("L", "R")}
        flags = s.flags if s else 0
        temps = [s.temp[i] for i in range(16)] if s else [0]
        sonar = {n: (None if s is None or s.sonar_cm[k] == 0xFFFF else s.sonar_cm[k] / 100.0)
                 for k, n in enumerate(("FL", "FR", "BL", "BR"))}
        bat = self.battery.read() if self.battery is not None else (None, Battery.UNKNOWN)
        return RobotState(t=self.clock(), arm_q=arm_q, grip=grip,
                          torque={"R": bool(flags & TP.SF_TORQUE_R), "L": bool(flags & TP.SF_TORQUE_L)},
                          neck=(self.rad.get("neck_pan", 0.0), self.rad.get("neck_tilt", 0.0)), drive=(self.v, self.w),
                          base_pose=tuple(self.pose), max_servo_temp_c=float(max(temps)), sonar_m=sonar, lidar_mm=None,
                          battery_pct=bat[0], battery=bat[1],
                          known={g: self.known(g) for g in ("L", "R", "N")})

    def neck_at(self, t: float) -> tuple[float, float] | None:
        h = self.neck_hist
        if not h or t < h[0][0] or t > h[-1][0] + 0.05:
            return None
        if t >= h[-1][0]:
            return h[-1][1], h[-1][2]
        for (t0, p0, q0), (t1, p1, q1) in zip(h, list(h)[1:]):
            if t0 <= t <= t1:
                a = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
                return p0 + a * (p1 - p0), q0 + a * (q1 - q0)
        return None
