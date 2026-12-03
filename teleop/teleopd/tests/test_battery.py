"""Phase 6 Task 2: the battery mode and percent from the battery bridge's status file (2026-12-02 battery rules)."""
import json

import pytest

from teleopd.battery import BatteryReader
from teleopd.modes import Battery


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def write(p, mode=None, pct=86, updated=1000.0):
    d = {"main_battery": {"voltage": 12.1, "percent": pct}, "updated": updated}
    if mode:
        d["policy"] = {"mode": mode, "reason": "test", "docked": False, "since": updated}
    p.write_text(json.dumps(d))


@pytest.mark.parametrize("mode,want", [("normal", Battery.NORMAL), ("low", Battery.LOW),
                                       ("charging_locked", Battery.CHARGING_LOCKED),
                                       ("charging_in_place", Battery.CHARGING_IN_PLACE),
                                       ("stranded", Battery.STRANDED), ("weird", Battery.UNKNOWN)])
def test_modes(tmp_path, mode, want):
    p = tmp_path / "battery_status.json"
    write(p, mode)
    assert BatteryReader(p, clock=Clock()).read() == (86, want)


def test_no_policy_yet_gives_the_percent_and_unknown(tmp_path):
    p = tmp_path / "battery_status.json"
    write(p)
    assert BatteryReader(p, clock=Clock()).read() == (86, Battery.UNKNOWN)


def test_stale_missing_or_garbage_is_unknown(tmp_path):
    p = tmp_path / "battery_status.json"
    write(p, "low", updated=900.0)
    assert BatteryReader(p, clock=Clock(1000.0)).read() == (None, Battery.UNKNOWN)   # 100 s old
    assert BatteryReader(tmp_path / "none.json", clock=Clock()).read() == (None, Battery.UNKNOWN)
    p.write_text("{not json")
    assert BatteryReader(p, clock=Clock()).read() == (None, Battery.UNKNOWN)


def test_read_at_most_once_a_second(tmp_path):
    p = tmp_path / "battery_status.json"
    write(p, "normal")
    clock = Clock()
    r = BatteryReader(p, clock=clock)
    assert r.read()[1] == Battery.NORMAL
    write(p, "low")
    assert r.read()[1] == Battery.NORMAL          # cached
    clock.t += 1.1
    assert r.read()[1] == Battery.LOW


def test_real_robot_reports_the_battery(tmp_path):
    from teleopd.calibration import Calibration
    from teleopd.fake_teensy import FakeTeensy
    from teleopd.real_robot import RealRobot
    p = tmp_path / "battery_status.json"
    write(p, "charging_in_place", pct=97)
    robot = RealRobot(FakeTeensy(), Calibration(), battery=BatteryReader(p, clock=Clock()))
    st = robot.state()
    assert st.battery_pct == 97 and st.battery == Battery.CHARGING_IN_PLACE
