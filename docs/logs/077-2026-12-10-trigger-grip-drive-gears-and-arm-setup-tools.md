# 077 — Trigger grip, drive gears, a drive log for the left veer, and tools to set up the arms quickly

| | |
|---|---|
| **Date** | 2026-12-10 |
| **Type** | Feature + bring-up prep |
| **Status** | ✅ Grippers on the index triggers (hold = closed, release = open, own speeds, lower holding force) · ✅ Three drive gears on the right squeeze, firmware 0.7.0 flashed (caps 450 mm/s, 95 % duty, stop line grows with speed) · ✅ teleopd, firmware and the Quest app deployed, nothing moved · ✅ Drive log + `drive-report` for the veer · ✅ `cal-signs` and `cal-gripper` · ⏳ Arm signs (right) and ranges (left) need someone at the robot · ⏳ The veer needs one drive to confirm |
| **Severity** | Routine |

---

Follows [076](076-2026-12-10-temperature-and-humidity-kept-for-later.md).

The user asked for full arm control from the headset, the gripper on the trigger, a faster drive with gears and a fix
for the robot pulling left when driving forward (not backward, at every speed). They were away; the rule was to
change nothing that moves. The robot sat on the floor in its corner (an external camera confirmed it was not on
blocks), so no wheel was spun and no servo was powered.

## 1. Gripper on the index trigger

Answer from the user: hold the trigger and the gripper closes fully, release and it opens fully; the speeds and the
force of closing and holding matter.

- `TriggerGrip` in `teleopd/mapping.py`: past 0.6 it closes, under 0.35 it opens, in between nothing changes.
- **Speeds:** the target ramps to closed (0.6 rad) at 2.0 rad/s, about 0.55 s for the full stroke, and to open
  (1.7 rad) at 2.5 rad/s. The gripper servo's own speed limit is set above both, so the ramp sets the pace.
- **Force:** while a jaw moves, and for 0.4 s after it stops, the force is the menu's grip force (0.40 by default).
  After that, holding or open, it drops to 0.25. That keeps the grip and puts less heat into the servo.
  - The two grippers share one torque limit in the firmware, so a moving jaw gets the full force even while the other
    one holds.
- **The menu:** the right trigger also clicks the menu. The app now sends `F_POINTING` (16) while the right controller
  is on a menu panel, and teleopd ignores the right trigger then. The left trigger never points.
- The squeeze no longer grips. HUD hints and the README controls table changed to match.

## 2. Drive gears

- Three gears, set in one place (`config.GEARS`):

  | Gear | Forward | Turn |
  |---|---|---|
  | 1 | 0.20 m/s | 0.8 rad/s |
  | 2 | 0.33 m/s | 1.2 rad/s |
  | 3 | 0.45 m/s | 1.6 rad/s |

- **Control:** a right-squeeze click (past 0.8, re-armed under 0.3) steps 1 › 2 › 3 › 1, and Menu › Drive has the
  three gears too. Every session starts in gear 1, and a squeeze already held while connecting doesn't count.
- **Feedback:** the gear rides in bits 8–9 of the state flags, so the packet size is the same and an older app just
  ignores it. The drive card says `G1`–`G3`, and the right controller buzzes N times for gear N.
- The menu's Max speed slider (setting 6) is gone.
- **Firmware 0.7.0:**
  - The caps are now 450 mm/s and 1600 mrad/s (were 300 and 1000).
  - The duty cap is now 95 % (was 40 %). The 36GP-555 motors (160 rpm at 12 V) turn the 33.15 mm wheels at about
    555 mm/s with no load. At 40 % that is about 220 mm/s free, less on the floor. So any target over about
    200 mm/s, most of the old 300 mm/s range, left both wheels at the duty cap, and the speed loop was no longer in
    control.
  - **The stop line grows with speed:** the robot stops at 15 cm + |v| × 0.30 s (about 28.5 cm at 450 mm/s). The
    latched stop and the stale-reading creep are unchanged.
- The sim and the fake Teensy use the same caps and the same stop line.

## 3. The left veer

Ruled out:

- **The sticks:** forward is the right stick's y and turning is the left stick's x, so a thumb drifting sideways
  can't add a turn.
- **Drive assist:** it only caps the speed and passes the turn through unchanged.

Two causes fit, and one drive will tell them apart:

1. **The duty cap (likely, now changed).** At 40 % both wheels sat at the cap for most stick positions, as
   section 2 explains. Then no loop holds the two wheels to the same speed, and any difference between the motors
   shows as a curve. Driving forward, the left motor runs one way and the right motor the other (`MOTOR_DIR` = +1/−1),
   so a motor that is faster in one direction pulls the robot one way going forward and the other way going back.
   With 95 % there is headroom in gears 1 and 2.
2. **Wheel size (small).** The counts per wheel turn were measured by hand as 827 (left) and 816 (right), and both
   wheels use 822. If those numbers are right, the right wheel turns about 1.3 % faster, which is about 2.6° per metre
   to the left. That would also happen going backward.

**The drive log:** teleopd now writes the commanded and measured speed and turn rate (from the encoders) while driving,
one CSV a day in `~/gerdoo-data/drive/`. `teleopd drive-report --minutes 10` gives, for straight stretches only
(turn stick at zero), the turn the encoders saw in degrees per metre, forward and backward.

- If the encoders say about 0 while the robot still curves, the wheels slip or differ in size: next is a separate
  count per wheel, or a trim.
- If the encoders see the turn, the speed loop is not holding the wheels together: look at the gains and the cap.

## 4. Arms: where they stand, and two tools

Read from the console with the servos limp:

- **Right arm (IDs 1–8):** a range is stored for all 8 joints, gripper included, each centred on 2048. Not yet set:
  which way each joint's reading runs compared with the URDF (the calibration signs). J4 rests 37 steps past its
  stored limit.
- **Left arm (IDs 11–18):** no ranges (0..4095), multi-turn on.
- `joint_cal.json` holds only the neck and the drive. teleopd won't move an arm with no calibration.
- **Both wrist cameras show their jaws apart: both grippers are open.** The right gripper reads 2672 in its range
  1362..2734, at the open end (95 %), so its sign is **+** with nothing moved. `cal-signs --side R --gripper open`.

**`teleopd cal-signs --side R|L`** finds the signs with the arm in your hands:

1. Fold the arm by hand into its resting fold and hold it still for 2 s.
2. For each joint, in plain words ("move the gripper down", "turn it counterclockwise seen from above", "roll the
   gripper…"), move it about 20° and back. It sees which joint moved and which way, so there is no Enter to press.
3. It asks whether the gripper is open or closed. The gripper can't be turned by hand, so that answer gives its
   sign.

How it checks itself:

- The fold is a second, independent source: every joint that folds 25° or more from the middle of its range (all
  but J4) gets a sign from where it rests. If the fold and the move disagree, nothing is written.
- It reads the arm through robot-face's API, so it doesn't fight robot-face over the console.
- It writes `joint_cal.json` through the same span check as `cal-arm`.

**`teleopd cal-gripper --side L|R`** finds the gripper's range:

- It sets the arm to 20 % force and turns torque on. TORQUE ON holds every joint where it is.
- It steps the gripper 25 steps at a time toward each end until it stops following (90 steps behind, 3 moves in a
  row), then makes the arm limp again, also after an error.
- It stops if any other joint moves more than 60 steps, and it never crosses the 0/4095 seam.
- It writes the range with CALIBRATE only if the span is within 25 % of the URDF's 1436 steps.

**Order at the robot (someone watching, about 15 min):**

1. **Right arm:** `cal-signs --side R --gripper open` (about 3 min), then turn the arm on with a systemd drop-in
   (`TELEOP_ARMS=right` on the `systemctl` command line never reaches the service; see log 078).
   In the headset: X, match the rings, the arm follows. Test the trigger grip and the gears.
2. **Left arm:** on the control panel, Calibrate…, move J1–J7 end to end by hand, Save. Then
   `cal-gripper --side L` and `cal-signs --side L`.
3. **Both arms:** `TELEOP_ARMS=both` in the same drop-in.

## 5. Deployed (17:29), nothing moved

- **teleopd:** synced with `install_teleopd.sh` and restarted, with the same flags as before (arms none, drive on).
- **Firmware `microros-0.7.0`:** flashed, micro-ros-agent started again. Climate readings came back fresh within a
  minute (the counters restarted from 0), and both arms answer.
- **Quest app:** built and installed with `adb install -r`. `pair.cfg` survived the install. The headset was asleep
  (not worn), so the app was not tried in it.

## 6. Verification

| Check | Result |
|---|---|
| teleopd tests (Mac) | 347 passed, 1 skipped |
| Firmware host tests | 54 passed |
| Quest app tests (headless Godot) | 77 passed |
| Mutation: `cal-signs` with the move sign flipped | its end-to-end test fails, as it should |
| teleopd tests on the Jetson | 341 passed. The 5 failures there are environment, not code: its older pytest can't import `tests.test_server` / `tests.test_real_robot` from other tests, and its ffmpeg prints no `pts_time` |

The tests were written first and seen to fail, except for `arm_signs` and `cal-signs`: those tests came right after
the code, and the mutation run above is what shows they can fail.

## 7. Open

- **Right arm:** `cal-signs`, then the first follow in the headset.
- **Left arm:** ranges (by hand on the panel), `cal-gripper`, `cal-signs`.
- **The veer:** drive straight forward and back about 2 m in gear 1 and in gear 2, then run `drive-report` (section 3).
- **Gear 3 top speed:** not measured on the floor. If the wheels saturate near 0.45 m/s the veer may come back at the
  top of gear 3 only.
- **The Jetson test environment:** a `conftest.py` with the rootdir on `sys.path`, and a newer ffmpeg check.

## Takeaways

1. **A speed loop at its output cap is open-loop.** Before blaming a wheel, check whether the target is within reach
   at the duty cap.
2. **Two independent sources for a sign.** A fold and a guided move each give a calibration sign, and a disagreement
   stops the write. One rough source alone would be wrong without saying so.
3. **Look before you spin.** The external camera showed the robot on the floor, not on blocks, which settled the
   question of spinning the wheels without asking anyone.
