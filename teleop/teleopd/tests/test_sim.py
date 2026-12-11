import numpy as np
import pytest

from teleopd.backend import Targets
from teleopd.kinematics import FOLD_L, FOLD_R, Rig
from teleopd.modes import Battery
from teleopd.sim_robot import SimRobot, SimWorld
from teleopd.test_video import DelayLine, TestPatternCamera


@pytest.fixture(scope="module")
def world():
    return SimWorld.load()


@pytest.fixture(scope="module")
def rig():
    return Rig.load()


def targets(**kw):
    t = dict(arm_q={"L": None, "R": None}, grip={"L": 1.7, "R": 1.7}, torque={"L": True, "R": True}, neck=None,
             drive=(0.0, 0.0), max_joint_speed=4.7, grip_force_cap=0.4, strength=0.6)
    t.update(kw)
    return Targets(**t)


def test_room_transcribed(world):
    names = [b["name"] for b in world.boxes]
    assert sum(n.startswith("wall") for n in names) == 4
    assert "table_top" in names and sum(n.startswith("table_leg") for n in names) == 4
    assert "crate" in names and "chair_seat" in names and sum(n.startswith("chair_leg") for n in names) == 4
    assert len(world.cylinders) == 3


def test_starts_folded_and_limp(world, rig):
    s = SimRobot(world, rig).state()
    assert np.allclose(s.arm_q["L"], FOLD_L) and np.allclose(s.arm_q["R"], FOLD_R)
    assert not s.torque["L"] and s.battery == Battery.NORMAL and s.battery_pct == 94


def test_joints_move_at_max_speed(world, rig):
    r = SimRobot(world, rig)
    goal = FOLD_R.copy()
    goal[0] += 1.0
    r.apply(targets(arm_q={"L": None, "R": goal}), 0.1)
    assert r.state().arm_q["R"][0] == pytest.approx(FOLD_R[0] + 0.47)


def test_limp_stays(world, rig):
    r = SimRobot(world, rig)
    r.apply(targets(arm_q={"L": None, "R": FOLD_R + 0.5}, torque={"L": False, "R": False}), 0.5)
    assert np.allclose(r.state().arm_q["R"], FOLD_R)


def test_unavailable_arm_never_moves(world, rig):
    r = SimRobot(world, rig, arms=("R",))
    r.apply(targets(arm_q={"L": FOLD_L + 0.5, "R": None}), 0.5)
    assert np.allclose(r.state().arm_q["L"], FOLD_L)


def test_neck_moves(world, rig):
    r = SimRobot(world, rig)
    r.apply(targets(neck=(1.0, 0.2)), 0.1)
    pan, tilt = r.state().neck
    assert pan == pytest.approx(0.47) and tilt == pytest.approx(0.2)


def test_base_turns(world, rig):
    r = SimRobot(world, rig)
    for _ in range(10):
        r.apply(targets(drive=(0.0, 0.5)), 0.1)
    assert r.state().base_pose[2] == pytest.approx(0.5)


def test_crate_seen_by_sonar_not_lidar(world, rig):
    pose = (1.38, -1.0, 0.0)
    s = world.sonar(pose)
    assert s["FL"] == pytest.approx(0.325, abs=0.01) and s["FR"] == pytest.approx(0.325, abs=0.01)
    lidar = world.lidar(pose, rig)
    assert lidar[0] >= 1000


def test_table_legs_seen_by_lidar(world, rig):
    lidar = world.lidar((1.0, 1.1, 0.0), rig)
    assert 300 < lidar[318] < 400


def test_teensy_stop_rule(world, rig):
    r = SimRobot(world, rig, start=(1.68, -1.0, 0.0))  # FL/FR 0.025 m from the crate face
    r.apply(targets(drive=(0.2, 0.0)), 0.1)
    assert r.state().base_pose[0] == pytest.approx(1.68) and r.state().drive[0] == 0.0
    r.apply(targets(drive=(-0.2, 0.0)), 0.1)
    assert r.state().base_pose[0] == pytest.approx(1.66)


def test_sim_stop_distance_grows_with_speed(world, rig):
    """The firmware's rule: stop at 15 cm + 0.3 s of travel (18 cm at 0.1 m/s, 28.5 cm at 0.45 m/s)."""
    r = SimRobot(world, rig, start=(1.505, -1.0, 0.0))   # FL/FR 0.20 m from the crate face
    r.apply(targets(drive=(0.1, 0.0)), 0.01)
    assert r.state().drive[0] == pytest.approx(0.1)
    r = SimRobot(world, rig, start=(1.505, -1.0, 0.0))
    r.apply(targets(drive=(0.45, 0.0)), 0.01)
    assert r.state().drive[0] == 0.0 and r.state().base_pose[0] == pytest.approx(1.505)


def test_no_driving_through_walls(world, rig):
    r = SimRobot(world, rig, start=(0.0, 0.0, np.pi))  # facing the back wall
    for _ in range(100):
        r.apply(targets(drive=(-0.3, 0.0)), 0.1)  # reverse = towards +x
        r.apply(targets(drive=(0.3, 0.0)), 0.1)
    x, y, _ = r.state().base_pose
    assert -0.425 + 0.13 <= x <= 2.675 - 0.13 and -1.75 < y < 1.75


def test_lidar_cached_at_10hz(world, rig):
    r = SimRobot(world, rig)
    a = r.state().lidar_mm
    r.apply(targets(drive=(0.0, 1.0)), 0.05)
    assert r.state().lidar_mm is a  # same scan until 0.1 s has passed
    r.apply(targets(drive=(0.0, 1.0)), 0.05)
    assert r.state().lidar_mm is not a


def test_pattern_is_jpeg():
    b = TestPatternCamera().frame(7, 0.1, -0.1)
    assert b[:2] == b"\xff\xd8" and len(b) > 5000


def test_delay_line():
    d = DelayLine(0.06)
    d.push(1.0, "a")
    assert d.pop_ready(1.059) == []
    assert d.pop_ready(1.06) == ["a"] and d.pop_ready(2.0) == []
