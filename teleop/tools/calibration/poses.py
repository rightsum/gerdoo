"""Read poses.txt: the calibration poses per arm."""
from __future__ import annotations

from pathlib import Path

POSES = Path(__file__).resolve().parent / "poses.txt"


def load(side: str, path: Path = POSES) -> dict[str, list[float]]:
    """{name: q}, names as written ("1 READY", ..., "REST"); also reachable by their number ("1".."8")."""
    out: dict[str, list[float]] = {}
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        s, name, q = (part.strip() for part in line.split("|"))
        if s != side:
            continue
        out[name] = [float(v) for v in q.split(",")]
        out.setdefault(name.split()[0], out[name])
    return out
