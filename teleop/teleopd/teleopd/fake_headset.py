"""A scripted stand-in for the Quest app: builds control packets, reads state, can put its hands on the rings.

Used by the tests and by `python -m teleopd fake-headset` to exercise a running teleopd without a headset.
"""
from __future__ import annotations

import numpy as np

from . import protocol as P
from .frames import G2R, mat_to_quat, quat_to_mat, ros_vec_to_godot, rot_z


class FakeHeadset:
    def __init__(self, key: bytes, session: int = 0xABCD0001):
        self.key = key
        self.c = P.ControlPacket(session=session, flags=P.F_FOCUSED | P.F_HEAD | P.F_LEFT | P.F_RIGHT,
                                 head_pos=[0.0, 1.2, 0.0], left_pos=[-0.2, 0.9, -0.3], right_pos=[0.2, 0.9, -0.3])
        self.last: P.StatePacket | None = None

    def control_bytes(self, t_us: int) -> bytes:
        self.c.seq += 1
        self.c.t_quest_us = t_us
        return P.pack_control(self.c, self.key)

    def on_state(self, b: bytes) -> P.StatePacket:
        s = P.unpack_state(b, self.key)
        self.c.nonce = s.nonce
        self.last = s
        return s

    def hold(self, bit: int, down: bool = True) -> None:
        self.c.buttons = (self.c.buttons | bit) if down else (self.c.buttons & ~bit)

    def look(self, yaw_deg: float, pitch_deg: float = 0.0) -> None:
        a, b = np.radians(yaw_deg) / 2, np.radians(pitch_deg) / 2
        qy = np.array([0, np.sin(a), 0, np.cos(a)])
        qx = np.array([np.sin(b), 0, 0, np.cos(b)])
        self.c.head_quat = list(mat_to_quat(quat_to_mat(qy) @ quat_to_mat(qx)))

    def ring_pose_godot(self, side: str) -> tuple[list, list]:
        s = self.last
        ring = s.ring_L if side == "L" else s.ring_R
        Rw = rot_z(s.op_rest_yaw)
        p = np.array(s.op_rest_pos) + ros_vec_to_godot(Rw @ np.array(ring[:3]))
        R_ros = Rw @ quat_to_mat(ring[3:])
        return list(p), list(mat_to_quat(G2R.T @ R_ros @ G2R))

    def place_on_rings(self) -> None:
        self.c.left_pos, self.c.left_quat = self.ring_pose_godot("L")
        self.c.right_pos, self.c.right_quat = self.ring_pose_godot("R")

    def move(self, side: str, d_godot) -> None:
        attr = "left_pos" if side == "L" else "right_pos"
        setattr(self.c, attr, list(np.array(getattr(self.c, attr)) + np.asarray(d_godot)))
