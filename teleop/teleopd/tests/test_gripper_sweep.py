import pytest

from teleopd.gripper_sweep import SweepError, calibrate_gripper, sweep


class FakeArm:
    """One arm through robot-face's API; the gripper (joint 8) follows its goal until a physical end stop."""

    def __init__(self, lo=1300, hi=2736, start=1906, other_drift=0):
        self.lo, self.hi = lo, hi
        self.pos = [2000, 2000, 2000, 2000, 2000, 2000, 2000, start]
        self.torque_on = False
        self.calls = []
        self.other_drift = other_drift

    def state(self):
        return {"torque": self.torque_on, "pos": list(self.pos), "min": [0] * 8, "max": [4095] * 8}

    def torque(self, on):
        self.calls.append(("torque", on))
        self.torque_on = on

    def strength(self, pct):
        self.calls.append(("strength", pct))

    def speed(self, v):
        self.calls.append(("speed", v))

    def move(self, joint, pos):
        assert self.torque_on
        assert joint == 8
        self.pos[7] = max(self.lo, min(self.hi, pos))
        self.pos[0] += self.other_drift

    def calibrate(self, joint, mid, half):
        self.calls.append(("calibrate", joint, mid, half))

    def wait(self, s):
        pass


def test_sweep_finds_both_end_stops_and_leaves_the_arm_limp():
    arm = FakeArm()
    lo, hi = sweep(arm)
    assert abs(lo - 1300) <= 1 and abs(hi - 2736) <= 1
    assert ("strength", 20) in arm.calls
    assert arm.calls[-1] == ("torque", False)


def test_calibrate_writes_the_middle_and_half_the_span():
    arm = FakeArm()
    mid, half = calibrate_gripper(arm)
    assert (mid, half) == (2018, 718)
    assert ("calibrate", 8, 2018, 718) in arm.calls


def test_a_span_far_from_the_urdf_is_not_written():
    arm = FakeArm(lo=1800, hi=2100)
    with pytest.raises(SweepError, match="span"):
        calibrate_gripper(arm)
    assert not any(c[0] == "calibrate" for c in arm.calls)
    assert arm.calls[-1] == ("torque", False)


def test_refuses_with_torque_already_on():
    arm = FakeArm()
    arm.torque_on = True
    with pytest.raises(SweepError, match="torque"):
        sweep(arm)


def test_stops_if_another_joint_moves():
    arm = FakeArm(other_drift=15)
    with pytest.raises(SweepError, match="J1"):
        sweep(arm)
    assert arm.calls[-1] == ("torque", False)


def test_never_crosses_the_seam():
    arm = FakeArm(lo=0, hi=4095, start=100)
    with pytest.raises(SweepError):
        sweep(arm)
    assert arm.calls[-1] == ("torque", False)
