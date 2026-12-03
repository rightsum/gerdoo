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


def _serve(a) -> int:
    if not a.sim:
        print("teleopd: only the simulator exists in this phase; run with --sim", file=sys.stderr)
        return 2
    from .kinematics import Rig
    from .modes import Battery
    from .server import ServerConfig, TeleopServer
    from .sim_robot import SimRobot, SimWorld

    arms = ("L", "R") if a.arms == "both" else ("R",)
    rig = Rig.load()
    robot = SimRobot(SimWorld.load(), rig, arms=arms)
    cfg = ServerConfig(bind=a.bind, port=a.port, arms=arms, video_delay_s=a.video_delay_ms / 1000)
    server = TeleopServer(cfg, robot, rig, ensure_key(Path(a.key_file)), video=a.video)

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


def _pair(a) -> int:
    key = ensure_key(Path(a.key_file))
    write_pair_cfg(a.host, key, Path(a.out), a.port)
    print(f"wrote {a.out} (keep it private). Put it on the headset with:")
    print(f"  adb push {a.out} /sdcard/Android/data/{APP_ID}/files/pair.cfg")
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
    s.add_argument("--bind", default="0.0.0.0")
    s.add_argument("--port", type=int, default=47100)
    s.add_argument("--arms", choices=("both", "right"), default="both")
    s.add_argument("--video", choices=("none", "test"), default="none")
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
    f = sub.add_parser("fixtures")
    f.set_defaults(fn=_fixtures)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
