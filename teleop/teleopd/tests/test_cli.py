import stat
import subprocess
import sys

from teleopd.pairing import ensure_key, write_pair_cfg


def test_ensure_key_creates_private_stable_key(tmp_path):
    p = tmp_path / "gerdoo" / "teleop_key"
    k1 = ensure_key(p)
    assert len(k1) == 32 and stat.S_IMODE(p.stat().st_mode) == 0o600
    assert ensure_key(p) == k1


def test_pair_cfg_format(tmp_path):
    out = tmp_path / "pair.cfg"
    write_pair_cfg("10.1.2.3", b"\xab" * 32, out)
    text = out.read_text()
    assert "[robot]" in text and 'host="10.1.2.3"' in text and "port=47100" in text
    assert f'key_hex="{"ab" * 32}"' in text


def test_cli_pair_never_prints_the_key(tmp_path):
    out = tmp_path / "pair.cfg"
    r = subprocess.run([sys.executable, "-m", "teleopd", "pair", "--host", "10.1.2.3", "--out", str(out),
                        "--key-file", str(tmp_path / "k")], capture_output=True, text=True, check=True)
    key_hex = (tmp_path / "k").read_bytes().hex()
    assert key_hex not in r.stdout + r.stderr
    assert "adb push" in r.stdout


def test_cli_serve_requires_sim_or_robot():
    r = subprocess.run([sys.executable, "-m", "teleopd", "serve"], capture_output=True, text=True)
    assert r.returncode != 0 and "--sim" in r.stderr and "--robot" in r.stderr


def test_cli_robot_needs_teensy_port():
    r = subprocess.run([sys.executable, "-m", "teleopd", "serve", "--robot"], capture_output=True, text=True)
    assert r.returncode != 0 and "--teensy" in r.stderr


def test_cal_set_writes_a_joint(tmp_path):
    from teleopd.calibration import Calibration
    p = tmp_path / "joint_cal.json"
    for args in (["neck_pan", "--id", "21", "--center", "2050", "--sign", "1", "--lo", "1030", "--hi", "3070"],
                 ["neck_tilt", "--id", "22", "--center", "2000", "--sign", "-1", "--lo", "1800", "--hi", "2400"]):
        subprocess.run([sys.executable, "-m", "teleopd", "cal-set", *args, "--file", str(p)], check=True,
                       capture_output=True)
    c = Calibration.load(p)
    assert c.to_display("neck_pan", 0.0) == 2050 and c.to_display("neck_tilt", 0.0) == 2000
    assert c.joints["neck_tilt"].sign == -1


def test_cal_set_refuses_bad_range(tmp_path):
    r = subprocess.run([sys.executable, "-m", "teleopd", "cal-set", "neck_pan", "--id", "21", "--center", "500",
                        "--sign", "1", "--lo", "1000", "--hi", "3000", "--file", str(tmp_path / "c.json")],
                       capture_output=True, text=True)
    assert r.returncode != 0 and "center" in r.stderr


def test_cal_arm_from_a_state_line(tmp_path):
    from teleopd.calibration import Calibration
    line = ("ARM L STATE torque=0 speed=400 strength=300 pos=2048,2048,2048,2048,2048,2048,2048,2048 "
            "load=0,0,0,0,0,0,0,0 temp=30,30,30,30,30,30,30,30 seam=0,0,0,0,0,0,0,0 "
            "min=1100,800,900,1000,500,1200,1000,1600 max=2996,3296,3196,3096,3596,2896,3096,2496 mt=1,1,1,1,1,1,1,1")
    p = tmp_path / "cal.json"
    r = subprocess.run([sys.executable, "-m", "teleopd", "cal-arm", "--side", "L", "--signs", "+,+,+,+,+,+,+,+",
                        "--state-line", line, "--file", str(p), "--accept-mismatch"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "L_j1" in r.stdout and Calibration.load(p).has("L_gripper")


def test_cli_robot_waits_for_the_teensy(tmp_path):
    """Phase 2 review C2: the core is only built after the first STATE; no Teensy, a clear error, no server."""
    r = subprocess.run([sys.executable, "-m", "teleopd", "serve", "--robot", "--teensy", str(tmp_path / "no-port"),
                        "--ready-timeout", "0.3", "--key-file", str(tmp_path / "k")],
                       capture_output=True, text=True, timeout=20)
    assert r.returncode == 2 and "no STATE from the Teensy" in r.stderr


def test_lidar_flags_build_a_listener():
    """serve --robot listens for scan_bridge's UDP scans; --lidar-port -1 turns it off."""
    import argparse

    from teleopd.__main__ import build_lidar
    li = build_lidar(argparse.Namespace(lidar_port=0, lidar_offset=90.0))
    try:
        assert li.offset_deg == 90.0 and li.port > 0
    finally:
        li.close()
    assert build_lidar(argparse.Namespace(lidar_port=-1, lidar_offset=0.0)) is None


MISMATCH_LINE = ("ARM L STATE torque=0 speed=400 strength=300 pos=2048,2048,2048,2048,2048,2048,2048,2048 "
                 "load=0,0,0,0,0,0,0,0 temp=30,30,30,30,30,30,30,30 seam=0,0,0,0,0,0,0,0 "
                 "min=1100,800,900,1000,500,1200,1000,1600 max=2996,3296,3196,3096,3596,2896,3096,2496 "
                 "mt=1,1,1,1,1,1,1,1")


def test_cal_arm_refuses_to_write_a_mismatch(tmp_path):
    """Phase 3 review I1: a calibration that failed its own span check is not written (joint_cal.json is live)."""
    p = tmp_path / "cal.json"
    r = subprocess.run([sys.executable, "-m", "teleopd", "cal-arm", "--side", "L", "--signs", "+,+,+,+,+,+,+,+",
                        "--state-line", MISMATCH_LINE, "--file", str(p)], capture_output=True, text=True)
    assert r.returncode != 0 and "MISMATCH" in r.stdout and "--accept-mismatch" in r.stderr
    assert not p.exists()


def test_cli_rejects_a_zero_speed_cap():
    """Phase 3 review I7: --speed-cap 0 used to mean "no cap"."""
    r = subprocess.run([sys.executable, "-m", "teleopd", "serve", "--robot", "--teensy", "/nonexistent",
                        "--speed-cap", "0"], capture_output=True, text=True, timeout=20)
    assert r.returncode == 2 and "--speed-cap" in r.stderr


def test_serial_ports_are_opened_exclusively(monkeypatch):
    """Phase 3 review I4: a second process (watch next to serve) must not share the realtime or console port."""
    import types

    from teleopd.console import Console
    from teleopd.real_robot import SerialTransport
    seen = []

    class FakeSerial:
        def __init__(self, *a, **kw):
            seen.append(kw)
            self.in_waiting = 0

    monkeypatch.setitem(sys.modules, "serial", types.SimpleNamespace(Serial=FakeSerial))
    SerialTransport("/dev/x").read()
    Console("/dev/y")
    assert len(seen) == 2 and all(kw.get("exclusive") is True for kw in seen)


def test_cli_record_flags(tmp_path):
    """Phase 5: where datasets go, the task list, and --no-record."""
    import argparse

    from teleopd.__main__ import build_recorder, load_tasks
    f = tmp_path / "tasks.txt"
    f.write_text("pick up the cube\n\n# a comment\nopen the drawer\n")
    assert load_tasks(f) == ["pick up the cube", "open the drawer"]
    assert load_tasks(tmp_path / "missing.txt") == []
    a = argparse.Namespace(no_record=False, record_root=str(tmp_path / "data"), dataset=None, tasks_file=str(f))
    rec, tasks, name = build_recorder(a, ["head"], sim=True)
    assert name == "gerdoo-sim" and rec.dir == tmp_path / "data" / "gerdoo-sim" and rec.cameras == ["head"]
    assert tasks == ["pick up the cube", "open the drawer"]
    a.no_record = True
    assert build_recorder(a, ["head"], sim=False) == (None, [], "")
    r = subprocess.run([sys.executable, "-m", "teleopd", "serve", "--help"], capture_output=True, text=True)
    assert all(x in r.stdout for x in ("--record-root", "--dataset", "--tasks-file", "--no-record"))


def test_panel_flags():
    import argparse

    from teleopd.__main__ import build_panel
    a = argparse.Namespace(panel_url=None, no_panel=False)
    assert build_panel(a, sim=True) is None
    p = build_panel(a, sim=False)
    assert p is not None
    p.close()
    a.no_panel = True
    assert build_panel(a, sim=False) is None


def test_no_panel_keeps_the_touchscreen():
    """Phase 6 review I3: --no-panel drops the menu pages, not the stop button and pairing code (--no-screen)."""
    import argparse

    from teleopd.__main__ import build_screen
    a = argparse.Namespace(panel_url=None, no_panel=True, no_screen=False)
    assert build_screen(a, sim=False) is not None
    a.no_screen = True
    assert build_screen(a, sim=False) is None


def test_start_while_the_touchscreen_stop_holds_the_teensy():
    """Phase 6 review I4: a latched Teensy sends no STATE; teleopd starts stopped instead of crash-looping."""
    from teleopd.__main__ import robot_start_state

    class Robot:
        def __init__(self, ready):
            self.ready = ready

        def wait_ready(self, timeout):
            return self.ready

    def status(latched):
        def http(method, path, body=None):
            assert (method, path) == ("GET", "/api/vr/status")
            return 200, {"latched": latched, "stopped": latched}
        return http

    def down(method, path, body=None):
        raise OSError("connection refused")
    assert robot_start_state(Robot(True), 0.1, status(True)) == "ready"
    assert robot_start_state(Robot(False), 0.1, status(True)) == "stopped"
    assert robot_start_state(Robot(False), 0.1, status(False)) == "absent"
    assert robot_start_state(Robot(False), 0.1, down) == "absent"
    assert robot_start_state(Robot(False), 0.1, None) == "absent"
