import numpy as np
import pytest

from teleopd.config import DriveConfig, GripConfig, NeckConfig, Workspace
from teleopd.frames import Pose, mat_to_quat, quat_to_mat
from teleopd.mapping import (ArmMapper, OperatorFrame, clamp_workspace, head_to_neck, TriggerGrip,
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
    # the head looks 21 deg down: limp, it reached 22 deg (log 080, reading 732 vs level 985); it used to stop at 15
    assert np.isclose(head_to_neck(qx(-40), f, (0, 0), 1.0, NECK)[1], np.radians(-21))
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


def _run(g, trigger, seconds, force=0.40):
    out = None
    for _ in range(int(round(seconds / 0.01))):
        out = g.step(trigger, 0.01, force)
    return out


def test_trigger_held_closes_fully_released_opens_fully():
    c = GripConfig()
    g = TriggerGrip(c)
    assert g.target == pytest.approx(c.open)
    assert _run(g, 1.0, 2.0)[0] == pytest.approx(c.closed)
    assert _run(g, 0.0, 2.0)[0] == pytest.approx(c.open)


def test_released_trigger_opens_near_the_jaws_end_stop():
    # "release and it opens fully" (log 077); 1.7 rad left the jaws at 78 % of their stroke, so the right gripper
    # looked half shut next to the left (log 080). Open is now close to the end stop, inside the URDF's limit and
    # both arms' calibrated ranges (2026-12-11: right 1283..2813, left 1327..2769 steps, centre 1330 -> 2.15 rad max)
    from teleopd import real_robot, sim_robot
    c = GripConfig()
    assert 2.0 <= c.open <= 2.15
    assert real_robot.GRIP_OPEN == sim_robot.GRIP_OPEN == c.open


def test_trigger_has_hysteresis():
    c = GripConfig()
    g = TriggerGrip(c)
    assert _run(g, 0.5, 2.0)[0] == pytest.approx(c.open)     # half a pull from open: stays open
    _run(g, 1.0, 2.0)
    assert _run(g, 0.5, 2.0)[0] == pytest.approx(c.closed)   # eased to half from closed: stays closed


def test_close_and_open_at_their_own_speeds():
    c = GripConfig(close_speed=2.0, open_speed=4.0)
    g = TriggerGrip(c)
    assert _run(g, 1.0, 0.25)[0] == pytest.approx(c.open - 0.5, abs=1e-6)
    _run(g, 1.0, 2.0)
    assert _run(g, 0.0, 0.1)[0] == pytest.approx(c.closed + 0.4, abs=1e-6)


def test_force_drops_to_hold_force_once_closed():
    c = GripConfig(hold_force=0.25, settle_s=0.4)
    g = TriggerGrip(c)
    assert _run(g, 1.0, 0.3, force=0.5)[1] == pytest.approx(0.5)            # still closing: full force
    t_close = (c.open - c.closed) / c.close_speed
    assert _run(g, 1.0, t_close - 0.3 + 0.2, force=0.5)[1] == pytest.approx(0.5)  # closed, settling
    assert _run(g, 1.0, 0.3, force=0.5)[1] == pytest.approx(0.25)           # holding
    assert _run(g, 1.0, 0.1, force=0.2)[1] == pytest.approx(0.2)            # never above the menu's force
    assert _run(g, 0.0, 0.05, force=0.5)[1] == pytest.approx(0.5)           # opening: full force again


def test_an_idle_open_gripper_asks_only_the_hold_force():
    c = GripConfig(hold_force=0.25, settle_s=0.4)
    g = TriggerGrip(c)
    assert _run(g, 0.0, 0.5, force=0.5)[1] == pytest.approx(0.25)


def test_trigger_none_keeps_the_grip():
    c = GripConfig()
    g = TriggerGrip(c)
    _run(g, 1.0, 2.0)
    assert _run(g, None, 1.0)[0] == pytest.approx(c.closed)
    _run(g, 0.0, 2.0)
    assert _run(g, None, 1.0)[0] == pytest.approx(c.open)
    assert g.moving is False


def test_sticks():
    d = DriveConfig(max_v=0.30)
    assert sticks_to_drive(0.1, 0.1, (0, 0), 1.0, d) == (0.0, 0.0)
    v, w = 0.0, 0.0
    for _ in range(100):
        v, w = sticks_to_drive(1.0, 0.0, (v, w), 0.02, d)
    assert np.isclose(v, 0.30)
    _, w = sticks_to_drive(0.0, 1.0, (0, 0), 1.0, d)
    assert w < 0
    v, _ = sticks_to_drive(1.0, 0.0, (0, 0), 0.1, d)
    assert np.isclose(v, 0.05)  # accel 0.5 m/s^2
