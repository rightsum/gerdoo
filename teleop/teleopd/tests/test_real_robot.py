import numpy as np
import pytest

from teleopd import teensy_proto as TP
from teleopd.backend import Targets
from teleopd.calibration import Calibration, JointCal
from teleopd.fake_teensy import FakeTeensy
from teleopd.real_robot import RealRobot

NECK_CAL = [JointCal(21, "neck_pan", 2048, 1, 1024, 3072), JointCal(22, "neck_tilt", 2048, 1, 1877, 2389)]


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def targets(neck=None, torque_r=False, rearm=False):
    return Targets(arm_q={"L": None, "R": None}, grip={"L": 1.7, "R": 1.7}, torque={"L": False, "R": torque_r},
                   neck=neck, drive=(0.0, 0.0), max_joint_speed=1.5, grip_force_cap=0.4, strength=0.6,
                   neck_speed=4.7, rearm=rearm)


def rig(**kw):
    clock = Clock()
    fake = FakeTeensy(neck_limits={21: (1024, 3072), 22: (1877, 2389)})
    robot = RealRobot(fake, Calibration(NECK_CAL), clock=clock, **kw)
    return clock, fake, robot


def run(clock, fake, robot, t, seconds):
    for _ in range(int(round(seconds / 0.01))):
        robot.apply(t, 0.01)
        fake.advance(0.01)
        clock.t += 0.01


def test_neck_target_moves_the_servos():
    clock, fake, robot = rig(neck=True)
    run(clock, fake, robot, targets(neck=(0.3, 0.1), rearm=True), 0.05)
    run(clock, fake, robot, targets(neck=(0.3, 0.1)), 1.0)
    pan, tilt = robot.state().neck
    assert pan == pytest.approx(0.3, abs=0.01) and tilt == pytest.approx(0.1, abs=0.01)
    assert robot.link_ok


def test_arms_disabled_never_get_torque():
    clock, fake, robot = rig(arms=(), neck=True)
    run(clock, fake, robot, targets(torque_r=True, rearm=True), 0.5)
    assert not fake.flags & TP.SF_TORQUE_R


def test_missing_neck_reply_is_not_tagged():
    clock, fake, robot = rig(neck=True)
    run(clock, fake, robot, targets(neck=(0.2, 0.0), rearm=True), 0.5)
    before = robot.state().neck
    fake.present_missing = {21}
    clock_before = clock.t
    run(clock, fake, robot, targets(neck=(0.4, 0.0)), 0.3)
    assert robot.state().neck[0] == pytest.approx(before[0], abs=1e-6)  # last good reading, not garbage
    assert robot.neck_at(clock.t - 0.02) is None                       # frames now can't be tagged
    assert robot.neck_at(clock_before - 0.1) is not None


def test_link_loss_then_reboot_needs_rearm():
    clock, fake, robot = rig(neck=True)
    run(clock, fake, robot, targets(neck=(0.2, 0.0), rearm=True), 0.5)
    assert fake.flags & TP.SF_NECK_TORQUE
    fake.disconnect()
    run(clock, fake, robot, targets(neck=(0.2, 0.0)), 0.15)
    assert not robot.link_ok
    fake.reboot()        # the Teensy restarted: torque off everywhere
    fake.reconnect()
    run(clock, fake, robot, targets(neck=(0.2, 0.0)), 0.5)
    assert robot.link_ok and not fake.flags & TP.SF_NECK_TORQUE   # not re-enabled by itself
    run(clock, fake, robot, targets(neck=(0.2, 0.0), rearm=True), 0.05)
    run(clock, fake, robot, targets(neck=(0.2, 0.0)), 0.3)
    assert fake.flags & TP.SF_NECK_TORQUE


def test_neck_history_interpolates():
    clock, fake, robot = rig(neck=True)
    run(clock, fake, robot, targets(neck=(0.0, 0.0), rearm=True), 0.2)
    run(clock, fake, robot, targets(neck=(0.5, 0.0)), 0.5)
    pans = [(t, p) for t, p, _ in robot.neck_hist]
    t_mid = (pans[10][0] + pans[11][0]) / 2
    assert robot.neck_at(t_mid)[0] == pytest.approx((pans[10][1] + pans[11][1]) / 2, abs=1e-6)


def test_fake_teensy_watchdog_holds():
    clock, fake, robot = rig(neck=True)
    run(clock, fake, robot, targets(neck=(0.3, 0.0), rearm=True), 0.5)
    for _ in range(30):           # 0.3 s with no frames at all
        fake.advance(0.01)
    assert fake.flags & TP.SF_HOLDING and fake.flags & TP.SF_NECK_TORQUE   # holds, never limp
