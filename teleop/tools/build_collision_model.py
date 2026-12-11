"""Build teleopd's self-collision model from the teleop rig and its meshes.

Reads  teleop/quest-app/assets/robot/rig.json and its .glb meshes (the ones the headset draws).
Writes teleop/teleopd/teleopd/collision_model.npz: per rigid part (the body, the two head links, and seven groups per
arm) surface points about 8 mm apart and a 5 mm distance grid in the part's frame, plus the pairs that are always
within the margin (not checked), found over random poses the way MoveIt's setup assistant finds them.

Run: teleop/teleopd/.venv/bin/python teleop/tools/build_collision_model.py   (needs trimesh and scipy: the dev extras)
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import trimesh
from scipy.cluster.vq import kmeans2
from scipy.spatial import cKDTree

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "teleop/teleopd"))
from teleopd.collision import GROUP_NAMES, MODEL_PATH, SIDE_NAMES, CollisionConfig, CollisionModel  # noqa: E402
from teleopd.kinematics import Rig, _rpy  # noqa: E402

MESHES = REPO / "teleop/quest-app/assets/robot"
VOXEL = 0.005      # m, distance grid
PAD = 0.04         # m, how far each grid reaches past its part
POINT = 0.007      # m, spacing of the query points (one per 7 mm cube)
DENSE = 0.0025     # m, spacing of the samples the distances are measured to
SAMPLES = 3000     # random poses for the always-close pairs
ALWAYS = 0.95      # a pair this often inside the margin is not checked
HEAD = {"neck_pan": "pan", "neck_tilt": "tilt"}


def link_mesh(rig: Rig, link: str) -> trimesh.Trimesh | None:
    ms = []
    for v in rig.data["links"].get(link, {}).get("visuals", []):
        m = trimesh.load(MESHES / v["mesh"], force="mesh")
        T = np.eye(4)
        T[:3, :3] = _rpy(v["rpy"])
        T[:3, 3] = v["xyz"]
        m.apply_transform(T)
        ms.append(m)
    return trimesh.util.concatenate(ms) if ms else None


def owner(rig: Rig, link: str) -> str:
    """Which part a link belongs to: '<side><k>' after arm joint k, 'pan'/'tilt' for the head, else 'body'."""
    key = "body"
    for j in rig.path_to(link):
        if j.name in HEAD:
            key = HEAD[j.name]
        if len(j.name) == 4 and j.name[0] in "LR" and j.name[1:3] == "_j":
            key = f"{j.name[0]}{j.name[3]}"
    return key


def anchor(rig: Rig, key: str) -> str:
    if key == "body":
        return "base_link"
    if key in ("pan", "tilt"):
        return {"pan": "neck_pan", "tilt": "neck_tilt"}[key]
    return rig.by_name[f"{key[0]}_j{key[1]}"].child


CAMERA_BOX = (0.040, 0.045, 0.045)   # m: the OV9281 module (38 x 38 x 22, log 027) with its mount and USB plug
CAMERA_FRONT = 0.015                 # m the box reaches in front of the camera point; the rest is behind (the plug)


def camera_box(rig: Rig, side: str) -> trimesh.Trimesh:
    """The wrist camera (not in the ElRobot CAD): a box at the rig's camera point, lens along the fingers."""
    cam = rig.data["wrist_camera"][side]
    f, u = np.array(cam["forward"], dtype=float), np.array(cam["up"], dtype=float)
    f /= np.linalg.norm(f)
    u -= f * (u @ f)
    u /= np.linalg.norm(u)
    T = np.eye(4)
    T[:3, :3] = np.column_stack([f, np.cross(u, f), u])
    T[:3, 3] = np.array(cam["xyz"]) + f * (CAMERA_FRONT - CAMERA_BOX[0] / 2)
    return trimesh.creation.box(extents=CAMERA_BOX, transform=T)


def part_meshes(rig: Rig) -> dict[str, trimesh.Trimesh]:
    """Each part's surface in its anchor's frame; the gripper twice (jaws open and closed)."""
    grip = {}
    for s in "LR":
        j = rig.by_name[f"{s}_gripper"]
        grip[s] = [j.lower or 0.0, j.upper or 0.0]
    out: dict[str, list] = {}
    for link in rig.data["links"]:
        m = link_mesh(rig, link)
        if m is None:
            continue
        key = owner(rig, link)
        a = anchor(rig, key)
        configs = [{}]
        if key[0] in "LR" and key[1:] == "7":
            configs = [{f"{key[0]}_gripper": g} for g in grip[key[0]]]
        for vals in configs:
            T = np.linalg.inv(rig.chain_T(a, vals)) @ rig.chain_T(link, vals)
            mm = m.copy()
            mm.apply_transform(T)
            out.setdefault(key, []).append(mm)
    for side in "LR":   # the camera hangs on the gripper base, the anchor of group 7
        assert rig.data["wrist_camera"][side]["link"] == anchor(rig, f"{side}7")
        out[f"{side}7"].append(camera_box(rig, side))
    return {k: trimesh.util.concatenate(v) for k, v in out.items()}


def even_points(mesh: trimesh.Trimesh, spacing: float) -> np.ndarray:
    """One surface point per `spacing` cube: no gap on the surface much wider than the spacing."""
    dense, _ = trimesh.sample.sample_surface(mesh, int(mesh.area / (spacing / 4) ** 2), seed=1)
    _, first = np.unique(np.floor(dense / spacing).astype(np.int64), axis=0, return_index=True)
    return dense[np.sort(first)]


def grid_for(mesh: trimesh.Trimesh):
    dense = np.vstack([mesh.vertices, trimesh.sample.sample_surface(mesh, int(min(1_500_000, mesh.area / DENSE ** 2 * 2)),
                                                                     seed=2)[0]])
    lo, hi = mesh.bounds[0] - PAD, mesh.bounds[1] + PAD
    shape = np.ceil((hi - lo) / VOXEL).astype(int) + 1
    axes = [lo[i] + VOXEL * np.arange(shape[i]) for i in range(3)]
    centres = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
    d, _ = cKDTree(dense).query(centres, workers=-1)
    d = np.clip(d - DENSE / 2, 0.0, 0.255)   # sample spacing: never report more room than there is
    return lo, np.round(d * 1000).astype(np.uint8).reshape(shape), dense


def name_of(key: str) -> str:
    if key == "body":
        return "body"
    if key in ("pan", "tilt"):
        return "head"
    return f"{SIDE_NAMES[key[0]]} {GROUP_NAMES[int(key[1])]}"


def main() -> None:
    rig = Rig.load()
    meshes = part_meshes(rig)
    arrays: dict[str, np.ndarray] = {}
    for key, mesh in sorted(meshes.items()):
        lo, grid, dense = grid_for(mesh)
        pts = even_points(mesh, POINT) if key != "body" else np.zeros((0, 3))
        c = (mesh.bounds[0] + mesh.bounds[1]) / 2
        k = max(1, len(pts) // 40)
        if len(pts):
            _, labels = kmeans2(pts, k, seed=4, minit="++")
            cc = np.stack([pts[labels == i].mean(axis=0) if (labels == i).any() else c for i in range(k)])
            cr = np.array([np.linalg.norm(pts[labels == i] - cc[i], axis=1).max() if (labels == i).any() else 0.0
                           for i in range(k)])
        else:
            labels, cc, cr = np.zeros(0, dtype=int), np.zeros((0, 3)), np.zeros(0)
        arrays |= {f"{key}.labels": labels.astype(np.int16), f"{key}.c_centers": cc, f"{key}.c_radii": cr}
        arrays |= {f"{key}.points": pts.astype(np.float32), f"{key}.grid": grid, f"{key}.origin": lo,
                   f"{key}.center": c, f"{key}.radius": np.float64(np.linalg.norm(dense - c, axis=1).max()),
                   f"{key}.name": np.array(name_of(key))}
        print(f"{key:5s} {name_of(key):18s} {len(pts):5d} points, grid {grid.shape}, {mesh.area * 1e4:.0f} cm2")
    arrays |= {"keys": np.array(sorted(meshes)), "voxel": np.float64(VOXEL), "pad": np.float64(PAD),
               "disabled": np.array([], dtype="<U16")}
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(MODEL_PATH, **arrays)

    # the always-close pairs, over random poses of both arms and the neck
    cfg = CollisionConfig()
    model = CollisionModel.load(rig)
    rng = np.random.default_rng(3)
    lim = {s: (rig.arm(s).lower, rig.arm(s).upper) for s in "LR"}
    neck = [(rig.by_name[n].lower, rig.by_name[n].upper) for n in ("neck_pan", "neck_tilt")]
    close = {s: np.zeros(len(model.pairs[s])) for s in "LR"}
    for _ in range(SAMPLES):
        q = {s: rng.uniform(*lim[s]) for s in "LR"}
        nk = tuple(rng.uniform(lo, hi) for lo, hi in neck)
        for s in "LR":
            o = "L" if s == "R" else "R"
            close[s] += model.distances(s, q[s], [q[o]], nk) < model.margins[s]
    disabled = []
    for s in "LR":
        for (a, b), n in zip(model.pairs[s], close[s] / SAMPLES):
            if n >= ALWAYS:
                disabled.append(f"{a}|{b}")
                print(f"not checked: {name_of(a)} / {'floor' if b == 'floor' else name_of(b)} "
                      f"(inside its margin in {n:.0%} of poses)")
    arrays["disabled"] = np.array(disabled, dtype="<U16")
    np.savez_compressed(MODEL_PATH, **arrays)
    print(f"wrote {MODEL_PATH.relative_to(REPO)} ({MODEL_PATH.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
