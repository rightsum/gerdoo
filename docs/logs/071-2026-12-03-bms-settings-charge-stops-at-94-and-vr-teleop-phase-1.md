# 071 — BMS settings final, why the charge stops at 94 %, and VR teleoperation from a Quest 3S (design + phase 1 in the simulator)

| | |
|---|---|
| **Date** | 2026-12-03 |
| **Type** | Bring-up + design decision + build |
| **Status** | ✅ BMS settings set in the app and verified read-only over Bluetooth · ✅ "Stops at 94 %" explained (charger, not BMS) · ✅ Teaser v2 rendered · ✅ VR teleop design approved · ✅ Phase 1 built and tested in the simulator · ✅ Phases 2–6 written and tested (code only, nothing flashed) · ⏳ In-headset run waits for "Allow USB debugging" on the Quest · ⏳ Robot bring-up after reassembly |
| **Severity** | Low |

---

Follows [070](070-2026-12-02-bms-over-bluetooth-fuse-box-wired-first-charge.md).

## 1. The morning charge and the final BMS settings

- Plugged in about 08:25. The IP2365 held the cells at 4.12–4.13 V with about 1.1 A still flowing (constant-voltage
  phase); unplugged by 10:17. At rest the cells read 4.113 / 4.116 / 4.114 V.
- The user set the BMS in the Daly app; every value was read back over Bluetooth with read-only Modbus (function 03,
  no password sent, no writes). Final values:

| Setting | Alarm | Cutoff |
|---|---|---|
| Capacity / type / strings / temperature probes | 8.0 Ah, NCM, 3S, 2 | |
| Cell over / under voltage | 4.15 / 2.80 V | 4.25 / 2.70 V |
| Pack over / under voltage | 12.4 / 8.5 V | **12.7** (the user's choice) / 8.2 V |
| Charge / discharge current | 4 / 24 A | 5 / 30 A |
| Charge temperature | 5–35 °C | 0–45 °C |
| Discharge temperature | −15–55 °C | −20–60 °C |
| Cell difference | 500 mV | 300 mV |
| Balancing | starts at 3900 mV, difference 50 mV | |

- **Register map of the settings block** (K-series, confirmed against the NovaPrime18 Daly BLE web app's research):
  0x80 capacity (0.1 Ah) · 0x81 cell reference voltage (mV, used for the SOC estimate) · 0x82 type (1 = NCM) ·
  0x83 strings · 0x86 NTC count · 0x8A sleep (s) · 0x8B/0x8C cell OV alarm/cutoff (mV) · 0x8D/0x8E cell UV ·
  0x8F/0x90 pack OV (0.1 V) · 0x91/0x92 pack UV · 0x93/0x94 charge over-current, stored 30000 − 10·A ·
  0x95/0x96 discharge over-current, stored 30000 + 10·A · 0x97–0x9E temperatures (°C + 40) · 0x9F/0xA0 cell
  difference (mV) · 0xA1/0xA2 temperature difference · 0xA3/0xA4 balance start / difference · 0xA5/0xA6 charge /
  discharge MOS switches · 0xA7 the SOC the app sets (0.1 %) · 0xA8 fan-on temperature. Live data: register 58 holds
  the level-1 alarm bits (an earlier "not alarms" reading was wrong). On this unit the current is **positive while
  charging**. The 0 % / 100 % calibration points in the app are not stored by this firmware.
- **Takeaway for the battery-rules design:** the BMS calls the pack full at about 4.125 V per cell under current, so
  the backup "full" rule must use max cell ≥ 4.10 V, not 4.15 V.

## 2. "It stopped charging at 94 %"

Not the BMS: charge MOS on, no alarms, 12.28 V, cells 4.095 V, 26 °C. The IP2365 on its 3S pad puts out **12.4 V**
open-circuit (log 070), which is 4.13 V per cell; it charges to that, tapers and stops. Resting at about 4.10 V, a
Samsung 40T is 90–94 % full, so the app's 94 % is honest. Plugging in again does nothing until the pack drops further.
Good for cycle life (roughly twice the cycles of 4.2 V), at a cost of about 0.5 Ah of 8 Ah, and it stays under the
12.4 V pack warning.

## 3. Teaser v2

Rebuilt from the real Fusion parts (388 bodies exported read-only) and rendered: 64.4 s, 1080p30. Arms credited to
ElRobot by NormaCore. The user's notes drove it: real design, camera on each hand, "built for training VLA / VLM",
up to 300 g, the reactor heart, no hands overhead, servo specs, battery, Jetson, mic ring, neck, touchscreen, VR.

## 4. VR teleoperation: the design

The user wants to drive Gerdoo from a Meta Quest 3S: the head camera fills the view and the neck follows the head;
X starts arms mode (match two rings, then the arms follow the hands; squeeze = proportional grip); the sticks drive;
warnings from the ultrasonics and the LiDAR while moving; menus on the left; record training data from day one; the
web control panel is retired afterwards. Responsiveness first: the user chose a **native app with a direct link**
over a browser page. Mockup in Claude Design; design in
`docs/superpowers/specs/2026-12-03-vr-teleop-quest-native-design.md` (approved). Research that shaped it: the
NimbRo / ANA Avatar XPRIZE trick (draw each camera frame where the neck pointed when it was taken, so head turns are
instant), Reachy 2 and LeRobot's engage safety (match a start pose, slow ramp, never jump), XLeRobot (closest
project: Quest + Feetech arms + mobile base, no head tracking).

The user's answers on safety: unattended hold 2 min (or a servo at 60 °C) then fold and go limp; battery `low` mid-
session: warn, 60 s, fold; arms always follow while X is on; nothing deployed to the robot until it is reassembled.

## 5. Phase 1: the app and a simulated Gerdoo

Built on branch `feat/vr-teleop` (local commits only), plan
`docs/superpowers/plans/2026-12-03-vr-teleop-phase1-app-and-sim.md`:

- `teleop/teleopd` (Python): rig and FK from the URDF, IK (damped least squares with an analytic Jacobian and the
  teaser's elbow cap), neck/arm/grip/drive mapping, the mode state machine (engage, holds, emergency, battery),
  drive assist, an authenticated UDP protocol (HMAC, server nonces, one session at a time), a simulated robot in the
  web demo's room (sonar and LiDAR traced through it), the 100 Hz server and a CLI.
- `teleop/quest-app` (Godot 4.7.2 + OpenXR, Meta vendor plugin 5.2.0): link, input, the pinned head patch, the sim
  cameras (the room and the full-size robot rendered from the head and wrist cameras), the robot twin, the HUD from
  the mockup (pills, notifications, menu list, neck/drive/arms cards, LiDAR strip, hints), arms mode (rings with
  hints, stepper, wrist views with grip meters), driving warnings (edge glow, banner, top-down view, beeps, buzz),
  the menu with a laser pointer and settings sync.
- Verified: 108 Python tests, 43 GDScript tests (headless), golden packets byte-equal across the two languages,
  FK equal to 1 mm, and desktop runs of the app against the sim (screenshots of look mode, matching, following,
  driving into a wall, the menu). The APK builds headless (94 MB debug).

### Wrong turns

- Godot tests hung after OpenXR found no runtime on the Mac: run them with `--xr-mode off` (`run_tests.sh`).
- The app sent nothing: exported node references in a hand-written `.tscn` need `node_paths=PackedStringArray(...)`
  on the node header, otherwise they load as null. Found with the desktop screenshot mode.
- HUD panels laid out at twice their size: anchors picked up the Mac's HiDPI scale; explicit pixel sizes fixed it.
- IK reached only 53 % of random full poses from one far seed (local minima, joint limits), 98 % warm-started.
  Teleop always warm-starts; the engage pose is solved from the folded pose and is reachable.
- The rings sat at the operator's chin, because the robot's grippers at ready are only 18 cm ahead of its camera:
  the rings now carry a comfort offset (15 cm forward, 15 cm down). The mapping is relative, so only the starting
  hand position moves.

### Findings for the user

- With the neck's −15° tilt limit, the head camera cannot see the grippers in the ready pose (about 50° below its
  horizon); manipulation relies on the wrist cameras. More tilt range or a ready pose further forward would fix it.
- The Quest shows up on USB but "unauthorized": accept "Allow USB debugging" in the headset to install the app.

## 6. Phase 2 (code only, nothing flashed)

- **Firmware realtime link** (`teensy_microros/rt_link.ino`, `src/rt/*.h`): Triple Serial, TARGETS / STATE frames
  (COBS + CRC-16) on `SerialUSB2`, one SYNC_WRITE and one SYNC_READ per 10 ms for all 18 servos, range clamps and a
  60-step-per-tick limit (seam-aware), a 200 ms watchdog that holds (goals captured once, never limp), console motion
  commands refused while it runs, `RT STOP` (torque off, latched) / `RT RESUME` / `RT STATUS`, `NECK RANGE`. The
  pure modules have host tests (16, clang on the Mac); the sketch compiles with arduino-cli (Teensy core 1.62.0,
  micro_ros_arduino 2.0.8-humble, with that library's documented Teensy link patch on the Mac).
- **teleopd on the real robot:** `RealRobot` over the link (tested against `FakeTeensy`, an emulation of the
  firmware), joint calibration in `~/.config/gerdoo/joint_cal.json`, start in HOLD when the arms report torque (a
  restarted teleopd never drops them), robot link loss = HOLD, torque masked after a link loss until X or A,
  Brio MJPEG pass-through tagged with the neck angle at capture. `serve --robot`, `cal-set`, a deploy script that
  refuses to run without `--i-reassembled-the-robot`.
- **Phase 1 review fixes** (a fresh reviewer read the whole branch): neck-follow reset on every new headset session,
  retired sessions can't come back, a dedicated "Fold now", X only with the headset on, IMU-only controller poses
  and the Quest's system recentre treated as tracking loss, one JPEG decode in flight per camera (the old path
  leaked every frame), video resets after a teleopd restart and dims when stale.

### Phase 2 review and fixes

A fresh reviewer read the phase 2 branch and said "not to be flashed as is": a USB gap just over 100 ms or a teleopd
restart made the robot go limp, and a hold pose captured from a missed servo reply could swing a servo at full speed.
Fixed, each with a test that failed first:

- **Keep bits** in TARGETS (one per group: right arm, left arm, neck): "change nothing, hold where you are". teleopd
  sends keep before it has seen the Teensy's first STATE, for groups masked after a link loss, and for groups the
  Teensy reports torqued that this teleopd never asked for. The firmware never switches off a group the host never
  switched on (console torque is held, not dropped). The decision is one pure function (`src/rt/rt_logic.h`) with
  host tests, and the Python stand-in for the Teensy now runs the same rule.
- Holds are captured from the last good reading and approached at most 60 steps a tick; joints without a stored
  range only ever hold. Known ranges clamp linearly (never round the back of the range).
- `serve --robot` waits for the first STATE before starting, so a restarted teleopd finds held arms and starts in
  HOLD. X re-arms the arms and A the neck, only with the link up. A held neck keeps one target instead of chasing its
  own sag. `ARM x TORQUE OFF` on the console now stops everything during realtime; `RT STOP` switches all servos off
  with one broadcast.
- Python 183 tests, host C++ 29, Godot 48; the firmware compiles. Nothing flashed.

## 7. Phase 3 (code only)

- `cal-arm` turns an arm's stored end-stop ranges (`ARM <side> STATE`) and the person's per-joint signs into the
  radians calibration, checking each joint's span against the URDF; `watch` streams measured angles and the gripper
  tip with torque never requested; the wrist cameras stream at up to 15 fps each; the real robot's arm joints are
  capped at 45°/s whatever the menu says; the headset's first pill says Simulator or Robot.
- A wrong turn in my own bookkeeping: one task's test command piped pytest through `tail`, so a failing run was
  recorded as complete. Caught on reading the output, corrected, and the remaining records use the plain command.

## 8. Phase 4 (code only): wheels, the ultrasonic stop on the Teensy, odometry, the real LiDAR

- **Firmware** (`src/rt/drive.h`, host-tested; wired in `rt_link.ino`): diff-drive kinematics from the URDF (wheel
  radius 33.15 mm, track 291.3 mm), a speed loop per wheel on the encoders (duty capped at 40 %), ramps (0.5 m/s²),
  top speed 0.30 m/s and 1.0 rad/s. The 15 cm stop lives on the Teensy: a forward command with a fresh front reading
  at or under 15 cm loses its forward part (turning in place still works), the same backwards. A sensor silent for
  150 ms is never trusted as clear: that direction creeps at 5 cm/s. Only the pair facing the travel direction
  fires while driving. The wheels only run with `TF_DRIVE`, not holding, and counts per turn stored (`DRIVE CAL`);
  a watchdog hold stops them at once (no coasting ramp).
- **teleopd:** `cal-drive`, `serve --robot --drive`, measured speed and an integrated base pose from the encoders
  (a jump faster than 1 m/s in one STATE is a reset, not motion), the Python Teensy stand-in drives wheels too.
- **LiDAR:** `scan_bridge.py` also sends every scan to teleopd over localhost UDP (the panel's HTTP feed is
  unchanged); teleopd turns it into 360 bearings for the drive assist and the headset's strip, and drops a scan
  older than 0.5 s.
- Python 189 tests, host C++ 29, scan_bridge 4; firmware compiles. Not flashed.

### Phase 3 and phase 4 reviews

Two fresh reviewers read phases 3 and 4. Both said "with fixes"; everything Critical or Important is fixed, each with
a test that failed first:

- **Calibration:** `cal-arm` no longer writes a calibration that failed its own span check (`--accept-mismatch`
  to override), refuses a joint that did not answer, one never calibrated multi-turn, or a range not centred on
  2048, and prints each joint's angle now beside its fold angle. The span check could never see a wrong sign (the
  README claimed it could); the arm resting folded now shows it.
- **Ports and cameras:** the realtime and console ports open for one program at a time (`watch` next to `serve`
  fought over the arm); an unplugged camera no longer spins a core and is reopened; wrist views dim when stale.
- **A restart weakening held arms:** a starting teleopd's first frames set every arm servo's torque limit to 10 %.
  0 now means "unchanged".
- **The 15 cm stop:** a close reading that went stale stopped counting, so the robot could creep into the obstacle
  at 5 cm/s. A close reading now blocks until a fresh reading says otherwise.
- **The wheel loop:** one pure, host-tested step; it uses the real tick time, ignores encoder jumps, trips a wheel
  that sits at the duty cap without turning, and `MOTOR STOP` latches; a 30 ms timer cuts the bridges if the loop
  stalls.
- **Holds:** no servo gets a hold target before it has answered once (one missed first reply used to walk it to
  its lower limit); teleopd holds a group until every joint is known.
- **Folds after a USB gap:** the masking from the phase 2 fixes blocked every fold (2 min, 60 °C, battery, "Fold
  now") after any gap; now only a group the Teensy reports off stays off until X/A.
- Python 204 tests, host C++ 40; the firmware compiles. Nothing flashed.

### For the user

- Wheel and encoder directions were never confirmed by eye (log 046). The README's "Wheels" steps check both per
  wheel on blocks before any drive; a wheel whose motor and encoder disagree must have its motor leads swapped.

## 9. Phase 5 (code only): recording LeRobot datasets

- B starts and stops an episode; Save or Discard under the view; the task comes from a list on the robot
  (Menu › Recording). Rows at exactly 30 fps on teleopd's 100 Hz loop: measured state, commanded action, both
  grippers' poses, and the newest frame of each camera (a camera with nothing new repeats its last frame and the row
  says so). JPEGs are written by a background thread; Save encodes the videos with ffmpeg in the background.
- The dataset is LeRobot v3.0. lerobot itself needs Python 3.12 and torch, and the Jetson runs 3.10, so the writer
  is our own (pyarrow + ffmpeg), built from the format as lerobot 0.7.0's source reads it
  (`docs/superpowers/specs/2026-12-03-lerobot-v3-format-notes.md`). Checked once with the real lerobot 0.7.0 in a
  throwaway environment on the Mac: the writer's tests pass under lerobot, and an episode recorded through the app
  in the simulator loads and every frame decodes within lerobot's timestamp tolerance.
- A save that fails (disk full, ffmpeg) leaves the dataset as it was and keeps the episode on disk; a stopped
  episode survives a teleopd restart.
- Python 237 tests (one more runs only where lerobot is installed), Godot 55.

### Phase 5 review

A fresh reviewer found the recording work able to stall teleopd's 100 Hz loop for longer than the link timeout:
the first B of a run opened the dataset on the loop, and stopping or discarding a long episode wrote or deleted
files there. Teleopd then saw a "lost link", stopped the episode and held the arms. Now the dataset is opened when
teleopd starts and every file operation runs on a background thread (checked with the reviewer's own end-to-end
reproduction). Also fixed: a save that failed in its last step could save the episode twice on retry; one bad
camera frame made an episode unsaveable (bad frames now become the previous good frame, marked as repeats); a
recorder error could stop teleopd; a save that failed while the operator was already on the next episode was not
offered again.

## 10. Phase 6 (code only): the panel in the headset, pairing on the screen, the stop, battery, latency

- **Menu:** Face & mood, Lights, Reactor screen, Voice, Audio and Battery in the headset, through teleopd to the
  panel's backend on the robot (a worker thread; nothing waits on it). Pages are data: the headset draws whatever
  teleopd describes. Two small changes to the panel's backend: mood and colour may now be set from the robot itself
  (as most of its routes already allowed), and a public list of moods and colours.
- **Pairing:** an unpaired headset looks for Gerdoo on the network; the touchscreen shows a 6-digit code; typed in
  the headset, it proves the request, and the key travels encrypted (RSA) to a key the headset made just for it.
  5 wrong codes make a new code. Godot has RSA but no key agreement, so this was the way without native code;
  Python-to-Godot encryption was checked in a throwaway project first. The remaining risk is written in the plan's
  ledger: someone on the home network who blocks the headset's request and guesses the code from it could pair
  instead, and the touchscreen would show "Headset paired".
- **Stop on the robot:** hold the red button on the touchscreen for 1.5 s: `RT STOP` at the Teensy (everything
  limp, latched), VR control ends, the headset says "Stopped on the robot"; hold again to release. It works with
  teleopd down.
- **Battery:** teleopd reads the battery bridge's status file for the percent and the battery-rules mode; stale or
  missing means unknown (motion allowed).
- **Latency:** a line every 10 s (control packet gaps, tick lateness, the Teensy round trip) and a neck CSV for the
  30° test; the glass-to-glass procedure is in the README. H.264 waits for that number.
- Found on the way: the Godot test runner counted a test that crashed as passed (one test had silently skipped
  its second half). Script errors now fail the run.
- Python 280 tests, Godot 65, robot-face 233 (2 failures on the Mac only: the reactor screen's font exists only on
  the robot).

### Phase 6 review

The fresh reviewer said "not ready": two ways for anyone on the home network to get the key and drive the robot.
The panel's public state (and its live stream) carried the pairing code; and since a broadcast opened a window
and five wrong guesses simply produced a new code, the code could be guessed in minutes. Now the code only goes to
the robot's own screen, a code appears only after a person taps "A VR headset wants to pair" on that screen, five
wrong codes close pairing until the next tap, and both the touchscreen and the headset show the same 4-digit
number for the headset's key, to compare (the README says so). Also fixed: the Battery page could crash teleopd
while the battery bridge had no reading yet; the first recording into a new dataset still paused the loop; the
stop button could disappear after a panel restart or a failed release; a teleopd started while the Teensy was
latched by the stop crash-looped (it now starts stopped and waits for the release).
Python 291 tests, Godot 67, robot-face 237 (the same 2 Mac-only font failures).

## Next

Everything is code and tests until the robot is reassembled and powered on. Then, in order, each step with the
person's go-ahead: deploy, flash, neck ranges, the neck in the headset, arm calibration and the right arm, wheels
on blocks, recording, the touchscreen stop.
