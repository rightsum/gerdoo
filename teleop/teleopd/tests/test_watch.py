from teleopd import teensy_proto as TP
from teleopd.calibration import STEPS_PER_RAD, Calibration, JointCal
from teleopd.fake_teensy import FakeTeensy
from teleopd.kinematics import Rig
from teleopd.real_robot import RealRobot
from teleopd.watch import watch_lines


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def test_watch_prints_angles_and_never_torques():
    rig = Rig.load()
    cal = Calibration([JointCal(i, f"R_j{i}", 2048, 1, 100, 4000) for i in range(1, 8)]
                      + [JointCal(8, "R_gripper", 2048, 1, 100, 4000)])
    fake = FakeTeensy()
    fake.pos[2] = 2048 + 0.5 * STEPS_PER_RAD  # R_j2 at +0.5 rad = +28.6 deg
    clock = Clock()
    robot = RealRobot(fake, cal, arms=(), neck=False, clock=clock)
    flags = []

    def advance(dt):
        fake.advance(dt)
        clock.t += dt
        flags.append(fake.targets.flags if fake.targets else 0)

    lines = watch_lines(robot, rig, ticks=40, dt=0.01, every=20, advance=advance)
    r_line = [line for line in lines if line.startswith("R ")][-1]
    assert "j2  +28.7" in r_line and "tip" in r_line  # 0.5 rad lands on display 2374 = 28.65 degrees
    assert "L  uncalibrated" in "\n".join(lines)
    assert not any(f & (TP.TF_TORQUE_R | TP.TF_TORQUE_L | TP.TF_NECK | TP.TF_DRIVE) for f in flags)
    assert not fake.flags & (TP.SF_TORQUE_R | TP.SF_TORQUE_L | TP.SF_NECK_TORQUE)


def test_watch_keeps_a_held_arm_and_says_so():
    """Phase 3 review Critical 1 (fixed by the phase 2 fix pass): watch never drops an arm the Teensy holds, and its
    line says the arm is held (it cannot be moved by hand then)."""
    rig = Rig.load()
    cal = Calibration([JointCal(i, f"R_j{i}", 2048, 1, 100, 4000) for i in range(1, 8)]
                      + [JointCal(8, "R_gripper", 2048, 1, 100, 4000)])
    fake = FakeTeensy(torque={"R": True})
    clock = Clock()
    robot = RealRobot(fake, cal, arms=(), neck=False, clock=clock)

    def advance(dt):
        fake.advance(dt)
        clock.t += dt

    lines = watch_lines(robot, rig, ticks=60, dt=0.01, every=20, advance=advance)
    assert fake.flags & TP.SF_TORQUE_R
    assert "torque on" in [line for line in lines if line.startswith("R ")][-1]
