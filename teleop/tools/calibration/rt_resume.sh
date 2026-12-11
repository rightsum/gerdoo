#!/usr/bin/env bash
# Release the RT STOP latch and start teleopd again. The neck holds where it is when teleopd starts. Run on the robot.
set -euo pipefail
curl -s -X POST http://127.0.0.1:8080/api/vr/resume; echo
systemctl --user start teleopd
sleep 6
systemctl --user is-active teleopd
journalctl --user-unit=teleopd -n 20 --no-pager -o cat | grep "^teleopd" | tail -1
