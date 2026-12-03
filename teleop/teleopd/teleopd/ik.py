"""Damped-least-squares IK for one 7-joint ElRobot arm (the teaser's solver with analytic Jacobian columns).

Residual: tip position, approach direction (w_dir), optional up direction (w_up), and an elbow-height hinge (w_elbow)
that only acts when the elbow rises above elbow_max_z. Joint steps are clamped, then joint limits minus a margin.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .kinematics import ArmChain


@dataclass(frozen=True)
class IKConfig:
    w_dir: float = 0.35
    w_up: float = 0.20
    w_elbow: float = 0.8
    elbow_max_z: float = 0.30
    lam2: float = 4e-4
    step_clamp: float = 0.15
    limit_margin: float = 0.02
    max_iter: int = 20
    tol_pos: float = 8e-4
    tol_dir: float = 0.01
    reach_tol: float = 0.004


@dataclass
class IKResult:
    q: np.ndarray
    pos_err: float
    dir_err: float
    elbow_excess: float
    iterations: int
    reached: bool


class ArmIK:
    def __init__(self, chain: ArmChain, cfg: IKConfig = IKConfig()):
        self.chain = chain
        self.cfg = cfg
        self.lo = chain.lower + cfg.limit_margin
        self.hi = chain.upper - cfg.limit_margin
        idx = chain.index
        self.moves_elbow = np.array([idx[k] <= chain.elbow_index for k in range(7)])

    def _residual(self, fk, pos, approach, up):
        c = self.cfg
        rows = [pos - fk.tcp, c.w_dir * (approach - fk.approach)]
        cols_pos = np.cross(fk.axes, fk.tcp - fk.origins)            # (7,3)
        cols_dir = c.w_dir * np.cross(fk.axes, fk.approach)           # (7,3)
        J = [cols_pos.T, cols_dir.T]
        if up is not None:
            rows.append(c.w_up * (up - fk.up))
            J.append((c.w_up * np.cross(fk.axes, fk.up)).T)
        excess = fk.elbow[2] - c.elbow_max_z
        if c.w_elbow > 0 and excess > 0:
            rows.append(np.array([-c.w_elbow * excess]))
            col = np.cross(fk.axes, fk.elbow - fk.origins)[:, 2] * self.moves_elbow
            J.append((c.w_elbow * col)[None, :])
        return np.concatenate(rows), np.vstack(J), max(excess, 0.0)

    def solve(self, pos, approach, up, seed, max_iter: int | None = None) -> IKResult:
        c = self.cfg
        pos = np.asarray(pos, dtype=float)
        approach = np.asarray(approach, dtype=float)
        approach = approach / np.linalg.norm(approach)
        if up is not None:
            up = np.asarray(up, dtype=float)
            up = up - approach * (up @ approach)
            up = up / np.linalg.norm(up)
        q = np.clip(np.asarray(seed, dtype=float), self.lo, self.hi)
        n = c.max_iter if max_iter is None else max_iter
        it = 0
        for it in range(n + 1):
            fk = self.chain.fk(q)
            e, J, excess = self._residual(fk, pos, approach, up)
            pos_err = float(np.linalg.norm(e[:3]))
            dir_err = float(np.linalg.norm(approach - fk.approach))
            if pos_err < c.tol_pos and dir_err < c.tol_dir and excess < 0.002:
                break
            if it == n:
                break
            y = np.linalg.solve(J @ J.T + c.lam2 * np.eye(J.shape[0]), e)
            dq = np.clip(J.T @ y, -c.step_clamp, c.step_clamp)
            q = np.clip(q + dq, self.lo, self.hi)
        return IKResult(q, pos_err, dir_err, excess, it, pos_err <= c.reach_tol)
