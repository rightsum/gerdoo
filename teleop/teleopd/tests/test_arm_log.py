import csv

import numpy as np

from teleopd.arm_log import FIELDS, ArmLog, follow_report

Q = np.zeros(7)


def _rows(log, t0, hand_dir, meas_dir, n=40, dt=0.05, side="R", yaw=0.0):
    for k in range(n):
        h = np.asarray(hand_dir, dtype=float) * 0.002 * k
        m = np.asarray(meas_dir, dtype=float) * 0.002 * k
        log.row(t0 + k * dt, side, "FOLLOWING", yaw, h, h, m, m, False, Q, Q)


def test_rows_go_to_one_csv_a_day(tmp_path):
    log = ArmLog(tmp_path)
    _rows(log, 1765400000.0, [1, 0, 0], [1, 0, 0], n=3)
    log.close()
    files = list(tmp_path.glob("*.csv"))
    assert len(files) == 1
    rows = list(csv.DictReader(files[0].open()))
    assert len(rows) == 3 and tuple(rows[0].keys()) == FIELDS
    assert rows[2]["side"] == "R" and float(rows[2]["hand_x"]) == 0.004 and rows[2]["blocked"] == "0"


def test_report_says_whether_the_gripper_went_the_hands_way(tmp_path):
    log = ArmLog(tmp_path)
    t0 = 1765400000.0
    _rows(log, t0, [1, 0, 0], [1, 0, 0])                          # forward: went forward
    _rows(log, t0 + 10, [0, 1, 0], [0, -1, 0])                    # left: went right
    log.close()
    r = follow_report(tmp_path, t0 - 1)["R"]
    assert r["moves"] == 2
    by_axis = {m["hand_axis"]: m for m in r["by_move"]}
    assert by_axis["+x"]["hand_meas_cos"] > 0.99
    assert by_axis["+y"]["hand_meas_cos"] < -0.99


def test_arm_report_command_prints_each_move(tmp_path, capsys):
    import time
    from teleopd.__main__ import main
    log = ArmLog(tmp_path)
    t0 = time.time() - 30
    _rows(log, t0, [1, 0, 0], [0, 1, 0])
    log.close()
    assert main(["arm-report", "--minutes", "5", "--dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "R: 1 move" in out and "+x" in out and "meas +0.00" in out
