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


def targets(neck=None, torque_r=False, rearm=False, rearm_arms=False):
    return Targets(arm_q={"L": None, "R": None}, grip={"L": 1.7, "R": 1.7}, torque={"L": False, "R": torque_r},
                   neck=neck, drive=(0.0, 0.0), max_joint_speed=1.5, grip_force_cap=0.4, strength=0.6,
                   neck_speed=4.7, rearm_neck=rearm, rearm_arms=rearm_arms)


def rig(fake_kw=None, **kw):
    clock = Clock()
    fake = FakeTeensy(neck_limits={21: (1024, 3072), 22: (1877, 2389)}, **(fake_kw or {}))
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


def test_link_loss_then_reboot_needs_rearm():  # noqa: D103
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


def test_short_usb_gap_keeps_torque():
    """Phase 2 review C1: a 150 ms gap with no reboot must not switch anything off."""
    clock, fake, robot = rig(neck=True)
    run(clock, fake, robot, targets(neck=(0.2, 0.0), rearm=True), 0.5)
    fake.disconnect()
    run(clock, fake, robot, targets(neck=(0.2, 0.0)), 0.15)
    fake.reconnect()
    run(clock, fake, robot, targets(neck=(0.2, 0.0)), 0.5)
    assert fake.flags & TP.SF_NECK_TORQUE             # never switched off by the gap


def test_no_frames_change_anything_before_the_first_state():
    """Phase 2 review C2 / minor 1: before any STATE the robot only sends keep frames."""
    clock, fake, robot = rig(fake_kw={"torque": {"R": True}}, neck=True)
    robot.apply(targets(neck=(0.3, 0.0)), 0.01)
    fake.advance(0.01)
    assert fake.targets.flags == TP.TF_KEEP_R | TP.TF_KEEP_L | TP.TF_KEEP_N


def test_wait_ready_then_core_starts_in_hold():
    """Phase 2 review C2: a restarted teleopd finds the right arm held and starts in HOLD."""
    import numpy as np
    from teleopd.fake_headset import FakeHeadset
    from teleopd.kinematics import Rig
    from teleopd.modes import Mode
    from teleopd.server import ServerConfig, TeleopCore
    arm_cal = ([JointCal(i, f"R_j{i}", 2048, 1, 100, 4000) for i in range(1, 8)]
               + [JointCal(8, "R_gripper", 2048, 1, 100, 4000)])
    clock = Clock()
    fake = FakeTeensy(torque={"R": True}, arm_limits={i: (100, 4000) for i in range(1, 9)})
    robot = RealRobot(fake, Calibration(arm_cal + NECK_CAL), arms=("R",), clock=clock)
    assert robot.wait_ready(2.0, sleep=lambda dt: (fake.advance(dt), setattr(clock, "t", clock.t + dt)))
    core = TeleopCore(ServerConfig(arms=("R",)), robot, Rig.load(), b"\x42" * 32)
    for _ in range(5):
        core.tick(clock.t)
        fake.advance(0.01)
        clock.t += 0.01
    assert core.machine.mode == Mode.HOLD and fake.flags & TP.SF_TORQUE_R


def test_console_torque_is_held_not_dropped():
    """Phase 2 review I1: arms torqued from the console stay held when teleopd runs with arms off."""
    clock, fake, robot = rig(fake_kw={"torque": {"R": True}}, arms=(), neck=True)
    run(clock, fake, robot, targets(neck=(0.1, 0.0), rearm=True), 0.5)
    assert fake.flags & TP.SF_TORQUE_R


def test_rearm_is_per_group_and_needs_the_link():
    """Phase 2 review I6: A re-arms the neck only, X the arms only, and only with the link up."""
    clock, fake, robot = rig(neck=True)
    run(clock, fake, robot, targets(neck=(0.2, 0.0), rearm=True), 0.3)
    fake.disconnect()
    run(clock, fake, robot, targets(neck=(0.2, 0.0), rearm=True), 0.2)  # A while the link is down: ignored
    fake.reboot()
    fake.reconnect()
    run(clock, fake, robot, targets(neck=(0.2, 0.0)), 0.3)
    assert not robot.allowed["N"]
    run(clock, fake, robot, targets(neck=(0.2, 0.0), rearm_arms=True), 0.05)
    assert not robot.allowed["N"] and robot.allowed["R"]
    run(clock, fake, robot, targets(neck=(0.2, 0.0), rearm=True), 0.05)
    assert robot.allowed["N"]


def test_keep_frames_do_not_weaken_held_arms():
    """Phase 4 review C1: a new teleopd's keep frames (torque limit 0) leave the old session's limits alone."""
    arm_cal = ([JointCal(i, f"R_j{i}", 2048, 1, 100, 4000) for i in range(1, 8)]
               + [JointCal(8, "R_gripper", 2048, 1, 100, 4000)])
    clock = Clock()
    fake = FakeTeensy(arm_limits={i: (100, 4000) for i in range(1, 9)})
    a = RealRobot(fake, Calibration(arm_cal + NECK_CAL), arms=("R",), clock=clock)
    run(clock, fake, a, targets(torque_r=True, rearm_arms=True), 0.3)
    assert fake.torque_limit == {"arm": 600, "grip": 400}
    b = RealRobot(fake, Calibration(arm_cal + NECK_CAL), arms=("R",), clock=clock)   # teleopd restarted
    assert b.wait_ready(1.0, sleep=lambda dt: (fake.advance(dt), setattr(clock, "t", clock.t + dt)))
    for _ in range(30):                                  # the new core is still starting: nothing else is sent
        fake.advance(0.01)
        clock.t += 0.01
    assert fake.torque_limit == {"arm": 600, "grip": 400}


def test_unread_joint_gets_no_made_up_hold():
    """Phase 4 review I6: a servo that has not answered yet keeps its pose; teleopd keeps its group meanwhile."""
    arm_cal = ([JointCal(i, f"R_j{i}", 2048, 1, 100, 4000) for i in range(1, 8)]
               + [JointCal(8, "R_gripper", 2048, 1, 100, 4000)])
    clock = Clock()
    fake = FakeTeensy(arm_limits={i: (100, 4000) for i in range(1, 9)}, torque={"R": True})
    fake.pos[3] = 2600.0
    fake.present_missing = {3}
    robot = RealRobot(fake, Calibration(arm_cal + NECK_CAL), arms=("R",), clock=clock)
    run(clock, fake, robot, targets(torque_r=True), 0.3)
    assert fake.targets.flags & TP.TF_KEEP_R and not robot.state().known["R"]
    fake.present_missing = set()
    run(clock, fake, robot, targets(torque_r=True), 0.05)
    assert robot.state().known["R"]
    assert fake.pos[3] == pytest.approx(2600.0, abs=1.0)


def test_masked_group_still_reported_on_follows_requests():
    """Phase 4 review I7: after a USB gap (no reboot) the folds and the limp after them still go through."""
    clock, fake, robot = rig(neck=True)
    run(clock, fake, robot, targets(neck=(0.2, 0.0), rearm=True), 0.5)
    fake.disconnect()
    run(clock, fake, robot, targets(neck=(0.2, 0.0)), 0.15)
    fake.reconnect()
    run(clock, fake, robot, targets(neck=(-0.2, 0.0)), 0.5)
    assert robot.state().neck[0] == pytest.approx(-0.2, abs=0.02)   # the masked neck still moves where asked
    run(clock, fake, robot, targets(neck=None), 0.2)
    assert not fake.flags & TP.SF_NECK_TORQUE                           # and still goes limp when asked


def test_fake_clamps_linearly_like_the_firmware():
    """Phase 4 review I8: a known range is a wall at its ends; the step goes through the range, not round the back."""
    fake = FakeTeensy(neck_limits={21: (500, 3596), 22: (1877, 2389)})
    fake.pos[21] = 600.0
    assert fake._clamp(21, 3500) == pytest.approx(660.0)


def test_a_late_tick_is_not_a_robot_link_loss():
    """Phase 6 review I2: STATE frames that arrived during a 150 ms stall count when the next tick asks."""
    clock, fake, robot = rig(neck=True)
    run(clock, fake, robot, targets(neck=(0.1, 0.0), rearm=True), 0.3)
    fake.advance(0.15)                       # the loop was busy; the Teensy kept answering
    clock.t += 0.15
    robot.state()
    assert robot.link_ok


def test_arm_limits_are_the_calibrated_ranges_in_radians():
    from teleopd.calibration import STEPS_PER_RAD
    cal = [JointCal(i, f"R_j{i}", 2048, 1 if i != 2 else -1, 1200, 2900) for i in range(1, 8)]
    robot = RealRobot(FakeTeensy(), Calibration(cal + NECK_CAL), arms=("R",))
    lo, hi = robot.arm_limits("R")
    assert lo[0] == pytest.approx((1200 - 2048) / STEPS_PER_RAD) and hi[0] == pytest.approx((2900 - 2048) / STEPS_PER_RAD)
    assert lo[1] == pytest.approx(-(2900 - 2048) / STEPS_PER_RAD) and hi[1] == pytest.approx(-(1200 - 2048) / STEPS_PER_RAD)
    assert robot.arm_limits("L") is None   # not calibrated: the URDF's limits stand
