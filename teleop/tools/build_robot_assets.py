"""Build the teleop robot rig from the simulator's URDF.

Reads  sim/web/gerdoo.urdf and its STL meshes.
Writes teleop/quest-app/assets/robot/rig.json  (joints, link visuals, gripper TCPs, cameras)
       teleop/quest-app/assets/robot/<mesh>.glb (one per STL, metres)
       teleop/quest-app/assets/robot/ELROBOT_LICENSE, ELROBOT_NOTICE (NormaCore's meshes)
       teleop/quest-app/assets/sim_room.json (copy of teleop/sim_room.json, when it exists)

Run: teleop/teleopd/.venv/bin/python teleop/tools/build_robot_assets.py
"""
from __future__ import annotations

import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import trimesh

REPO = Path(__file__).resolve().parents[2]
URDF = REPO / "sim/web/gerdoo.urdf"
SIM_WEB = REPO / "sim/web"
OUT = REPO / "teleop/quest-app/assets/robot"


def floats(s: str | None, n: int, default: float = 0.0) -> list[float]:
    if not s:
        return [default] * n
    return [float(v) for v in s.split()]


def rpy_matrix(rpy: list[float]) -> np.ndarray:
    r, p, y = rpy
    cx, sx, cy, sy, cz, sz = np.cos(r), np.sin(r), np.cos(p), np.sin(p), np.cos(y), np.sin(y)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return rz @ ry @ rx


def tf(xyz: list[float], rpy: list[float]) -> np.ndarray:
    t = np.eye(4)
    t[:3, :3] = rpy_matrix(rpy)
    t[:3, 3] = xyz
    return t


def parse_urdf():
    root = ET.parse(URDF).getroot()
    links: dict[str, dict] = {}
    for link in root.findall("link"):
        visuals = []
        for vis in link.findall("visual"):
            mesh = vis.find("geometry/mesh")
            if mesh is None:
                continue
            org = vis.find("origin")
            color = vis.find("material/color")
            visuals.append({
                "stl": mesh.get("filename"),
                "mesh": Path(mesh.get("filename")).stem + ".glb",
                "scale": floats(mesh.get("scale"), 3, 1.0),
                "xyz": floats(org.get("xyz") if org is not None else None, 3),
                "rpy": floats(org.get("rpy") if org is not None else None, 3),
                "color": floats(color.get("rgba"), 4, 0.5)[:3] if color is not None else [0.1, 0.1, 0.11],
            })
        links[link.get("name")] = {"visuals": visuals}
    joints = []
    for j in root.findall("joint"):
        org, axis, lim, mimic = j.find("origin"), j.find("axis"), j.find("limit"), j.find("mimic")
        joints.append({
            "name": j.get("name"),
            "type": j.get("type"),
            "parent": j.find("parent").get("link"),
            "child": j.find("child").get("link"),
            "xyz": floats(org.get("xyz") if org is not None else None, 3),
            "rpy": floats(org.get("rpy") if org is not None else None, 3),
            "axis": floats(axis.get("xyz") if axis is not None else None, 3) if axis is not None else [1.0, 0.0, 0.0],
            "lower": float(lim.get("lower")) if lim is not None and lim.get("lower") else None,
            "upper": float(lim.get("upper")) if lim is not None and lim.get("upper") else None,
            "mimic": ({"joint": mimic.get("joint"), "multiplier": float(mimic.get("multiplier", 1)),
                       "offset": float(mimic.get("offset", 0))} if mimic is not None else None),
        })
    return links, topo_sort(joints)


def topo_sort(joints: list[dict]) -> list[dict]:
    by_parent: dict[str, list[dict]] = {}
    for j in joints:
        by_parent.setdefault(j["parent"], []).append(j)
    out, stack = [], ["base_link"]
    while stack:
        link = stack.pop(0)
        for j in by_parent.get(link, []):
            out.append(j)
            stack.append(j["child"])
    assert len(out) == len(joints), "URDF is not a tree rooted at base_link"
    return out


def load_mesh(visual: dict) -> trimesh.Trimesh:
    m = trimesh.load(SIM_WEB / visual["stl"], force="mesh")
    m.apply_scale(visual["scale"])
    return m


def visual_points(links: dict, link: str) -> np.ndarray:
    """All vertices of a link's visuals, in that link's frame."""
    pts = []
    for v in links[link]["visuals"]:
        m = load_mesh(v)
        pts.append(trimesh.transform_points(m.vertices, tf(v["xyz"], v["rpy"])))
    return np.vstack(pts)


def child_tf(joints: list[dict], parent: str, child: str) -> np.ndarray:
    for j in joints:
        if j["parent"] == parent and j["child"] == child:
            return tf(j["xyz"], j["rpy"])
    raise KeyError((parent, child))


def jaw_axis(joints: list[dict], side: str) -> np.ndarray:
    for j in joints:
        if j["name"] == f"{side}_jaw_a":
            a = np.array(j["axis"]) @ rpy_matrix(j["rpy"]).T  # axis in the parent frame
            return a / np.linalg.norm(a)
    raise KeyError(side)


def tcp_for(links: dict, joints: list[dict], side: str) -> dict:
    """The teaser's buildGrip() rule (build/teaser/assets/stage.js:662), jaws at gripper = 0."""
    gb = f"{side}_Gripper_Base_v1_1"
    base = visual_points(links, gb)
    jaws = []
    for jaw in (f"{side}_Gripper_Jaw_01_v1_1", f"{side}_Gripper_Jaw_02_v1_1"):
        jaws.append(trimesh.transform_points(visual_points(links, jaw), child_tf(joints, gb, jaw)))
    jaws = np.vstack(jaws)
    cb = (base.min(0) + base.max(0)) / 2
    cj = (jaws.min(0) + jaws.max(0)) / 2
    axis = (cj - cb) / np.linalg.norm(cj - cb)
    size = jaws.max(0) - jaws.min(0)
    ext = float(np.abs(axis) @ size)
    tip = cj + axis * ext * 0.28
    side_axis = jaw_axis(joints, side)
    side_axis = side_axis - axis * (side_axis @ axis)
    side_axis /= np.linalg.norm(side_axis)
    up = np.cross(axis, side_axis)
    up /= np.linalg.norm(up)
    return {"link": gb, "xyz": tip.round(6).tolist(), "approach": axis.round(6).tolist(), "up": up.round(6).tolist()}


def main() -> None:
    links, joints = parse_urdf()
    OUT.mkdir(parents=True, exist_ok=True)
    written = set()
    for name, link in links.items():
        for v in link["visuals"]:
            if v["mesh"] not in written:
                load_mesh(v).export(OUT / v["mesh"])
                written.add(v["mesh"])
    tcp = {s: tcp_for(links, joints, s) for s in ("L", "R")}
    wrist_camera = {}
    for s in ("L", "R"):
        t = tcp[s]
        tip, a, u = np.array(t["xyz"]), np.array(t["approach"]), np.array(t["up"])
        wrist_camera[s] = {"link": t["link"], "xyz": (tip - a * 0.08 + u * 0.035).round(6).tolist(),
                           "forward": t["approach"], "up": t["up"]}
    rig = {
        "version": 1,
        "source": "sim/web/gerdoo.urdf",
        "joints": joints,
        "links": {n: {"visuals": [{k: v[k] for k in ("mesh", "xyz", "rpy", "color")} for v in l["visuals"]]}
                  for n, l in links.items()},
        "tcp": tcp,
        "head_camera": {"link": "neck_tilt", "xyz": [0.04, 0.0, 0.0]},
        "wrist_camera": wrist_camera,
        "elbow_link": {"L": "L_ST3215_4_v1_1", "R": "R_ST3215_4_v1_1"},
    }
    (OUT / "rig.json").write_text(json.dumps(rig, indent=1))
    shutil.copy(SIM_WEB / "meshes/elrobot/LICENSE", OUT / "ELROBOT_LICENSE")
    shutil.copy(SIM_WEB / "meshes/elrobot/NOTICE", OUT / "ELROBOT_NOTICE")
    room = REPO / "teleop/sim_room.json"
    if room.exists():
        shutil.copy(room, OUT.parent / "sim_room.json")
    print(f"rig.json: {len(joints)} joints, {len(links)} links, {len(written)} meshes")
    print("tcp:", json.dumps(tcp))


if __name__ == "__main__":
    main()
