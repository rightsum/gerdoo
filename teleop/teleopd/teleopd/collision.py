"""Self-collision guard: keeps every part of a moving arm off the robot, the head and the other arm.

The model (collision_model.npz, built by teleop/tools/build_collision_model.py from the same meshes the headset
draws) has, per rigid part, surface points about 7 mm apart and a distance map: a 5 mm voxel grid of the distance
to that part's surface, in the part's own frame. A part's clearance to another is its points looked up in the
other's map; the body's map is in base_link. This is the distance-field way of MoveIt's CHOMP planner, precomputed:
FCL (MoveIt's collision library) on the meshes took 7-10 ms a check on a Mac, too slow for the 100 Hz tick.

A part is a group of links that move together: k = 1..7 is everything after joint k of that arm, up to joint k+1.
Pairs that are always within their margin (each shoulder and the body at its mount, found over random poses when
the model is built) are not checked, the way MoveIt's setup assistant disables them.

CollisionGuard.limit walks a command from the measured joints toward the goal and stops at the last pose where
every checked pair keeps its margin or, for a pair already inside it, does not get closer. All the poses along one
move are checked in one batch: on the Jetson each numpy call costs tens of microseconds, so the work is shaped as
a few large calls (bounding spheres first, then the points of the clusters that are near, one lookup per map).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .kinematics import Rig

MODEL_PATH = Path(__file__).resolve().parent / "collision_model.npz"
SIDES = ("L", "R")
GROUP_NAMES = {1: "shoulder", 2: "upper arm", 3: "elbow", 4: "forearm", 5: "wrist", 6: "wrist", 7: "gripper"}
SIDE_NAMES = {"L": "left", "R": "right"}


@dataclass(frozen=True)
class CollisionConfig:
    margin: float = 0.02   # m kept from the body, the head and the other arm (cables and covers are not in the model)
    self_margin: float = 0.01   # m kept between parts of one arm: the fold itself has the wrist 1.6 cm off the forearm
    floor: float = 0.01    # m kept above the floor
    step: float = 0.05     # rad between checked poses along a move
    lead: float = 0.30     # rad a command may run ahead of the measured joints (bounds the servos' corner cutting)


_CORNERS = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)])


class Grid:
    """Distance to a part's surface on a voxel grid (mm in uint8), trilinear between voxel centres."""

    def __init__(self, origin, voxel: float, data: np.ndarray, pad: float):
        self.origin = np.asarray(origin, dtype=float)
        self.inv_voxel = 1.0 / float(voxel)
        data = np.asarray(data, dtype=np.float64) * 0.001
        self.shape = np.array(data.shape)
        self.hi = self.shape - 1.000001
        self.flat = data.ravel()
        self.strides = np.array([self.shape[1] * self.shape[2], self.shape[2], 1])
        self.pad = float(pad)   # the grid reaches this far past the part: outside it, at least this clear
        self.corner_offsets = _CORNERS @ self.strides

    def lookup(self, p: np.ndarray) -> np.ndarray:
        u = (p - self.origin) * self.inv_voxel
        outside = ((u < 0) | (u > self.hi)).any(axis=1)
        u = np.minimum(np.maximum(u, 0.0), self.hi)
        i0 = u.astype(np.int64)
        f = u - i0
        v = self.flat[(i0 @ self.strides)[:, None] + self.corner_offsets]                    # (n, 8)
        g = np.stack([1 - f, f], axis=2)                                                     # (n, 3, 2)
        w = g[:, 0, _CORNERS[:, 0]] * g[:, 1, _CORNERS[:, 1]] * g[:, 2, _CORNERS[:, 2]]   # (n, 8)
        out = (v * w).sum(axis=1)
        out[outside] = self.pad
        return out


@dataclass
class Part:
    key: str            # "R3", "L7", "pan", "tilt", "body"
    name: str           # for people: "right elbow", "head", "body"
    points: np.ndarray  # (n, 3) in the part's frame, sorted by cluster
    grid: Grid
    center: np.ndarray  # bounding sphere in the part's frame
    radius: float
    labels: np.ndarray       # (n,) cluster of each point
    c_centers: np.ndarray    # (k, 3) cluster bounding spheres, part frame
    c_radii: np.ndarray


class _Chain:
    """Batched FK of one arm to the frames of j1..j7's child links: the fixed transforms folded together."""

    def __init__(self, rig: Rig, side: str):
        ch = rig.arm(side)
        self.pre, self.axes = [], []
        acc = np.eye(4)
        k = 0
        for i, j in enumerate(ch.chain):
            acc = acc @ j.origin
            if k < 7 and i == ch.index[k]:
                self.pre.append(acc)
                self.axes.append(j.axis)
                acc = np.eye(4)
                k += 1
        a = np.array(self.axes)
        self.K = np.stack([np.array([[0, -x[2], x[1]], [x[2], 0, -x[0]], [-x[1], x[0], 0]]) for x in a])
        self.K2 = self.K @ self.K

    def frames(self, Q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Q (n, 7) -> R (n, 7, 3, 3), t (n, 7, 3)."""
        n = len(Q)
        R = np.empty((n, 7, 3, 3))
        t = np.empty((n, 7, 3))
        s, c = np.sin(Q), 1 - np.cos(Q)
        Rc, tc = np.broadcast_to(np.eye(3), (n, 3, 3)), np.zeros((n, 3))
        for k in range(7):
            P = self.pre[k]
            tc = Rc @ P[:3, 3] + tc
            rot = np.eye(3) + s[:, k, None, None] * self.K[k] + c[:, k, None, None] * self.K2[k]
            Rc = Rc @ P[:3, :3] @ rot
            R[:, k], t[:, k] = Rc, tc
        return R, t


class CollisionModel:
    def __init__(self, rig: Rig, parts: dict[str, Part], disabled: set[tuple[str, str]], cfg: CollisionConfig):
        self.rig, self.parts, self.disabled, self.cfg = rig, parts, disabled, cfg
        self.chains = {s: _Chain(rig, s) for s in SIDES}
        self.pairs: dict[str, list[tuple[str, str]]] = {}
        for s in SIDES:
            o = "L" if s == "R" else "R"
            pairs = []
            for i in range(1, 8):
                a = f"{s}{i}"
                targets = ["body", "pan", "tilt", "floor"] + [f"{o}{j}" for j in range(1, 8)]
                targets += [f"{s}{j}" for j in range(1, 8) if abs(i - j) >= 2 and j < i]
                pairs += [(a, b) for b in targets if (a, b) not in disabled and (b, a) not in disabled]
            self.pairs[s] = pairs
        self.margins = {s: np.array([cfg.floor if b == "floor" else cfg.self_margin if b[0] == a[0] else cfg.margin
                                     for a, b in self.pairs[s]]) for s in SIDES}
        self._centers = {s: np.stack([parts[f"{s}{k}"].center for k in range(1, 8)]) for s in SIDES}
        self._radii = {s: np.array([parts[f"{s}{k}"].radius for k in range(1, 8)]) for s in SIDES}
        self._store()
        self._kind = {}
        for s in SIDES:
            col = lambda pred: np.array([n for n, (a, b) in enumerate(self.pairs[s]) if pred(a, b)], dtype=int)
            grp = lambda idx: np.array([int(self.pairs[s][n][0][1]) - 1 for n in idx], dtype=int)
            body, floor = col(lambda a, b: b == "body"), col(lambda a, b: b == "floor")
            own = col(lambda a, b: b[0] == a[0])
            self._kind[s] = {"body": (body, grp(body)), "floor": (floor, grp(floor)),
                             "own": (own, grp(own), np.array([int(self.pairs[s][n][1][1]) - 1 for n in own], dtype=int)),
                             "other": [(n, int(a[1]) - 1, b) for n, (a, b) in enumerate(self.pairs[s])
                                       if b not in ("body", "floor") and b[0] != a[0]]}

    def _store(self) -> None:
        """Every map in one flat array and every arm point in one table, so the exact pass is a few numpy calls."""
        keys = list(self.parts)
        self.tid = {k: i for i, k in enumerate(keys)}
        grids = [self.parts[k].grid for k in keys]
        offs = np.cumsum([0] + [len(g.flat) for g in grids[:-1]])
        self.g_flat = np.concatenate([g.flat for g in grids])
        self.g_off, self.g_origin = offs.astype(np.int64), np.stack([g.origin for g in grids])
        self.g_inv = grids[0].inv_voxel
        self.g_hi, self.g_strides = np.stack([g.hi for g in grids]), np.stack([g.strides for g in grids])
        self.g_corners = self.g_strides @ _CORNERS.T + self.g_off[:, None]          # (grids, 8)
        self.pad = grids[0].pad
        pts, c_start, c_len, c_center, c_radius, g_first, g_count = [], [], [], [], [], {}, {}
        at = 0
        for side in SIDES:
            for k in range(1, 8):
                pa = self.parts[f"{side}{k}"]
                g_first[f"{side}{k}"], g_count[f"{side}{k}"] = len(c_start), len(pa.c_radii)
                for c in range(len(pa.c_radii)):
                    sel = pa.points[pa.labels == c]
                    pts.append(sel)
                    c_start.append(at)
                    c_len.append(len(sel))
                    c_center.append(pa.c_centers[c])
                    c_radius.append(pa.c_radii[c])
                    at += len(sel)
        self.P = np.concatenate(pts)
        self.c_start, self.c_len = np.array(c_start), np.array(c_len)
        self.c_center, self.c_radius = np.array(c_center), np.array(c_radius)
        self.grp_first = {s: np.array([g_first[f"{s}{k}"] for k in range(1, 8)]) for s in SIDES}
        self.grp_count = {s: np.array([g_count[f"{s}{k}"] for k in range(1, 8)]) for s in SIDES}

    def _lookup(self, p: np.ndarray, tid: np.ndarray) -> np.ndarray:
        """Distance maps of mixed parts: point i looked up in map tid[i]."""
        u = (p - self.g_origin[tid]) * self.g_inv
        hi = self.g_hi[tid]
        outside = ((u < 0) | (u > hi)).any(axis=1)
        u = np.minimum(np.maximum(u, 0.0), hi)
        i0 = u.astype(np.int64)
        f = u - i0
        v = self.g_flat[(i0 * self.g_strides[tid]).sum(axis=1)[:, None] + self.g_corners[tid]]
        g = np.stack([1 - f, f], axis=2)
        w = g[:, 0, _CORNERS[:, 0]] * g[:, 1, _CORNERS[:, 1]] * g[:, 2, _CORNERS[:, 2]]
        out = (v * w).sum(axis=1)
        out[outside] = self.pad
        return out

    @classmethod
    def load(cls, rig: Rig, path: Path = MODEL_PATH, cfg: CollisionConfig = CollisionConfig()) -> "CollisionModel":
        z = np.load(path, allow_pickle=False)
        parts = {}
        for key in [str(k) for k in z["keys"]]:
            labels = z[f"{key}.labels"].astype(int)
            order = np.argsort(labels, kind="stable")
            parts[key] = Part(key, str(z[f"{key}.name"]), z[f"{key}.points"].astype(float)[order],
                              Grid(z[f"{key}.origin"], float(z["voxel"]), z[f"{key}.grid"], float(z["pad"])),
                              z[f"{key}.center"].astype(float), float(z[f"{key}.radius"]),
                              labels[order], z[f"{key}.c_centers"].astype(float), z[f"{key}.c_radii"].astype(float))
        disabled = {tuple(str(p).split("|")) for p in z["disabled"]}
        return cls(rig, parts, disabled, cfg)

    def pair_names(self, side: str) -> list[str]:
        return [f"{self.parts[a].name} / {'floor' if b == 'floor' else self.parts[b].name}" for a, b in self.pairs[side]]

    def scene(self, side: str, other_qs, neck) -> dict:
        """What this arm is checked against, posed once per check: the other arm (one or more poses), the head."""
        o = "L" if side == "R" else "R"
        frames: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
        if len(other_qs):
            R, t = self.chains[o].frames(np.asarray(other_qs, dtype=float).reshape(-1, 7))
            for k in range(7):
                frames[f"{o}{k + 1}"] = [(R[i, k], t[i, k]) for i in range(len(R))]
        pan, tilt = neck
        for key, T in (("pan", self.rig.chain_T("neck_pan", {"neck_pan": pan})),
                       ("tilt", self.rig.chain_T("neck_tilt", {"neck_pan": pan, "neck_tilt": tilt}))):
            frames[key] = [(T[:3, :3], T[:3, 3])]
        inst = [(n, a, b, Rt) for n, a, b in self._kind[side]["other"] for Rt in frames.get(b, [])]
        return {"p": np.array([x[0] for x in inst], dtype=int), "a": np.array([x[1] for x in inst], dtype=int),
                "cb": np.array([x[3][0] @ self.parts[x[2]].center + x[3][1] for x in inst]).reshape(-1, 3),
                "rb": np.array([self.parts[x[2]].radius for x in inst]),
                "tid": np.array([self.tid[x[2]] for x in inst], dtype=int),
                "R": np.array([x[3][0] for x in inst]).reshape(-1, 3, 3),
                "t": np.array([x[3][1] for x in inst]).reshape(-1, 3)}

    def distances(self, side: str, q, other_qs=(), neck=(0.0, 0.0), scene=None) -> np.ndarray:
        """Clearance of every checked pair of this arm (m; the closest pose of the other arm counts)."""
        S = self.scene(side, other_qs, neck) if scene is None else scene
        return self.distances_batch(side, np.asarray(q, dtype=float)[None], S)[0]

    def distances_batch(self, side: str, Q: np.ndarray, S: dict) -> np.ndarray:
        """(n, pairs) clearances for n poses of this arm. A pair whose bounding spheres keep its margin reports that
        lower bound instead of its exact clearance (the guard only needs to know it is clear)."""
        n, m = len(Q), self.margins[side]
        out = np.full((n, len(self.pairs[side])), np.inf)
        R, t = self.chains[side].frames(Q)
        ca = np.einsum("nkij,kj->nki", R, self._centers[side]) + t
        ra = self._radii[side]
        K = self._kind[side]
        eye, zero = np.eye(3), np.zeros(3)
        todo = []   # per kind: pose, pair, group, target map (-1 = floor), target R (k,3,3), target t (k,3)
        p, a = K["body"]
        if len(p):
            b = self.parts["body"].grid.lookup(ca[:, a].reshape(-1, 3)).reshape(n, -1) - ra[a]
            out[:, p] = b
            i, j = np.nonzero(b <= m[p])
            todo.append((i, p[j], a[j], np.full(len(i), self.tid["body"]), np.broadcast_to(eye, (len(i), 3, 3)),
                         np.broadcast_to(zero, (len(i), 3))))
        p, a = K["floor"]
        if len(p):
            b = ca[:, a, 2] - ra[a]
            out[:, p] = b
            i, j = np.nonzero(b <= m[p])
            todo.append((i, p[j], a[j], np.full(len(i), -1), np.broadcast_to(eye, (len(i), 3, 3)),
                         np.broadcast_to(zero, (len(i), 3))))
        p, a, bj = K["own"]
        if len(p):
            b = np.linalg.norm(ca[:, a] - ca[:, bj], axis=2) - ra[a] - ra[bj]
            out[:, p] = b
            i, j = np.nonzero(b <= m[p])
            tids = np.array([self.tid[f"{side}{x + 1}"] for x in bj], dtype=int)
            todo.append((i, p[j], a[j], tids[j], R[i, bj[j]], t[i, bj[j]]))
        if len(S["p"]):
            p, a = S["p"], S["a"]
            b = np.linalg.norm(ca[:, a] - S["cb"], axis=2) - ra[a] - S["rb"]
            for j in range(len(p)):
                np.minimum(out[:, p[j]], b[:, j], out=out[:, p[j]])
            i, j = np.nonzero(b <= m[p])
            todo.append((i, p[j], a[j], S["tid"][j], S["R"][j], S["t"][j]))
        todo = [x for x in todo if len(x[0])]
        if todo:
            cat = [np.concatenate([x[c] for x in todo]) for c in range(6)]
            self._exact(side, *cat, R, t, out, m)
        return out

    def _exact(self, side, pose, pair, grp, tid, TR, Tt, R, t, out, m) -> None:
        """Clusters of the group in the target's frame; the points of the near ones looked up; all in one batch."""
        Ra, ta = R[pose, grp], t[pose, grp]
        Mr = np.einsum("nji,njk->nik", TR, Ra)                    # target <- group
        Mt = np.einsum("nji,nj->ni", TR, ta - Tt)
        first, count = self.grp_first[side][grp], self.grp_count[side][grp]
        rows = np.repeat(np.arange(len(pose)), count)             # one row per (combo, cluster)
        cid = np.repeat(first - np.cumsum(count) + count, count) + np.arange(count.sum())
        cc = np.einsum("nij,nj->ni", Mr[rows], self.c_center[cid]) + Mt[rows]
        floor = tid[rows] < 0
        val = cc[:, 2].copy()
        if (~floor).any():
            val[~floor] = self._lookup(cc[~floor], tid[rows][~floor])
        bound = val - self.c_radius[cid]
        near = bound <= m[pair][rows]
        best = np.full(len(pose), np.inf)
        np.minimum.at(best, rows[~near], bound[~near])
        if near.any():
            nr, nc = rows[near], cid[near]
            ln = self.c_len[nc]
            prow = np.repeat(nr, ln)
            pid = np.repeat(self.c_start[nc] - np.cumsum(ln) + ln, ln) + np.arange(ln.sum())
            pts = np.einsum("nij,nj->ni", Mr[prow], self.P[pid]) + Mt[prow]
            pf = tid[prow] < 0
            v = pts[:, 2].copy()
            if (~pf).any():
                v[~pf] = self._lookup(pts[~pf], tid[prow][~pf])
            np.minimum.at(best, prow, v)
        exact = np.full(out.shape, np.inf)
        np.minimum.at(exact, (pose, pair), best)
        hit = np.isfinite(exact)
        out[hit] = exact[hit]


@dataclass
class GuardResult:
    q: np.ndarray
    blocked: bool
    pair: str | None = None
    clearance: float | None = None


class CollisionGuard:
    SCENE_REUSE = 0.005   # rad: the other arm and the neck moved less than this, so their parts moved < ~2 mm

    def __init__(self, model: CollisionModel, cfg: CollisionConfig | None = None):
        self.model = model
        self.cfg = cfg or model.cfg
        self._scenes: dict[str, tuple[np.ndarray, dict]] = {}

    def _scene(self, side: str, other_qs, neck) -> dict:
        key = np.concatenate([np.asarray(other_qs, dtype=float).ravel(), np.asarray(neck, dtype=float)])
        hit = self._scenes.get(side)
        if hit is not None and hit[0].shape == key.shape and np.max(np.abs(hit[0] - key)) < self.SCENE_REUSE:
            return hit[1]
        S = self.model.scene(side, other_qs, neck)
        self._scenes[side] = (key, S)
        return S

    def limit(self, side: str, q_meas, q_goal, other_qs, neck, floor=None) -> GuardResult:
        """The farthest pose toward q_goal (at most `lead` from the measured joints) that keeps every pair clear,
        checked along the path the servos take: every joint at the same speed, so the short moves finish first.
        `floor` (optional) lets a pair come that close even inside its margin (a fold onto the rest): per pair, or a
        function giving the floors at each looked-at pose (n, 7) -> (n, pairs). The function is what a planned move
        needs: one floor for the measured pose stops an arm at the edge of a relaxed zone it is looking into (log 080)."""
        c, m = self.cfg, self.model
        start = np.asarray(q_meas, dtype=float)
        d = np.clip(np.asarray(q_goal, dtype=float) - start, -c.lead, c.lead)
        span = float(np.max(np.abs(d)))
        n = int(np.ceil(span / c.step)) if span > 1e-9 else 0
        f = span * np.arange(n + 1) / max(n, 1)
        Q = start + np.clip(d[None], -f[:, None], f[:, None])           # row 0 is the start
        D = m.distances_batch(side, Q, self._scene(side, other_qs, neck))
        # a pair inside its margin (or the caller's lower floor) may not get any closer than it is now. No allowance
        # per check: one would let a slow push ratchet in a little every check, down to contact (log 079)
        if floor is None:
            lowest = m.margins[side]
        else:
            lowest = np.minimum(m.margins[side], floor(Q[1:]) if callable(floor) else floor)
        ok = (D[1:] >= lowest) | (D[1:] >= D[0])
        bad_rows = np.nonzero(~ok.all(axis=1))[0]
        if not len(bad_rows):
            return GuardResult(start + d, False)
        r = int(bad_rows[0])
        cols = np.nonzero(~ok[r])[0]
        k = int(cols[np.argmin(D[r + 1, cols])])
        return GuardResult(Q[r], True, m.pair_names(side)[k], float(D[r + 1, k]))
