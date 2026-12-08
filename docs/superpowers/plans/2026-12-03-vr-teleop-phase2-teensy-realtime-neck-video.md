# VR Teleop Phase 2 (Teensy Realtime Link, STS3215 Neck, Real Head Video) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Everything teleopd needs to drive the real robot's neck and stream the real head camera: a realtime binary
link to the Teensy (100 Hz, all 18 servos in one SYNC_WRITE/SYNC_READ, watchdog hold), the STS3215 neck in that
loop, a `RealRobot` backend, joint calibration, and Brio MJPEG pass-through tagged with the neck angle at capture.
Code and tests only: nothing is flashed or deployed until the person has reassembled the robot and turned it on.

**Architecture:** Firmware logic that can be tested lives in header-only C++ (`teensy_microros/rt/`) with host
tests compiled by clang on the Mac; the sketch only wires it to the bus and USB. The same frame format is
implemented in Python (`teleopd/teensy_proto.py`) and checked against shared golden frames. `RealRobot` implements
phase 1's `RobotBackend` over a serial transport; a `FakeTeensy` (Python) emulates the firmware for tests.

**Tech Stack:** C++17 (Teensy 4.1 / arduino-cli; clang++ on the Mac for host tests), Python ≥ 3.10 (pyserial,
OpenCV for V4L2 MJPEG on the Jetson), the phase 1 teleopd.

**Spec:** `docs/superpowers/specs/2026-12-03-vr-teleop-quest-native-design.md` (6.3, 6.5, 6.10, 6.13 step 2).

## Global Constraints

- **No flashing, no deploys, no motion** until the person has reassembled the robot and turned it on (2026-12-03).
  Firmware is verified by host tests and an `arduino-cli compile`; teleopd by tests against `FakeTeensy`.
- Servo bus: Serial7, 1 Mbaud. IDs: right arm 1–8, left arm 11–18, neck pan 21, neck tilt 22. Frame order of the
  18 servos everywhere: `SERVO_IDS = [1..8, 11..18, 21, 22]`.
- Positions on the wire are **display steps** (0–4095, the firmware's `mod4096` reading; calibrated joints centre on
  2048). The Teensy converts to multi-turn goals: `abs = present + (target − mod4096(present))`, refused if the
  difference exceeds 2048 (half a turn).
- Realtime watchdog: no valid TARGETS frame for **200 ms** → every torqued servo holds its present position and the
  wheels stop. **Never limp on a timeout.** Fresh frames resume.
- Limits: calibrated joints are **clamped** to their EEPROM range in realtime mode; uncalibrated joints and neck
  servos without a stored range ignore goals (hold where they are). Maximum change per 10 ms cycle: 60 display
  steps (5.3°).
- Neck limits: pan ±90°, tilt −15° to +30° (enforced by teleopd and by the stored ranges).
- While realtime mode is active, console motion commands (`ARM … MOVE/TORQUE ON/STRENGTH/SPEED`, `SERVO`, `MOTOR`,
  `JOINT TEST`) answer `refused: realtime mode active`. `RT STOP` ends realtime mode with torque **off** (the
  bystander / panel stop, spec 6.10). Reads keep working.
- USB: Triple Serial (`usb=serial3`): console on `Serial`, micro-ROS on `SerialUSB1`, realtime on `SerialUSB2`.
- Loop budget: no call in `loop()` may block for more than 5 ms while realtime is active (micro-ROS ping timeout
  5 ms, `spin_some` 0 ms; the old per-joint arm watchdog is skipped while realtime runs).
- teleopd never starts in LIMP when the robot reports torque on: it starts in HOLD (a teleopd restart must not drop
  the arms).
- Arms stay disabled in phase 2 (`--arms none` default for the real robot) until phase 3's calibration.
- Commits: local only on `feat/vr-teleop`, privacy scan first.

## Review Focus

1. **A TARGETS frame torn or corrupted on USB:** CRC/COBS reject it; the previous goals stay; never a half-applied
   frame. Test in Task 2 (C++) and Task 6 (Python).
2. **teleopd killed while the arms are out:** the Teensy holds (watchdog), and the restarted teleopd starts in HOLD,
   not LIMP. Tests in Task 3 (C++ watchdog) and Task 9 (core start mode).
3. **A servo that does not answer the SYNC_READ:** its present reads `0x7FFF` (no reply) and its goal is not
   advanced from a stale position; teleopd treats a missing neck reading as no neck data (video untagged → not
   shown). Tests in Task 4 and Task 8.
4. **A goal near the encoder seam (display 4090 → 5):** the multi-turn conversion moves 11 steps, not a full turn.
   Test in Task 3.
5. **USB disconnect / Teensy reboot mid-session:** `RealRobot` reports link down; teleopd's link to the robot drops →
   HOLD, and reconnects without re-enabling torque by itself. Test in Task 8.

---

## File Structure

```
teensy_microros/
  rt/cobs.h, rt/crc16.h          framing
  rt/frames.h                    TARGETS / STATE layouts, pack/parse
  rt/sts.h                       STS3215 SYNC_WRITE / SYNC_READ packets, status parsing, signed-15 codec
  rt/safety.h                    clamps, step limit, seam conversion, watchdog
  tests/host_tests.cpp           host tests (clang++), reads teleop/fixtures/teensy_*.bin
  Makefile                       + host-test target, usb=serial3
  teensy_microros.ino            realtime wiring (SerialUSB2, rtTick), console refusals, RT STOP, loop budget
teleop/teleopd/teleopd/
  teensy_proto.py                COBS, CRC-16, TargetsFrame / StateFrame
  calibration.py                 JointCal, rad <-> display steps
  fake_teensy.py                 firmware emulation for tests
  real_robot.py                  RealRobot backend (serial thread, neck history)
  camera.py                      CameraSource, V4L2 MJPEG source, fake source, Flask handover
teleop/deploy/                   install script + systemd user unit (written, not run)
```

---

### Task 1: Host test harness for firmware modules

**Files:** Create `teensy_microros/tests/host_tests.cpp`, `teensy_microros/tests/check.h`; modify `teensy_microros/Makefile` (target `host-test`).

**Interfaces:** `CHECK(cond)`, `CHECK_EQ(a, b)`; `TEST(name) { ... }` registered in a static list; `main()` runs all, prints `N passed, M failed`, exit code 1 on failure. `make host-test` = `clang++ -std=c++17 -Wall -Wextra -I. tests/host_tests.cpp -o build/host_tests && build/host_tests`.

- [ ] Write a failing smoke test (`TEST(smoke) { CHECK_EQ(1 + 1, 3); }`), run `make host-test` → FAIL; fix to 2 → PASS. Commit.

### Task 2: COBS + CRC-16 framing (C++ and Python)

**Files:** Create `teensy_microros/rt/cobs.h`, `teensy_microros/rt/crc16.h`, `teleop/teleopd/teleopd/teensy_proto.py` (framing part), `teleop/teleopd/tests/test_teensy_proto.py`; extend `teleop/teleopd/teleopd/fixtures.py` (teensy frames).

**Interfaces:**
- C++: `size_t cobs_encode(const uint8_t *in, size_t n, uint8_t *out)`; `size_t cobs_decode(const uint8_t *in, size_t n, uint8_t *out)` (0 on error); `uint16_t crc16_ccitt(const uint8_t *p, size_t n)` (poly 0x1021, init 0xFFFF, no reflection).
  A wire frame = `cobs(payload + crc16_le) + 0x00`.
- Python: `cobs_encode(b) -> bytes`, `cobs_decode(b) -> bytes` (raises `FrameError`), `crc16_ccitt(b) -> int`,
  `wrap(payload) -> bytes`, `unwrap(frame_without_delimiter) -> bytes` (raises `FrameError` on bad CRC/COBS),
  `class Deframer: feed(data: bytes) -> list[bytes]` (payloads of good frames; bad ones counted in `.errors`).
- [ ] Tests (both languages): `crc16_ccitt(b"123456789") == 0x29B1`; COBS vectors (`00` → `01 01 00`… as in the
  COBS paper, incl. 254 non-zero bytes); round trip of random payloads 1–300 B; a corrupted byte → rejected; the
  deframer splits two frames in one read and one frame across two reads (Review Focus 1). C++ test reads
  `teleop/fixtures/teensy_wrap.bin` written by Python and must decode it to the same payload.
- [ ] RED → implement → GREEN in both; commit.

### Task 3: Realtime safety (clamps, step limit, seam conversion, watchdog) in C++

**Files:** Create `teensy_microros/rt/safety.h`; tests in `tests/host_tests.cpp`.

**Interfaces:**
- `struct JointLimit { bool known; int16_t lo, hi; }` (display steps)
- `int16_t clamp_goal(int16_t goal, const JointLimit &lim, int16_t present_display, int16_t max_step)` — unknown
  limit → returns `present_display` (hold); else clamp to `[lo, hi]`, then to `present ± max_step`.
- `bool display_to_multiturn(int32_t present_abs, int16_t goal_display, int32_t *out)` — false when
  `|goal − mod4096(present)| > 2048`.
- `class Watchdog { void frame(uint32_t now_ms); bool holding(uint32_t now_ms) const; }` (holding after 200 ms
  without a frame; a new frame clears it).
- [ ] Tests: clamp inside / outside the range; unknown limit holds; step limit 60; seam: present abs 4090 (display
  4090), goal display 5 → **4101** (Review Focus 4); present −10 (display 4086), goal 100 → 4; refusal beyond half a
  turn; watchdog: frame at 0 → not holding at 199 ms, holding at 201 ms, a frame at 300 clears it (Review Focus 2).
- [ ] RED → implement → GREEN; commit.

### Task 4: STS3215 packets (SYNC_WRITE goals, SYNC_READ status) in C++

**Files:** Create `teensy_microros/rt/sts.h`; tests in `tests/host_tests.cpp`.

**Interfaces:**
- `uint16_t enc15(int32_t v)`, `int32_t dec15(uint16_t v)` (sign-magnitude, bit 15).
- `size_t sync_write_goals(const uint8_t *ids, const int32_t *goals_abs, const uint16_t *speeds, uint8_t n, uint8_t acc, uint8_t *out)` — instruction 0x83, start address 41 (ACC), 7 data bytes per servo (acc, goal lo/hi, time 0/0, speed lo/hi).
- `size_t sync_read_request(const uint8_t *ids, uint8_t n, uint8_t addr, uint8_t len, uint8_t *out)` — instruction 0x82.
- `struct ServoStatus { bool ok; int32_t pos_abs; int16_t load_pct; uint8_t volt_dv; uint8_t temp_c; }`
- `int parse_status(const uint8_t *buf, size_t n, uint8_t id, const uint8_t **next)` style helper:
  `bool parse_present_block(const uint8_t *buf, size_t n, uint8_t id, ServoStatus *st)` reads an 8-byte block from
  register 56 (pos u16, speed u16, load u16, volt u8, temp u8).
- [ ] Tests: checksums against hand-computed packets for 2 servos; enc15/dec15 round trip incl. −30719; a status
  packet with a bad checksum is rejected; a missing servo leaves `ok=false` (Review Focus 3).
- [ ] RED → implement → GREEN; commit.

### Task 5: TARGETS / STATE frames (C++ and Python)

**Files:** Create `teensy_microros/rt/frames.h`; extend `teensy_proto.py`; tests in both; fixtures `teensy_targets.bin`, `teensy_state.bin`.

**Interfaces:** little-endian payloads (before wrap):
- TARGETS (54 B): `type u8 = 0x01 | seq u16 | flags u8 (b0 torque_R, b1 torque_L, b2 neck_on, b3 drive_on) | goals i16[18] (display steps, SERVO_IDS order) | arm_speed u16 | grip_speed u16 | neck_speed u16 (steps/s) | arm_torque u16 | grip_torque u16 (0–1000) | drive_v i16 (mm/s) | drive_w i16 (mrad/s)`.
- STATE (147 B): `type u8 = 0x81 | seq u16 | echo u16 | flags u8 (b0 rt_active, b1 holding, b2 bus_error, b3 stop_front, b4 stop_back, b5 torque_R, b6 torque_L, b7 neck_torque) | present i16[18] (display steps, 0x7FFF = no reply) | enc i32[2] | sonar_cm u16[4] (0xFFFF none) | load i8[18] (%) | temp u8[18] (°C) | volt_dv u8`.
- C++: `struct Targets`, `struct State`, `size_t pack_state(const State&, uint8_t*)`, `bool parse_targets(const uint8_t*, size_t, Targets*)`.
- Python: `TargetsFrame`, `StateFrame` dataclasses with `pack()` / `parse(payload)`.
- [ ] Tests: sizes 54 / 147; field offsets; Python-packed TARGETS fixture parses in C++ with every field equal;
  C++-packed STATE (written by the host test to `build/teensy_state_cpp.bin`) parses in Python (test skips with a
  message if the C++ test has not run).
- [ ] RED → implement → GREEN; commit.

### Task 6: Firmware integration (compile only)

**Files:** Modify `teensy_microros/teensy_microros.ino`, `teensy_microros/Makefile`.

- [ ] FQBN → `usb=serial3`; `SerialUSB2.begin()`; a `Deframer` on SerialUSB2; `rtTick()` every 10 ms while
  realtime is active: for torqued groups compute clamped goals (`clamp_goal`, `display_to_multiturn` with the last
  present), one SYNC_WRITE, one SYNC_READ of register 56 × 8 bytes for all 18, pack and send STATE; drive and sonar
  fields carry the existing encoder/sonar readings (wheels themselves stay off until phase 4: `drive_on` is ignored).
- [ ] Torque transitions only when a flag changes: on → write goal = present first, then torque on (as
  `armTorqueCmd` does); off → torque off.
- [ ] Watchdog: holding → goals = present for torqued servos, drive 0; `holding` flag in STATE.
- [ ] Console: motion commands refused while active; `RT STOP` ends realtime with torque off; `RT STATUS` prints
  active, holding, frames ok/bad, loop max µs.
- [ ] Loop budget: micro-ROS ping timeout 5 ms, `spin_some` 0 ms; `armWatchdog()` skipped while realtime runs; track
  `loop_max_us` (printed in the heartbeat).
- [ ] Neck: IDs 21/22 join the realtime servo list; their ranges load from the same EEPROM table
  (`rangeLoad(21/22)`); a new console command `NECK RANGE <pan|tilt> <lo> <hi>` stores them (torque off only).
  The SG90 `SERVO` path stays for the old pins but is refused while realtime is active.
- [ ] Verify: install the Teensy core and the micro_ros_arduino library used on the Jetson into arduino-cli on the
  Mac (pre-approved downloads) and `arduino-cli compile --fqbn teensy:avr:teensy41:usb=serial3,... .` succeeds.
  `make host-test` still passes. Commit. **Do not flash.**

### Task 7: Joint calibration model

**Files:** Create `teleop/teleopd/teleopd/calibration.py`, `teleop/teleopd/tests/test_calibration.py`.

**Interfaces:** `JointCal(servo_id: int, joint: str, center: int, sign: int, lo: int, hi: int)`;
`Calibration.load(path=~/.config/gerdoo/joint_cal.json) -> Calibration` (missing file → empty);
`.to_display(joint, rad) -> int | None` (None = uncalibrated), `.to_rad(joint, display) -> float | None`,
`.save(path)`; `STEPS_PER_RAD = 4096 / (2π)`. Joint names: `R_j1..R_j7, R_gripper, L_j1.., L_gripper, neck_pan, neck_tilt`; servo ids per `SERVO_IDS`.
- [ ] Tests: round trip; sign −1; clamps to lo/hi; uncalibrated → None; file round trip. RED → GREEN; commit.

### Task 8: RealRobot backend and FakeTeensy

**Files:** Create `teleop/teleopd/teleopd/fake_teensy.py`, `teleop/teleopd/teleopd/real_robot.py`, `teleop/teleopd/tests/test_real_robot.py`.

**Interfaces:**
- `FakeTeensy`: in-memory firmware emulation (`write(bytes)`, `read() -> bytes`, `advance(dt)`): parses TARGETS,
  moves servos toward clamped goals at the frame's speeds, applies the 200 ms watchdog, emits STATE every 10 ms of
  emulated time; `disconnect()` / `reconnect()`; per-servo `present_missing` set.
- `RealRobot(transport, calibration, arms=(), neck=True)` implements `RobotBackend`: `apply(targets, dt)` packs one
  TARGETS (rad → display via calibration; arms only for enabled sides; neck when `neck=True` and calibrated);
  `state()` returns the latest STATE as `RobotState` (display → rad; missing → previous value, flagged);
  `neck_at(t) -> tuple[float, float] | None` interpolates a 2 s history; `link_ok` property (STATE within 100 ms).
  Real transport: `SerialTransport(port)` (pyserial, a reader thread feeding the deframer).
- [ ] Tests: neck target → FakeTeensy neck moves; arms disabled → arm goals never torque; a missing neck reply
  (Review Focus 3); disconnect → `link_ok` false within 100 ms and torque is not re-enabled on reconnect without a
  new torque flag (Review Focus 5); `neck_at` interpolation. RED → GREEN; commit.

### Task 9: teleopd on the real backend

**Files:** Modify `teleop/teleopd/teleopd/server.py`, `teleop/teleopd/teleopd/modes.py`, `teleop/teleopd/teleopd/__main__.py`; tests in `test_server.py`, `test_modes.py`.

- [ ] `ModeMachine(..., start_mode=Mode.LIMP)`; `TeleopCore` starts in `HOLD` when the backend reports torque on for
  any arm (Review Focus 2). Test: a backend that starts with torque on → first state shows HOLD, arms hold.
- [ ] Robot link loss (`backend.link_ok` false) counts as link loss for the mode machine (HOLD) and drive stops.
- [ ] CLI: `serve --robot --teensy /dev/serial/by-id/...-if04 [--arms none|right|both] [--video none|real|test]`;
  `--arms` defaults to `none` for the real robot in this phase. Refuses to start without `--robot` or `--sim`.
- [ ] RED → GREEN (FakeTeensy as the backend's transport); commit.

### Task 10: Real head video (Brio MJPEG pass-through)

**Files:** Create `teleop/teleopd/teleopd/camera.py`, `teleop/teleopd/tests/test_camera.py`; modify `server.py`.

**Interfaces:** `class CameraSource(Protocol): read() -> tuple[float, bytes] | None` (capture time, JPEG);
`V4L2MjpegSource(device="/dev/v4l/by-id/...-video-index0", size=(1280, 720), fps=30)` (OpenCV `CAP_V4L2`, FOURCC
MJPG, `CAP_PROP_CONVERT_RGB=0` to get the camera's own JPEG; a grabber thread keeps only the newest frame);
`FakeCameraSource(frames)`; `release_from_panel(base="http://127.0.0.1:8080")` posts `/api/camera/stop`
(best-effort, 1 s timeout). In the server, `--video real`: each new frame is tagged with
`backend.neck_at(t_capture)`; frames without a neck reading are dropped; fragments go to the app's video port.
- [ ] Tests: tagging uses the capture time (not send time); untagged frames dropped; newest-frame-wins; JPEG bytes
  passed through unchanged. RED → GREEN; commit.

### Task 11: Deploy script (written, not run), docs, log

**Files:** Create `teleop/deploy/install_teleopd.sh`, `teleop/deploy/teleopd.service`; modify `teleop/README.md`; log entry.
- [ ] The script rsyncs `teleop/` to the Jetson, creates the venv, installs the user unit (not enabled), and prints
  the flash command for the firmware; it refuses to run without `--i-reassembled-the-robot`. Document the first
  real session: flash, `NECK RANGE`, neck calibration, `teleopd serve --robot --arms none --video real`.
- [ ] Privacy scan; commit.
