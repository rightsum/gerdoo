"""Move one arm to a calibration pose along a planned, collision-checked path, hold it there, and go limp when asked.

Runs on the robot (the Jetson), next to robot-face: the moves go through its control panel (/api/arm/...), so
teleopd must be stopped and realtime ended first (rt_pause.sh). The path comes from teleopd's planner and its
collision model, the same ones the headset's unfold uses (logs 078, 079); every step is checked again against the
measured joints, and the arm holds where it is on a stop.

  cd ~/teleop/teleopd && .venv/bin/python ../tools/calibration/pose_go.py --side R --pose 3
  touch /tmp/gerdoo-cal/limp          # from another shell: the arm goes limp so it can be corrected by hand
  .venv/bin/python ../tools/calibration/pose_go.py --side R --pose REST --rest   # back onto the rest, then limp

Exit codes: 0 done, 2 goal outside the limits, 3 no path, 4 stopped too close, 5 stalled, 1 interrupted (holding).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "teleopd"))    # teleop/teleopd, in the repo and on the robot
sys.path.insert(0, str(HERE))

from poses import load as load_poses   # noqa: E402
from teleopd.arm_path import ArmPlanner, Ends, servo_path, urdf_limits   # noqa: E402
from teleopd.calibration import Calibration   # noqa: E402
from teleopd.collision import CollisionModel   # noqa: E402
from teleopd.kinematics import FOLD_L, FOLD_R, Rig   # noqa: E402

API = "http://127.0.0.1:8080/api/arm"
ARRIVED_RAD = 0.07       # every joint within this of the step: the servos stop short by a few steps under load
STALL_S = 3.0            # no progress for this long: hold and stop


def call(arm: str, path: str = "", body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(f"{API}/{arm}{path}", data=data, method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=4) as r:
        return json.loads(r.read())


def read_q(cal: Calibration, side: str) -> np.ndarray:
    st = call("right" if side == "R" else "left")
    fold = FOLD_R if side == "R" else FOLD_L
    q = [cal.to_rad(f"{side}_j{k + 1}", st["pos"][k]) for k in range(7)]
    return np.array([fold[k] if v is None else v for k, v in enumerate(q)])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("goal", nargs="?", help="q1,..,q7 in rad (or use --pose)")
    ap.add_argument("--side", choices=("R", "L"), default="R")
    ap.add_argument("--pose", help="a pose from poses.txt: 1-8 or REST")
    ap.add_argument("--strength", type=int, default=50, help="percent")
    ap.add_argument("--speed", type=int, default=150, help="servo steps/s")
    ap.add_argument("--flag", default="/tmp/gerdoo-cal/limp", help="the arm goes limp when this file appears")
    ap.add_argument("--rest", action="store_true", help="the goal is the rest: its pairs may close up, limp on arrival")
    ap.add_argument("--dry", action="store_true", help="plan only, do not move")
    a = ap.parse_args()
    if (a.goal is None) == (a.pose is None):
        ap.error("give a goal or --pose")
    goal = np.array(load_poses(a.side)[a.pose] if a.pose else [float(v) for v in a.goal.split(",")])
    side, other = a.side, ("L" if a.side == "R" else "R")
    arm = "right" if side == "R" else "left"
    names = [f"{side}_j{k}" for k in range(1, 8)]

    rig, cal = Rig.load(), Calibration.load()
    model = CollisionModel.load(rig)
    limits = urdf_limits(rig)
    ends_c = np.array([[cal.to_rad(n, cal.joints[n].lo), cal.to_rad(n, cal.joints[n].hi)] for n in names])
    limits[side] = (np.maximum(limits[side][0], ends_c.min(axis=1)), np.minimum(limits[side][1], ends_c.max(axis=1)))
    if np.any(goal < limits[side][0]) or np.any(goal > limits[side][1]):
        print("goal outside the joint limits:", np.round(limits[side][0], 2), np.round(limits[side][1], 2))
        return 2
    q0, q_other, neck = read_q(cal, side), read_q(cal, other), (0.0, 0.0)
    t = time.monotonic()
    path = ArmPlanner(model, limits).plan(side, q0, goal, [q_other], neck, rest=a.rest)
    if path is None:
        print("no collision-free path found")
        return 3
    ends = Ends.of(model, side, q0, goal, [q_other], neck, rest=a.rest)
    print(f"planned {len(path)} waypoints in {time.monotonic() - t:.1f} s; from {np.round(q0, 2)}", flush=True)
    if a.dry:
        return 0

    flag = Path(a.flag)
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.unlink(missing_ok=True)
    call(arm, "/strength", {"percent": a.strength})
    call(arm, "/speed", {"speed": a.speed})
    call(arm, "/torque", {"on": True})   # the firmware holds each joint's present position first
    sent = None
    try:
        for wp in path[1:]:
            for sub in servo_path(sent if sent is not None else q0, wp, 0.1):
                for k in range(7):
                    call(arm, "/move", {"joint": k + 1, "pos": int(cal.to_display(names[k], float(sub[k])))})
                sent = sub
                best, since = None, time.monotonic()
                while True:
                    q = read_q(cal, side)
                    low = model.distances(side, q, [q_other], neck) < ends.floor(q) - 0.005
                    if np.any(low):
                        bad = [model.pair_names(side)[i] for i in np.flatnonzero(low)]
                        call(arm, "/torque", {"on": True})   # hold right here
                        print(f"STOP: too close {bad} at {np.round(q, 2)}; holding", flush=True)
                        return 4
                    err = float(np.max(np.abs(q - sub)))
                    if err <= ARRIVED_RAD:
                        break
                    if best is None or best - err > 0.01:
                        best, since = err, time.monotonic()
                    elif time.monotonic() - since > STALL_S:
                        call(arm, "/torque", {"on": True})
                        print(f"STOP: stalled {err:.2f} rad off, at {np.round(q, 2)}; holding", flush=True)
                        return 5
                    time.sleep(0.05)
        q = read_q(cal, side)
        print(f"ARRIVED {np.round(q, 3)} (off by {np.round(q - goal, 3)}); holding until {flag}", flush=True)
        while not a.rest and not flag.exists():
            time.sleep(0.1)
        call(arm, "/torque", {"on": False})
        print("LIMP", flush=True)
        flag.unlink(missing_ok=True)
        return 0
    except KeyboardInterrupt:
        call(arm, "/torque", {"on": True})
        print("interrupted: holding", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
