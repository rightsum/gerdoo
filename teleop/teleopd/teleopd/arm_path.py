"""Planned arm moves for unfolding and folding: a joint-space path around the body that the collision guard lets through.

From the real rest (log 078) the arm lies folded on itself 2 cm from the body, and a straight move to READY takes the
elbow into the body's margin: the guard stops it. This finds a way out the way MoveIt's default planner does
(RRT-Connect, then shortcuts), checked with the guard's own model and rule:

- every pair keeps its margin. Only within `near_end` rad of the move's start (any pair) or goal (the arm's own pairs),
  a pair that is inside its margin there may come as close as it is there (less 1 mm, and never below half of it):
  the arm can leave its folded rest and fold back onto it, and nowhere else is any margin relaxed (Ends);
- a segment between waypoints is checked every `step` rad along the way the servos take it (every joint at the same
  speed, so the short moves finish first), as the guard checks it;
- a path is kept only if a tick-by-tick walk through the guard, with the same floors, as the server will follow it,
  gets to the end.
"""
from __future__ import annotations

import multiprocessing
import os
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

import numpy as np

from .collision import CollisionGuard, CollisionModel


@dataclass(frozen=True)
class PlanConfig:
    step: float = 0.05        # rad between checked poses along a segment (the guard's step)
    extend: float = 0.3       # rad: the longest single step of a search tree
    iters: int = 1500         # tree steps per attempt
    shortcuts: int = 60
    attempts: int = 4         # searches (each with its own random draws) before giving up
    tol: float = 0.001        # m, as the guard's
    speed: float = 0.8        # rad/s: the unfold speed, for the walk
    dt: float = 0.02          # s: the guard checks each arm every other 10 ms tick
    near: float = 0.03        # rad: a waypoint counts as reached, and the next one is commanded
    accept: float = 0.15      # rad: a move held by the guard this close to its goal, on its last stretch, is done
    near_end: float = 0.35    # rad: how close to its start or goal a pose must be for that end's floors to apply
    budget_s: float = 12.0    # s: a plan gives up after this (Jetson: plans take 1.5-6.5 s; a hopeless one would run on)


def servo_path(a, b, step: float) -> np.ndarray:
    """The poses after `a`, up to and including `b`, every `step` rad along the way the servos go from a to b."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    d = b - a
    span = float(np.max(np.abs(d)))
    n = max(1, int(np.ceil(span / step - 1e-9)))
    f = span * np.arange(1, n + 1) / n
    return a + np.clip(d[None], -f[:, None], f[:, None])


def urdf_limits(rig, edge: float = 0.05) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Each arm's joint limits from the URDF, `edge` rad inside them."""
    out = {}
    for s in ("L", "R"):
        js = [rig.by_name[f"{s}_j{k}"] for k in range(1, 8)]
        out[s] = (np.array([j.lower for j in js]) + edge, np.array([j.upper for j in js]) - edge)
    return out


@dataclass(frozen=True)
class Ends:
    """The per-pair floors of one move. Near its start, a pair inside its margin there may come as close as it is
    there, less `tol` but never below half of it (so the arm can leave a guard stop, or its folded rest). Near its
    goal only the arm's own pairs may (so it can fold back onto itself): a goal inside the body's, the head's, the
    other arm's or the floor's margin is never reached. The exception is the rest (`rest=True`): the real arm lies
    there, so near it the other pairs may too, as long as the rest keeps half their margin (log 080: the measured
    rest has the upper arm 1.99 cm from the body in the model). Everywhere else every pair keeps its full margin.
    "Near" is per pair: the joints that move the pair are all within `near` of the end."""
    start: np.ndarray
    goal: np.ndarray
    at_start: np.ndarray
    at_goal: np.ndarray
    margin: np.ndarray
    near: float
    joints: np.ndarray | None = None   # (pairs, 7): the joints that move each pair; None: all seven

    @classmethod
    def of(cls, model: CollisionModel, side: str, start, goal, other_qs, neck, cfg: PlanConfig | None = None,
           scene=None, rest: bool = False) -> "Ends":
        cfg = cfg or PlanConfig()
        start, goal = np.asarray(start, dtype=float), np.asarray(goal, dtype=float)
        S = scene if scene is not None else model.scene(side, other_qs, neck)
        d = model.distances_batch(side, np.stack([start, goal]), S)
        margin = model.margins[side]
        f = np.where(d >= margin, margin, np.maximum(d - cfg.tol, d / 2))
        own = np.array([b[0] == a[0] for a, b in model.pairs[side]])
        # part Rk moves with j1..jk: the arm's own pair (Ra, Rb) with j(b+1)..ja, any other pair with j1..ja
        lo = [int(b[1:]) if b[0] == a[0] else 0 for a, b in model.pairs[side]]
        hi = [int(a[1:]) for a, b in model.pairs[side]]
        joints = np.array([[l < k + 1 <= h for k in range(7)] for l, h in zip(lo, hi)])
        # at a goal only the arm's own pairs may close up, except at the rest, where the real arm lies: there the other
        # pairs may too, but only if the rest keeps half their margin (a rest measured into the body is refused)
        loose = own | ((d[1] >= margin / 2) if rest else False)
        return cls(start, goal, f[0], np.where(loose, f[1], margin), margin, cfg.near_end, joints)

    def floors(self, Q) -> np.ndarray:
        """The floors at each pose of Q (n, 7): (n, pairs). A pair is near an end when the joints that move it are
        all within `near` of that end (log 080: one zone over all seven joints left the upper arm at its rest
        clearance from the body while j4 still had 0.38 rad to go, outside the zone, and the fold stopped there)."""
        Q = np.atleast_2d(Q)
        out = np.broadcast_to(self.margin, (len(Q), len(self.margin))).copy()
        for end, f in ((self.start, self.at_start), (self.goal, self.at_goal)):
            dev = np.abs(Q - end)                                       # (n, 7)
            if self.joints is None:
                near = (np.max(dev, axis=1) <= self.near)[:, None]
            else:
                near = np.max(dev[:, None, :] * self.joints[None], axis=2) <= self.near   # (n, pairs)
            out = np.where(near, np.minimum(out, f), out)
        return out

    def floor(self, q) -> np.ndarray:
        return self.floors(np.asarray(q, dtype=float)[None])[0]


class ArmPlanner:
    def __init__(self, model: CollisionModel, limits: dict[str, tuple[np.ndarray, np.ndarray]],
                 cfg: PlanConfig | None = None):
        self.model, self.limits, self.cfg = model, limits, cfg or PlanConfig()
        self.guard = CollisionGuard(model)   # its own: the server's guard keeps a scene cache the tick uses

    def plan(self, side: str, start, goal, other_qs, neck, seed: int = 0,
             rest: bool = False) -> list[np.ndarray] | None:
        """Waypoints from start to goal (both included) that the guard lets through, or None (also when the time
        budget runs out). The server follows it with the guard's floors from Ends.of(the same arguments)."""
        c, m = self.cfg, self.model
        deadline = time.monotonic() + c.budget_s
        start, goal = np.asarray(start, dtype=float), np.asarray(goal, dtype=float)
        S = m.scene(side, other_qs, neck)
        ends = Ends.of(m, side, start, goal, other_qs, neck, c, scene=S, rest=rest)

        def clear(a, b) -> bool:
            Q = servo_path(a, b, c.step)
            return bool((m.distances_batch(side, Q, S) >= ends.floors(Q)).all())

        if clear(start, goal) and self._walks(side, [start, goal], other_qs, neck, ends, deadline):
            return [start, goal]
        lo, hi = self.limits[side]
        for attempt in range(c.attempts):
            if time.monotonic() > deadline:
                return None
            rng = np.random.default_rng(seed * 1000 + attempt)
            path = self._connect(start, goal, lo, hi, clear, rng, deadline)
            if path is None:
                continue
            path = self._shortcut(path, clear, rng)
            if self._walks(side, path, other_qs, neck, ends, deadline):
                return path
        return None

    def _connect(self, start, goal, lo, hi, clear, rng, deadline: float) -> list[np.ndarray] | None:
        """RRT-Connect: grow a tree from each end toward random poses, and each toward the other's newest pose."""
        trees = [([start], [-1]), ([goal], [-1])]

        def extend(tree, x):
            nodes, parent = tree
            i = int(np.argmin(np.max(np.abs(np.asarray(nodes) - x), axis=1)))
            d = x - nodes[i]
            span = float(np.max(np.abs(d)))
            y = nodes[i] + d * min(1.0, self.cfg.extend / max(span, 1e-12))
            if not clear(nodes[i], y):
                return None
            nodes.append(y)
            parent.append(i)
            return len(nodes) - 1

        def trace(tree, i):
            nodes, parent = tree
            out = []
            while i != -1:
                out.append(nodes[i])
                i = parent[i]
            return out

        for it in range(self.cfg.iters):
            if it % 20 == 0 and time.monotonic() > deadline:
                return None
            j = extend(trees[0], rng.uniform(lo, hi))
            if j is not None:
                target = trees[0][0][j]
                while True:
                    k = extend(trees[1], target)
                    if k is None:
                        break
                    if np.max(np.abs(trees[1][0][k] - target)) < 1e-9:
                        a, b = trace(trees[0], j)[::-1], trace(trees[1], k)[1:]
                        path = a + b
                        return path if np.array_equal(path[0], start) else path[::-1]
            trees.reverse()
        return None

    def _shortcut(self, path, clear, rng) -> list[np.ndarray]:
        path = list(path)
        for _ in range(self.cfg.shortcuts):
            if len(path) < 3:
                break
            i, j = sorted(rng.choice(len(path), 2, replace=False))
            if j - i >= 2 and clear(path[i], path[j]):
                path = path[:i + 1] + path[j:]
        return path

    def _walks(self, side, path, other_qs, neck, ends: Ends, deadline: float) -> bool:
        """Follow the path tick by tick through the guard with the move's floors, as the server does: does it get
        there? A stop by the guard counts only on the last stretch, within `accept` of the goal."""
        c = self.cfg
        q, i, goal = np.array(path[0], dtype=float), 1, path[-1]
        for k in range(int(120 / c.dt)):
            if i >= len(path) or (k % 50 == 0 and time.monotonic() > deadline):
                return i >= len(path)
            r = self.guard.limit(side, q, path[i], other_qs, neck, floor=ends.floors)
            if r.blocked and np.max(np.abs(r.q - q)) < 1e-9:
                return bool(np.max(np.abs(q - goal)) <= c.accept and i == len(path) - 1)
            q = q + np.clip(r.q - q, -c.speed * c.dt, c.speed * c.dt)
            while i < len(path) - 1 and np.max(np.abs(q - path[i])) < c.near:
                i += 1
            if i == len(path) - 1 and np.max(np.abs(q - goal)) < 1e-6:
                return True
        return False


# ---------- planning in a worker process ----------
# The planner is pure Python. On a thread it holds the GIL the 100 Hz tick needs: on the Jetson 82 % of ticks ran past
# 10 ms while it planned (log 079). A process of its own has a core of its own.

_worker: ArmPlanner | None = None


def _start_worker(rig_data: dict, model_cfg, limits, cfg: PlanConfig) -> None:
    global _worker
    from .kinematics import Rig
    try:
        os.nice(5)   # the tick's process comes first
    except OSError:
        pass
    _worker = ArmPlanner(CollisionModel.load(Rig(rig_data), cfg=model_cfg), limits, cfg)


def plan_in_worker(*args, **kwargs) -> list[np.ndarray] | None:
    """ArmPlanner.plan, in the worker process."""
    return _worker.plan(*args, **kwargs)


def planner_process(rig, planner: ArmPlanner) -> ProcessPoolExecutor:
    """One worker process with its own copy of the planner, started now rather than at the first unfold."""
    pool = ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn"), initializer=_start_worker,
                               initargs=(rig.data, planner.model.cfg, planner.limits, planner.cfg))
    pool.submit(os.getpid)
    return pool
