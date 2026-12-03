#!/usr/bin/env bash
# Puts teleopd and the realtime firmware sources on the Jetson. Does NOT flash, start or enable anything.
#   GERDOO_HOST=user@robot teleop/deploy/install_teleopd.sh --i-reassembled-the-robot
# The robot address comes from the environment so it never lands in the repo.
set -euo pipefail
[ "${1:-}" = "--i-reassembled-the-robot" ] || { echo "Refusing: run only once the robot is reassembled and on."; exit 2; }
: "${GERDOO_HOST:?set GERDOO_HOST=user@robot}"
HERE="$(cd "$(dirname "$0")/../.." && pwd)"
rsync -az --delete --exclude .venv --exclude __pycache__ --exclude 'quest-app/build' --exclude 'quest-app/addons' \
  --exclude 'quest-app/.godot' --exclude 'quest-app/android' "$HERE/teleop/" "$GERDOO_HOST:teleop/"
rsync -az --exclude build "$HERE/teensy_microros/" "$GERDOO_HOST:teensy_microros/"
ssh "$GERDOO_HOST" 'set -e
  cd ~/teleop/teleopd
  [ -d .venv ] || python3 -m venv --system-site-packages .venv    # system OpenCV (python3-opencv) for the Brio
  .venv/bin/pip install -q numpy pillow pyserial pyarrow pandas     # pyarrow + pandas: LeRobot datasets
  command -v ffmpeg >/dev/null || echo "Recording needs ffmpeg with libx264: sudo apt install ffmpeg"
  mkdir -p ~/.config/systemd/user
  cp ~/teleop/deploy/teleopd.service ~/.config/systemd/user/
  systemctl --user daemon-reload
  .venv/bin/python -m pytest -q 2>/dev/null | tail -1 || true'
cat <<'NEXT'
Installed, nothing started. Next, on the robot, with someone watching:
  1. Flash the realtime firmware:   cd ~/teensy_microros && make upload && make health
  2. Console: RT STATUS            (active=0 until teleopd sends frames)
  3. Neck ranges and calibration:  see teleop/README.md, "First session on the robot"
  4. Start:                        systemctl --user start teleopd    (arms off: --arms-robot none)
NEXT
