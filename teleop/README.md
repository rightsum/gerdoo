# Gerdoo VR teleoperation (Meta Quest 3S)

A native Quest 3S app (`quest-app/`, Godot 4.7 + OpenXR) talks straight to `teleopd` (`teleopd/`, Python) over the
home network. `teleopd` does the mapping, IK, safety modes, drive assist and (later) recording; the app draws the
head camera pinned in the room, the HUD and the menu, and sends head and controller poses at headset rate.

Design: [`docs/superpowers/specs/2026-12-03-vr-teleop-quest-native-design.md`](../docs/superpowers/specs/2026-12-03-vr-teleop-quest-native-design.md).
Plans: `docs/superpowers/plans/2026-12-03-vr-teleop-*.md`.

**State:** phases 1–6 are written and tested: the app and a simulated Gerdoo, the realtime Teensy link with the
neck and head video, arm calibration and the real arms, the wheels with the ultrasonic stop on the Teensy, the
real LiDAR, recording LeRobot datasets, the web panel's controls in the headset's menu, pairing with a code on
the robot's touchscreen, a hold-to-stop on that screen, the battery mode, and latency logging. Nothing has been flashed or deployed. `teleopd serve --sim` runs the robot in the web demo's room
(`sim_room.json`); `teleopd serve --robot` drives the real one.

## Setup on the Mac

```bash
# Python service
python3 -m venv teleop/teleopd/.venv
teleop/teleopd/.venv/bin/pip install numpy pillow trimesh pytest pyserial pyarrow pandas cryptography   # + ffmpeg on PATH
cd teleop/teleopd && .venv/bin/python -m pytest -q          # 183 tests

# Godot 4.7.2 + export templates + the OpenXR vendors addon 5.2.0 (downloads to ~/.local/share/gerdoo-tools)
teleop/tools/install_godot_deps.sh
teleop/quest-app/run_tests.sh                                  # GDScript tests, headless, XR off
```

Godot's editor settings need a JDK 17 (`/opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home`) and the
Android SDK (`~/Library/Android/sdk`); the debug keystore is Godot's own.

Regenerate the robot rig and meshes after the URDF changes: `teleop/teleopd/.venv/bin/python teleop/tools/build_robot_assets.py`.
Regenerate the cross-language test fixtures after a protocol change: `cd teleop/teleopd && .venv/bin/python -m teleopd fixtures`.

## Run the sim and pair the headset

```bash
cd teleop/teleopd
.venv/bin/python -m teleopd serve --sim                  # udp/47100; --arms right, --video test, --sim-battery low --sim-battery-after-s 30
.venv/bin/python -m teleopd pair --host <this Mac's IP> --out pair.cfg
adb push pair.cfg /data/local/tmp/pair.cfg
adb shell run-as org.gerdoo.teleop sh -c 'cp /data/local/tmp/pair.cfg files/pair.cfg'
adb shell rm /data/local/tmp/pair.cfg               # then delete the local pair.cfg too
adb shell am force-stop org.gerdoo.teleop           # the app reads pair.cfg at start
```

The app reads `user://pair.cfg`, which on the Quest is its internal storage (`/data/data/org.gerdoo.teleop/files`),
reachable only through `run-as` on a debug build. A push to `/sdcard/Android/data/…/files` lands where the app never
looks (2026-12-07: the headset kept using an old pairing and showed "no link"). The pairing key lives in
`~/.config/gerdoo/teleop_key` (mode 600) and in the app's private files. Never commit `pair.cfg` (it is git-ignored).

**Pairing without a cable (phase 6):** an app with no `pair.cfg` looks for Gerdoo on the network by itself and
shows the robot's address and **this headset's 4-digit number**. The robot's touchscreen says "A VR headset wants
to pair": **tap it** (nothing on the network can make a code appear by itself), and it shows a 6-digit code for
2 minutes; type it on the headset's keypad. The key then travels encrypted to a key the headset made for this
pairing, and both sides check it with the code. Afterwards the touchscreen says "Headset 1234 paired": **the
number must match the one in the headset.** If it does not, someone else paired: make a new
`~/.config/gerdoo/teleop_key`, restart teleopd and pair again. Five wrong codes stop pairing until the next tap; a
used or expired code is gone. Without the touchscreen (the simulator, or `--no-screen`) a code appears on the
headset's request and teleopd prints it. The `adb push pair.cfg` route above still works.

## Build and install the app

```bash
cd teleop/quest-app
~/.local/share/gerdoo-tools/godot-4.7.2/Godot.app/Contents/MacOS/Godot --headless --path . --export-debug "Quest" build/gerdoo-teleop.apk
adb install -r build/gerdoo-teleop.apk     # Quest: Developer mode on, USB cable, "Allow USB debugging" in the headset
```

Launch it from Library › Unknown sources.

## Desktop preview (no headset)

The app runs on the Mac with XR off; scripted input checks the flows and saves a screenshot:

```bash
G=~/.local/share/gerdoo-tools/godot-4.7.2/Godot.app/Contents/MacOS/Godot
$G --xr-mode off --path teleop/quest-app --resolution 1600x900 -- \
   --screenshot=/tmp/shot.png --after=14 --press=a@2,x@3 --auto-rings --squeeze=r:0.6@11 --look=0
```

`--press=name@t` (x y a b l_click r_click l_trig r_trig), `--stick=ry:1.0@2-9`, `--squeeze=r:0.6@11`,
`--auto-rings` (hands follow the rings), `--look=deg` (turn the view). The pair file for the desktop app is
`~/Library/Application Support/Godot/app_userdata/Gerdoo Teleop/pair.cfg` (host 127.0.0.1).

## First session on the robot (phase 2: neck and head video)

Someone watches the robot the whole time. Arms stay off (`--arms-robot none`).

1. Install from the Mac: `GERDOO_HOST=user@robot teleop/deploy/install_teleopd.sh --i-reassembled-the-robot`.
2. On the robot: `cd ~/teensy_microros && make upload && make health`. The firmware is now Triple Serial
   (console `-if00`, micro-ROS `-if02`, realtime `-if04`); restart `micro-ros-agent` after flashing.
3. Neck ranges (torque off, the neck moved by hand): read each servo with `BUS POS 21` / `BUS POS 22` at straight
   ahead and level, then at each limit (pan ±43°: further left the head cable is at risk, log 074; tilt −15° and +30°). Display = reading mod 4096. `NECK RANGE`
   needs lo ≤ hi, so the reading must not wrap (4095 → 0) inside the travel: if straight ahead or level reads far
   from 2048, hold it there and run `NECK CENTER pan` (or `tilt`) first, which rewrites the servo's offset so the
   held pose reads 2048 (on the robot, 2026-12-07: pan 4047 → 2049). Store:
   `NECK RANGE pan <lo> <hi>` and `NECK RANGE tilt <lo> <hi>`.
4. Sign: turn the neck to the **robot's** left by hand (your right when you face it); if the pan reading goes up,
   the pan sign is +1. Tilt up: same for tilt. Check in the headset and flip a sign with `cal-set` if a direction
   is reversed (2026-12-07: pan ended at −1, tilt at +1, after one wrong flip of tilt).
5. Calibration for teleopd:
   `~/teleop/teleopd/.venv/bin/python -m teleopd cal-set neck_pan --id 21 --center <ahead> --sign <±1> --lo <lo> --hi <hi>`
   and the same for `neck_tilt --id 22` (center = level).
6. `systemctl --user start teleopd`; in the headset press A: the neck follows the head; the Brio picture is pinned
   where the neck pointed. `RT STATUS` on the console shows frames and the loop's longest pass.
7. Stop: `RT STOP` on the console turns torque off and latches until `RT RESUME`.

`serve --robot` waits up to 3 s (`--ready-timeout`) for the Teensy's first STATE and exits if none comes. After a
robot link loss every group holds where it is (it is never switched off) until the operator presses X (arms) or
A (neck) with the link back.

## Arms on the robot (phase 3)

Right arm first; someone stands by the robot's touchscreen / console, ready to `RT STOP`.

1. Ranges: with the control panel, run **Calibrate** on every joint of the arm, gripper included (log 028: move each
   joint from end stop to end stop; the middle then reads 2048 and the limits are stored on the Teensy).
2. Signs: for each joint, move it by hand toward the URDF's positive direction (the simulator's slider shows which
   way that is) and note whether the reading (`ARM R STATE`) goes up (+) or down (−).
3. Fold the arm by hand into its resting fold, then
   `~/teleop/teleopd/.venv/bin/python -m teleopd cal-arm --side R --signs +,-,+,+,-,+,+,+ --console /dev/serial/by-id/...-if00`.
   It refuses a joint that did not answer, one the panel's Calibrate never ran on, or a range not centred on 2048,
   and it does not write the file while any joint's span reads `MISMATCH` (wrong end stop, or the hand did not reach
   it): recalibrate that joint, or pass `--accept-mismatch` once you have checked it. The span check cannot see a
   wrong sign: each joint's `now` should be near its `folded` angle; one far off, often with the opposite sign, has
   its sign wrong.
4. Stop teleopd first (`systemctl --user stop teleopd`: the realtime port opens for one program at a time), then
   `~/teleop/teleopd/.venv/bin/python -m teleopd watch --teensy /dev/serial/by-id/...-if04`. Move each joint by hand
   toward its URDF-positive direction: its angle must go up. A line ending in `[torque on: ...]` means the Teensy is
   holding that arm (from an earlier session): `RT STOP` then `RT RESUME` on the console lets it go limp.
5. Check the collision model against the real arm, motors off: `~/teleop/teleopd/.venv/bin/python -m teleopd
   collision-check --side R` prints the closest parts twice a second; move the elbow and gripper toward the body by
   hand, and where the real gap is about 2 cm it should say about 2 cm.
6. Turn the arm on with a systemd drop-in (a variable on the `systemctl` command line never reaches the service):
   `printf '[Service]\nEnvironment=TELEOP_ARMS=right\n' > ~/.config/systemd/user/teleopd.service.d/arms.conf`, then
   `systemctl --user daemon-reload && systemctl --user restart teleopd` (or `serve --robot --arms-robot right`). The
   joint speed is capped at 45°/s (`--speed-cap`), strength 60 %, grip force 40 %. The first pill in the headset says
   **Robot**. Every moving command goes through the collision guard (log 078): 2 cm from the body, head and other
   arm, 1 cm within one arm; a stop shows as a note, `Arm stopped: ...`.
7. X unfolds the arm along a planned path out of its rest (log 079). The arm holds still for about a second while the
   path is planned, then moves. `No clear way to READY for the right arm` means no path was found; the arm stays
   where it is. Then rings, hold still, slow ramp: the arm follows. Fold (the menu, or X while the arms are out)
   goes back onto the rest along a planned path and then goes limp. A fold that finds no way back holds and tries
   again every 5 s, and after 60 s lets go (`Fold stuck ...`). Left stick press holds everything; `RT STOP` on the
   console makes everything limp.
8. Then the left arm the same way, and `TELEOP_ARMS=both`.

Calibration by picture (signs and centres), the gripper sweep, the neck's range, and how the collision guard and
the planner work: [tools/calibration/README.md](tools/calibration/README.md).

The collision model is built from the rig's meshes: after `build_robot_assets.py`, run
`teleop/teleopd/.venv/bin/python teleop/tools/build_collision_model.py` (dev extras: trimesh, scipy).

## Wheels on the robot (phase 4)

The wheels only turn in realtime mode with `serve --robot --drive`, a stored counts-per-turn on the Teensy and a
drive calibration in teleopd; otherwise the bridges stay off. **First drive with the robot on blocks, wheels off the
ground.**

1. Counts per wheel turn: put a tape mark on each wheel. On the console `ENC ZERO`, turn one wheel forward by hand
   exactly ten turns, `ENC`; counts per turn = |reading| / 10 (do both wheels, they should agree within a few counts).
2. Directions, per wheel: turning it forward by hand must make its `ENC` reading go **up**, and `MOTOR L 15 500`
   (then `MOTOR R 15 500`) must turn it **forward**. If only one of the two is reversed, swap that motor's two leads
   at its IBT-2 output; if both are, set that wheel's `WHEEL_DIR` to −1 in `rt_link.ino`. Never drive with them
   disagreeing: the speed loop would push the wheel to its duty cap.
3. Store: `DRIVE CAL <counts>` on the console (EEPROM; `DRIVE CAL` alone shows it), and in teleopd
   `teleopd cal-drive --counts <counts> --dir-l <WHEEL_DIR L> --dir-r <WHEEL_DIR R>`.
4. On blocks: `serve --robot --drive`, right stick gently: both wheels forward, then back; left stick: they
   turn opposite ways. The headset's drive card shows the measured speed. Hold a hand 10 cm in front of the front
   ultrasonics while driving forward: the wheels stop (15 cm stop on the Teensy), reverse still works.
5. The real LiDAR: `rplidar.service` runs `scan_bridge.py`, which also sends every scan to teleopd on udp/47120
   (`--lidar-port`, `-1` for none). If the scan in the headset is rotated, set `--lidar-offset <deg>` (CCW from
   forward to the LiDAR's zero).

Gears (right squeeze click: 1 › 2 › 3 › 1, or Menu › Drive; every session starts in gear 1): 0.20 m/s and
0.8 rad/s, 0.33 m/s and 1.2 rad/s, 0.45 m/s and 1.6 rad/s (`GEARS` in `teleopd/config.py`). The firmware caps
450 mm/s, 1600 mrad/s, 0.5 m/s², duty ≤ 95 % (at the old 40 % the 36GP-555 motors topped out near 0.2 m/s, below
the old 0.30 m/s target). The stop line moves out with speed: 15 cm + 0.3 s of travel (15 cm creeping, 24 cm at
0.30 m/s, 28.5 cm at 0.45 m/s). A sonar pair silent for 150 ms caps that direction at 5 cm/s instead of trusting
it, and a reading inside the stop line keeps blocking until a fresh one says otherwise; a watchdog
hold stops the wheels at once, and so does a stalled loop (a 30 ms timer cuts the bridges). `MOTOR STOP` on the
console during a session latches the wheels off, and a wheel that sits at the duty cap without turning (dead
encoder, stall, reversed wiring) trips them off; both last until `RT STOP`, `RT RESUME`. `ENC ZERO` and `PINTEST`
are refused during a session.

## Recording (phase 5)

Every session can become training data in the **LeRobot dataset v3.0** format (30 fps).

- **B** starts an episode (a red `REC m:ss` pill); **B** again stops it, then point at **Save episode** or
  **Discard** under the view and pull the trigger. An episode also stops when the headset or the robot link goes,
  and at 5 minutes; a stopped episode survives a teleopd restart and is offered again.
- The task: Menu › Recording lists the tasks from `~/.config/gerdoo/tasks.txt` on the robot (one per line, `#`
  for comments); pick one before pressing B. Without the file the task is "Gerdoo teleoperation".
- What is stored per frame: `observation.state` and `action` (20 values each: left arm 7 joints, left gripper
  0–1, right arm, right gripper, neck pan and tilt, base speed and turn rate; the action is what teleopd commanded),
  `ee_pose` (both grippers' positions and orientations from forward kinematics), `frame_repeat` (1 where a camera
  had no new picture), and one video per camera (`observation.images.head`, `.left_wrist`, `.right_wrist`, h264).
- Where: `~/gerdoo-data/lerobot/gerdoo-robot/` on the robot (`--record-root`, `--dataset`; the simulator writes
  `gerdoo-sim`). Recording is refused under 2 GB free. `--no-record` turns B off.
- Copy to the Mac and load:

```bash
rsync -a user@robot:gerdoo-data/lerobot/ ~/gerdoo-data/lerobot/
# with lerobot installed (Python >= 3.12):
python -c "from lerobot.datasets.lerobot_dataset import LeRobotDataset as D; d = D('local/gerdoo-robot', root='$HOME/gerdoo-data/lerobot/gerdoo-robot'); print(len(d), d.meta.total_episodes)"
```

A dataset keeps one camera set: recording with other cameras (say, the wrist cameras unplugged) needs another
`--dataset` name. The writer is our own (`teleopd/lerobot_writer.py`, pyarrow + ffmpeg) because lerobot needs
Python 3.12 and torch; it was checked against lerobot 0.7.0's loader.

## Menu: the web panel's controls (phase 6)

Menu › Face & mood, Lights, Reactor screen, Voice, Audio and Battery show what the robot-face panel shows and
change it: teleopd talks to the panel's backend on the robot itself (`127.0.0.1:8080`, `--panel-url`,
`--no-panel`), so the headset never needs the panel password. Pages refresh every 2 s and say "Waiting for the
robot's panel service" when the backend does not answer. In the simulator the panel is off unless `--panel-url`
points at a running robot-face.

## Stop on the robot (phase 6)

While someone drives Gerdoo from the headset, the touchscreen shows a red round button. **Press and hold it for
1.5 s**: the Teensy turns every servo off and latches (`RT STOP`), the wheels stop, VR control ends and the headset
shows "Stopped on the robot". The same button then says "Hold to release": holding it releases the Teensy
(`RT RESUME`; if the Teensy does not answer, the stop stays on the screen); the operator presses X (arms) or A
(neck) to start again. It works when teleopd is down too (the panel sends `RT STOP` to the Teensy itself), and a
teleopd that starts while the Teensy is latched starts stopped and waits for the release.

## Battery (phase 6)

teleopd reads the battery bridge's `/tmp/battery_status.json`: the motor pack's percent for the pill, and the
battery-rules mode (`policy.mode`) for the rules in the design: `low` warns and folds after 60 s, `charging_in_place`
keeps the sticks off, `charging_locked` and `stranded` move nothing. A missing or stale (60 s) file means "unknown":
motion allowed, as the battery design says.

## Latency (phase 6)

teleopd prints a line every 10 s: the gaps between control packets from the headset, how late its own 100 Hz tick
ran, and the round trip to the Teensy (a TARGETS frame to the STATE that echoes it). The headset's pills show its
own round trip. Targets (spec 6.12): controller to servo command ≤ 30 ms; head camera glass-to-glass ≤ 100 ms;
the neck catches a 30° head turn in about 0.25 s.

- **Glass to glass:** show a millisecond clock on a screen next to the robot's head camera; film, with one phone
  at 240 fps, the clock and the headset's lens together (the headset showing the head camera). The difference
  between the clock and its picture in the lens is the glass-to-glass time; take the median of ten readings.
- **Neck catch-up:** `serve --robot --latency-csv /tmp/neck.csv`, press A, turn your head 30° quickly and hold;
  the CSV has `t, head_pan_target, neck_pan` every 10 ms: the time from the target's step to the neck reaching
  90 % of it.
- H.264 video is not built: the JPEG path stays unless glass-to-glass misses 100 ms.

## Controls

| Input | Left hand | Right hand |
|---|---|---|
| X / A | arms mode on / off | neck-follow on / off |
| Y / B | menu | record: start / stop an episode |
| Stick | turn | drive forward / back |
| Stick press | emergency hold | recentre the view |
| Squeeze | unused | gear: click 1 › 2 › 3 › 1 (HUD shows G1–G3, N buzzes for gear N) |
| Trigger | left gripper: hold = closed, release = open | right gripper the same; on a menu panel it clicks there instead |

Nothing moves until a button is pressed; neck-follow is off when the app connects.

## Checklist for the first session in the headset (phase 1, sim)

- [ ] The app connects (the status label disappears) and the pills show the link time in ms.
- [ ] A: the neck follows the head; fast head turns feel instant and the picture settles.
- [ ] X: arms unfold, rings appear near chest height; matching both rings and holding still starts the ramp; then the
      arms follow the hands; holding a trigger closes its gripper fully, releasing opens it; wrist views show side by side.
- [ ] Recentre (right stick press) during follow: no jump. Menu › Arms › scale change during follow: no jump.
- [ ] Left stick press: emergency hold. Headset off: hold; back within 2 min, X: rings again. Wait 2 min: arms fold.
- [ ] Drive at the crate: amber, red, buzz, beeps, stop at the stop line (15 cm creeping, further at speed);
      reversing works.
- [ ] Right squeeze click: G1 › G2 › G3 › G1 on the drive card, N buzzes; the drive cap follows the gear; Menu ›
      Drive sets a gear; reconnecting starts in G1.
- [ ] Note the round-trip time shown in the pills on 5 GHz (target ≤ 30 ms).

## Layout

```
teleop/
  teleopd/          Python service: mapping, IK, modes, drive assist, protocol, sim robot, server, CLI
  quest-app/        Godot app: net/ (protocol, link, video), xr/ (input, head patch, pointer), hud/, robot/, sim/
  tools/            rig + mesh builder, Godot deps installer
  fixtures/         golden packets shared by the Python and GDScript tests
  sim_room.json     the web demo's room in ROS axes
```
