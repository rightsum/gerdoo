"""Operator -> robot mapping: head -> neck, controller -> gripper target, trigger -> gripper, sticks -> drive."""
from __future__ import annotations

import numpy as np

from .config import DriveConfig, GripConfig, NeckConfig, Workspace
from .frames import G2R, Pose, godot_pose_to_ros, quat_to_mat, rot_z

_FWD_G = np.array([0.0, 0.0, -1.0])


def _heading(q_xyzw) -> tuple[float, float]:
    f = G2R @ (quat_to_mat(q_xyzw) @ _FWD_G)
    return float(np.arctan2(f[1], f[0])), float(np.arctan2(f[2], np.hypot(f[0], f[1])))


class OperatorFrame:
    """The operator's 'rest' frame: head position and heading at the last recentre (Godot space)."""

    def __init__(self):
        self.rest_pos = np.zeros(3)
        self.yaw = 0.0

    def recenter(self, head_pos_godot, head_quat_xyzw) -> None:
        self.rest_pos = np.asarray(head_pos_godot, dtype=float).copy()
        self.yaw = _heading(head_quat_xyzw)[0]

    def to_robot_aligned(self, p_godot) -> np.ndarray:
        return rot_z(-self.yaw) @ (G2R @ (np.asarray(p_godot, dtype=float) - self.rest_pos))

    def pose_to_robot_aligned(self, p_godot, q_xyzw) -> Pose:
        return Pose(self.to_robot_aligned(p_godot), rot_z(-self.yaw) @ godot_pose_to_ros(p_godot, q_xyzw).R)


def head_to_neck(head_q_xyzw, frame: OperatorFrame, prev: tuple[float, float], dt: float,
                 cfg: NeckConfig) -> tuple[float, float]:
    yaw, pitch = _heading(head_q_xyzw)
    pan = float(np.clip(np.arctan2(np.sin(yaw - frame.yaw), np.cos(yaw - frame.yaw)), cfg.pan_min, cfg.pan_max))
    tilt = float(np.clip(pitch, cfg.tilt_min, cfg.tilt_max))
    step = cfg.max_rate * dt
    return (float(prev[0] + np.clip(pan - prev[0], -step, step)),
            float(prev[1] + np.clip(tilt - prev[1], -step, step)))


def clamp_workspace(p, ws: Workspace) -> tuple[np.ndarray, bool]:
    p = np.asarray(p, dtype=float)
    out = np.array([np.clip(p[0], *ws.x), np.clip(p[1], *ws.y), np.clip(p[2], *ws.z)])
    r = np.hypot(out[0], out[1])
    if r < ws.body_radius:
        out[:2] = out[:2] / r * ws.body_radius if r > 1e-9 else (ws.body_radius, 0.0)
    return out, bool(not np.allclose(out, p))


class ArmMapper:
    """Relative mapping from the engage instant: the robot's gripper moves as the hand moves since then.

    Controller poses are raw Godot poses; the operator heading is a snapshot taken at engage, so a recentre during
    follow never moves the arm.
    """

    def __init__(self, ws: Workspace):
        self.ws = ws
        self.engaged = False

    def _aligned(self, p_godot, q_xyzw) -> Pose:
        R = rot_z(-self.yaw)
        ros = godot_pose_to_ros(p_godot, q_xyzw)
        return Pose(R @ ros.p, R @ ros.R)

    def engage(self, ctrl_p_godot, ctrl_q_godot, grip: Pose, scale: float, yaw: float) -> None:
        self.yaw = float(yaw)
        self.ctrl0 = self._aligned(ctrl_p_godot, ctrl_q_godot)
        self.grip0 = grip
        self.scale = float(scale)
        self.engaged = True

    def target(self, ctrl_p_godot, ctrl_q_godot) -> tuple[Pose, bool]:
        c = self._aligned(ctrl_p_godot, ctrl_q_godot)
        p, clamped = clamp_workspace(self.grip0.p + self.scale * (c.p - self.ctrl0.p), self.ws)
        return Pose(p, c.R @ self.ctrl0.R.T @ self.grip0.R), clamped

    def set_scale(self, scale: float, ctrl_p_godot, ctrl_q_godot, grip_now: Pose) -> None:
        self.engage(ctrl_p_godot, ctrl_q_godot, grip_now, scale, self.yaw)


class TriggerGrip:
    """One gripper from its index trigger: pulled past trigger_on the target ramps to closed at close_speed,
    eased under trigger_off it ramps to open at open_speed (hysteresis in between). A trigger of None (the right
    trigger while it clicks the menu) keeps the grip as it is. step() returns (target rad, force 0..1): the menu's
    force while the jaws move or settle, then min(that, hold_force) while they stay still (holding, or open)."""

    def __init__(self, cfg: GripConfig):
        self.cfg = cfg
        self.closing = False
        self.target = cfg.open
        self.settled = 0.0
        self.moving = False

    def step(self, trigger: float | None, dt: float, force: float) -> tuple[float, float]:
        c = self.cfg
        if trigger is not None:
            if trigger >= c.trigger_on:
                self.closing = True
            elif trigger <= c.trigger_off:
                self.closing = False
        goal, rate = (c.closed, c.close_speed) if self.closing else (c.open, c.open_speed)
        step = rate * dt
        before = self.target
        self.target = float(before + np.clip(goal - before, -step, step))
        self.moving = abs(self.target - before) > 1e-9
        self.settled = 0.0 if self.moving else self.settled + dt
        still = self.settled >= c.settle_s - 1e-9
        return self.target, (min(force, c.hold_force) if still else force)


def sticks_to_drive(r_stick_y: float, l_stick_x: float, prev: tuple[float, float], dt: float,
                    cfg: DriveConfig) -> tuple[float, float]:
    y = 0.0 if abs(r_stick_y) < cfg.deadzone else float(np.clip(r_stick_y, -1, 1))
    x = 0.0 if abs(l_stick_x) < cfg.deadzone else float(np.clip(l_stick_x, -1, 1))
    v_t, w_t = y * cfg.max_v, -x * cfg.max_w
    dv, dw = cfg.accel_v * dt, cfg.accel_w * dt
    v = prev[0] + float(np.clip(v_t - prev[0], -dv, dv))
    w = prev[1] + float(np.clip(w_t - prev[1], -dw, dw))
    return (0.0 if abs(v) < 1e-12 else v), (0.0 if abs(w) < 1e-12 else w)
