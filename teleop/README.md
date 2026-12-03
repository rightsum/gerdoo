# Gerdoo VR teleoperation (Meta Quest 3S)

A native Quest 3S app (`quest-app/`, Godot 4.7 + OpenXR) talks straight to `teleopd` (`teleopd/`, Python) over the
home network. `teleopd` does the mapping, IK, safety modes, drive assist and (later) recording; the app draws the
head camera pinned in the room, the HUD and the menu, and sends head and controller poses at headset rate.

Design: [`docs/superpowers/specs/2026-12-03-vr-teleop-quest-native-design.md`](../docs/superpowers/specs/2026-12-03-vr-teleop-quest-native-design.md).
Plans: `docs/superpowers/plans/2026-12-03-vr-teleop-*.md`.

**State:** phase 1 (the app + a simulated Gerdoo) and phase 2 (the realtime Teensy link, the STS3215 neck in it, real
head video) are written and tested; nothing has been flashed or deployed. `teleopd serve --sim` runs the robot in the
web demo's room (`sim_room.json`); `teleopd serve --robot` drives the real one (arms off until phase 3).

## Setup on the Mac

```bash
# Python service
python3 -m venv teleop/teleopd/.venv
teleop/teleopd/.venv/bin/pip install numpy pillow trimesh pytest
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
adb push pair.cfg /sdcard/Android/data/org.gerdoo.teleop/files/pair.cfg   # then delete the local pair.cfg
```

The pairing key lives in `~/.config/gerdoo/teleop_key` (mode 600) and in the app's private files. Never commit
`pair.cfg` (it is git-ignored).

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
   ahead and level, then at each limit (pan ±90°, tilt −15° and +30°). Display = reading mod 4096. Store:
   `NECK RANGE pan <lo> <hi>` and `NECK RANGE tilt <lo> <hi>`.
4. Sign: turn the neck left by hand; if the pan reading goes up, the pan sign is +1. Tilt up: same for tilt.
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
3. `~/teleop/teleopd/.venv/bin/python -m teleopd cal-arm --side R --signs +,-,+,+,-,+,+,+ --console /dev/serial/by-id/...-if00`
   prints every joint's span against the URDF. Fix any `MISMATCH` (wrong end stop, wrong sign) before going on.
4. `teleopd watch --teensy /dev/serial/by-id/...-if04` with torque off: move the arm by hand and check the angles and
   the gripper tip against the twin in the headset (or the simulator).
5. `TELEOP_ARMS=right systemctl --user restart teleopd` (or `serve --robot --arms-robot right`). The joint speed is
   capped at 45°/s (`--speed-cap`), strength 60 %, grip force 40 %. The first pill in the headset says **Robot**.
6. X, rings, hold still, slow ramp: the arm follows. Left stick press holds everything; `RT STOP` on the console
   makes everything limp.
7. Then the left arm the same way, and `--arms-robot both`.

## Controls

| Input | Left hand | Right hand |
|---|---|---|
| X / A | arms mode on / off | neck-follow on / off |
| Y / B | menu | record (phase 5) |
| Stick | turn | drive forward / back |
| Stick press | emergency hold | recentre the view |
| Squeeze | left gripper, proportional | right gripper, proportional |
| Trigger | select in menus | select in menus (pointer) |

Nothing moves until a button is pressed; neck-follow is off when the app connects.

## Checklist for the first session in the headset (phase 1, sim)

- [ ] The app connects (the status label disappears) and the pills show the link time in ms.
- [ ] A: the neck follows the head; fast head turns feel instant and the picture settles.
- [ ] X: arms unfold, rings appear near chest height; matching both rings and holding still starts the ramp; then the
      arms follow the hands; squeeze closes the grippers proportionally; wrist views show side by side.
- [ ] Recentre (right stick press) during follow: no jump. Menu › Arms › scale change during follow: no jump.
- [ ] Left stick press: emergency hold. Headset off: hold; back within 2 min, X: rings again. Wait 2 min: arms fold.
- [ ] Drive at the crate: amber, red, buzz, beeps, stop at 15 cm; reversing works.
- [ ] Menu settings apply (the drive cap changes with Max speed).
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
