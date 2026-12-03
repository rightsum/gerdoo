#!/usr/bin/env bash
# Headless GDScript tests. XR is off: there is no OpenXR runtime on the Mac and the loader would stall the run.
set -o pipefail
G="${GODOT:-$HOME/.local/share/gerdoo-tools/godot-4.7.2/Godot.app/Contents/MacOS/Godot}"
cd "$(dirname "$0")"
timeout 300 "$G" --headless --xr-mode off --path . --import >/dev/null 2>&1
timeout 300 "$G" --headless --xr-mode off --path . --script res://tests/run_tests.gd 2>&1 | grep -E '^(FAIL|SCRIPT ERROR|ERROR|[0-9]+ passed)'
