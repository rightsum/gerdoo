"""Forward kinematics from the generated rig (teleop/quest-app/assets/robot/rig.json)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .frames import Pose

RIG_PATH = Path(__file__).resolve().parents[2] / "quest-app" / "assets" / "robot" / "rig.json"
MIRROR = np.array([-1.0, 1.0, 1.0, 1.0, -1.0, 1.0, -1.0])
FOLD_L = np.array([-1.2741, 0.9076, 0.576, -0.1571, 2.3562, 1.7628, 1.4137])  # the teaser's folded idle pose
FOLD_R = FOLD_L * MIRROR


def _rpy(rpy) -> np.ndarray:
    r, p, y = rpy
    cx, sx, cy, sy, cz, sz = np.cos(r), np.sin(r), np.cos(p), np.sin(p), np.cos(y), np.sin(y)
    return (np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
            @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
            @ np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]))


def _axis_angle(axis: np.ndarray, a: float) -> np.ndarray:
    x, y, z = axis
    c, s, C = np.cos(a), np.sin(a), 1 - np.cos(a)
    return np.array([[c + x * x * C, x * y * C - z * s, x * z * C + y * s],
                     [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
                     [z * x * C - y * s, z * y * C + x * s, c + z * z * C]])


@dataclass
class Joint:
    name: str
    type: str
    parent: str
    child: str
    origin: np.ndarray  # 4x4
    axis: np.ndarray
    lower: float | None
    upper: float | None
    mimic: dict | None

    def motion(self, q: float) -> np.ndarray:
        t = np.eye(4)
        if self.type in ("revolute", "continuous"):
            t[:3, :3] = _axis_angle(self.axis, q)
        elif self.type == "prismatic":
            t[:3, 3] = self.axis * q
        return t


@dataclass
class ArmFK:
    tcp: np.ndarray
    approach: np.ndarray
    up: np.ndarray
    R: np.ndarray
    elbow: np.ndarray
    origins: np.ndarray  # (7, 3) joint origins of j1..j7, base_link frame
    axes: np.ndarray     # (7, 3) joint axes of j1..j7, base_link frame
    tcp_link_T: np.ndarray


class Rig:
    def __init__(self, data: dict):
        self.data = data
        self.joints: list[Joint] = []
        for j in data["joints"]:
            o = np.eye(4)
            o[:3, :3] = _rpy(j["rpy"])
            o[:3, 3] = j["xyz"]
            ax = np.array(j["axis"], dtype=float)
            n = np.linalg.norm(ax)
            self.joints.append(Joint(j["name"], j["type"], j["parent"], j["child"], o,
                                     ax / n if n else ax, j["lower"], j["upper"], j["mimic"]))
        self.by_child = {j.child: j for j in self.joints}
        self.by_name = {j.name: j for j in self.joints}
        self._arms: dict[str, ArmChain] = {}

    @classmethod
    def load(cls, path: Path = RIG_PATH) -> "Rig":
        return cls(json.loads(Path(path).read_text()))

    def path_to(self, link: str) -> list[Joint]:
        out = []
        while link != "base_link":
            j = self.by_child[link]
            out.append(j)
            link = j.parent
        return out[::-1]

    def chain_T(self, link: str, values: dict[str, float]) -> np.ndarray:
        T = np.eye(4)
        for j in self.path_to(link):
            q = values.get(j.name, 0.0)
            if j.mimic:
                q = j.mimic["multiplier"] * values.get(j.mimic["joint"], 0.0) + j.mimic["offset"]
            T = T @ j.origin @ j.motion(q)
        return T

    def arm(self, side: str) -> "ArmChain":
        if side not in self._arms:
            self._arms[side] = ArmChain(self, side)
        return self._arms[side]

    def head_camera(self, pan: float, tilt: float) -> Pose:
        cam = self.data["head_camera"]
        T = self.chain_T(cam["link"], {"neck_pan": pan, "neck_tilt": tilt})
        return Pose(T[:3, :3] @ np.array(cam["xyz"]) + T[:3, 3], T[:3, :3].copy())

    def head_rest(self) -> np.ndarray:
        return self.head_camera(0.0, 0.0).p

    def joint_height(self, name: str) -> float:
        return float(self.chain_T(self.by_name[name].child, {})[2, 3])


class ArmChain:
    def __init__(self, rig: Rig, side: str):
        self.side = side
        tcp = rig.data["tcp"][side]
        self.chain = rig.path_to(tcp["link"])
        self.joint_names = [f"{side}_j{i}" for i in range(1, 8)]
        names = [j.name for j in self.chain]
        self.index = [names.index(n) for n in self.joint_names]
        self.lower = np.array([rig.by_name[n].lower for n in self.joint_names])
        self.upper = np.array([rig.by_name[n].upper for n in self.joint_names])
        elbow = rig.data["elbow_link"][side]
        self.elbow_index = [j.child for j in self.chain].index(elbow)
        self.tcp_xyz = np.array(tcp["xyz"])
        a = np.array(tcp["approach"], dtype=float)
        a /= np.linalg.norm(a)
        u = np.array(tcp["up"], dtype=float)
        u -= a * (u @ a)  # rig.json rounds to 6 decimals; keep the frame exactly orthonormal
        self.tcp_approach, self.tcp_up = a, u / np.linalg.norm(u)

    def fk(self, q) -> ArmFK:
        qmap = dict(zip(self.joint_names, q))
        T = np.eye(4)
        origins, axes = np.zeros((7, 3)), np.zeros((7, 3))
        elbow = None
        k = 0
        for i, j in enumerate(self.chain):
            T = T @ j.origin
            if k < 7 and i == self.index[k]:
                origins[k] = T[:3, 3]
                axes[k] = T[:3, :3] @ j.axis
                k += 1
            T = T @ j.motion(qmap.get(j.name, 0.0))
            if i == self.elbow_index:
                elbow = T[:3, 3].copy()
        Rl = T[:3, :3]
        a = Rl @ self.tcp_approach
        u = Rl @ self.tcp_up
        R = np.column_stack([a, np.cross(u, a), u])
        return ArmFK(Rl @ self.tcp_xyz + T[:3, 3], a, u, R, elbow, origins, axes, T)
