"""Draw the calibration pictures: the robot model in each pose of poses.txt, three views, the arm's links coloured by
the joint that moves them and the wrist camera's view direction marked. The real arm is moved to the same pose
(pose_go.py) and compared with the picture by eye (log 080).

Runs on the Mac (needs matplotlib, trimesh and fast-simplification, e.g. in a venv of their own):
  python teleop/tools/calibration/render_poses.py --side R --out /tmp/poses-R      # pose1.png .. pose8.png
  python teleop/tools/calibration/render_poses.py --side L --q -0.906,0.113,...  --out /tmp/one
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import trimesh
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

HERE = Path(__file__).resolve().parent
WEB = HERE.parents[2] / "sim/web"
URDF = WEB / "gerdoo.urdf"
CAM = {"link": "{side}_Gripper_Base_v1_1", "xyz": [0.001349, 0.009179, 0.026717],
       "forward": [0.001999, 0.991875, 0.127198], "up": [0.015184, -0.127213, 0.991759]}
ARM_COLOURS = ["#1f77b4", "#ff7f0e", "#2ca02c", "#9467bd", "#8c564b", "#e377c2", "#17becf", "#bcbd22"]


def rpy_matrix(r, p, y):
    cr, sr, cp, sp, cy, sy = np.cos(r), np.sin(r), np.cos(p), np.sin(p), np.cos(y), np.sin(y)
    return np.array([[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
                     [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
                     [-sp, cp * sr, cp * cr]])


def T(xyz, rpy):
    M = np.eye(4)
    M[:3, :3] = rpy_matrix(*rpy)
    M[:3, 3] = xyz
    return M


def axis_angle(axis, a):
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    M = np.eye(4)
    M[:3, :3] = np.eye(3) + np.sin(a) * K + (1 - np.cos(a)) * K @ K
    return M


def _origin(el):
    o = el.find("origin")
    if o is None:
        return np.zeros(3), np.zeros(3)
    return (np.array([float(v) for v in o.get("xyz", "0 0 0").split()]),
            np.array([float(v) for v in o.get("rpy", "0 0 0").split()]))


class Robot:
    def __init__(self, faces_per_mesh=1500):
        root = ET.parse(URDF).getroot()
        self.visuals = {}
        for link in root.findall("link"):
            vs = []
            for v in link.findall("visual"):
                m = v.find("geometry/mesh")
                if m is None:
                    continue
                xyz, rpy = _origin(v)
                scale = np.array([float(s) for s in m.get("scale", "1 1 1").split()])
                mesh = trimesh.load(WEB / m.get("filename"), force="mesh")
                mesh.apply_scale(scale)
                if len(mesh.faces) > faces_per_mesh:
                    try:
                        mesh = mesh.simplify_quadric_decimation(face_count=faces_per_mesh)
                    except Exception:
                        pass
                vs.append((T(xyz, rpy), mesh))
            self.visuals[link.get("name")] = vs
        self.joints = []
        children = set()
        for j in root.findall("joint"):
            xyz, rpy = _origin(j)
            ax = j.find("axis")
            self.joints.append(dict(name=j.get("name"), type=j.get("type"), parent=j.find("parent").get("link"),
                                    child=j.find("child").get("link"), T=T(xyz, rpy),
                                    axis=[float(a) for a in ax.get("xyz").split()] if ax is not None else [1, 0, 0]))
            children.add(j.find("child").get("link"))
        self.root = next(l for l in self.visuals if l not in children)

    def frames(self, q: dict):
        F = {self.root: np.eye(4)}
        pending = list(self.joints)
        while pending:
            rest = []
            for j in pending:
                if j["parent"] not in F:
                    rest.append(j)
                    continue
                M = F[j["parent"]] @ j["T"]
                v = q.get(j["name"], 0.0)
                if j["type"] in ("revolute", "continuous"):
                    M = M @ axis_angle(j["axis"], v)
                elif j["type"] == "prismatic":
                    M = M.copy()
                    M[:3, 3] += M[:3, :3] @ (np.array(j["axis"]) * v)
                F[j["child"]] = M
            pending = rest
        return F


VIEWS = {"R": (("front, from its right", 18, -40), ("robot's right side", 8, -90), ("from above", 89, -90)),
         "L": (("front, from its left", 18, 40), ("robot's left side", 8, 90), ("from above", 89, -90))}
LIMITS = {"R": ((-0.18, 0.42), (-0.48, 0.12), (0.0, 0.60)), "L": ((-0.18, 0.42), (-0.12, 0.48), (0.0, 0.60))}


def link_colour(name, side):
    if name.startswith(side + "_"):
        return None                   # coloured by the joint that moves it
    if name[:2] in ("R_", "L_"):
        return "#c8c8c8"              # the other arm
    return "#8a8a8a"


def render(robot, side, q_arm, out, title="", q_other=None):
    other = "L" if side == "R" else "R"
    q = {f"{side}_j{k + 1}": float(v) for k, v in enumerate(q_arm)}
    if q_other is not None:
        q.update({f"{other}_j{k + 1}": float(v) for k, v in enumerate(q_other)})
    F = robot.frames(q)
    owner, current = {}, -1           # which of the arm's joints moves each of its links
    for j in robot.joints:
        if not j["name"].startswith(side + "_"):
            continue
        if j["name"][:3] == side + "_j" and j["name"][3:].isdigit():
            current = int(j["name"][3:]) - 1
        owner[j["child"]] = max(current, 0)
    polys, cols = [], []
    light = np.array([0.4, -0.3, 0.85])
    light /= np.linalg.norm(light)
    for link, vs in robot.visuals.items():
        if link not in F:
            continue
        base = link_colour(link, side)
        c = ARM_COLOURS[min(owner.get(link, 0) + 1, 7)] if base is None else base
        if base is None and owner.get(link, -1) == 0 and "Rigid" in link:
            c = ARM_COLOURS[0]
        for Tv, mesh in vs:
            M = F[link] @ Tv
            v = (M[:3, :3] @ mesh.vertices.T).T + M[:3, 3]
            tri = v[mesh.faces]
            n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
            shade = 0.45 + 0.55 * np.abs(n @ light)
            rgb = np.array(matplotlib.colors.to_rgb(c))
            polys.append(tri)
            cols.append(np.clip(rgb[None] * shade[:, None], 0, 1))
    polys, cols = np.concatenate(polys), np.concatenate(cols)
    Mc = F[CAM["link"].format(side=side)]
    cam_p = Mc[:3, :3] @ np.array(CAM["xyz"]) + Mc[:3, 3]
    cam_f = Mc[:3, :3] @ np.array(CAM["forward"])
    cam_u = Mc[:3, :3] @ np.array(CAM["up"])
    views = VIEWS[side]
    fig = plt.figure(figsize=(6.5 * len(views), 7.2))
    for i, (name, elev, azim) in enumerate(views):
        ax = fig.add_subplot(1, len(views), i + 1, projection="3d")
        ax.add_collection3d(Poly3DCollection(polys, facecolors=cols, edgecolors="none"))
        ax.quiver(*cam_p, *(cam_f * 0.12), color="red", linewidth=3)
        ax.quiver(*cam_p, *(cam_u * 0.08), color="gold", linewidth=3)
        ax.scatter(*cam_p, color="red", s=60)
        lim = LIMITS[side]
        ax.set_xlim(*lim[0])
        ax.set_ylim(*lim[1])
        ax.set_zlim(*lim[2])
        ax.set_box_aspect((1, 1, 1), zoom=1.35)
        ax.view_init(elev=elev, azim=azim)
        ax.set_axis_off()
        ax.set_title(name, fontsize=13)
    fig.suptitle(title, fontsize=14)
    handles = [plt.Line2D([], [], color=ARM_COLOURS[k], lw=8, label=f"moved by j{k}") for k in range(1, 8)]
    handles += [plt.Line2D([], [], color="red", lw=3, label="wrist camera looks"),
                plt.Line2D([], [], color="gold", lw=3, label="camera image up")]
    fig.legend(handles=handles, loc="lower center", ncol=9, fontsize=10)
    fig.tight_layout(rect=(0, 0.06, 1, 0.95))
    fig.savefig(out, dpi=80)
    plt.close(fig)


if __name__ == "__main__":
    import argparse
    sys.path.insert(0, str(HERE))
    from poses import load as load_poses
    ap = argparse.ArgumentParser()
    ap.add_argument("--side", choices=("R", "L"), default="R")
    ap.add_argument("--q", help="one pose, q1,..,q7 in rad (default: every numbered pose in poses.txt)")
    ap.add_argument("--out", required=True, help="a folder")
    a = ap.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=True)
    robot = Robot()
    arm = "right" if a.side == "R" else "left"
    rest_other = load_poses("L" if a.side == "R" else "R")["REST"]   # the other arm lies on its rest
    if a.q:
        todo = [("pose", "", [float(v) for v in a.q.split(",")])]
    else:
        todo = [(f"pose{name.split()[0]}", f"{arm} arm, pose {name}", q)
                for name, q in load_poses(a.side).items() if name.split()[0].isdigit() and " " in name]
    for stem, title, q in todo:
        out = Path(a.out) / f"{stem}.png"
        render(robot, a.side, q, out, title, q_other=rest_other)
        print(out)
