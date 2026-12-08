import numpy as np
import pytest

from teleopd.kinematics import FOLD_L, FOLD_R, MIRROR, Rig


@pytest.fixture(scope="module")
def rig():
    return Rig.load()


def test_arm_chain_names(rig):
    assert rig.arm("R").joint_names == [f"R_j{i}" for i in range(1, 8)]
    assert rig.arm("L").lower.shape == (7,)


def test_fk_mirror(rig):
    L, R = rig.arm("L"), rig.arm("R")
    for q in (np.zeros(7), FOLD_L):
        tl, tr = L.fk(q).tcp, R.fk(q * MIRROR).tcp
        # The two ElRobot arms are the same part mounted twice, not mirror images: a few mm of asymmetry is real.
        assert np.allclose(tr, tl * [1, -1, 1], atol=0.01), (tl, tr)


def test_fold_r_is_mirror(rig):
    assert np.allclose(FOLD_R, FOLD_L * MIRROR)


def test_j1_rotation_keeps_radius(rig):
    R = rig.arm("R")
    q = np.zeros(7)
    base = R.fk(q)
    o, z = base.origins[0], base.axes[0]
    radii = []
    for a in np.linspace(-1, 1, 9):
        q[0] = a
        p = R.fk(q).tcp - o
        radii.append(np.linalg.norm(p - z * (p @ z)))
    assert np.ptp(radii) < 0.0005


def test_reach_bound(rig):
    rng = np.random.default_rng(7)
    for side in ("L", "R"):
        arm = rig.arm(side)
        for _ in range(500):
            q = rng.uniform(arm.lower, arm.upper)
            fk = arm.fk(q)
            assert np.linalg.norm(fk.tcp - fk.origins[0]) <= 0.46


def test_positive_tilt_looks_up(rig):
    f = lambda tilt: rig.head_camera(0.0, tilt).R[:, 0][2]
    assert f(0.3) > f(0.0) > f(-0.2)


def test_positive_pan_looks_left(rig):
    assert rig.head_camera(0.5, 0.0).R[:, 0][1] > 0


def test_head_rest_height(rig):
    assert 0.28 < rig.head_rest()[2] < 0.36


def test_fk_frames_orthonormal(rig):
    fk = rig.arm("R").fk(FOLD_R)
    assert np.allclose(fk.R.T @ fk.R, np.eye(3), atol=1e-9)
    assert np.isclose(np.linalg.norm(fk.approach), 1) and np.isclose(fk.approach @ fk.up, 0, atol=1e-6)
