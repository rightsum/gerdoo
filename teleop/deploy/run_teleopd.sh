#!/usr/bin/env bash
# Started by teleopd.service: finds the Teensy's realtime port (Triple Serial, interface 04) and runs teleopd.
# TELEOP_DRIVE=1 (a systemd drop-in) lets the wheels run: needs DRIVE CAL on the Teensy and teleopd cal-drive.
# TELEOP_SPEED_CAP=20 (deg/s, a drop-in) slows the arm joints below the default 45 (a first powered test).
set -euo pipefail
PORT=$(ls /dev/serial/by-id/usb-Teensyduino_Triple_Serial_*-if04 2>/dev/null | head -n 1)
[ -n "$PORT" ] || { echo "no Teensy realtime port (flash the usb=serial3 firmware first)"; exit 1; }
cd "$HOME/teleop/teleopd"
exec .venv/bin/python -m teleopd serve --robot --teensy "$PORT" --arms-robot "${TELEOP_ARMS:-none}" --video real \
  --head-size "${TELEOP_HEAD_SIZE:-1920x1080}" --head-quality "${TELEOP_HEAD_QUALITY:-75}" ${TELEOP_DRIVE:+--drive} \
  ${TELEOP_SPEED_CAP:+--speed-cap "$TELEOP_SPEED_CAP"}
