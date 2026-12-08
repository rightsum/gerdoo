"""Phase 6 Task 5: the latency numbers of spec 6.12, measured and logged."""
import csv

import pytest

from teleopd.latency import Percentiles


def test_percentiles():
    p = Percentiles(maxlen=1000)
    assert p.summary() == {"p50": None, "p95": None, "max": None, "n": 0}
    for v in range(1, 101):
        p.add(float(v))
    s = p.summary()
    assert s["n"] == 100 and s["max"] == 100.0
    assert s["p50"] == pytest.approx(50.5) and s["p95"] == pytest.approx(95.05)
    small = Percentiles(maxlen=10)
    for v in range(100):
        small.add(float(v))
    assert small.summary()["n"] == 10 and small.summary()["max"] == 99.0       # the newest samples


def test_teensy_round_trip_on_the_fake():
    from tests.test_real_robot import rig, run, targets
    clock, fake, robot = rig(neck=True)
    run(clock, fake, robot, targets(neck=(0.1, 0.0), rearm=True), 0.5)
    s = robot.teensy_rtt.summary()
    assert s["n"] > 20 and 5.0 <= s["p50"] <= 25.0                             # about one 10 ms tick, in ms


def test_core_logs_control_gaps_and_teensy_rtt():
    from tests.test_server import KEY, Sim
    from teleopd.kinematics import Rig
    from teleopd.sim_robot import SimWorld
    s = Sim(Rig.load(), SimWorld.load())
    s.run(1.0)
    line = s.core.latency_line()
    assert "control gap" in line and "p95" in line


def test_neck_csv(tmp_path):
    from tests.test_server import KEY, Sim
    from teleopd.kinematics import Rig
    from teleopd.server import ServerConfig, TeleopCore
    from teleopd.sim_robot import SimWorld
    rig = Rig.load()
    s = Sim(rig, SimWorld.load())
    path = tmp_path / "neck.csv"
    s.core = TeleopCore(ServerConfig(), s.robot, rig, KEY, latency_csv=path)
    s.run(0.3)
    from teleopd import protocol as P
    s.press(P.B_A)
    s.hs.look(30.0)
    s.run(0.5)
    s.core.close()
    rows = list(csv.reader(path.open()))
    assert rows[0] == ["t", "head_pan_target", "neck_pan"]
    vals = [(float(r[1]), float(r[2])) for r in rows[1:]]
    assert len(vals) > 50 and max(v[0] for v in vals) > 0.4 and max(v[1] for v in vals) > 0.3
