"""Where the hand went and where the arm went, kept while an arm follows the headset (log 079: "the arm moved a
different way from my hand").

One CSV per day in ~/gerdoo-data/arms/, a row per arm per tick while it follows, all in the robot frame (m):
hand (the controller, turned by the operator's heading), goal (the gripper target the mapping made from it), cmd
(the gripper where the commanded joints put it, after IK and the collision guard) and meas (the gripper where the
measured joints put it), the guard's verdict, and the commanded and measured joints (rad).

`follow_report` reads it back and cuts it into moves (the hand going one way): for each, how well the goal, the
command and the measured gripper went the hand's way (cosines). A bad hand/goal cosine points at the frame or the
mapping, a bad goal/cmd one at IK or the guard, and a bad cmd/meas one at the servos. The measured gripper comes from
the same model as the command, so a good cosine all the way through while the real arm goes elsewhere points at the
model itself: a joint sign, a zero, or a link (compare with a video).
"""
from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

import numpy as np

DATA_DIR = Path.home() / "gerdoo-data" / "arms"
_XYZ = ("hand", "goal", "cmd", "meas")
FIELDS = ("time", "epoch", "side", "mode", "yaw",
          *(f"{n}_{a}" for n in _XYZ for a in "xyz"), "blocked",
          *(f"qc{j}" for j in range(1, 8)), *(f"qm{j}" for j in range(1, 8)))
FOLLOW_MODES = ("RAMPING", "FOLLOWING")
GAP_S = 0.5          # a longer gap between rows starts a new run
WINDOW_S = 0.25      # the hand's path is cut into windows this long
MOVING_M = 0.005     # a window where the hand went less than this is the hand holding still
SAME_WAY = 0.7       # a window keeps the move going while its direction is within ~45 deg of the move's
MIN_MOVE_M = 0.01    # shorter moves are not reported
LAG_S = 0.6          # the arm is read this long after the hand stops (speed cap, servo lag)


def _f(v) -> str:
    return f"{float(v):.4f}"


class ArmLog:
    def __init__(self, data_dir: Path = DATA_DIR):
        self.dir = Path(data_dir)
        self._day: str | None = None
        self._f = None

    def row(self, epoch: float, side: str, mode: str, yaw: float, hand, goal, cmd, meas, blocked: bool,
            q_cmd, q_meas) -> None:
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
        vals = [f"{when:%H:%M:%S.%f}"[:12], f"{epoch:.3f}", side, mode, _f(yaw)]
        for v in (hand, goal, cmd, meas):
            vals += [_f(x) for x in v]
        vals.append("1" if blocked else "0")
        vals += [_f(x) for x in q_cmd] + [_f(x) for x in q_meas]
        self._f.write(",".join(vals) + "\n")

    def close(self) -> None:
        if self._f is not None:
            self._f.close()
            self._f = None
            self._day = None


def _load(data_dir: Path, since: float, until: float | None) -> dict:
    out: dict[str, list] = {}
    for path in sorted(Path(data_dir).glob("*.csv")):
        with path.open(newline="") as f:
            for r in csv.DictReader(f):
                try:
                    t = float(r["epoch"])
                    if t < since or (until is not None and t > until) or r["mode"] not in FOLLOW_MODES:
                        continue
                    xyz = {n: np.array([float(r[f"{n}_{a}"]) for a in "xyz"]) for n in _XYZ}
                    out.setdefault(r["side"], []).append((t, xyz, r["blocked"] == "1", r["time"]))
                except (KeyError, ValueError):
                    continue
    for rows in out.values():
        rows.sort(key=lambda x: x[0])
    return out


def _cos(a, b) -> float:
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    return float(a @ b / (na * nb)) if na > 1e-9 and nb > 1e-9 else 0.0


def _runs(rows):
    run = []
    for r in rows:
        if run and r[0] - run[-1][0] > GAP_S:
            yield run
            run = []
        run.append(r)
    if run:
        yield run


def _moves(run):
    """(start, end) row indices of the hand's moves in one run."""
    cuts = [0]
    for i, r in enumerate(run):
        if r[0] - run[cuts[-1]][0] >= WINDOW_S:
            cuts.append(i)
    if cuts[-1] != len(run) - 1:
        cuts.append(len(run) - 1)
    moves, cur = [], None
    for a, b in zip(cuts, cuts[1:]):
        d = run[b][1]["hand"] - run[a][1]["hand"]
        moving = np.linalg.norm(d) >= MOVING_M
        if moving and cur is not None and _cos(d, run[b][1]["hand"] - run[cur[0]][1]["hand"]) >= SAME_WAY:
            cur[1] = b
            continue
        if cur is not None:
            moves.append(tuple(cur))
        cur = [a, b] if moving else None
    if cur is not None:
        moves.append(tuple(cur))
    return [(a, b) for a, b in moves if np.linalg.norm(run[b][1]["hand"] - run[a][1]["hand"]) >= MIN_MOVE_M]


def follow_report(data_dir: Path, since: float, until: float | None = None) -> dict:
    """Per side: the number of moves, each move (when, the hand's main axis, lengths in cm, the goal/cmd/meas
    cosines with the hand, the share of rows the guard blocked), and `fit`, the 3x3 matrix that best turns the
    hand's moves into the measured gripper's (identity times the scale when all is well; a swapped or negative
    entry is an axis the arm gets wrong), once there are three moves or more."""
    report = {}
    for side, rows in _load(Path(data_dir), since, until).items():
        by_move, H, M = [], [], []
        for run in _runs(rows):
            ms = _moves(run)
            for k, (a, b) in enumerate(ms):
                stop = ms[k + 1][0] if k + 1 < len(ms) else len(run) - 1
                j = b
                while j < stop and run[j + 1][0] <= run[b][0] + LAG_S:
                    j += 1
                d = {n: run[b if n in ("hand", "goal") else j][1][n] - run[a][1][n] for n in _XYZ}
                h = d["hand"]
                ax = int(np.argmax(np.abs(h)))
                by_move.append({
                    "at": run[a][3], "hand_axis": ("+" if h[ax] > 0 else "-") + "xyz"[ax],
                    "hand_cm": round(float(np.linalg.norm(h)) * 100, 1),
                    "meas_cm": round(float(np.linalg.norm(d["meas"])) * 100, 1),
                    "hand_goal_cos": round(_cos(h, d["goal"]), 3),
                    "hand_cmd_cos": round(_cos(h, d["cmd"]), 3),
                    "hand_meas_cos": round(_cos(h, d["meas"]), 3),
                    "blocked": round(sum(r[2] for r in run[a:j + 1]) / (j + 1 - a), 2),
                })
                H.append(h)
                M.append(d["meas"])
        fit = None
        if len(H) >= 3:
            X, *_ = np.linalg.lstsq(np.array(H), np.array(M), rcond=None)
            fit = np.round(X.T, 2).tolist()
        report[side] = {"moves": len(by_move), "by_move": by_move, "fit": fit}
    return report
