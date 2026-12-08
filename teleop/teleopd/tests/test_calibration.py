import math

import numpy as np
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


from teleopd.calibration import arm_calibration  # noqa: E402
from teleopd.console import ArmState  # noqa: E402
from teleopd.kinematics import Rig  # noqa: E402


def synthetic_state(rig, side="R", shrink=None):
    mins, maxs = [], []
    names = [f"{side}_j{k}" for k in range(1, 8)] + [f"{side}_gripper"]
    for i, n in enumerate(names):
        j = rig.by_name[n]
        half = (j.upper - j.lower) / 2 * STEPS_PER_RAD
        if shrink == i:
            half *= 0.8
        mins.append(round(2048 - half + 30))
        maxs.append(round(2048 + half - 30))
    return ArmState(side, False, [2048] * 8, mins, maxs, [1] * 8)


def test_arm_calibration_centres_and_spans():
    rig = Rig.load()
    signs = [1, -1, 1, 1, -1, 1, 1, 1]
    cals, report = arm_calibration(synthetic_state(rig), rig, signs)
    assert [c.joint for c in cals] == [f"R_j{k}" for k in range(1, 8)] + ["R_gripper"]
    assert [c.servo_id for c in cals] == list(range(1, 9))
    j2 = rig.by_name["R_j2"]
    assert cals[1].center == round(2048 + (j2.lower + j2.upper) / 2 * STEPS_PER_RAD)  # sign -1
    assert all("OK" in line for line in report)


def test_arm_calibration_flags_a_span_mismatch():
    rig = Rig.load()
    _, report = arm_calibration(synthetic_state(rig, shrink=2), rig, [1] * 8)
    assert "MISMATCH" in report[2] and "OK" in report[0]


def test_arm_calibration_refuses_uncalibrated_and_bad_signs():
    rig = Rig.load()
    s = synthetic_state(rig, "L")
    s.min[4], s.max[4] = 0, 4095
    with pytest.raises(ValueError):
        arm_calibration(s, rig, [1] * 8)
    with pytest.raises(ValueError):
        arm_calibration(synthetic_state(rig), rig, [1] * 7)


def test_arm_calibration_refuses_an_unanswered_joint():
    """Phase 3 review I2: pos=-1 (no reply) is refused, never half-calibrated."""
    rig = Rig.load()
    st = synthetic_state(rig)
    st.pos[3] = -1
    with pytest.raises(ValueError, match="did not answer"):
        arm_calibration(st, rig, [1] * 8)


def test_arm_calibration_refuses_a_single_turn_joint():
    """Phase 3 review I2: mt=0 means the panel's Calibrate never ran on that joint."""
    rig = Rig.load()
    st = synthetic_state(rig)
    st.mt[2] = 0
    with pytest.raises(ValueError, match="Calibrate"):
        arm_calibration(st, rig, [1] * 8)


def test_arm_calibration_refuses_an_off_centre_range():
    """Phase 3 review I2: the model needs the range centred on 2048; a shifted one would be wrong by the shift."""
    rig = Rig.load()
    st = synthetic_state(rig)
    st.min[2] += 300
    st.max[2] += 300
    with pytest.raises(ValueError, match="not centred"):
        arm_calibration(st, rig, [1] * 8)


def test_report_shows_each_joint_now_and_folded():
    """Phase 3 review I3: the span check cannot see a sign; the report shows each joint's angle now (under the new
    calibration) beside the fold pose, so an arm resting folded shows a wrong sign before any motion."""
    from teleopd.kinematics import FOLD_R
    rig = Rig.load()
    st = synthetic_state(rig)
    cals, report = arm_calibration(st, rig, [1] * 8)
    j2 = rig.by_name["R_j2"]
    mid_deg = np.degrees((j2.lower + j2.upper) / 2)
    assert f"now {mid_deg:+.0f}°" in report[1] and f"folded {np.degrees(FOLD_R[1]):+.0f}°" in report[1]
