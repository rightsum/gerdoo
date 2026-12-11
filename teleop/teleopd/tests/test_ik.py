import time

import numpy as np
import pytest

from teleopd.ik import ArmIK, IKConfig
from teleopd.kinematics import TEASER_FOLD_L, TEASER_FOLD_R, Rig


@pytest.fixture(scope="module")
def rig():
    return Rig.load()


def _random_targets(arm, n, seed, with_q=False):
    rng = np.random.default_rng(seed)
    out = []
    while len(out) < n:
        q = rng.uniform(arm.lower + 0.05, arm.upper - 0.05)
        fk = arm.fk(q)
        if fk.elbow[2] <= 0.30:
            out.append((q, fk) if with_q else fk)
    return out


def test_roundtrip(rig):
    # Teleop always warm-starts near the last solution: seed = true q + 0.3 rad noise per joint.
    rng = np.random.default_rng(4)
    for side in ("R", "L"):
        arm = rig.arm(side)
        ik = ArmIK(arm)
        targets = _random_targets(arm, 100, 3, with_q=True)
        ok = sum(ik.solve(t.tcp, t.approach, t.up, q + rng.normal(0, 0.3, 7), max_iter=300).pos_err < 0.004
                 for q, t in targets)
        assert ok >= 95, (side, ok)


def test_respects_limits(rig):
    arm = rig.arm("R")
    ik = ArmIK(arm)
    for t in _random_targets(arm, 30, 5):
        q = ik.solve(t.tcp, t.approach, t.up, TEASER_FOLD_R, max_iter=300).q
        assert np.all(q >= arm.lower + 0.02 - 1e-12) and np.all(q <= arm.upper - 0.02 + 1e-12)


def test_unreachable_is_graceful(rig):
    arm = rig.arm("R")
    res = ArmIK(arm).solve(np.array([1.2, -0.3, 0.2]), np.array([1.0, 0, 0]), None, TEASER_FOLD_R, max_iter=300)
    assert res.reached is False
    assert np.all(np.isfinite(res.q))


def test_elbow_cap(rig):
    arm = rig.arm("R")
    free = ArmIK(arm, IKConfig(w_elbow=0.0))
    capped = ArmIK(arm)
    # a high target the free solver reaches with the elbow above the cap
    target, approach = np.array([0.25, -0.12, 0.33]), np.array([1.0, 0.0, 0.0])
    f = free.solve(target, approach, None, TEASER_FOLD_R, max_iter=300)
    assert arm.fk(f.q).elbow[2] > 0.30
    c = capped.solve(target, approach, None, TEASER_FOLD_R, max_iter=300)
    assert arm.fk(c.q).elbow[2] <= 0.305


def test_warm_start_fast(rig):
    arm = rig.arm("R")
    ik = ArmIK(arm)
    q0, t = _random_targets(arm, 1, 11, with_q=True)[0]
    first = ik.solve(t.tcp, t.approach, t.up, q0 + 0.1, max_iter=300)
    assert first.reached
    moved = first.q.copy()
    target = arm.fk(first.q).tcp + np.array([0.005, 0.0, 0.0])
    fk = arm.fk(first.q)
    t0 = time.perf_counter()
    res = ik.solve(target, fk.approach, fk.up, moved)
    dt = time.perf_counter() - t0
    assert res.reached and res.iterations <= 5, res
    assert dt < 0.005, dt


def test_ready_pose_solvable(rig):
    a = np.array([1.0, 0.0, -0.9])
    res = ArmIK(rig.arm("R")).solve(np.array([0.32, -0.20, 0.12]), a / np.linalg.norm(a), None, TEASER_FOLD_R, max_iter=300)
    assert res.reached, res
