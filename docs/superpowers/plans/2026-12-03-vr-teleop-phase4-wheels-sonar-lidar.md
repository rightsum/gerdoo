# VR Teleop Phase 4 (Wheels, Sonar Stop on the Teensy, Odometry, LiDAR Feed) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Drive the real base from the headset: per-wheel speed control on the encoders inside the realtime loop,
the 15 cm ultrasonic stop enforced on the Teensy, ultrasonic pairs fired in the direction of travel, odometry back to
teleopd (measured speed, base pose), and the real LiDAR scan feeding drive assist and the HUD. Code and tests only.

**Architecture:** Pure C++ in `src/rt/drive.h` (kinematics, PI loop, stop rule, sonar schedule) with host tests;
`rt_link.ino` wires it to the IBT-2 pins and encoders. teleopd gets drive calibration, odometry and a LiDAR UDP
listener fed by the existing `robot-face/scan_bridge.py`.

**Spec:** `docs/superpowers/specs/2026-12-03-vr-teleop-quest-native-design.md` (6.5, 6.6, 6.13 step 4).

## Global Constraints

- No flashing or motion until the robot is reassembled; first drive on blocks, wheels off the ground.
- Wheels only run in realtime mode with `TF_DRIVE` set, not holding, and **counts per wheel turn stored**
  (`DRIVE CAL <counts>` on the console, EEPROM); otherwise duty 0 and the bridges' EN low.
- Geometry from the URDF: wheel radius 33.15 mm, track 291.3 mm. Top speed 0.30 m/s, acceleration 0.5 m/s²,
  turn rate ≤ 1.0 rad/s, duty capped at 40 %.
- Stop rule (Teensy): a forward command with the nearest **fresh** (≤ 150 ms) FL/FR reading ≤ 15 cm makes the forward
  part 0 (turning in place still allowed); the same for reverse with BL/BR; flags `SF_STOP_FRONT/BACK`.
- Sonar schedule: moving forward fires FL, FR only; reverse BL, BR; turning in place or stopped all four.
- teleopd: drive is off unless started with `--drive`; drive calibration lives in `joint_cal.json` (`"drive"`).
- LiDAR: `scan_bridge.py` also sends each downsampled scan as JSON over UDP to `127.0.0.1:47120`; teleopd converts to
  360 bearings (degrees CCW from forward, mounting offset configurable).
- Commits: local only, privacy scan first.

## Review Focus

1. **A stale ultrasonic reading** (sensor silent): never counts as clear for the stop rule beyond 150 ms — the robot
   creeps at the slow cap instead of trusting old data. Test in Task 1.
2. **Encoder counter wrap / reset** (`ENC ZERO`, Teensy reboot): odometry ignores a jump larger than physically
   possible in one tick. Test in Task 3.
3. **Watchdog hold while driving:** wheels stop at once (no ramp-down coast) and EN goes low. Test in Task 1 (host)
   and Task 3 (fake).

---

### Task 1: `src/rt/drive.h` (host-tested)

- `void diff_drive(int16_t v_mm_s, int16_t w_mrad_s, float track_mm, float *vl, float *vr)`
- `float wheel_mm_s(int32_t dcounts, float counts_per_rev, float radius_mm, float dt_s)`
- `struct SpeedPI { float kp, ki, i, max_duty; float step(float target, float measured, float dt); void reset(); }`
  (target 0 → reset and 0 out; integrator clamped to ±max_duty).
- `int16_t stop_rule(int16_t v_mm_s, const uint16_t sonar_cm[4], const uint32_t age_ms[4], uint8_t *flags)` (stale ⇒
  treated as unknown: speed capped to 50 mm/s in that direction, not stopped).
- `uint8_t sonar_mask(int16_t v, int16_t w)` (bit per FL, FR, BL, BR).
- `int16_t ramp(int16_t current, int16_t target, int16_t max_step)`.
- [ ] Host tests for each (kinematics signs, PI convergence on a first-order plant, stop at 15 cm, stale handling,
  schedule masks, ramp). RED → GREEN; commit.

### Task 2: Firmware wiring (compile only)

- [ ] In `rt_link.ino`: per tick, if drive allowed: ramp v/w, `stop_rule`, `diff_drive`, measure each wheel from
  encoder deltas, PI → duty (≤ 40 %), `driveApply`, EN high; else duty 0, EN low (immediately on hold). Sonar: the
  firing loop skips sensors outside `sonar_mask`; per-sensor age tracked. `DRIVE CAL <counts>` / `DRIVE CAL` (show)
  in EEPROM. STATE: encoders, sonar, stop flags.
- [ ] `arduino-cli compile` passes; host tests pass. Commit; do not flash.

### Task 3: teleopd drive, odometry (FakeTeensy with wheels)

- `Calibration.drive -> DriveCal(counts_per_rev, radius_m=0.03315, track_m=0.2913) | None`; `cal-drive --counts N`.
- `RealRobot(..., drive=False)`: sets `TF_DRIVE` only when `drive` and a drive calibration exist; `state()` returns
  measured (v, w) from encoder deltas and an integrated base pose; an encoder jump larger than 0.5 m in one STATE is
  ignored (Review Focus 2).
- FakeTeensy emulates wheels (encoders advance with the commanded, ramped speed when `TF_DRIVE`; stop rule; hold).
- [ ] Tests: drive forward 1 s at 0.2 m/s → x ≈ 0.2 m (ramps included); turn in place; hold stops the wheels; encoder
  reset ignored; no drive calibration → no TF_DRIVE. RED → GREEN; commit.

### Task 4: LiDAR feed

- `robot-face/scan_bridge.py`: also `sendto` the same JSON it posts (angle_min, angle_increment, ranges) to
  `127.0.0.1:47120` (best effort, never blocks the HTTP path); test in `robot-face/tests`.
- teleopd `LidarListener(port=47120, offset_deg=0)`: newest scan → `np.ndarray(360)` mm by bearing; `TeleopCore`
  uses it when the backend reports no LiDAR. Tests with a local UDP socket. RED → GREEN; commit.

### Task 5: CLI, docs, log

- [ ] `serve --robot ... --drive`; README "Wheels" section (measure counts per turn: `ENC ZERO`, ten marked turns by
  hand, `ENC`; `DRIVE CAL`, `cal-drive`; first drive on blocks). Log. Commit.
