import math

import numpy as np
import pytest

from teleopd.arm_signs import FOLD_MIN_DEG, excursion, fold_guess, gripper_sign, plus_hint
from teleopd.calibration import STEPS_PER_RAD
from teleopd.kinematics import FOLD_L, FOLD_R, Rig


@pytest.fixture(scope="module")
def rig():
    return Rig.load()


def test_hints_name_a_direction_a_person_can_follow(rig):
    hints = [plus_hint(rig, "R", k) for k in range(7)]
    assert "seen from above" in hints[0]     # j1 turns about the vertical
    assert hints[1].endswith("down")         # j2-j4 pitch: + tips the gripper down from the fold
    assert hints[3].endswith("down")
    assert "roll" in hints[6]                # j7 rolls the gripper about its fingers
    assert all(h for h in [plus_hint(rig, "L", k) for k in range(7)])


def _folded_readings(rig, side, signs, fold, error_deg=0.0):
    pos = []
    for k in range(7):
        j = rig.by_name[f"{side}_j{k + 1}"]
        mid = (j.lower + j.upper) / 2
        pos.append(round(2048 + signs[k] * (fold[k] + math.radians(error_deg) - mid) * STEPS_PER_RAD))
    return pos


@pytest.mark.parametrize("side,fold", [("R", FOLD_R), ("L", FOLD_L)])
def test_fold_guess_recovers_signs_and_leaves_small_joints_open(rig, side, fold):
    signs = [1, -1, 1, 1, -1, 1, -1]
    guess = fold_guess(rig, side, _folded_readings(rig, side, signs, fold, error_deg=12))
    for k in range(7):   # at the rest j1, j2 and j4 sit far from their middles; j3 (since log 080) and the wrist do not
        j = rig.by_name[f"{side}_j{k + 1}"]
        off = abs(math.degrees(fold[k] - (j.lower + j.upper) / 2))
        if off >= FOLD_MIN_DEG + 2:
            assert guess[k] == signs[k], k
        elif off <= FOLD_MIN_DEG - 2:
            assert guess[k] is None, k
    assert [guess[0], guess[1], guess[3]] == [signs[0], signs[1], signs[3]]


def test_fold_guess_refuses_a_pose_that_is_not_the_fold(rig):
    pos = _folded_readings(rig, "R", [1] * 7, np.zeros(7))   # every joint at its URDF zero, not folded
    assert fold_guess(rig, "R", pos)[1] is None


def test_excursion_is_the_sign_of_the_biggest_move():
    assert excursion([2000, 2010, 2100, 2150, 2040, 2001], 2000) == 1
    assert excursion([2000, 1990, 1900, 1850, 1990], 2000) == -1
    assert excursion([2000, 2030, 1980, 2010], 2000) == 0      # under the threshold: nothing seen


def test_gripper_sign_from_whether_it_is_open_now():
    assert gripper_sign(2672, 1362, 2734, is_open=True) == 1     # reads near its top end and is open
    assert gripper_sign(2672, 1362, 2734, is_open=False) == -1
    assert gripper_sign(2050, 1362, 2734, is_open=True) is None  # half way: can't tell


def test_cal_signs_walks_the_fold_and_the_moves_and_writes_the_signs(rig, tmp_path, monkeypatch, capsys):
    import io
    import json
    import time
    import urllib.request

    from teleopd.__main__ import main
    from teleopd.calibration import Calibration

    signs = [1, -1, 1, 1, -1, 1, -1]
    folded = _folded_readings(rig, "R", signs, FOLD_R, error_deg=5) + [2672]
    lo = [1180, 1016, 914, 956, 160, 1066, 166, 1362]
    hi = [4096 - x for x in lo]
    clock = {"t": 0.0}

    def pos_at(t):
        p = list(folded)
        k = int((t - 2.5) // 2) if t >= 2.5 else -1
        if 0 <= k < 7 and (t - 2.5) % 2 < 1.0:
            p[k] += 200 * signs[k]          # the person moves joint k the + way: its reading goes signs[k] way
        return p

    def urlopen(url, timeout=0):
        assert url.endswith("/api/arm/right")
        body = {"torque": False, "pos": pos_at(clock["t"]), "min": lo, "max": hi, "mt": [1] * 8}
        return io.BytesIO(json.dumps(body).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(time, "sleep", lambda s: clock.__setitem__("t", clock["t"] + s))
    out = tmp_path / "joint_cal.json"
    assert main(["cal-signs", "--side", "R", "--gripper", "open", "--file", str(out)]) == 0
    cal = Calibration.load(out)
    assert [cal.joints[f"R_j{k}"].sign for k in range(1, 8)] == signs
    assert cal.joints["R_gripper"].sign == 1
    assert "signs: +,-,+,+,-,+,-,+" in capsys.readouterr().out
