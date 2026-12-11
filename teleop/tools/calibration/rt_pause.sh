#!/usr/bin/env bash
# Stop teleopd and end realtime (RT STOP, latched): the robot-face panel's arm moves and the Teensy's console
# commands that move or reconfigure servos (NECK RANGE, CALIBRATE, MOVE) are refused while realtime runs.
# Every servo goes limp, so an arm held in the air drops: this refuses while an arm has torque, unless --force.
# Run on the robot. Undo with rt_resume.sh.
set -euo pipefail
API=http://127.0.0.1:8080/api
if [ "${1:-}" != "--force" ]; then
  for arm in right left; do
    if curl -s "$API/arm/$arm" | grep -q '"torque":true'; then
      echo "the $arm arm has torque on (held): fold it onto its rest first, or support it and pass --force" >&2
      exit 2
    fi
  done
fi
systemctl --user stop teleopd
curl -s -X POST "$API/vr/stop"; echo
echo "teleopd stopped, realtime ended, everything limp. rt_resume.sh brings it back."
