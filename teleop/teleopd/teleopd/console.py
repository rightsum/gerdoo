"""The Teensy's human console (if00): send a line, collect the reply lines; parse `ARM <side> STATE`."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass

_STATE = re.compile(r"^ARM (?P<side>[LR]) STATE torque=(?P<torque>[01]) .*? pos=(?P<pos>[-\d,]+) load=\S+ temp=\S+ "
                    r"seam=\S+ min=(?P<min>[-\d,]+) max=(?P<max>[-\d,]+) mt=(?P<mt>[-\d,]+)\s*$")


@dataclass
class ArmState:
    side: str
    torque: bool
    pos: list
    min: list
    max: list
    mt: list

    @property
    def complete(self) -> bool:
        return all(p >= 0 for p in self.pos)


def _ints(s: str) -> list[int]:
    v = [int(x) for x in s.split(",")]
    if len(v) != 8:
        raise ValueError("expected 8 joints")
    return v


def parse_arm_state(line: str) -> ArmState:
    m = _STATE.match(line.strip())
    if not m:
        raise ValueError(f"not an ARM STATE reply: {line[:60]!r}")
    return ArmState(m["side"], m["torque"] == "1", _ints(m["pos"]), _ints(m["min"]), _ints(m["max"]), _ints(m["mt"]))


def first_arm_state(lines: list[str], side: str) -> ArmState:
    for line in lines:
        if line.startswith(f"ARM {side} STATE"):
            return parse_arm_state(line)
    raise ValueError(f"no ARM {side} STATE line")


class Console:
    """Nothing else may read the console at the same time (the panel's arm cards flush it)."""

    def __init__(self, port: str, baud: int = 115200):
        import serial
        self.s = serial.Serial(port, baud, timeout=0.05, exclusive=True)

    def command(self, line: str, prefix: str, timeout: float = 3.0) -> list[str]:
        self.s.reset_input_buffer()
        self.s.write((line + "\n").encode())
        out, buf, end = [], b"", time.monotonic() + timeout
        while time.monotonic() < end:
            buf += self.s.read(256)
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                text = raw.decode(errors="replace").strip()
                if text.startswith(prefix):
                    out.append(text)
            if out:
                break
        return out
