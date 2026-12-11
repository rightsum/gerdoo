"""Send one console command to the Teensy through robot-face's console module and print the reply.

Runs on the robot. robot-face opens the console port per command, so this can run while it is up; realtime must be
ended (rt_pause.sh) for commands that move or reconfigure servos.

  python3 teensy_cmd.py "NECK RANGE tilt 745 1333"
  python3 teensy_cmd.py "RT STATUS" --expect "RT active="
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / "robot-face"))
import teensy  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("command")
ap.add_argument("--expect", help="the reply starts with this (default: the command's first two words)")
ap.add_argument("--timeout", type=float, default=3.0)
a = ap.parse_args()
prefix = a.expect or " ".join(a.command.split()[:2])
reply = teensy.send(a.command, lambda line: line.startswith(prefix), timeout=a.timeout)
print(reply if reply is not None else f"no reply starting with {prefix!r} within {a.timeout:g} s")
sys.exit(0 if reply is not None and "refused" not in reply else 1)
