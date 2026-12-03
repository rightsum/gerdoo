# VR Teleop Phase 3 (Arm Calibration Tooling, Real Arms, Wrist Video) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Everything needed for the first real arm session: turn each arm's stored end-stop ranges plus measured
joint signs into a radians calibration, a live "watch" tool to check it against the twin with torque off, the real
wrist cameras in the headset, conservative speed caps for the first sessions, and the app telling the operator
whether it drives the simulator or the robot. Code and tests only.

**Architecture:** A small console client (`console.py`) reads `ARM <side> STATE` lines from the Teensy's human
console; `cal-arm` combines them with the URDF limits; `watch` streams measured joints over the realtime link with
no torque requested. Wrist cameras reuse the phase 2 MJPEG source. Caps live in `ServerConfig`.

**Tech Stack:** phase 1/2 teleopd, pyserial, Godot app.

**Spec:** `docs/superpowers/specs/2026-12-03-vr-teleop-quest-native-design.md` (6.4, 6.13 step 3).

## Global Constraints

- No flashing, deploys or motion until the robot is reassembled and on. Tools that talk to the robot are tested
  against recorded console output and `FakeTeensy`.
- Calibration model (log 028): after the panel's Calibrate, each joint's recorded end-stop range is centred on display
  2048 and the stored `min`/`max` sit `ARM_CAL_MARGIN = 30` steps inside the end stops. Assume the URDF's
  `[lower, upper]` spans the end stops: display 2048 ↔ `(lower + upper) / 2` rad, so
  `center = round(2048 − sign · (lower + upper) / 2 · STEPS_PER_RAD)`; `lo = min`, `hi = max`. Report a span
  mismatch when `|(max − min + 60) / STEPS_PER_RAD − (upper − lower)| > 0.1 rad`.
- Signs are measured by the person per joint (move the joint toward its URDF-positive direction by hand; the reading
  goes up → +1), entered as `--signs +,-,...` (8 values, the gripper last).
- Uncalibrated joints (`min = 0, max = 4095`) are refused by `cal-arm`.
- First sessions on the real robot: joint speed capped at **45°/s**, arm strength default **60 %**, grip force cap
  **40 %**, right arm only (`--arms-robot right`).
- Commits: local only on `feat/vr-teleop`, privacy scan first.

## Review Focus

1. **A console line from another command interleaved with `ARM R STATE`** (the heartbeat): the parser takes only the
   matching line; garbage → a clear error, never a half-parsed calibration. Test in Task 1.
2. **A sign typed wrong:** `watch` makes it visible (the twin moves the opposite way); `cal-arm` prints each joint's
   span check so a wrong range is caught before motion. Test in Task 2.
3. **Wrist camera unplugged mid-session:** frames stop, the panel dims (phase 1 stale rule), teleopd keeps running.
   Test in Task 4.
4. **The speed cap is applied after the menu setting:** a menu value of 270°/s still yields 45°/s on the real robot.
   Test in Task 5.

---

### Task 1: Console client and `ARM STATE` parser

**Files:** Create `teleop/teleopd/teleopd/console.py`, `teleop/teleopd/tests/test_console.py`.

**Interfaces:** `parse_arm_state(line: str) -> ArmState` (`side, torque, pos[8], min[8], max[8], mt[8]`; raises
`ValueError` on a line that is not a complete `ARM <L|R> STATE` reply); `Console(port).command(line, prefix, timeout)
-> list[str]` (pyserial; drains, writes, collects lines starting with `prefix`).
- [ ] Tests with recorded lines (a real-format line; a heartbeat line in between; a truncated line → ValueError;
  `pos=-1` for a joint that did not answer → ValueError for calibration use). RED → GREEN; commit.

### Task 2: `cal-arm`

**Files:** Modify `teleop/teleopd/teleopd/calibration.py`, `teleop/teleopd/teleopd/__main__.py`; tests in `test_calibration.py`, `test_cli.py`.

**Interfaces:** `arm_calibration(state: ArmState, rig: Rig, signs: list[int]) -> tuple[list[JointCal], list[str]]`
(cals for joints 1–7 and the gripper; report lines with each joint's span check, "OK" or "MISMATCH x.xx rad").
CLI: `cal-arm --side R --signs +,+,-,... [--state-line "<recorded line>" | --console /dev/serial/by-id/...-if00] [--file]`.
- [ ] Tests: a synthetic state built from URDF limits gives center 2048 − sign·mid; spans OK; a shrunk range →
  MISMATCH listed; an uncalibrated joint refused; signs count must be 8. RED → GREEN; commit.

### Task 3: `watch`

**Files:** Modify `teleop/teleopd/teleopd/__main__.py`; create `teleop/teleopd/teleopd/watch.py`; tests `test_watch.py`.

**Interfaces:** `watch_lines(robot: RealRobot, rig: Rig, ticks: int, dt: float) -> list[str]` — sends targets with
no torque and no neck, prints per side the measured joint angles (degrees) and the gripper tip from FK, 5 Hz.
CLI `watch --teensy <port>`.
- [ ] Test with FakeTeensy and a calibration: lines show the expected degrees; no torque flag ever sent. RED → GREEN; commit.

### Task 4: Wrist cameras

**Files:** Modify `teleop/teleopd/teleopd/camera.py`, `teleop/teleopd/teleopd/server.py`, `__main__.py`; tests in `test_camera.py`.

**Interfaces:** `TeleopCore(..., wrist_cams: dict[int, CameraSource] | None)`; wrist frames (cams 1 = left,
2 = right) sent at most 15 fps each, untagged (pan/tilt 0); devices from env `ROBOT_ARM_CAMERA_LEFT/RIGHT`
(the by-path names robot-face uses), 640 × 400.
- [ ] Tests: frames go out on cam 1/2 at ≤ 15 fps; a source returning None for a while (unplugged) does not stop
  head video or the control loop. RED → GREEN; commit.

### Task 5: Real-robot caps

**Files:** Modify `teleop/teleopd/teleopd/server.py`, `__main__.py`; tests in `test_server.py`.

**Interfaces:** `ServerConfig(max_joint_speed_cap_dps: float | None = None)`; the arm joint speed sent to the backend
is `min(menu, cap)`; `serve --robot` sets the cap to 45 unless `--speed-cap` says otherwise.
- [ ] Test: menu 270°/s, cap 45 → targets' max_joint_speed = 45°/s in rad. RED → GREEN; commit.

### Task 6: App shows simulator vs robot

**Files:** Modify `teleop/quest-app/hud/hud_model.gd`; tests in `test_hud_model.gd`.
- [ ] `pills` adds a first pill "Simulator" (tone muted) when the state's sim flag is set, "Robot" (tone arms) when
  not. Test both. RED → GREEN; commit.

### Task 7: First arm session guide and log

- [ ] README: right arm calibration steps (panel Calibrate per joint, signs by hand, `cal-arm`, `watch` against the
  twin, then `--arms-robot right` with the caps), the left arm and grippers likewise. Log entry. Commit.
