#!/usr/bin/env bash
# Save one frame from a wrist camera: wrist_frame.sh left|right out.jpg. Run on the robot, with teleopd stopped
# (rt_pause.sh): while it runs it holds the wrist cameras.
# The wrist view is how a joint's sign is checked against the model (log 080: the floor planks turn one way or the
# other as the wrist rolls). Until robot-face's camera.py from this repo is deployed, the panel's arm_right stream
# is the LEFT wrist camera and arm_left the right one; WRIST_SWAPPED=1 corrects for that.
set -euo pipefail
side=$1; out=$2
name=arm_$side
if [ "${WRIST_SWAPPED:-0}" = 1 ]; then name=arm_$([ "$side" = left ] && echo right || echo left); fi
started=$(curl -s -X POST "http://127.0.0.1:8080/api/cameras/$name/start")
if echo "$started" | grep -q '"error":"'; then
  echo "$name: $started" >&2
  echo "(is teleopd running? it holds the wrist cameras: rt_pause.sh first)" >&2
  exit 1
fi
sleep 1.5
tmp=$(mktemp)
timeout 3 curl -s "http://127.0.0.1:8080/cameras/$name/stream.mjpg" > "$tmp" || true
python3 - "$tmp" "$out" <<'PY'
import sys
data = open(sys.argv[1], "rb").read()
a = data.find(b"\xff\xd8"); b = data.find(b"\xff\xd9", a)
if a < 0 or b < 0:
    sys.exit("no JPEG frame in the stream")
open(sys.argv[2], "wb").write(data[a:b + 2])
print(sys.argv[2])
PY
rm -f "$tmp"
