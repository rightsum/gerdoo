import pytest

from teleopd.assist import AssistLevel, AssistSetting, drive_assist

CLEAR = {"FL": None, "FR": 2.0, "BL": 1.5, "BR": None}


def run(v, sonar=None, front=None, back=None, setting=AssistSetting.WARN_SLOW, w=0.0):
    return drive_assist(v, w, {**CLEAR, **(sonar or {})}, front, back, setting, 0.30)


def test_clear():
    r = run(0.2)
    assert r.level == AssistLevel.CLEAR and r.v == 0.2 and r.v_cap == 0.30 and r.side == 0


def test_amber_cap_value():
    r = run(0.3, {"FR": 0.45})
    assert r.level == AssistLevel.AMBER and r.v_cap == pytest.approx(0.2167, abs=1e-3)
    assert r.v == pytest.approx(r.v_cap)


def test_red_level():
    r = run(0.2, {"FL": 0.25})
    assert r.level == AssistLevel.RED and r.v_cap == pytest.approx(0.05 + 0.10 / 0.45 * 0.25)
    assert r.v == pytest.approx(r.v_cap)


def test_stop_forward_allows_reverse():
    assert run(0.2, {"FL": 0.12}).v == 0.0
    assert run(0.2, {"FL": 0.12}).level == AssistLevel.STOP
    r = run(-0.2, {"FL": 0.12})
    assert r.v == -0.2 and r.level == AssistLevel.CLEAR


def test_warn_has_no_cap():
    r = run(0.3, {"FR": 0.45}, setting=AssistSetting.WARN)
    assert r.level == AssistLevel.AMBER and r.v == 0.3


def test_off_still_stops():
    r = run(0.3, {"FR": 0.45}, setting=AssistSetting.OFF)
    assert r.level == AssistLevel.CLEAR and r.v == 0.3
    r = run(0.3, {"FR": 0.10}, setting=AssistSetting.OFF)
    assert r.v == 0.0 and r.level == AssistLevel.STOP  # the Teensy stop is always on, and says so


def test_side_reported():
    assert run(0.2, {"FL": 0.4, "FR": 0.5}).side == 1
    assert run(-0.2, {"BR": 0.4}).side == 4


def test_lidar_counts():
    r = run(0.2, front=0.35)
    assert r.level == AssistLevel.AMBER and r.side == 5 and r.nearest_m == pytest.approx(0.35)
    assert run(0.2, back=0.1).level == AssistLevel.CLEAR


def test_turning_in_place_reports_but_does_not_cap():
    r = run(0.0, {"BL": 0.2}, w=0.5)
    assert r.level == AssistLevel.RED and r.w == 0.5 and r.v == 0.0


def test_idle_reports_clear():
    r = run(0.0, {"FL": 0.1, "BL": 0.2}, w=0.0)
    assert r.level == AssistLevel.CLEAR and r.side == 0 and r.v == 0.0
