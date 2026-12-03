import math

import pytest

from teleopd.calibration import JOINT_FOR_ID, STEPS_PER_RAD, Calibration, JointCal


def cal():
    return Calibration([JointCal(21, "neck_pan", 2048, 1, 1024, 3072), JointCal(22, "neck_tilt", 2100, -1, 1900, 2450)])


def test_ids_cover_all_servos():
    assert JOINT_FOR_ID[1] == "R_j1" and JOINT_FOR_ID[8] == "R_gripper" and JOINT_FOR_ID[11] == "L_j1"
    assert JOINT_FOR_ID[21] == "neck_pan" and JOINT_FOR_ID[22] == "neck_tilt" and len(JOINT_FOR_ID) == 18


def test_roundtrip():
    c = cal()
    d = c.to_display("neck_pan", 0.5)
    assert d == round(2048 + 0.5 * STEPS_PER_RAD)
    assert c.to_rad("neck_pan", d) == pytest.approx(0.5, abs=1 / STEPS_PER_RAD)


def test_sign():
    c = cal()
    assert c.to_display("neck_tilt", 0.1) == round(2100 - 0.1 * STEPS_PER_RAD)
    assert c.to_rad("neck_tilt", 2000) == pytest.approx(100 / STEPS_PER_RAD)


def test_clamps_to_range():
    c = cal()
    assert c.to_display("neck_pan", math.pi) == 3072
    assert c.to_display("neck_tilt", -1.0) == 2450


def test_uncalibrated_is_none():
    c = cal()
    assert c.to_display("R_j1", 0.0) is None and c.to_rad("R_j1", 2048) is None
    assert not c.has("R_j1") and c.has("neck_pan")


def test_file_roundtrip(tmp_path):
    p = tmp_path / "joint_cal.json"
    cal().save(p)
    back = Calibration.load(p)
    assert back.to_display("neck_tilt", 0.2) == cal().to_display("neck_tilt", 0.2)
    assert Calibration.load(tmp_path / "missing.json").joints == {}
