from datetime import datetime

from teleopd.drive_log import DriveLog, veer_report


def _at(h, m, s):
    return datetime(2026, 12, 10, h, m, s).timestamp()


def test_rows_only_while_driving_and_one_header(tmp_path):
    log = DriveLog(tmp_path)
    log.row(_at(18, 0, 0), 0.0, 0.0, 0.0, 0.0)          # standing still: nothing written
    log.row(_at(18, 0, 1), 0.2, 0.0, 0.19, 0.01)
    log.row(_at(18, 0, 2), 0.0, 0.0, 0.05, 0.0)         # coasting after the stick: still written
    log.close()
    lines = (tmp_path / "2026-12-10.csv").read_text().splitlines()
    assert lines[0] == "time,epoch,cmd_v,cmd_w,meas_v,meas_w"
    assert len(lines) == 3
    assert lines[1].startswith("18:00:01,")


def test_veer_report_splits_forward_and_backward_straight_driving(tmp_path):
    log = DriveLog(tmp_path)
    t = _at(18, 0, 0)
    for i in range(100):   # straight forward, the robot turning left (+w) at 0.05 rad/s
        log.row(t + i * 0.01, 0.2, 0.0, 0.2, 0.05)
    for i in range(100):   # straight backward, no turn
        log.row(t + 2 + i * 0.01, -0.2, 0.0, -0.2, 0.0)
    for i in range(100):   # turning on purpose: not straight, left out
        log.row(t + 4 + i * 0.01, 0.2, 0.5, 0.2, 0.5)
    log.close()
    r = veer_report(tmp_path, since=t - 1)
    assert r["forward"]["n"] == 100 and r["backward"]["n"] == 100
    assert abs(r["forward"]["deg_per_m"] - 14.3) < 0.2    # 0.05 rad/s at 0.2 m/s = 0.25 rad/m
    assert abs(r["backward"]["deg_per_m"]) < 1e-6
