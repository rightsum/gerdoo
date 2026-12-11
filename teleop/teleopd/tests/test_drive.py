import math

import pytest

from teleopd import teensy_proto as TP
from teleopd.backend import Targets
from teleopd.calibration import Calibration, DriveCal
from teleopd.fake_teensy import FakeTeensy
from teleopd.real_robot import RealRobot


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def targets(v=0.0, w=0.0):
    return Targets(arm_q={"L": None, "R": None}, grip={"L": 1.7, "R": 1.7}, torque={"L": False, "R": False},
                   neck=None, drive=(v, w), max_joint_speed=1.0, grip_force_cap=0.4, strength=0.6)


def rig(drive_cal=True):
    clock = Clock()
    fake = FakeTeensy(drive_cpr=1000)
    cal = Calibration()
    if drive_cal:
        cal.drive = DriveCal(counts_per_rev=1000)
    return clock, fake, RealRobot(fake, cal, drive=True, clock=clock)


def run(clock, fake, robot, t, seconds, send=True):
    for _ in range(int(round(seconds / 0.01))):
        if send:
            robot.apply(t, 0.01)
        else:
            robot._poll()
        fake.advance(0.01)
        clock.t += 0.01


def test_forward_odometry_includes_the_ramp():
    clock, fake, robot = rig()
    run(clock, fake, robot, targets(v=0.2), 1.0)
    x, y, yaw = robot.state().base_pose
    assert x == pytest.approx(0.16, abs=0.02) and abs(y) < 1e-3 and abs(yaw) < 1e-3
    assert robot.state().drive[0] == pytest.approx(0.2, abs=0.02)


def test_turn_in_place():
    clock, fake, robot = rig()
    run(clock, fake, robot, targets(w=0.5), 1.0)
    x, y, yaw = robot.state().base_pose
    assert yaw == pytest.approx(0.4375, abs=0.03) and abs(x) < 0.005


def test_hold_stops_wheels_at_once():
    clock, fake, robot = rig()
    run(clock, fake, robot, targets(v=0.2), 1.0)
    run(clock, fake, robot, targets(), 0.25, send=False)  # no frames: the fake Teensy holds
    assert fake.flags & TP.SF_HOLDING and fake.wheel_v == 0.0


def test_encoder_reset_is_ignored():
    clock, fake, robot = rig()
    run(clock, fake, robot, targets(v=0.1), 0.6)
    before = robot.state().base_pose
    fake.enc = [0, 0]                       # ENC ZERO / a reboot mid-run
    run(clock, fake, robot, targets(), 0.05)
    after = robot.state().base_pose
    assert after[0] == pytest.approx(before[0], abs=0.01)


def test_no_drive_calibration_no_drive_flag():
    clock, fake, robot = rig(drive_cal=False)
    run(clock, fake, robot, targets(v=0.2), 0.3)
    assert fake.targets and not fake.targets.flags & TP.TF_DRIVE and fake.enc == [0, 0]


def test_drive_cal_file_roundtrip(tmp_path):
    c = Calibration()
    c.drive = DriveCal(counts_per_rev=1234, dir_r=-1)
    c.save(tmp_path / "c.json")
    d = Calibration.load(tmp_path / "c.json").drive
    assert d.counts_per_rev == 1234 and d.dir_r == -1 and d.radius_m == pytest.approx(0.03315)


def test_teensy_reboot_does_not_move_the_pose():
    """Phase 4 review I2: a reboot restarts STATE seq at 1 and the encoders at 0; that is not motion."""
    clock, fake, robot = rig()
    run(clock, fake, robot, targets(v=0.2), 1.5)
    before = robot.state().base_pose
    assert before[0] > 0.1
    fake.reboot()
    run(clock, fake, robot, targets(), 0.3)
    assert robot.state().base_pose[0] == pytest.approx(before[0], abs=0.01)


def test_fake_caps_are_the_firmware_caps():
    clock, fake, robot = rig()
    run(clock, fake, robot, targets(v=0.6), 1.5)
    assert fake.wheel_v == 450
    run(clock, fake, robot, targets(w=2.0), 1.0)
    assert fake.wheel_w == 1600


def test_fake_stop_distance_grows_with_speed():
    """15 cm + 0.3 s of travel: 18 cm at 100 mm/s, 20 cm at ~167 mm/s (the firmware's stop_rule)."""
    clock, fake, robot = rig()
    fake.sonar = [20, 0xFFFF, 0xFFFF, 0xFFFF]
    run(clock, fake, robot, targets(v=0.1), 0.4)
    assert fake.wheel_v == 100 and not fake.flags & TP.SF_STOP_FRONT
    top, stopped = 0.0, False
    for _ in range(60):
        run(clock, fake, robot, targets(v=0.45), 0.01)
        top = max(top, fake.wheel_v)
        stopped |= bool(fake.flags & TP.SF_STOP_FRONT)
    assert 160 <= top < 170 and stopped
    run(clock, fake, robot, targets(v=-0.45), 1.2)     # reversing: the back pair is clear
    assert fake.wheel_v == -450
