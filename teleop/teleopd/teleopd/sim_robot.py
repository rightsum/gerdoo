"""A simulated Gerdoo in the web demo's room (teleop/sim_room.json): joints, neck, base, sonar, LiDAR."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .backend import RobotState, Targets
from .config import GripConfig
from .kinematics import FOLD_L, FOLD_R, Rig
from .modes import Battery

ROOM_PATH = Path(__file__).resolve().parents[2] / "sim_room.json"
SONARS = {"FL": (0.12, 0.09, 0.0), "FR": (0.12, -0.09, 0.0), "BL": (-0.12, 0.09, np.pi), "BR": (-0.12, -0.09, np.pi)}
SONAR_HEIGHT, SONAR_MAX, STOP_M, STOP_S = 0.08, 4.3, 0.15, 0.30   # stop: 15 cm + 0.3 s of travel
LIDAR_MAX = 12.0
FOOTPRINT = 0.13
GRIP_OPEN = GripConfig().open


class SimWorld:
    def __init__(self, room: dict):
        self.boxes = room["boxes"]
        self.cylinders = room["cylinders"]
        self.start = tuple(room.get("start", (0.0, 0.0, 0.0)))

    @classmethod
    def load(cls, path: Path = ROOM_PATH) -> "SimWorld":
        return cls(json.loads(Path(path).read_text()))

    def _cut(self, h: float):
        """Shapes that a horizontal plane at height h passes through: ('box', xmin, xmax, ymin, ymax) / ('cyl', x, y, r)."""
        out = []
        for b in self.boxes:
            (cx, cy, cz), (sx, sy, sz) = b["center"], b["size"]
            if cz - sz / 2 <= h <= cz + sz / 2:
                out.append(("box", cx - sx / 2, cx + sx / 2, cy - sy / 2, cy + sy / 2))
        for c in self.cylinders:
            cx, cy, cz = c["center"]
            if cz - c["height"] / 2 <= h <= cz + c["height"] / 2:
                out.append(("cyl", cx, cy, c["radius"]))
        return out

    @staticmethod
    def _ray(shapes, ox, oy, a, max_d):
        dx, dy = np.cos(a), np.sin(a)
        best = max_d
        for s in shapes:
            if s[0] == "box":
                _, x0, x1, y0, y1 = s
                tmin, tmax = -np.inf, np.inf
                for o, d, lo, hi in ((ox, dx, x0, x1), (oy, dy, y0, y1)):
                    if abs(d) < 1e-12:
                        if not lo <= o <= hi:
                            tmin, tmax = 1, 0
                            break
                    else:
                        t0, t1 = sorted(((lo - o) / d, (hi - o) / d))
                        tmin, tmax = max(tmin, t0), min(tmax, t1)
                if tmin <= tmax and tmax >= 0:
                    best = min(best, max(tmin, 0.0))
            else:
                _, cx, cy, r = s
                fx, fy = ox - cx, oy - cy
                b = fx * dx + fy * dy
                c = fx * fx + fy * fy - r * r
                disc = b * b - c
                if disc >= 0:
                    t = -b - np.sqrt(disc)
                    if t < 0:
                        t = -b + np.sqrt(disc)
                    if t >= 0:
                        best = min(best, t)
        return best

    def sonar(self, pose) -> dict:
        x, y, yaw = pose
        shapes = self._cut(SONAR_HEIGHT)
        c, s = np.cos(yaw), np.sin(yaw)
        out = {}
        for name, (sx, sy, sa) in SONARS.items():
            ox, oy = x + c * sx - s * sy, y + s * sx + c * sy
            d = min(self._ray(shapes, ox, oy, yaw + sa + np.radians(k), SONAR_MAX) for k in (-15, 0, 15))
            out[name] = None if d >= SONAR_MAX else float(d)
        return out

    def lidar(self, pose, rig: Rig) -> np.ndarray:
        x, y, yaw = pose
        shapes = self._cut(rig.joint_height("lidar") + 0.03)
        out = np.zeros(360, dtype=np.int32)
        for i in range(360):
            d = self._ray(shapes, x, y, yaw + np.radians(i), LIDAR_MAX)
            out[i] = 0 if d >= LIDAR_MAX else int(round(d * 1000))
        return out

    def collides(self, pose, radius: float = FOOTPRINT) -> bool:
        x, y, _ = pose
        for s in self._cut(0.05) + self._cut(0.30):
            if s[0] == "box":
                _, x0, x1, y0, y1 = s
                if np.hypot(x - np.clip(x, x0, x1), y - np.clip(y, y0, y1)) < radius:
                    return True
            elif np.hypot(x - s[1], y - s[2]) < radius + s[3]:
                return True
        return False


def _toward(cur: np.ndarray, goal: np.ndarray, step: float) -> np.ndarray:
    return cur + np.clip(goal - cur, -step, step)


class SimRobot:
    is_sim = True

    def __init__(self, world: SimWorld, rig: Rig, arms=("L", "R"), battery_pct: int | None = 94,
                 battery: Battery = Battery.NORMAL, start=None):
        self.world, self.rig, self.arms = world, rig, tuple(arms)
        self.t = 0.0
        self.q = {"L": FOLD_L.copy(), "R": FOLD_R.copy()}
        self.grip = {"L": GRIP_OPEN, "R": GRIP_OPEN}
        self.torque = {"L": False, "R": False}
        self.q_goal = {"L": None, "R": None}
        self.neck = np.zeros(2)
        self.neck_goal = None
        self.drive = (0.0, 0.0)
        self.pose = tuple(start if start is not None else world.start)
        self.battery_pct, self.battery = battery_pct, battery
        self._lidar, self._lidar_t = None, -1.0

    def apply(self, t: Targets, dt: float) -> None:
        self.t += dt
        step = t.max_joint_speed * dt
        for side in ("L", "R"):
            if side not in self.arms:
                continue
            self.torque[side] = bool(t.torque.get(side, False))
            if t.arm_q.get(side) is not None:
                self.q_goal[side] = np.asarray(t.arm_q[side], dtype=float)
            if self.torque[side]:
                if self.q_goal[side] is not None:
                    self.q[side] = _toward(self.q[side], self.q_goal[side], step)
                gstep = step if t.grip_speed is None else t.grip_speed * dt
                self.grip[side] = float(_toward(np.array(self.grip[side]), np.array(t.grip.get(side, self.grip[side])),
                                                gstep))
        if t.neck is not None:
            self.neck_goal = np.asarray(t.neck, dtype=float)
        if self.neck_goal is not None:
            self.neck = _toward(self.neck, self.neck_goal, t.neck_speed * dt)
        v, w = t.drive
        sonar = self.world.sonar(self.pose)
        ahead = [sonar[n] for n in (("FL", "FR") if v > 0 else ("BL", "BR"))] if v else []
        if any(d is not None and d <= STOP_M + abs(v) * STOP_S for d in ahead):
            v = 0.0
        x, y, yaw = self.pose
        new = (x + v * np.cos(yaw) * dt, y + v * np.sin(yaw) * dt, yaw + w * dt)
        if self.world.collides(new):
            v, w = 0.0, 0.0
        else:
            self.pose = new
        self.drive = (v, w)

    def state(self) -> RobotState:
        return RobotState(self.t, {k: v.copy() for k, v in self.q.items()}, dict(self.grip), dict(self.torque),
                          (float(self.neck[0]), float(self.neck[1])), self.drive, self.pose, 35.0,
                          self.world.sonar(self.pose), self._scan(), self.battery_pct, self.battery)

    def _scan(self) -> np.ndarray:
        if self._lidar is None or self.t - self._lidar_t >= 0.1 - 1e-9:  # the C1 turns at 10 Hz
            self._lidar, self._lidar_t = self.world.lidar(self.pose, self.rig), self.t
        return self._lidar
