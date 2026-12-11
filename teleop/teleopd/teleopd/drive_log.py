"""What the wheels were told and what the encoders say they did, kept while driving (log 077: the left veer).

One CSV per day in ~/gerdoo-data/drive/: time, epoch, cmd_v, cmd_w (after assist), meas_v, meas_w (from the
encoders). `veer_report` reads it back: on straight stretches (no turn asked), how far the encoders say the robot
turned per metre, forward and backward. Encoders that say straight while the robot curves point at the wheels
slipping or differing in size; encoders that say it turned point at the speed loop.
"""
from __future__ import annotations

import csv
import math
from datetime import datetime
from pathlib import Path

DATA_DIR = Path.home() / "gerdoo-data" / "drive"
FIELDS = ("time", "epoch", "cmd_v", "cmd_w", "meas_v", "meas_w")
MOVING = 1e-3
STRAIGHT_W = 0.02     # rad/s: a commanded turn smaller than this counts as straight
MIN_V = 0.03          # m/s: slower than this the encoder turn rate is mostly noise


class DriveLog:
    def __init__(self, data_dir: Path = DATA_DIR):
        self.dir = Path(data_dir)
        self._day: str | None = None
        self._f = None

    def row(self, epoch: float, cmd_v: float, cmd_w: float, meas_v: float, meas_w: float) -> None:
        if max(abs(cmd_v), abs(cmd_w), abs(meas_v), abs(meas_w)) < MOVING:
            return
        when = datetime.fromtimestamp(epoch)
        day = when.strftime("%Y-%m-%d")
        if day != self._day:
            self.close()
            self.dir.mkdir(parents=True, exist_ok=True)
            path = self.dir / f"{day}.csv"
            new = not path.exists()
            self._f = path.open("a", newline="")
            if new:
                self._f.write(",".join(FIELDS) + "\n")
            self._day = day
        self._f.write(f"{when:%H:%M:%S},{epoch:.3f},{cmd_v:.4f},{cmd_w:.4f},{meas_v:.4f},{meas_w:.4f}\n")

    def close(self) -> None:
        if self._f is not None:
            self._f.close()
            self._f = None
            self._day = None


def veer_report(data_dir: Path, since: float, until: float | None = None) -> dict:
    """Straight stretches since `since` (epoch), forward and backward: rows, mean speed, encoder turn in deg/m
    (+ = turning left)."""
    acc = {"forward": [0, 0.0, 0.0], "backward": [0, 0.0, 0.0]}
    for path in sorted(Path(data_dir).glob("*.csv")):
        with path.open(newline="") as f:
            for r in csv.DictReader(f):
                try:
                    t, cv, cw = float(r["epoch"]), float(r["cmd_v"]), float(r["cmd_w"])
                    mv, mw = float(r["meas_v"]), float(r["meas_w"])
                except (KeyError, TypeError, ValueError):
                    continue
                if t < since or (until is not None and t > until):
                    continue
                if abs(cw) > STRAIGHT_W or abs(cv) < MIN_V or abs(mv) < MIN_V:
                    continue
                a = acc["forward" if cv > 0 else "backward"]
                a[0] += 1
                a[1] += abs(mv)
                a[2] += mw
    out = {}
    for k, (n, sv, sw) in acc.items():
        out[k] = {"n": n, "v": sv / n if n else 0.0,
                  "deg_per_m": math.degrees(sw / sv) if sv > 0 else 0.0}
    return out
