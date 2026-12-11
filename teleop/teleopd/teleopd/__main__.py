"""teleopd command line.

  python -m teleopd serve --sim [--bind 0.0.0.0] [--port 47100] [--arms both|right] [--video none|test]
                                [--video-delay-ms 60] [--sim-battery MODE] [--sim-battery-after-s N]
  python -m teleopd pair --host <robot-ip> --out pair.cfg
  python -m teleopd fixtures
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from .pairing import KEY_PATH, ensure_key, write_pair_cfg

APP_ID = "org.gerdoo.teleop"


def parse_size(text: str) -> tuple[int, int]:
    """'1920x1080' -> (1920, 1080), for --head-size."""
    w, sep, h = text.lower().partition("x")
    if not (sep and w.isdigit() and h.isdigit() and int(w) > 0 and int(h) > 0):
        raise argparse.ArgumentTypeError(f"expected WIDTHxHEIGHT, like 1280x720, not {text!r}")
    return int(w), int(h)


def load_tasks(path) -> list[str]:
    """One recording task per line; blank lines and # comments skipped."""
    p = Path(path).expanduser()
    if not p.exists():
        return []
    return [ln.strip() for ln in p.read_text().splitlines() if ln.strip() and not ln.strip().startswith("#")]


def build_panel(a, sim: bool):
    """The web panel's slow controls through Flask on localhost (robot: on unless --no-panel; sim: --panel-url)."""
    url = a.panel_url or (None if sim else "http://127.0.0.1:8080")
    if a.no_panel or not url:
        return None
    from .panel import PanelProxy
    return PanelProxy(url)


def build_screen(a, sim: bool):
    """What the robot's touchscreen shows (robot-face, POST /api/vr/screen), or None without robot-face."""
    from .pairing_service import ScreenNotifier
    url = a.panel_url or (None if sim else "http://127.0.0.1:8080")
    return ScreenNotifier(url).post if url and not a.no_screen else None


def build_pairing(a, key: bytes, sim: bool, screen=None):
    """Pairing by a code on the robot's touchscreen, also printed here (the simulator has no screen)."""
    from .pairing_service import PairingService

    def show(d):
        if d.get("pair_code"):
            print(f"teleopd: pairing code {d['pair_code']} (for 2 min)", flush=True)
        if screen:
            screen(d)
    return PairingService(key, show=show, auto_open=screen is None)


def build_recorder(a, cameras: list[str], sim: bool):
    """(Recorder or None, tasks, dataset name) from the serve flags."""
    if a.no_record:
        return None, [], ""
    from .recording import Recorder
    name = a.dataset or ("gerdoo-sim" if sim else "gerdoo-robot")
    return Recorder(Path(a.record_root).expanduser() / name, cameras), load_tasks(a.tasks_file), name


def _serve(a) -> int:
    if not a.sim and not a.robot:
        print("teleopd: choose --sim or --robot", file=sys.stderr)
        return 2
    if a.robot and not a.teensy:
        print("teleopd: --robot needs --teensy /dev/serial/by-id/...-if04 (the realtime port)", file=sys.stderr)
        return 2
    if a.robot:
        return _serve_robot(a)
    from .kinematics import Rig
    from .modes import Battery
    from .server import ServerConfig, TeleopServer
    from .sim_robot import SimRobot, SimWorld

    arms = ("L", "R") if a.arms == "both" else ("R",)
    rig = Rig.load()
    robot = SimRobot(SimWorld.load(), rig, arms=arms)
    cfg = ServerConfig(bind=a.bind, port=a.port, arms=arms, video_delay_s=a.video_delay_ms / 1000)
    rec, tasks, dataset = build_recorder(a, ["head"] if a.video == "test" else [], sim=True)
    key = ensure_key(Path(a.key_file))
    screen = build_screen(a, sim=True)
    server = TeleopServer(cfg, robot, rig, key, video=a.video, recorder=rec, tasks=tasks, dataset=dataset,
                          panel=build_panel(a, sim=True), pairing=build_pairing(a, key, sim=True, screen=screen),
                          screen=screen, latency_csv=a.latency_csv, log_input=a.log_input)

    async def main():
        stop = asyncio.Event()
        task = asyncio.create_task(server.run(stop))
        while server.port is None:
            await asyncio.sleep(0.01)
        print(f"teleopd (sim, arms {'+'.join(arms)}) on udp/{server.port}: waiting for the headset", flush=True)
        t0 = asyncio.get_running_loop().time()
        try:
            while not task.done():
                await asyncio.sleep(0.25)
                if a.sim_battery and asyncio.get_running_loop().time() - t0 >= a.sim_battery_after_s:
                    robot.battery = Battery[a.sim_battery.upper()]
        except asyncio.CancelledError:
            pass
        finally:
            stop.set()
            await task

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    return 0


def robot_start_state(robot, timeout: float, http) -> str:
    """"ready" (a STATE came), "stopped" (no STATE because the touchscreen stop latched the Teensy) or "absent"."""
    if robot.wait_ready(timeout):
        return "ready"
    if http is None:
        return "absent"
    try:
        status, body = http("GET", "/api/vr/status")
    except Exception:  # noqa: BLE001  (robot-face not running)
        return "absent"
    return "stopped" if status == 200 and (body.get("latched") or body.get("stopped")) else "absent"


def build_lidar(a):
    """The real LiDAR via robot-face/scan_bridge.py's UDP copy (port -1: none)."""
    if a.lidar_port < 0:
        return None
    from .lidar import LidarListener
    return LidarListener(port=a.lidar_port, offset_deg=a.lidar_offset)


def _serve_robot(a) -> int:
    if a.speed_cap is not None and a.speed_cap <= 0:
        print("teleopd: --speed-cap must be > 0 deg/s", file=sys.stderr)
        return 2
    from .calibration import Calibration
    from .kinematics import Rig
    from .real_robot import RealRobot, SerialTransport
    from .server import ServerConfig, TeleopServer

    arms = {"none": (), "right": ("R",), "both": ("L", "R")}[a.arms_robot]
    rig = Rig.load()
    from .battery import BatteryReader
    robot = RealRobot(SerialTransport(a.teensy), Calibration.load(), arms=arms, neck=True, drive=a.drive,
                      battery=BatteryReader())
    from .panel import urllib_http
    url = a.panel_url or "http://127.0.0.1:8080"
    start = robot_start_state(robot, a.ready_timeout, None if a.no_screen else urllib_http(url, timeout=3.0))
    if start == "stopped":
        print("teleopd: the Teensy is latched by the touchscreen stop: release it on the robot's screen", flush=True)
    if start == "absent":   # the core reads the Teensy's torque state to pick HOLD or LIMP
        print(f"teleopd: no STATE from the Teensy on {a.teensy} within {a.ready_timeout:g} s "
              "(realtime firmware flashed? the -if04 port? another teleopd or watch using it?)", file=sys.stderr)
        return 2
    from .arm_log import DATA_DIR as ARM_LOG_DIR
    from .drive_log import DATA_DIR as DRIVE_LOG_DIR
    cfg = ServerConfig(bind=a.bind, port=a.port, arms=arms or ("R",), video_delay_s=0.0,
                       max_joint_speed_cap_dps=a.speed_cap, drive_log_dir=str(DRIVE_LOG_DIR),
                       arm_log_dir=str(ARM_LOG_DIR))
    camera = None
    if a.video == "real":
        from .camera import V4L2MjpegSource, find_brio, release_from_panel
        dev = find_brio()
        if dev is None:
            print("teleopd: no Brio under /dev/v4l/by-id (set ROBOT_CAMERA_DEVICE)", file=sys.stderr)
            return 2
        release_from_panel()
        camera = V4L2MjpegSource(dev, size=a.head_size, quality=a.head_quality)
    wrists = {}
    if a.video == "real" and arms:
        from .camera import ARM_LEFT_DEVICE, ARM_RIGHT_DEVICE, V4L2MjpegSource
        if "L" in arms:
            wrists[1] = V4L2MjpegSource(ARM_LEFT_DEVICE, size=(640, 400), fps=30)
        if "R" in arms:
            wrists[2] = V4L2MjpegSource(ARM_RIGHT_DEVICE, size=(640, 400), fps=30)
    cams = (["head"] if camera is not None else []) + [{1: "left_wrist", 2: "right_wrist"}[c] for c in wrists]
    rec, tasks, dataset = build_recorder(a, cams, sim=False)
    key = ensure_key(Path(a.key_file))
    screen = build_screen(a, sim=False)
    server = TeleopServer(cfg, robot, rig, key, video=a.video, camera=camera, wrist_cams=wrists,
                          lidar=build_lidar(a), recorder=rec, tasks=tasks, dataset=dataset,
                          panel=build_panel(a, sim=False), pairing=build_pairing(a, key, sim=False, screen=screen),
                          screen=screen, latency_csv=a.latency_csv, stopped=start == "stopped",
                          log_input=a.log_input)

    async def main():
        stop = asyncio.Event()
        task = asyncio.create_task(server.run(stop))
        while server.port is None:
            await asyncio.sleep(0.01)
        print(f"teleopd (robot, arms {'+'.join(arms) or 'none'}) on udp/{server.port}", flush=True)
        await task

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    return 0


def _pair(a) -> int:
    key = ensure_key(Path(a.key_file))
    write_pair_cfg(a.host, key, Path(a.out), a.port)
    print(f"wrote {a.out} (keep it private). Put it on the headset with:")
    print(f"  adb push {a.out} /sdcard/Android/data/{APP_ID}/files/pair.cfg")
    return 0


def _cal_set(a) -> int:
    from .calibration import CAL_PATH, JOINT_FOR_ID, Calibration, JointCal
    if JOINT_FOR_ID.get(a.id) != a.joint:
        print(f"teleopd: servo {a.id} is not {a.joint}", file=sys.stderr)
        return 2
    if not (0 <= a.lo <= a.center <= a.hi <= 4095) or a.sign not in (1, -1):
        print("teleopd: need 0 <= lo <= center <= hi <= 4095 and sign 1 or -1", file=sys.stderr)
        return 2
    path = Path(a.file) if a.file else CAL_PATH
    cal = Calibration.load(path)
    cal.joints[a.joint] = JointCal(a.id, a.joint, a.center, a.sign, a.lo, a.hi)
    cal.save(path)
    print(f"{a.joint}: center {a.center}, sign {a.sign:+d}, range {a.lo}..{a.hi} -> {path}")
    return 0


def _cal_arm(a) -> int:
    from .calibration import CAL_PATH, Calibration, arm_calibration
    from .console import Console, first_arm_state
    from .kinematics import Rig
    signs = [1 if x.strip() == "+" else -1 if x.strip() == "-" else 0 for x in a.signs.split(",")]
    try:
        if a.state_line:
            lines = [a.state_line]
        else:
            lines = Console(a.console).command(f"ARM {a.side} STATE", f"ARM {a.side} STATE")
        cals, report = arm_calibration(first_arm_state(lines, a.side), Rig.load(), signs)
    except ValueError as e:
        print(f"teleopd: {e}", file=sys.stderr)
        return 2
    print("\n".join(report))
    if any("MISMATCH" in r for r in report) and not a.accept_mismatch:
        print("teleopd: not written: a joint's span does not match the URDF (wrong end stop, or the hand did not "
              "reach it). Recalibrate that joint, or pass --accept-mismatch if you checked it.", file=sys.stderr)
        return 3
    path = Path(a.file) if a.file else CAL_PATH
    cal = Calibration.load(path)
    for c in cals:
        cal.joints[c.joint] = c
    cal.save(path)
    print(f"written to {path}. Signs are not checked here: with the arm resting folded, each joint's 'now' should "
          "be near 'folded'; then confirm every joint with `watch` before any motion.")
    return 0


def _cal_signs(a) -> int:
    """Guided: fold the arm by hand, then move each joint the way it says; writes the arm's calibration."""
    import json
    import time
    import urllib.request
    from .arm_signs import excursion, fold_guess, gripper_sign, plus_hint
    from .calibration import CAL_PATH, Calibration, arm_calibration
    from .console import ArmState
    from .kinematics import Rig
    rig = Rig.load()
    url = f"{a.api.rstrip('/')}/api/arm/{'right' if a.side == 'R' else 'left'}"

    def read() -> ArmState:
        with urllib.request.urlopen(url, timeout=3) as r:
            d = json.loads(r.read())
        return ArmState(a.side, bool(d["torque"]), d["pos"], d["min"], d["max"], d["mt"])

    def wait_still(seconds: float, timeout: float) -> ArmState | None:
        end, ref, since = time.monotonic() + timeout, None, time.monotonic()
        while time.monotonic() < end:
            st = read()
            if ref is None or max(abs(p - q) for p, q in zip(st.pos, ref.pos)) > 8:
                ref, since = st, time.monotonic()
            elif time.monotonic() - since >= seconds:
                return st
            time.sleep(0.1)
        return None

    st = read()
    if st.torque:
        print("teleopd: the arm's torque is on; turn it off (limp) first", file=sys.stderr)
        return 2
    bad = [k + 1 for k in range(8) if (st.min[k], st.max[k]) == (0, 4095) or abs((st.min[k] + st.max[k]) / 2 - 2048) > 3]
    if bad:
        print(f"teleopd: joints {bad} have no centred range: run the panel's Calibrate on them first", file=sys.stderr)
        return 2
    print("1/3  Fold the arm by hand into its resting fold, then hold still...", flush=True)
    folded = wait_still(2.0, a.timeout)
    if folded is None:
        print("teleopd: the arm never held still", file=sys.stderr)
        return 2
    guess = fold_guess(rig, a.side, folded.pos)
    print("     got it.", flush=True)
    moved: list[int] = []
    for k in range(7):
        print(f"2/3  Joint {k + 1} (from the shoulder): {plus_hint(rig, a.side, k)}, about 20 deg, then back to the "
              "fold.", flush=True)
        start, samples, end = read().pos[k], [], time.monotonic() + a.timeout
        while time.monotonic() < end:
            samples.append(read().pos[k])
            if excursion(samples, start) and abs(samples[-1] - start) < 40:
                break   # went and came back
            time.sleep(0.1)
        moved.append(excursion(samples, start))
        print(f"     {'+' if moved[-1] > 0 else '-' if moved[-1] < 0 else 'nothing seen'}", flush=True)
    if a.gripper:
        is_open = a.gripper == "open"
    else:
        is_open = input("3/3  Is the gripper open or closed right now? [o/c] ").strip().lower().startswith("o")
    now = read()
    signs, problems = [], []
    for k in range(7):
        m, g = moved[k] or None, guess[k]
        if m is not None and g is not None and m != g:
            problems.append(f"j{k + 1}: the move says {m:+d}, the fold says {g:+d}")
        s_ = m if m is not None else g
        if s_ is None:
            problems.append(f"j{k + 1}: no sign (no move seen and the fold can't tell)")
        signs.append(s_ or 1)
        print(f"j{k + 1}: move {m if m is None else f'{m:+d}'}, fold {g if g is None else f'{g:+d}'}")
    gs = gripper_sign(now.pos[7], now.min[7], now.max[7], is_open)
    if gs is None:
        problems.append("gripper: half open, its sign can't be told by hand (open or close it fully first)")
    signs.append(gs or 1)
    print("signs: " + ",".join("+" if x > 0 else "-" for x in signs))
    if problems:
        print("teleopd: not written:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 3
    try:
        cals, report = arm_calibration(folded, rig, signs)
    except ValueError as e:
        print(f"teleopd: {e}", file=sys.stderr)
        return 2
    print("\n".join(report))
    if a.dry_run:
        return 0
    path = Path(a.file) if a.file else CAL_PATH
    cal = Calibration.load(path)
    for c in cals:
        cal.joints[c.joint] = c
    cal.save(path)
    print(f"written to {path}; restart teleopd to load it")
    return 0


def _collision_check(a) -> int:
    """Live, motors off: the arm's closest parts as the collision model sees them, to check it against the real arm."""
    import numpy as np
    import json
    import time
    import urllib.request
    from .calibration import Calibration
    from .collision import CollisionModel
    from .kinematics import FOLD_L, FOLD_R, Rig
    rig, cal = Rig.load(), Calibration.load()
    model = CollisionModel.load(rig)
    fold = {"L": FOLD_L, "R": FOLD_R}

    def arm(side: str) -> np.ndarray:
        with urllib.request.urlopen(f"{a.api.rstrip('/')}/api/arm/{'right' if side == 'R' else 'left'}", timeout=3) as r:
            pos = json.loads(r.read())["pos"]
        q = [cal.to_rad(f"{side}_j{k + 1}", pos[k]) for k in range(7)]
        return np.array([fold[side][k] if v is None else v for k, v in enumerate(q)])

    other = "L" if a.side == "R" else "R"
    names = model.pair_names(a.side)
    print("motors stay off; move the arm by hand. Neck assumed straight ahead. Ctrl+C to stop.", flush=True)
    end = time.monotonic() + a.seconds
    while time.monotonic() < end:
        d = model.distances(a.side, arm(a.side), [arm(other)], (0.0, 0.0))
        order = np.argsort(d)[:3]
        print(" | ".join(f"{names[i]} {d[i] * 100:4.1f} cm{' <' if d[i] < model.margins[a.side][i] else ''}"
                         for i in order), flush=True)
        time.sleep(0.5)
    return 0


def _cal_gripper(a) -> int:
    """Powered sweep at 20 % force to find the gripper's end stops, then the panel's CALIBRATE on joint 8."""
    from .gripper_sweep import HttpArm, SweepError, calibrate_gripper
    if not a.yes:
        print(f"The {'right' if a.side == 'R' else 'left'} gripper will close and open slowly at 20 % force, and "
              "the arm will hold its pose meanwhile. Support the arm, keep fingers out of the jaws.")
        if input("Type yes to go: ").strip().lower() != "yes":
            return 1
    try:
        mid, half = calibrate_gripper(HttpArm(a.api, a.side))
    except SweepError as e:
        print(f"teleopd: {e}", file=sys.stderr)
        return 3
    print(f"gripper: middle {mid}, half span {half} steps: calibrated (the arm is limp again)")
    return 0


def _drive_report(a) -> int:
    import time
    from .drive_log import DATA_DIR, veer_report
    r = veer_report(Path(a.dir) if a.dir else DATA_DIR, since=time.time() - a.minutes * 60)
    for k in ("forward", "backward"):
        x = r[k]
        print(f"{k}: {x['n']} straight samples, {x['v']:.2f} m/s, encoders say "
              f"{x['deg_per_m']:+.1f} deg per metre ({'left' if x['deg_per_m'] > 0 else 'right'})")
    return 0


def _arm_report(a) -> int:
    import time
    from .arm_log import DATA_DIR, follow_report
    r = follow_report(Path(a.dir) if a.dir else DATA_DIR, since=time.time() - a.minutes * 60)
    if not r:
        print("no following in that time")
    for side, x in sorted(r.items()):
        print(f"{side}: {x['moves']} move{'s' if x['moves'] != 1 else ''} "
              "(cosines with the hand: 1 = the hand's way, 0 = across, -1 = backwards)")
        for m in x["by_move"]:
            print(f"  {m['at']} hand {m['hand_axis']} {m['hand_cm']:.1f} cm, gripper {m['meas_cm']:.1f} cm: "
                  f"goal {m['hand_goal_cos']:+.2f} cmd {m['hand_cmd_cos']:+.2f} meas {m['hand_meas_cos']:+.2f}"
                  + (f", guard blocked {m['blocked']:.0%}" if m["blocked"] else ""))
        if x["fit"] is not None:
            print("  gripper = M @ hand, M rows x y z: " + "  ".join(
                "[" + " ".join(f"{v:+.2f}" for v in row) + "]" for row in x["fit"]))
    return 0


def _watch(a) -> int:
    from .calibration import Calibration
    from .kinematics import Rig
    from .real_robot import RealRobot, SerialTransport
    from .watch import describe, idle_targets
    import time
    rig = Rig.load()
    robot = RealRobot(SerialTransport(a.teensy), Calibration.load(), arms=(), neck=False)
    end = time.monotonic() + a.seconds
    last = 0.0
    while time.monotonic() < end:
        robot.apply(idle_targets(), 0.01)
        time.sleep(0.01)
        if time.monotonic() - last >= 0.2:
            last = time.monotonic()
            print(" | ".join(describe(robot, rig)) if robot.link_ok else "no STATE from the Teensy", flush=True)
    return 0


def _neck_range(a) -> int:
    from .calibration import Calibration
    from .neck_range import NeckRange, measure
    from .real_robot import RealRobot, SerialTransport
    cal = Calibration.load()
    robot = RealRobot(SerialTransport(a.teensy), cal, arms=(), neck=False)
    rng = NeckRange()
    print(f"neck limp for {a.seconds:.0f} s: move the head by hand to each end and hold it there a moment", flush=True)
    measure(robot, rng, a.seconds)
    if rng.pan is None and rng.tilt is None:
        print("no neck readings: is teleopd stopped and the realtime port right?")
        return 1
    print("\n".join(rng.summary(cal)))
    cmds = rng.suggest(cal, a.margin_deg)
    if cmds:
        print(f"to store this range ({a.margin_deg:g} deg inside what the hand reached; a cable may need less):")
        print("\n".join("  " + c for c in cmds))
    return 0


def _cal_drive(a) -> int:
    from .calibration import CAL_PATH, Calibration, DriveCal
    if a.counts < 10 or a.dir_l not in (1, -1) or a.dir_r not in (1, -1):
        print("teleopd: need --counts >= 10 and directions of 1 or -1", file=sys.stderr)
        return 2
    path = Path(a.file) if a.file else CAL_PATH
    cal = Calibration.load(path)
    cal.drive = DriveCal(counts_per_rev=a.counts, dir_l=a.dir_l, dir_r=a.dir_r)
    cal.save(path)
    print(f"drive: {a.counts} counts per wheel turn, directions {a.dir_l:+d}/{a.dir_r:+d} -> {path}")
    return 0


def _fixtures(_a) -> int:
    from .fixtures import FIXTURE_DIR, write_fixtures
    write_fixtures()
    print(f"fixtures written to {FIXTURE_DIR}")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="teleopd")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--sim", action="store_true")
    s.add_argument("--robot", action="store_true")
    s.add_argument("--teensy", default=None)
    s.add_argument("--arms-robot", choices=("none", "right", "both"), default="none")
    s.add_argument("--speed-cap", type=float, default=45.0, help="deg/s cap on arm joints (real robot)")
    s.add_argument("--drive", action="store_true", help="let the wheels run (needs cal-drive and DRIVE CAL)")
    s.add_argument("--ready-timeout", type=float, default=3.0, help="s to wait for the Teensy's first STATE")
    s.add_argument("--record-root", default="~/gerdoo-data/lerobot", help="where LeRobot datasets are written")
    s.add_argument("--dataset", default=None, help="dataset name (default gerdoo-robot / gerdoo-sim)")
    s.add_argument("--tasks-file", default="~/.config/gerdoo/tasks.txt", help="recording tasks, one per line")
    s.add_argument("--no-record", action="store_true", help="B does nothing")
    s.add_argument("--panel-url", default=None, help="robot-face Flask for the menu's slow controls "
                   "(default http://127.0.0.1:8080 on the robot; off in the simulator)")
    s.add_argument("--no-panel", action="store_true", help="no face/lights/voice/audio pages in the menu")
    s.add_argument("--no-screen", action="store_true",
                   help="nothing on the robot's touchscreen (no stop button, pairing codes print here instead)")
    s.add_argument("--latency-csv", default=None, help="write t, head pan target, neck pan every tick (CSV)")
    s.add_argument("--log-input", action="store_true", help="print the headset's sticks/buttons/flags as they change")
    s.add_argument("--lidar-port", type=int, default=47120, help="UDP port of scan_bridge's scans (-1: no LiDAR)")
    s.add_argument("--lidar-offset", type=float, default=0.0, help="deg CCW from the robot's forward to the LiDAR's 0")
    s.add_argument("--bind", default="0.0.0.0")
    s.add_argument("--port", type=int, default=47100)
    s.add_argument("--arms", choices=("both", "right"), default="both")
    s.add_argument("--video", choices=("none", "test", "real"), default="none")
    s.add_argument("--head-size", type=parse_size, default=(1920, 1080),
                   help="head camera WxH with --video real (default 1920x1080, the Brio's best)")
    s.add_argument("--head-quality", type=int, default=75,
                   help="re-encode head frames at this JPEG quality on the Jetson's hardware (0: send the camera's own)")
    s.add_argument("--video-delay-ms", type=float, default=60.0)
    s.add_argument("--sim-battery", choices=("normal", "low", "charging_in_place", "charging_locked", "stranded"))
    s.add_argument("--sim-battery-after-s", type=float, default=0.0)
    s.add_argument("--key-file", default=str(KEY_PATH))
    s.set_defaults(fn=_serve)
    q = sub.add_parser("pair")
    q.add_argument("--host", required=True)
    q.add_argument("--port", type=int, default=47100)
    q.add_argument("--out", default="pair.cfg")
    q.add_argument("--key-file", default=str(KEY_PATH))
    q.set_defaults(fn=_pair)
    c = sub.add_parser("cal-set")
    c.add_argument("joint")
    c.add_argument("--id", type=int, required=True)
    c.add_argument("--center", type=int, required=True)
    c.add_argument("--sign", type=int, required=True)
    c.add_argument("--lo", type=int, required=True)
    c.add_argument("--hi", type=int, required=True)
    c.add_argument("--file", default=None)
    c.set_defaults(fn=_cal_set)
    ca = sub.add_parser("cal-arm")
    ca.add_argument("--accept-mismatch", action="store_true", help="write even if a span check fails")
    ca.add_argument("--side", choices=("L", "R"), required=True)
    ca.add_argument("--signs", required=True, help="8 of + or -, comma-separated: joints 1-7, then the gripper")
    ca.add_argument("--state-line", default=None)
    ca.add_argument("--console", default=None, help="/dev/serial/by-id/...-if00")
    ca.add_argument("--file", default=None)
    ca.set_defaults(fn=_cal_arm)
    cs = sub.add_parser("cal-signs", help="guided: fold the arm, move each joint; writes its calibration signs")
    cs.add_argument("--side", choices=("L", "R"), required=True)
    cs.add_argument("--api", default="http://127.0.0.1:8080", help="robot-face, which owns the Teensy console")
    cs.add_argument("--gripper", choices=("open", "closed"), default=None, help="instead of asking")
    cs.add_argument("--timeout", type=float, default=60.0, help="seconds to wait at each step")
    cs.add_argument("--dry-run", action="store_true")
    cs.add_argument("--file", default=None)
    cs.set_defaults(fn=_cal_signs)
    cc = sub.add_parser("collision-check", help="live, motors off: the arm's closest parts per the collision model")
    cc.add_argument("--side", choices=("L", "R"), required=True)
    cc.add_argument("--api", default="http://127.0.0.1:8080")
    cc.add_argument("--seconds", type=float, default=120.0)
    cc.set_defaults(fn=_collision_check)
    cg = sub.add_parser("cal-gripper", help="powered low-force sweep: the gripper's range, then CALIBRATE")
    cg.add_argument("--side", choices=("L", "R"), required=True)
    cg.add_argument("--api", default="http://127.0.0.1:8080")
    cg.add_argument("--yes", action="store_true", help="don't ask (someone is watching the arm)")
    cg.set_defaults(fn=_cal_gripper)
    dr = sub.add_parser("drive-report", help="the encoders' turn per metre on straight stretches, fwd and back")
    dr.add_argument("--minutes", type=float, default=60.0)
    dr.add_argument("--dir", default=None)
    dr.set_defaults(fn=_drive_report)
    ar = sub.add_parser("arm-report", help="for each move of the hand while an arm followed: did the gripper go "
                                           "the same way (goal, command, measured)")
    ar.add_argument("--minutes", type=float, default=60.0)
    ar.add_argument("--dir", default=None)
    ar.set_defaults(fn=_arm_report)
    wa = sub.add_parser("watch")
    wa.add_argument("--teensy", required=True)
    wa.add_argument("--seconds", type=float, default=60.0)
    wa.set_defaults(fn=_watch)
    nr = sub.add_parser("neck-range", help="neck limp, move the head by hand: its real range and the lines to store it")
    nr.add_argument("--teensy", required=True)
    nr.add_argument("--seconds", type=float, default=180.0)
    nr.add_argument("--margin-deg", type=float, default=1.0)
    nr.set_defaults(fn=_neck_range)
    cd = sub.add_parser("cal-drive")
    cd.add_argument("--counts", type=int, required=True)
    cd.add_argument("--dir-l", type=int, default=1)
    cd.add_argument("--dir-r", type=int, default=1)
    cd.add_argument("--file", default=None)
    cd.set_defaults(fn=_cal_drive)
    f = sub.add_parser("fixtures")
    f.set_defaults(fn=_fixtures)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
