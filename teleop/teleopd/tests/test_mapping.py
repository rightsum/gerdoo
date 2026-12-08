import numpy as np
import pytest

from teleopd.config import DriveConfig, GripConfig, NeckConfig, Workspace
from teleopd.frames import Pose, mat_to_quat, quat_to_mat
from teleopd.mapping import (ArmMapper, OperatorFrame, clamp_workspace, head_to_neck, squeeze_to_grip,
                             sticks_to_drive)


def qy(deg):  # Godot rotation about +Y (turn left)
    a = np.radians(deg) / 2
    return np.array([0, np.sin(a), 0, np.cos(a)])


def qx(deg):  # Godot rotation about +X (look up)
    a = np.radians(deg) / 2
    return np.array([np.sin(a), 0, 0, np.cos(a)])


def qz(deg):  # Godot rotation about +Z (roll)
    a = np.radians(deg) / 2
    return np.array([0, 0, np.sin(a), np.cos(a)])


def qmul(a, b):
    return mat_to_quat(quat_to_mat(a) @ quat_to_mat(b))


NECK = NeckConfig()


def test_neck_follows_yaw_and_pitch():
    pan, tilt = head_to_neck(qmul(qy(30), qx(10)), OperatorFrame(), (0.0, 0.0), 1.0, NECK)
    assert np.isclose(pan, np.radians(30), atol=1e-6) and np.isclose(tilt, np.radians(10), atol=1e-6)


def test_neck_clamps():
    f = OperatorFrame()
    assert np.isclose(head_to_neck(qy(120), f, (0, 0), 1.0, NECK)[0], np.radians(90))
    assert np.isclose(head_to_neck(qx(-40), f, (0, 0), 1.0, NECK)[1], np.radians(-15))
    assert np.isclose(head_to_neck(qx(50), f, (0, 0), 1.0, NECK)[1], np.radians(30))


def test_neck_ignores_roll():
    a = head_to_neck(qmul(qmul(qy(20), qx(5)), qz(30)), OperatorFrame(), (0, 0), 1.0, NECK)
    b = head_to_neck(qmul(qy(20), qx(5)), OperatorFrame(), (0, 0), 1.0, NECK)
    assert np.allclose(a, b, atol=1e-6)


def test_neck_rate_limit():
    pan, tilt = head_to_neck(qy(60), OperatorFrame(), (0.0, 0.0), 0.01, NECK)
    assert 0 < pan <= np.radians(3.0) + 1e-9


def test_neck_relative_to_recenter():
    f = OperatorFrame()
    f.recenter(np.zeros(3), qy(40))
    pan, _ = head_to_neck(qy(40), f, (0, 0), 1.0, NECK)
    assert abs(pan) < 1e-6


GRIP0 = Pose(np.array([0.3, -0.2, 0.12]), np.eye(3))
WS = Workspace()


def _engaged(scale=1.0, yaw=0.0):
    m = ArmMapper(WS)
    m.engage(np.array([0.2, 1.0, -0.3]), np.array([0, 0, 0, 1.0]), GRIP0, scale, yaw)
    return m


def test_arm_follows_delta():
    m = _engaged()
    t, clamped = m.target(np.array([0.2, 1.0, -0.35]), np.array([0, 0, 0, 1.0]))  # 5 cm along Godot -Z = forward
    assert np.allclose(t.p, [0.35, -0.2, 0.12], atol=1e-9) and np.allclose(t.R, np.eye(3)) and not clamped


def test_arm_follows_delta_in_engage_heading():
    m = _engaged(yaw=np.radians(90))  # operator faced Godot -X (their left) at engage
    t, _ = m.target(np.array([0.15, 1.0, -0.3]), np.array([0, 0, 0, 1.0]))  # 5 cm along Godot -X = their forward
    assert np.allclose(t.p, [0.35, -0.2, 0.12], atol=1e-9)


def test_arm_scale():
    m = _engaged(scale=0.5)
    t, _ = m.target(np.array([0.2, 1.0, -0.35]), np.array([0, 0, 0, 1.0]))
    assert np.isclose(t.p[0], 0.325)


def test_scale_change_no_jump():
    m = _engaged()
    p, q = np.array([0.2, 1.05, -0.38]), qy(10)
    before, _ = m.target(p, q)
    m.set_scale(0.5, p, q, before)
    after, _ = m.target(p, q)
    assert np.allclose(before.p, after.p, atol=1e-12) and np.allclose(before.R, after.R, atol=1e-12)


def test_recenter_no_jump():
    frame = OperatorFrame()
    m = _engaged(yaw=frame.yaw)
    p, q = np.array([0.2, 1.05, -0.38]), qy(10)
    before, _ = m.target(p, q)
    frame.recenter(np.array([1.0, 1.6, 2.0]), qy(75))  # the operator recentres mid-follow
    after, _ = m.target(p, q)
    assert np.allclose(before.p, after.p) and np.allclose(before.R, after.R)


def test_workspace_clamp():
    p, c = clamp_workspace(np.array([0.3, 0.0, 0.6]), WS)
    assert c and np.isclose(p[2], 0.40)
    p, c = clamp_workspace(np.array([0.05, 0.0, 0.2]), WS)
    assert c and np.allclose(p, [0.17, 0.0, 0.2])
    p, c = clamp_workspace(np.array([0.3, -0.2, 0.12]), WS)
    assert not c


def test_squeeze():
    g = GripConfig()
    assert squeeze_to_grip(0.0, g) == pytest.approx(1.7)
    assert squeeze_to_grip(1.0, g) == pytest.approx(0.6)
    assert squeeze_to_grip(1.4, g) == pytest.approx(0.6)
    assert squeeze_to_grip(-1.0, g) == pytest.approx(1.7)


def test_sticks():
    d = DriveConfig()
    assert sticks_to_drive(0.1, 0.1, (0, 0), 1.0, d) == (0.0, 0.0)
    v, w = 0.0, 0.0
    for _ in range(100):
        v, w = sticks_to_drive(1.0, 0.0, (v, w), 0.02, d)
    assert np.isclose(v, 0.30)
    _, w = sticks_to_drive(0.0, 1.0, (0, 0), 1.0, d)
    assert w < 0
    v, _ = sticks_to_drive(1.0, 0.0, (0, 0), 0.1, d)
    assert np.isclose(v, 0.05)  # accel 0.5 m/s^2
