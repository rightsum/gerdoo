# 080 — Both arms calibrated by picture; the left wrist's roll signs found wrong by its camera

| | |
|---|---|
| **Date** | 2026-12-11 |
| **Type** | Calibration |
| **Status** | ✅ Right arm checked pose by pose against rendered pictures: J1–J5 within a few degrees · ✅ Rest corrected, READY's wrist camera made upright, fold zones per pair · ✅ Left arm: ranges, limits, signs and calibration written; its 8 poses run and filmed · ✅ Left J5 and J7 signs were wrong (hand-found); fixed from the wrist camera, checked against the right arm · ✅ Right gripper: range redone, released opens to 2.05 rad (was 1.7, 78 %) · ✅ Wheels back on (deadzone 0.20) · ✅ Neck 21° down, ±48° pan · ✅ Quest app reinstalled · ✅ 400 teleopd tests pass · ⚠️ Wrist-roll zeros ±15° · ⏳ Left arm not yet on in the headset (`TELEOP_ARMS=right`) |
| **Severity** | Safety |

---

Follows [079](079-2026-12-10-planned-unfold-and-fold.md).

The goal of the day: both arms under the headset's control without hitting the robot. That needs every joint's sign
and zero right. A wrong one puts the real arm somewhere the collision model does not think it is.

## 1. Fixes before the calibration

- **The rest.** The right arm's rest from log 079 was measured with J3/J4 off. Corrected by hand: J3 0.70 rad lower
  and J4 0.62 rad higher. `FOLD_R` is now `[1.1858, -1.5570, 0.3145, 1.4297, -0.5031, -0.2362, 0.1871]`, and
  `FOLD_L` is its mirror.
- **READY's wrist camera was upside down.** READY was solved with no "up", so the right wrist camera ended 132° from
  upright. Every turn of the hand looked wrong in the headset.
  - READY is now searched for the most reach with the gripper's angle kept, and the camera is upright.
  - `test_at_ready_the_wrist_camera_is_upright` covers both arms.
- **Fold zones per pair.** One "near the end" zone over all seven joints left the upper arm at its rest clearance
  while J4 still had 0.38 rad to go, and the fold stopped there.
  - A pair is now near an end when the joints that move it are near.
  - The guard takes the floors as a function of the looked-at pose.
  - At the rest (`rest=True`) the other pairs may close up too, as long as the rest keeps half their margin.

## 2. Calibration by picture (the person's method)

Each pose is rendered from the robot's side: one joint moved from READY, the arm coloured link by link. Then:

1. The robot plans to the pose and holds it.
2. It goes limp on request.
3. The person moves the arm to match the picture.

This needed a pose runner that plans with the collision planner and streams the servos' own path. It stops and holds
on a guard breach or a 3 s stall. Right arm, 8 poses:

- **J1–J5:** within a few degrees of the picture.
- **J6/J7:** the person's corrections pointed different ways from pose to pose. No change was made.
- **At READY** the wrist camera is upright.

## 3. The left arm

- **Ranges.** A range recorder unwraps the servo seam, then Calibrate centres each range on 2048.
  - J1–J7 and the gripper are set.
  - J7 swings only 220° before its cable stops it. Saved as is: the narrow side is the safe one.
- **Signs.** The person moved each joint the way the hint said, and an excursion recorder read the result. It found
  J1–J4 and J6 `+`, J5 and J7 `−`. Section 4 shows J5 and J7 were wrong.
- **The 8 poses** ran on their own, with the Sony from above and the wrist camera at each pose.
  - J1, J2 and J3 move the way the model does.
  - Pose 4 (J3 −46°) stalled 0.22 rad short at 50 % strength with low load. The per-step tolerance of 0.04 rad was
    too tight for a joint under load. At 0.07 it arrived.
- **The panel's wrist cameras are still swapped.** The Jetson's robot-face `camera.py` is the old one: log 078's port
  swap was never deployed there, so `arm_left` shows the right arm. teleopd has the right ports.

## 4. The left wrist's roll signs, from its camera

The floor's planks are a free reference. They run one way, and each wrist camera sees them at an angle that the model
predicts from the joints:

- a plank direction on the floor;
- the vanishing point in the camera, which needs no height;
- the angle at each 128×100 patch, read from the image's gradients.

**Two cameras that should agree did not.** At READY the two arms are mirror images and point the same way, so their
cameras should see the planks at about the same angle. They saw 1.8° (left) and 38.4° (right).

**A known joint step must turn the image the way the model says.** From READY:

| Move | Real image | Model, signs as found | Model, sign flipped |
|---|---|---|---|
| Left J7 −62° | −52° | +59° to +66° | −57° to −64° |
| Left J5 +13° | +18.5° | −10° to −15° | +10° to +16° |
| Left J5 −69° | −49° | +55° to +77° | −50° to −70° |

These hold for any plank direction that fits READY.

**Control on the right arm, whose signs the pictures confirmed.** A J7 −42° step and a J5 +13° step pick the right
arm's own signs: 10° and 8° off, against 86° and 19° flipped.

The mirror argument says the same with no model: a mirrored motion turns a camera the other way round. The image is
not mirrored (text on a ball reads correctly).

**Left J5 and J7 are `+`, like the right arm.**

### Zeros

A sign flip moves the zero too. Plank angles alone cannot split J5 from J7: least-squares fits over all frames jumped
between solutions. So each zero is set from the best evidence for it:

- **J5 centre 1391.** At this centre the left rest reads +32° against the right rest's mirrored +29°. The Sony shows
  the two grippers at rest as mirror images.
  - A first try at 1300 left the folded arm where the planner found no way out inside J5's calibrated range.
  - At 1391 the plans to READY and back to rest are found on the Mac and on the Jetson.
- **J7 centre 2300.** Best fit over 71 plank patches in 8 frames of both arms, sharing one plank direction:
  - 11° rms, against 24° for the old calibration.
  - At the rest this reads −33° against a mirrored −11°. The hand-placed rest only shows J5 + J7 together, since
    J6 is near 0 there.

The file is `~/.config/gerdoo/joint_cal.json` on the Jetson, with backup `joint_cal.json.bak-2026-12-11-leftsigns`.

### Check after the change

At READY the left camera now sees the planks at 41.8°, the right at 38.0°. The model says 35° and 37.5°. A J7 step
turns the left image within 7° of the model. The arm unfolded, stepped and folded back onto its rest, then went limp.

## 5. On the Jetson

- **macOS `rsync` (openrsync) silently copied nothing.** teleopd is deployed with
  `COPYFILE_DISABLE=1 tar ... | ssh ... tar -x`, then checked with md5.
- **Panel moves need teleopd stopped and realtime ended.**
  - The panel's TORQUE OFF during realtime latches the stop.
  - `POST /api/vr/resume` releases it before teleopd starts again.
- **Use `ssh -n` inside shell loops.** Without it ssh reads the loop's input, and only the first item ran.

## 6. The right gripper opens wider

The person saw the right gripper open less than the left. Two causes:

- **Its stored range was short.** It was 1362..2734, about 80 steps short of each end stop.
  - The Teensy refuses moves outside a stored range, so the range was first widened with the panel's CALIBRATE (2048 ± 2047).
  - The `cal-gripper` sweep (20 % force) then found the end stops 1590 steps apart. Stored range: 1283..2813, the middle at 2048.
  - The left measures 1327..2769. The URDF's stroke is 1436.
- **"Released" was not fully open.** The trigger opened both grippers to 1.7 rad, 78 % of the stroke, although log 077
  asked for "release and it opens fully". It is now 2.05 rad, about 10° short of the open end stop on both arms.
  - Full stroke is 1.45 rad, closing in about 0.7 s.
  - `GRIP_OPEN` in the real and sim robots now comes from `GripConfig`.
  - Covered by `test_released_trigger_opens_near_the_jaws_end_stop`.
  - 399 tests pass. Deployed, teleopd restarted.

## 7. The wheels are back, and the headset app updated

- **The wheels were off on purpose** (`drive.conf.off`, log 079). The right stick rests at +0.12 to +0.16, on the
  0.12 deadzone.
  - In the sim a resting stick crept the robot at 3 cm/s.
  - Or it kept "let go of both sticks" up, so nothing drove.
- **The deadzone is now 0.20,** and the "sticks centred" check uses the same value (it was a separate literal 0.12).
  - Covered by `test_a_stick_resting_off_centre_neither_drives_nor_blocks_driving`.
  - 400 tests pass.
  - Deployed; `drive.conf` is back on, so teleopd runs with `--drive`.
- **The Quest app** (77 Godot tests pass) was exported and installed at 15:06. Its pairing was kept.
- **The headset had not connected since 13:10.** teleopd was stopped for most of the afternoon's calibration, so a try
  in that window could not move anything.

## 8. The head looks further down and to the sides

The user felt the head could tilt down further than the headset allowed, and turn 10–15 % further each way.

**How it was measured:**
- A scratch logger ran teleopd's realtime link with neck torque off, and the firmware confirmed it
  (`SF_NECK_TORQUE` clear).
- The user moved the head by hand while the logger recorded raw pan and tilt and the extremes.
- A first try lost its readings: the hard stop (`RT STOP`) ends the state stream, so the readings froze.

**What it found:**
- Down: 732, 22° below level (985). The headset stopped at 15° (`NeckConfig.tilt_min`); the stored servo range
  ended at 759, 20° down.
- Sides: the hard stops are about ±89° (1039..3064). The cable is the real limit: ±43° since log 074. The user
  judged 10–15 % more room.

| | Before | Now |
|---|---|---|
| Tilt down, headset | −15° | **−21°** (`tilt_min`, test `test_neck_clamps`) |
| Tilt, servo range | 759..1333 | **745..1333** (21° down, 30° up) |
| Pan, servo range | 1562..2536 (±43°) | **1503..2595 (±48°)** |

**Applied:**
1. Backed up `joint_cal.json.bak-2026-12-11-neck`.
2. `RT STOP`.
3. `NECK RANGE tilt 745 1333` and `NECK RANGE pan 1503 2595`, sent through robot-face's console module.
4. `cal-set` for both joints.
5. `RT RESUME`, then teleopd started.

400 tests pass.

## 9. The calibration tools, kept

The scratch scripts of the day are now in the repo, for the next calibration or whoever does it.

**`teleop/tools/calibration/`:**
- `poses.txt`: the eight poses per arm, plus the rests.
- `render_poses.py`: the pictures (one script for both sides).
- `pose_go.py`: planned, collision-checked moves; limp on request.
- `rt_pause.sh` / `rt_resume.sh`: refuses while an arm is held.
- `teensy_cmd.py`.
- `wrist_frame.sh`: says so when teleopd holds the camera.

The README there has the step-by-step guide and how the collision guard and the planner work.

**New command, `teleopd neck-range`:**
- The neck limp, with readings, and the lines that store its range.
- 5 tests. 405 pass.

**Tried on the robot, nothing moving:**
- `pose_go.py --dry` planned both arms (3 waypoints from the right rest to READY in 1.8 s).
- `teensy_cmd.py "RT STATUS"` answered.
- `wrist_frame.sh` saved a right-wrist frame.

## 10. Open

- **Wrist-roll zeros are ±15°** on both arms. The right arm's J7 frames leave 11–19° residuals. A picture check of
  pose 8 on each arm, with the person matching the gripper by hand, would settle it in a minute.
- **The left arm is not yet on in the headset** (`TELEOP_ARMS=right`). Next: unfold and fold it from the headset at
  20°/s, then follow.
- **Deploy robot-face's `camera.py`** so the panel's wrist views are the right way round.
- **Two Sony files never got their index** (`sony-3-left-a/b.mp4`: two stuck recorders on one camera). Their footage
  is also in `sony-4-left.mp4`.

## Takeaways

- **Roll joints can't have their signs found by hand.** "Turn it the + way" is ambiguous for a joint that spins about
  its own axis, and the hint was wrong for both of the left wrist's roll joints. The wrist camera answers it: step the
  joint, and the image must turn the way the model says.
- **Check a measuring method on a known case first.** The same method had to pick the right arm's confirmed signs
  before its answer on the left arm was trusted.
- **A zero that the planner can't leave from is a finding,** not a planner bug. The first J5 zero put the folded arm
  where no path out stays inside the calibrated range.
