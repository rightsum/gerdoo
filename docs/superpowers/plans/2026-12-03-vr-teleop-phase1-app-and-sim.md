# VR Teleop Phase 1 (Quest App + Simulated Gerdoo) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The person puts on the Quest 3S, opens "Gerdoo Teleop", and drives a simulated Gerdoo: look mode with a
neck that follows the head (pinned-picture reprojection on simulated camera frames), arms mode with the
start-pose rings and IK following, proportional grippers, driving with drive-assist warnings, the HUD and menu from
the mockup. No real robot motion in this phase.

**Architecture:** A Python service `teleopd` (runs on the Mac now, on the Jetson later) owns mapping, IK, the mode
state machine and drive assist, and talks to a `RobotBackend`; phase 1 ships `SimRobot` (+ simulated cameras,
sonar, LiDAR). A native Godot 4 OpenXR app on the Quest is a thin client: it sends head/controller poses at
headset rate over UDP and draws state and video. A generated `rig.json` (from the URDF + meshes) is the single
kinematic description both sides read.

**Tech Stack:** Python ≥ 3.10 (numpy, Pillow; trimesh for the asset tool; pytest), Godot 4 (latest stable 4.x at
install time) + OpenXR + `godot_openxr_vendors` (Meta), Android SDK/JDK 17 on the Mac, adb sideload.

**Spec:** `docs/superpowers/specs/2026-12-03-vr-teleop-quest-native-design.md` (approved 2026-12-03). Mockup:
the Claude Design canvas linked in the spec. Phase = the spec's build-order step 1.

## Global Constraints

- **No real robot motion and no deploys** (Jetson, Teensy) until the person has assembled the robot and turned it
  on (the person, 2026-12-03). Everything is developed and tested against the sim and the web demo's room.
  `teleopd` runs only with `--sim` in this phase.
- Neck limits: pan ±90°, tilt −15° to +30° (URDF `neck_tilt` axis (0,−1,0): positive tilt looks up). No roll.
- Link watchdog: no fresh authenticated control packet for **0.2 s** → arms hold (powered), wheels stop.
- Unattended hold: **120 s**, or sooner if any arm servo reaches **60 °C** → fold slowly → limp.
- Engage: hands within **3 cm and 15°** of the rings, held still **1 s**, then follow ramps over **3 s**.
- Grip: squeeze 0–1 proportional; grip force cap default **40%**; arm scale default **1.0**.
- Drive: top speed **0.30 m/s**; assist zones clear > 0.60 m, amber 0.30–0.60 m, red < 0.30 m, stop ≤ 0.15 m in
  the direction of travel (stop is always on, even with assist Off); assist default **Warn + slow**.
- Battery `low` mid-session: warn, **60 s**, then fold and limp; X blocked; neck faces forward; driving allowed.
  `charging_in_place`: no driving. `charging_locked` / `stranded`: nothing new moves. Unknown mode: allow.
- Neck-follow is **off at connect**; nothing moves until the person presses a button.
- Left arm: config flag; real robot will run right-arm-only until calibrated. Sim default: both arms.
- Rates: control loop 100 Hz; state to the app 50 Hz; LiDAR 5 Hz; sim head video 25 fps, wrist video 15 fps.
- Ports (UDP): `teleopd` listens on **47100**; the app receives state on **47110** and video on **47111**.
- Secrets: the pairing key lives in `~/.config/gerdoo/teleop_key` (Mac/Jetson) and `user://pair.cfg` (Quest).
  `pair.cfg`, keys and IP addresses never enter the repo. Add `teleop/**/pair.cfg`, `teleop/**/.venv/`,
  `teleop/quest-app/build/`, `teleop/quest-app/.godot/` to `.gitignore` in Task 1.
- Commits: **local only** on branch `feat/vr-teleop` (no push; the person, 2026-12-03); privacy scan of the staged
  diff before each commit (no IPs, keys, names, emails). Each task ends with a commit.
- Downloads (Godot editor, export templates, the vendors plugin, pip packages) are pre-approved by the person
  ("fully autonomous", 2026-12-03); record versions in `teleop/README.md`.
- ElRobot meshes are NormaCore's: copy `sim/web/meshes/elrobot/LICENSE` and `NOTICE` next to the derived `.glb`s.

## Review Focus

1. **Out-of-order or duplicate UDP packets:** an older control packet arriving after a newer one must be ignored
   (seq per session), never re-applied. Test in Task 4.
2. **App restarted mid-follow (new session id):** treated as link loss → HOLD; the new session never inherits the
   old engage origin; X and the rings are needed again. Test in Task 8.
3. **A controller loses tracking or reports non-finite values while following:** HOLD, never a jump to the origin.
   Tests in Task 4 (non-finite rejected) and Task 5 (tracking flag → HOLD).
4. **Recentre (right stick press) while following:** moves the HUD and rings only; the arms do not jump.
   Test in Task 3.
5. **Arm scale changed in the menu while following:** the mapping re-bases at the change; the arm does not jump.
   Test in Task 3.

---

## File Structure

```
teleop/
  README.md                         run the sim, build/install the app, pairing (Task 18)
  tools/build_robot_assets.py       URDF + STL -> rig.json + .glb meshes (Task 1)
  sim_room.json                     the web demo's room (walls, table, crate, person, chair), ROS axes (Task 7)
  fixtures/                         golden packets shared by Python and GDScript tests (Task 4)
  teleopd/                          Python service
    pyproject.toml
    teleopd/config.py               every number from Global Constraints, one dataclass per area
    teleopd/frames.py               Pose, quaternion helpers, Godot <-> ROS axes
    teleopd/kinematics.py           Rig loading, ArmChain FK, head camera pose
    teleopd/ik.py                   damped-least-squares IK with analytic Jacobian
    teleopd/mapping.py              head -> neck, controller -> arm target, squeeze -> grip, workspace clamp, sticks -> drive
    teleopd/protocol.py             packet formats + HMAC auth + nonces
    teleopd/modes.py                arm/neck/drive mode state machine
    teleopd/assist.py               drive assist
    teleopd/backend.py              Targets, RobotState, RobotBackend protocol
    teleopd/sim_robot.py            SimRobot + SimWorld (room, sonar, LiDAR)
    teleopd/test_video.py           test-pattern JPEG source for the UDP video path, delay line
    teleopd/server.py               asyncio UDP server wiring everything at 100 Hz
    teleopd/pairing.py              key creation, pair.cfg writer
    teleopd/__main__.py             CLI: serve, pair, fixtures
    tests/test_*.py
  quest-app/                        Godot project
    project.godot, export_presets.cfg, main.tscn
    addons/godotopenxrvendors/      vendor plugin (downloaded, Task 9)
    assets/robot/                   rig.json, *.glb, ELROBOT_LICENSE, ELROBOT_NOTICE (Task 1)
    net/protocol.gd, net/link.gd, net/video_receiver.gd, net/settings.gd
    xr/input_reader.gd, xr/head_patch.gd, xr/head_patch.gdshader, xr/pointer.gd
    sim/sim_room.gd, sim/sim_cameras.gd   the room + full-size robot rendered from the head and wrist cameras
    robot/robot_twin.gd
    hud/hud_model.gd, hud/hud.tscn, hud/hud.gd, hud/rings.gd, hud/arms_layout.gd, hud/drive_warn.gd, hud/menu.gd
    tests/run_tests.gd, tests/t.gd, tests/test_*.gd
```

---

### Task 1: Robot rig and meshes (`rig.json` + `.glb`) and Python FK

**Files:**
- Create: `teleop/tools/build_robot_assets.py`, `teleop/teleopd/pyproject.toml`, `teleop/teleopd/teleopd/__init__.py`,
  `teleop/teleopd/teleopd/frames.py`, `teleop/teleopd/teleopd/kinematics.py`, `teleop/teleopd/tests/test_kinematics.py`,
  `teleop/teleopd/tests/test_frames.py`
- Generated (committed): `teleop/quest-app/assets/robot/rig.json`, `teleop/quest-app/assets/robot/*.glb`,
  `ELROBOT_LICENSE`, `ELROBOT_NOTICE`
- Modify: `.gitignore`

**Interfaces:**
- Produces:
  - `rig.json` schema v1: `{"version":1, "joints":[{name,type,parent,child,xyz,rpy,axis,lower,upper,mimic|null}] (parent before child), "links":{name:{"visuals":[{mesh,xyz,rpy,color}]}}, "tcp":{"L"|"R":{link,xyz,approach,up}}, "head_camera":{"link":"neck_tilt","xyz":[0.04,0,0]}, "elbow_link":{"L":"L_ST3215_4_v1_1","R":"R_ST3215_4_v1_1"}}`
  - `frames.Pose(p: np.ndarray(3), R: np.ndarray(3,3))` (frozen dataclass); `quat_to_mat(q_xyzw) -> (3,3)`;
    `mat_to_quat(R) -> (4,) xyzw`; `G2R: (3,3)` with `ros = G2R @ godot`; `godot_pose_to_ros(p, q_xyzw) -> Pose`;
    `ros_vec_to_godot(v) -> (3,)`; `rot_z(a) -> (3,3)`; `yaw_of(R) -> float`
  - `kinematics.RIG_PATH` (= `teleop/quest-app/assets/robot/rig.json`); `Rig.load(path=RIG_PATH) -> Rig`;
    `Rig.arm(side: "L"|"R") -> ArmChain`; `ArmChain.joint_names: list[str]` (`f"{side}_j{i}"`, i=1..7),
    `ArmChain.lower/upper: np.ndarray(7)`, `ArmChain.fk(q: np.ndarray(7)) -> ArmFK`;
    `ArmFK(tcp: np.ndarray(3), approach: (3,), up: (3,), R: (3,3), elbow: (3,), origins: (7,3), axes: (7,3))`
    all in `base_link` (metres, ROS axes); `Rig.head_camera(pan: float, tilt: float) -> Pose`;
    `Rig.head_rest() -> np.ndarray(3)` (= head camera position at pan = tilt = 0); `MIRROR = np.array([-1,1,1,1,-1,1,-1])`;
    `FOLD_L = np.array([-1.2741, 0.9076, 0.576, -0.1571, 2.3562, 1.7628, 1.4137])`, `FOLD_R = FOLD_L * MIRROR`
    (the teaser's folded idle pose).

- [ ] **Step 1:** Install into a new venv: `numpy`, `pillow`, `trimesh`, `pytest`. `python3 -m venv teleop/teleopd/.venv` and install; add the `.gitignore` lines
  from Global Constraints.
- [ ] **Step 2: Write `build_robot_assets.py`**: parse `sim/web/gerdoo.urdf`; for each visual STL under
  `sim/web/meshes/` export a `.glb` (trimesh, merged per link, metres); compute each TCP the teaser's way
  (`build/teaser/assets/stage.js:662` `buildGrip`): in the `<S>_Gripper_Base_v1_1` frame, `axis` = unit vector from
  the base mesh's bounding-box centre to the jaws' union centre, `tip = jaws_centre + axis * extent_along_axis * 0.28`,
  `approach = axis`, `up` = unit component of (camera-box centre − tip) orthogonal to `axis`; write `rig.json`;
  copy the ElRobot LICENSE/NOTICE. Run it: `teleop/teleopd/.venv/bin/python teleop/tools/build_robot_assets.py`.
  Expected: `rig.json` plus one `.glb` per visual link.
- [ ] **Step 3: Write failing tests** `test_frames.py`:
  `test_godot_forward_is_ros_x` (`G2R @ [0,0,-1] == [1,0,0]`), `test_godot_left_is_ros_y` (`[-1,0,0] -> [0,1,0]`),
  `test_up_is_up`, `test_quat_roundtrip` (random unit quats, `mat_to_quat(quat_to_mat(q))` equals ±q within 1e-9).
  `test_kinematics.py`:
  `test_fk_mirror` (for q in [zeros, FOLD_L]: `R.fk(q*MIRROR).tcp == L.fk(q).tcp * [1,-1,1]` within 1 mm),
  `test_j1_rotation_keeps_radius` (distance from tcp to the j1 axis line constant within 0.5 mm over j1 ∈ [−1, 1]),
  `test_reach_bound` (500 seeded-random q within limits: `|tcp − origins[0]| ≤ 0.46`),
  `test_positive_tilt_looks_up` (camera forward z-component at tilt=+0.3 > at tilt=0 > at tilt=−0.2),
  `test_head_rest_height` (`0.28 < head_rest()[2] < 0.36`).
- [ ] **Step 4:** Run `cd teleop/teleopd && .venv/bin/python -m pytest -q` → FAIL (modules missing).
- [ ] **Step 5: Implement** `frames.py` and `kinematics.py` to the Interfaces above. FK walks `joints` in file
  order with 4×4 transforms (URDF `rpy` = fixed-axis XYZ); `mimic` joints follow their master.
- [ ] **Step 6:** Run the tests → PASS.
- [ ] **Step 7: Checkpoint** (privacy scan, local commit).

### Task 2: IK (damped least squares, analytic Jacobian)

**Files:** Create `teleop/teleopd/teleopd/ik.py`, `teleop/teleopd/tests/test_ik.py`

**Interfaces:**
- Consumes: `ArmChain`, `ArmFK` (Task 1).
- Produces: `IKConfig(w_dir=0.35, w_up=0.20, w_elbow=0.8, elbow_max_z=0.30, lam2=4e-4, step_clamp=0.15, limit_margin=0.02, max_iter=20, tol_pos=8e-4, tol_dir=0.01)`;
  `IKResult(q: np.ndarray(7), pos_err: float, dir_err: float, elbow_excess: float, iterations: int, reached: bool)`;
  `ArmIK(chain: ArmChain, cfg: IKConfig = IKConfig())`;
  `ArmIK.solve(pos: np.ndarray(3), approach: (3,), up: (3,) | None, seed: np.ndarray(7), max_iter: int | None = None) -> IKResult`.
  `reached` = `pos_err ≤ 0.004`.

- [ ] **Step 1: Write failing tests:**
  `test_roundtrip` (200 seeded-random q within limits with `fk(q).elbow[2] ≤ 0.30`: solve for `fk(q)` tcp/approach/up
  from seed `FOLD` with `max_iter=300` → `pos_err < 0.004` for ≥ 95% of cases),
  `test_respects_limits` (every returned q within `[lower+0.02, upper−0.02]`),
  `test_unreachable_is_graceful` (target 1.0 m away: returns, `reached is False`, no exception, finite q),
  `test_elbow_cap` (target that the free solver reaches with elbow above 0.30: result elbow z ≤ 0.305),
  `test_warm_start_fast` (from a solved q, move target 5 mm: `iterations ≤ 5` and wall time < 5 ms),
  `test_ready_pose_solvable` (R: pos (0.32, −0.20, 0.12), approach normalised (1, 0, −0.9), seed FOLD_R, max_iter 300 → `reached`).
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3: Implement** `ArmIK.solve`. Residual `r = [pos − tcp (3), w_dir·(approach − a) (3), w_up·(up − u) (3, omitted when up is None), w_elbow·min(0, elbow_max_z − elbow_z) (1)]`.
  Jacobian columns from one FK per iteration: for joint i with origin `o_i`, axis `z_i`: position `z_i × (tcp − o_i)`,
  direction `z_i × a` and `z_i × u` (scaled by weights), elbow z `(z_i × (elbow − o_i))_z` for joints before the
  elbow link, else 0. Step `dq = Jᵀ (J Jᵀ + lam2·I)⁻¹ r`, each component clamped to ±`step_clamp`, then joint limits
  minus `limit_margin` (the teaser's solver, `stage.js:722`, with analytic columns).
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5: Checkpoint.**

### Task 3: Mapping (neck, arms, grip, drive sticks)

**Files:** Create `teleop/teleopd/teleopd/config.py`, `teleop/teleopd/teleopd/mapping.py`, `teleop/teleopd/tests/test_mapping.py`

**Interfaces:**
- Consumes: `Pose`, `godot_pose_to_ros`, `rot_z`, `yaw_of` (Task 1).
- Produces (config.py): `NeckConfig(pan_min=-90°, pan_max=90°, tilt_min=-15°, tilt_max=30°, max_rate=300°/s)` (stored in radians);
  `Workspace(x=(0.05,0.55), y=(-0.45,0.45), z=(0.01,0.40), body_radius=0.17)`;
  `GripConfig(open=1.7, closed=0.6, force_cap=0.40)`;
  `DriveConfig(max_v=0.30, max_w=1.0, deadzone=0.12, accel_v=0.5, accel_w=2.0)`;
  `EngageConfig(tol_m=0.03, tol_deg=15.0, still_s=1.0, still_speed=0.05, ramp_s=3.0)`;
  `Timing(link_timeout=0.2, hold_limit=120.0, hold_temp_c=60.0, low_battery_grace=60.0)`.
- Produces (mapping.py):
  - `class OperatorFrame`: `recenter(head_pos_godot: np.ndarray(3), head_quat_xyzw: np.ndarray(4)) -> None` sets
    `rest_pos` (Godot xyz of the head) and `yaw` (head yaw about Godot +Y);
    `to_robot_aligned(p_godot) -> np.ndarray(3)` = `rot_z(−yaw) @ (G2R @ (p − rest_pos))`;
    `pose_to_robot_aligned(p_godot, q_xyzw) -> Pose` (same position rule; `R = rot_z(−yaw) @ godot_pose_to_ros(p, q).R`).
  - `head_to_neck(head_q_xyzw, frame: OperatorFrame, prev: tuple[float,float], dt: float, cfg: NeckConfig) -> tuple[float,float]`
    (yaw relative to `frame.yaw`, pitch; roll ignored; clamp; rate limit `max_rate·dt`).
  - `class ArmMapper`: `engage(ctrl: Pose, grip: Pose, scale: float) -> None` (ctrl in robot-aligned operator frame,
    grip in `base_link`); `target(ctrl: Pose) -> tuple[Pose, bool]` (target in `base_link`, `clamped` flag);
    `set_scale(scale: float, ctrl_now: Pose, grip_now: Pose) -> None` re-bases at the current poses.
    Position `grip.p + scale·(ctrl.p − ctrl0.p)`, rotation `(ctrl.R @ ctrl0.Rᵀ) @ grip0.R`.
  - `clamp_workspace(p, ws: Workspace) -> tuple[np.ndarray, bool]` (box clamp, then push radially out of the
    `body_radius` cylinder about the base z-axis).
  - `squeeze_to_grip(s: float, cfg: GripConfig) -> float` (s clamped to [0,1]; `open + s·(closed − open)`).
  - `sticks_to_drive(r_stick_y: float, l_stick_x: float, prev: tuple[float,float], dt: float, cfg: DriveConfig) -> tuple[float,float]`
    (deadzone, `v = y·max_v`, `w = −x·max_w`, accel limits).
- [ ] **Step 1: Write failing tests:**
  `test_neck_follows_yaw_and_pitch` (head yawed +30° left, pitched +10° → (0.5236, 0.1745) after enough dt),
  `test_neck_clamps` (yaw 120° → pan 90°; pitch −40° → tilt −15°; pitch +50° → +30°),
  `test_neck_ignores_roll` (roll 30° changes nothing),
  `test_neck_rate_limit` (dt 0.01, step ≤ 3°),
  `test_neck_relative_to_recenter` (recentred at yaw 40°: head at 40° → pan 0),
  `test_arm_follows_delta` (engage, then controller +5 cm robot-forward → target +5 cm x, same R),
  `test_arm_scale` (scale 0.5 → +2.5 cm),
  `test_scale_change_no_jump` (Review Focus 5: set_scale mid-motion → target unchanged at that instant within 1e-9),
  `test_recenter_no_jump` (Review Focus 4: `OperatorFrame.recenter` during follow does not change `ArmMapper.target`
  for the same controller pose, because ArmMapper keeps the frame captured at engage),
  `test_workspace_clamp` (z 0.6 → 0.40, clamped True; point at (0.05, 0, 0.2) → pushed to radius 0.17),
  `test_squeeze` (0 → 1.7, 1 → 0.6, 1.4 → 0.6, −1 → 1.7),
  `test_sticks` (deadzone 0.1 → 0; full forward → 0.30 after ramp; stick right → negative w).
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement to the Interfaces. **Step 4:** Run → PASS. **Step 5:** Checkpoint.

### Task 4: Wire protocol and authentication

**Files:** Create `teleop/teleopd/teleopd/protocol.py`, `teleop/teleopd/tests/test_protocol.py`, `teleop/fixtures/*`

**Interfaces:** all little-endian; `hmac16` = first 16 bytes of HMAC-SHA256(key, all preceding bytes).
- `ControlPacket` (160 B): `0 b"GDC1" | 4 session u32 | 8 seq u32 | 12 nonce u32 | 16 t_quest_us u64 | 24 flags u16 (b0 focused, b1 head_tracked, b2 left_tracked, b3 right_tracked) | 26 buttons u16 (b0 X, b1 Y, b2 A, b3 B, b4 L_stick_click, b5 R_stick_click, b6 L_trigger_click, b7 R_trigger_click) | 28 head pos f32×3, quat xyzw f32×4 | 56 left pos/quat | 84 right pos/quat | 112 l_squeeze, r_squeeze, l_trigger, r_trigger f32 | 128 l_stick xy f32×2, r_stick xy f32×2 | 144 hmac16`. Poses in Godot XR space (Y-up, −Z forward), aim pose for controllers.
- `StatePacket` (230 B + note + 16): `0 b"GDS1" | 4 seq u32 | 8 t_robot_us u64 | 16 nonce u32 | 20 echo_seq u32 | 24 echo_t_quest_us u64 | 32 mode u8 | 33 neck_follow u8 | 34 flags u16 (b0 left_avail, b1 right_avail, b2 sim, b3 x_blocked, b4 drive_blocked, b5 clamped_L, b6 clamped_R) | 36 settings_rev u16 | 38 match_bits u8 | 39 battery_pct u8 (255 unknown) | 40 progress f32 | 44 joints f32×18 (L j1..j7, L grip 0–1, R j1..j7, R grip 0–1, neck pan, neck tilt; measured, rad) | 116 ring_L pos f32×3 quat f32×4 (relative to robot head rest, ROS axes) | 144 ring_R | 172 op_rest_pos f32×3 (Godot) | 184 op_rest_yaw f32 | 188 drive_v, drive_w, drive_cap f32 | 200 sonar_cm u16×4 (FL, FR, BL, BR; 0xFFFF none) | 208 lidar_min_cm u16 | 210 lidar_min_bearing_deg i16 | 212 assist_level u8 | 213 assist_side u8 (0 none, 1 FL, 2 FR, 3 BL, 4 BR, 5 lidar) | 214 battery_mode u8 (0 unknown, 1 normal, 2 low, 3 charging_locked, 4 charging_in_place, 5 stranded) | 215 note_len u8 (≤ 160) | 216 base_x f32 | 220 base_y f32 | 224 base_yaw f32 (odometry / sim pose in the room, ROS axes) | 228 note_id u16 | 230 note utf8 | hmac16`.
- `LidarPacket`: `b"GDL1" | seq u32 | t u64 | count u16 | ranges_mm u16×count (0 none) | hmac16`.
- `SettingsPacket`: `b"GDP1" | session u32 | seq u32 | nonce u32 | rev u16 | count u8 | (key u8, value f32)×count | hmac16`; keys: 1 arm_scale [0.5, 1.5], 2 max_joint_speed_dps [30, 270], 3 grip_force_cap [0.1, 1.0], 4 strength [0.3, 1.0], 5 drive_assist {0 off, 1 warn, 2 warn_slow}, 6 max_drive_speed [0.05, 0.30].
- `VideoFragment` (no HMAC; 32 B header + ≤ 1200 B): `b"GDV1" | cam u8 (0 head, 1 L wrist, 2 R wrist) | pad u8 | frag_idx u16 | frag_count u16 | payload_len u16 | frame_id u32 | t_capture_us u64 | pan f32 | tilt f32 | payload`.
- Python: dataclasses of the same names; `pack_control/unpack_control(b, key)`, `pack_state/unpack_state`,
  `pack_lidar/unpack_lidar`, `pack_settings/unpack_settings`, `fragment_jpeg(cam, frame_id, t_us, pan, tilt, jpeg) -> list[bytes]`,
  `parse_fragment(b) -> VideoFragment`; `AuthError`, `FormatError` (bad magic/length/non-finite).
  `class NonceBook(window_s=5.0)`: `issue(now) -> int` (new random u32 every 1 s), `valid(nonce, now) -> bool`.
  `class SessionGate`: `accept(pkt: ControlPacket) -> bool` (rejects seq ≤ last seq of the current session;
  a new session id replaces the current one only when its nonce is valid).
- `python -m teleopd fixtures` writes `teleop/fixtures/{control,state,lidar,settings,video}.bin` + `.json` (fields),
  key = 32 bytes of 0x11.

- [ ] **Step 1: Write failing tests:** roundtrip for each packet; `test_state_offsets` (pack with known fields, read
  bytes at the offsets above with `struct`); `test_bad_hmac_raises`; `test_nonfinite_pose_rejected` (Review Focus 3:
  NaN in left pos → `FormatError`); `test_out_of_order_dropped` (Review Focus 1: seq 10 then 9 → second refused;
  duplicate 10 refused); `test_stale_nonce_not_accepted_as_new_session`; `test_fragment_reassembly_sizes`
  (300 kB JPEG → fragments ≤ 1232 B, `frag_count` consistent); `test_fixtures_stable` (regenerate equals committed bytes).
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement; generate fixtures. **Step 4:** Run → PASS. **Step 5:** Checkpoint.

### Task 5: Mode state machine

**Files:** Create `teleop/teleopd/teleopd/modes.py`, `teleop/teleopd/tests/test_modes.py`

**Interfaces:**
- Produces: `Mode(IntEnum) LIMP=0 UNFOLDING=1 MATCHING=2 RAMPING=3 FOLLOWING=4 FOLDING=5 HOLD=6 LOCKED=7`;
  `ArmCmd(Enum) LIMP, GOTO_READY, GOTO_FOLD, HOLD, FOLLOW`; `NeckCmd(Enum) HOLD, FOLLOW, FORWARD`;
  `Battery(IntEnum)` = protocol `battery_mode` values;
  `Inputs(t, link_ok, focused, tracked_L, tracked_R, x, a, l_click, r_click (press edges, bool), sticks_centered, hands_matched, hands_still, arms_at_target, max_servo_temp_c, battery)`;
  `Note(id: int, text: str)`;
  `Outputs(mode, arm: ArmCmd, gain: float, neck: NeckCmd, neck_follow: bool, drive_allowed: bool, x_blocked: bool, recenter: bool, progress: float, notes: list[Note])`;
  `ModeMachine(engage: EngageConfig, timing: Timing)`, `step(inp: Inputs) -> Outputs`.
- [ ] **Step 1: Write failing tests** (time injected through `Inputs.t`), one per rule:
  `test_starts_limp_neck_off_with_prompt` (note "Press A to let the neck follow your head");
  `test_a_toggles_neck`; `test_x_unfolds_then_matches` (X → UNFOLDING with GOTO_READY and `recenter=True`;
  arms_at_target → MATCHING);
  `test_match_needs_one_second_still` (0.9 s → MATCHING; 1.0 s → RAMPING; a break resets the timer);
  `test_ramp_three_seconds` (gain 0.5 at 1.5 s; FOLLOWING at 3.0 s, gain 1.0);
  `test_x_off_folds_then_limp`;
  `test_link_loss_holds` (link_ok False while FOLLOWING → HOLD, ArmCmd.HOLD, drive not allowed);
  `test_unfocused_holds` (headset off);
  `test_tracking_lost_holds` (Review Focus 3);
  `test_hold_folds_after_120s` and `test_hold_folds_at_60C`;
  `test_x_from_hold_goes_to_matching` (no unfold);
  `test_emergency_hold` (l_click while FOLLOWING → HOLD, note "Emergency hold"; drive blocked until sticks centred);
  `test_r_click_recenters` (`recenter=True`, mode unchanged);
  `test_low_battery_grace` (battery LOW while FOLLOWING: note at once, still FOLLOWING at 59.9 s, FOLDING at 60 s,
  then `x_blocked`; neck FORWARD; drive allowed);
  `test_charging_in_place_blocks_drive`; `test_locked_modes` (charging_locked/stranded: X ignored; arms out → HOLD,
  then LIMP (not fold) after 120 s); `test_unknown_battery_allows`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS. **Step 5:** Checkpoint.

### Task 6: Drive assist

**Files:** Create `teleop/teleopd/teleopd/assist.py`, `teleop/teleopd/tests/test_assist.py`

**Interfaces:**
- Produces: `AssistSetting(IntEnum) OFF=0 WARN=1 WARN_SLOW=2`; `AssistLevel(IntEnum) CLEAR=0 AMBER=1 RED=2 STOP=3`;
  `AssistResult(level, side: int (protocol assist_side), nearest_m: float | None, v_cap: float, v: float, w: float)`;
  `drive_assist(v: float, w: float, sonar_m: dict[str, float | None], lidar_front_m: float | None, lidar_back_m: float | None, setting: AssistSetting, max_v: float) -> AssistResult`.
  Relevant sensors: v > 0 → FL, FR, lidar front (±30°); v < 0 → BL, BR, lidar back; v = 0 → all, caps unused.
  Levels: > 0.60 CLEAR, 0.30–0.60 AMBER, 0.15–0.30 RED, ≤ 0.15 STOP. WARN_SLOW cap: max_v when CLEAR; linear from max_v
  at 0.60 m to 0.05 at 0.15 m; STOP → 0 toward the obstacle. WARN and OFF: no cap except STOP (always on). OFF reports CLEAR.
- [ ] **Step 1: Write failing tests:** `test_clear`, `test_amber_cap_value` (nearest 0.45 m, WARN_SLOW, max 0.30 →
  v_cap 0.2167 ± 1e-3), `test_stop_forward_allows_reverse` (FL 0.12 m: v=+0.2 → 0; v=−0.2 → −0.2),
  `test_warn_has_no_cap`, `test_off_still_stops`, `test_side_reported` (FL nearest → side 1), `test_lidar_counts`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS. **Step 5:** Checkpoint.

### Task 7: Simulated robot, the web demo's room, test video

**Files:** Create `teleop/sim_room.json`, `teleop/teleopd/teleopd/backend.py`, `teleop/teleopd/teleopd/sim_robot.py`,
`teleop/teleopd/teleopd/test_video.py`, `teleop/teleopd/tests/test_sim.py`

**Interfaces:**
- `sim_room.json` (transcribed from `sim/web/index.html:383-395`, three.js (x, y-up, z) → ROS (x, −z, y)):
  `{"version":1, "boxes":[{"name","center":[x,y,z],"size":[sx,sy,sz]}], "cylinders":[{"name","center":[x,y,z],"radius","height"}], "start":[0,0,0]}`
  (walls h 0.5 around x ∈ [−0.45, 2.7], y ∈ [−1.75, 1.75]; table top 0.74 m on four legs; crate 0.45×0.35×0.40 m at
  (2.05, −1.0); a standing person (two legs + body) at (1.25, −0.32/−0.56); chair at (0.7, −1.25)). The robot starts at
  the origin facing +x, as in the web demo.
- Produces (backend.py): `Targets(arm_q: dict[str, np.ndarray | None], grip: dict[str, float], torque: dict[str, bool], neck: tuple[float,float] | None, drive: tuple[float,float], max_joint_speed: float, grip_force_cap: float, strength: float)`;
  `RobotState(t: float, arm_q: dict[str, np.ndarray], grip: dict[str, float], torque: dict[str, bool], neck: tuple[float,float], drive: tuple[float,float], base_pose: tuple[float,float,float], max_servo_temp_c: float, sonar_m: dict[str, float | None], lidar_mm: np.ndarray | None, battery_pct: int | None, battery: Battery)`;
  `class RobotBackend(Protocol): apply(targets: Targets, dt: float) -> None; state() -> RobotState`.
- Produces (sim_robot.py): `SimWorld.load(path=teleop/sim_room.json)`; `SimWorld.sonar(pose) -> dict` (HC-SR04P at
  base corners (±0.12, ±0.09) m, height 0.08 m, facing ±x, 3 rays at −15°/0°/+15°, max 4.3 m); `SimWorld.lidar(pose) -> np.ndarray(360) mm`
  (plane at the rig's `lidar` joint height + 0.03 m; objects count only where the plane cuts them: the 0.40 m crate is
  below it, the table legs are not); `SimWorld.collides(pose, radius=0.17) -> bool`;
  `SimRobot(world, rig, arms=("L","R"), battery_pct=94, battery=Battery.NORMAL)`: joints move toward targets at
  ≤ `max_joint_speed` (default 4.7 rad/s); torque-off joints stay where they are; base integrates (v, w), applies the
  Teensy stop rule (nearest relevant sonar ≤ 0.15 m → v = 0 toward it) and never enters a collision; temperature 35 °C.
- Produces (test_video.py): `TestPatternCamera(size=(1280, 720))`, `.frame(frame_id: int, pan: float, tilt: float) -> bytes`
  (JPEG q80: grid, frame id, pan/tilt text) — exercises the UDP video path end to end; `DelayLine(delay_s)`:
  `push(t, item)`, `pop_ready(t) -> list`.
- [ ] **Step 1: Write failing tests:** `test_room_transcribed` (4 walls, table with 4 legs, crate, chair 4 legs + seat,
  person 3 cylinders), `test_joints_move_at_max_speed` (0 → 1 rad target, dt 0.1, speed 4.7 → 0.47), `test_limp_stays`,
  `test_base_turns`, `test_crate_seen_by_sonar_not_lidar` (robot at (1.5, −1.0) facing +x: FL/FR ≈ 0.33 m;
  lidar beam 0° ≥ 1.0 m), `test_table_legs_seen_by_lidar`, `test_teensy_stop_rule`, `test_no_driving_through_walls`,
  `test_pattern_is_jpeg`, `test_delay_line` (item pushed at t is popped at t + delay, not before).
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS. **Step 5:** Checkpoint.

### Task 8: `teleopd` server, pairing and CLI

**Files:** Create `teleop/teleopd/teleopd/server.py`, `teleop/teleopd/teleopd/pairing.py`, `teleop/teleopd/teleopd/__main__.py`,
`teleop/teleopd/tests/test_server.py`

**Interfaces:**
- Consumes: everything from Tasks 1–7.
- Produces:
  - `pairing.ensure_key(path=~/.config/gerdoo/teleop_key) -> bytes` (32 random bytes, file mode 0600);
    `pairing.write_pair_cfg(host: str, key: bytes, out: Path) -> None` (Godot ConfigFile text: `[robot] host=…, port=47100, key_hex=…`).
  - `ServerConfig(bind="0.0.0.0", port=47100, app_state_port=47110, app_video_port=47111, arms=("L","R"), video_delay_s=0.06)`.
  - `TeleopServer(cfg, backend: RobotBackend, rig: Rig, key: bytes, cameras: bool = True)`; `async run(stop: asyncio.Event)`.
    Each 10 ms tick: take the newest accepted control packet; derive press edges from button bits; compute
    `hands_matched` (each available arm: controller in the operator frame vs ring pose within `EngageConfig` tolerances,
    angle between controller approach (ROS x of its R) and ring approach ≤ 15°) and `hands_still` (controller speed
    < 0.05 m/s); `ModeMachine.step`; on `recenter` call `OperatorFrame.recenter`; on entering RAMPING call
    `ArmMapper.engage` per arm with the measured grip pose; in RAMPING/FOLLOWING `target = ArmMapper.target`,
    blend `q = q_meas + gain·(q_ik − q_meas)`; IK warm-started from the last solution; neck from `head_to_neck` when
    FOLLOW, `(0, 0)` when FORWARD; drive from `sticks_to_drive` → `drive_assist` (LiDAR sectors from the latest scan);
    `backend.apply`. Every 2nd tick send `StatePacket`; every 200 ms `LidarPacket`; video: head 25 fps / wrists
    15 fps through `DelayLine(video_delay_s)`, tagged with the neck angles **at capture**, only when started with
    `--video test` (default sim: the app renders the camera views itself, Task 12). Settings packets update
    scale (`ArmMapper.set_scale`), speeds, caps, assist; echoed via `settings_rev`. Replies go to the source IP of the
    newest accepted control packet.
  - CLI: `python -m teleopd serve --sim [--bind] [--port] [--arms both|right] [--video-delay-ms 60]
    [--sim-battery normal|low|charging_in_place|charging_locked|stranded] [--sim-battery-after-s N]` (switches the sim
    battery mode N seconds after start, so the person can feel the low-battery grace);
    `python -m teleopd pair --host <robot-ip> --out <file>` (prints the adb push command; never echoes the key);
    `python -m teleopd fixtures`.
- [ ] **Step 1: Write failing tests** (a fake client in the test over 127.0.0.1, real time, marked `slow`):
  `test_hello_gets_state_without_motion` (packet with unknown nonce → state reply, mode LIMP, joints unchanged);
  `test_full_engage_and_follow` (A → neck follows a 20° head yaw within 0.5 s; X → UNFOLDING → MATCHING; client puts
  controllers on the rings from state → RAMPING after 1 s → FOLLOWING after 3 s; controller +5 cm forward → sim R tcp
  +5 cm x within 6 mm);
  `test_silence_holds` (stop sending → HOLD within 0.25 s);
  `test_new_session_mid_follow_holds` (Review Focus 2: new session id → HOLD; following needs X again);
  `test_drive_assist_end_to_end` (drive at the low box: state assist_level reaches RED then STOP, sim base stops);
  `test_video_tags_capture_angles` (`--video test`: head fragment pan/tilt equal the neck angles at capture, not at send).
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run `pytest -q` (all) → PASS; run
  `python -m teleopd serve --sim` by hand: it prints its port and "waiting for headset". **Step 5:** Checkpoint.

### Task 9: Godot toolchain, project skeleton, test runner, first APK on the Quest

**Files:** Create `teleop/quest-app/project.godot`, `export_presets.cfg`, `main.tscn`, `tests/run_tests.gd`, `tests/t.gd`,
`tests/test_smoke.gd`; vendor plugin under `addons/godotopenxrvendors/`

**Interfaces:**
- Produces: `godot --headless --path teleop/quest-app --script res://tests/run_tests.gd` runs every `tests/test_*.gd`
  (each `extends RefCounted`, methods `test_*`), prints `N passed, M failed`, exit code 0 only if M = 0.
  `tests/t.gd` (`class_name T`): `static func eq(a, b, msg := "")`, `near(a: float, b: float, tol: float, msg := "")`,
  `vec_near(a: Vector3, b: Vector3, tol: float, msg := "")`, `ok(cond: bool, msg := "")`.
  Export: preset `Quest` (Android, arm64-v8a, Use Gradle Build on, XR Mode OpenXR, Meta vendor plugin enabled,
  package `org.gerdoo.teleop`, name "Gerdoo Teleop"), output `teleop/quest-app/build/gerdoo-teleop.apk`.
- [ ] **Step 1:** Download: Godot 4.x stable macOS editor
  (godotengine.org / GitHub, ~150 MB), matching export templates (~1 GB), `godot_openxr_vendors` release matching
  the Godot version (GitHub GodotVR, ~50 MB). Record the exact versions in `teleop/README.md`.
- [ ] **Step 2: The person's part** (not blocking; continue without the headset if not done): Meta developer mode on the Quest (Meta Horizon
  app → device → Developer mode; needs their Meta developer account), connect the Quest by USB-C and accept
  "Allow USB debugging" in the headset. Verify: `adb devices` lists the Quest.
- [ ] **Step 3:** Project settings: OpenXR on, reference space Local Floor, physics ticks 90, renderer Mobile;
  `main.tscn` = `XROrigin3D` + `XRCamera3D` + `XRController3D` ×2 (trackers `left_hand`/`right_hand`, pose `aim`) +
  a 3D `Label3D` "Gerdoo Teleop · not connected" 2 m ahead.
- [ ] **Step 4:** Write `test_smoke.gd` (`test_math`: `T.eq(1 + 1, 2)`) and the runner; run headless → `1 passed, 0 failed`.
- [ ] **Step 5:** Debug keystore (`~/.android/debug.keystore`, create with `keytool` if missing; JDK 17 at
  `/opt/homebrew/opt/openjdk@17`); set Godot editor settings for Android SDK/JDK paths; export headless:
  `godot --headless --path teleop/quest-app --export-debug "Quest" build/gerdoo-teleop.apk` → APK exists.
- [ ] **Step 6:** `adb install -r teleop/quest-app/build/gerdoo-teleop.apk`; the person launches it from
  Library › Unknown sources and confirms they see the label. **Step 7:** Checkpoint.

### Task 10: GDScript protocol and robot link

**Files:** Create `teleop/quest-app/net/protocol.gd`, `teleop/quest-app/net/link.gd`, `teleop/quest-app/tests/test_protocol.gd`

**Interfaces:**
- Consumes: the byte layouts and fixtures from Task 4 (`res://../fixtures` is outside the project: the test reads
  them through `ProjectSettings.globalize_path("res://") + "/../fixtures/"`).
- Produces: `class_name GProto` with `static func pack_control(f: Dictionary, key: PackedByteArray) -> PackedByteArray`
  (keys: session, seq, nonce, t_quest_us, flags, buttons, head_pos: Vector3, head_quat: Quaternion, left_pos,
  left_quat, right_pos, right_quat, l_squeeze, r_squeeze, l_trigger, r_trigger, l_stick: Vector2, r_stick: Vector2),
  `unpack_state(b: PackedByteArray, key) -> Dictionary` (`{}` on bad magic/length/HMAC; field names as in Task 4, joints as
  `PackedFloat32Array`), `unpack_lidar(b, key) -> Dictionary`, `pack_settings(f: Dictionary, key) -> PackedByteArray`,
  `parse_fragment(b) -> Dictionary`. HMAC via `Crypto.new().hmac_digest(HashingContext.HASH_SHA256, key, msg).slice(0, 16)`.
  `class_name RobotLink extends Node`: loads `user://pair.cfg` (`[robot] host, port, key_hex`); binds UDP 47110;
  `send_control(f: Dictionary)` fills session (random at start), seq, nonce (latest from state), t_quest_us;
  signals `state_received(s: Dictionary)`, `lidar_received(ranges_mm: PackedInt32Array)`, `note_received(id: int, text: String)`;
  properties `connected: bool` (state within 0.5 s), `rtt_ms: float` (from echo_t_quest_us).
- [ ] **Step 1: Write failing tests:** `test_control_matches_fixture` (pack `control.json` fields with key 0x11×32 →
  bytes == `control.bin`), `test_state_fixture_unpacks` (every field equals `state.json`), `test_bad_hmac_empty`,
  `test_lidar_fixture`, `test_settings_matches_fixture`, `test_video_fragment_fixture`.
- [ ] **Step 2:** Run the Godot tests → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS. **Step 5:** Checkpoint.

### Task 11: XR input reader and control sending

**Files:** Create `teleop/quest-app/xr/input_reader.gd`, `teleop/quest-app/tests/test_input.gd`; modify `main.tscn`

**Interfaces:**
- Consumes: `RobotLink.send_control` (Task 10).
- Produces: `class_name InputReader extends Node` (exports: `camera: XRCamera3D`, `left: XRController3D`, `right: XRController3D`, `link: RobotLink`);
  every physics frame sends one control packet; `static func pack_buttons(b: Dictionary) -> int` (keys `x, y, a, b,
  l_click, r_click, l_trig, r_trig` → bit layout of Task 4); `static func flags(focused: bool, head: bool, l: bool, r: bool) -> int`.
  Action names (Godot default OpenXR action map): `trigger`, `trigger_click`, `grip`, `primary` (Vector2),
  `primary_click`, `ax_button`, `by_button`. Focus from `XRInterface` session state (`session_focussed` /
  `session_visible` / `session_stopping` signals). `func pulse(side: String, amplitude: float, duration_s: float)` wraps
  `XRController3D.trigger_haptic_pulse("haptic", 0.0, amplitude, duration_s, 0.0)`.
- [ ] **Step 1: Write failing tests:** `test_pack_buttons` (x + b + r_click → bits 0, 3, 5 → 0b101001 = 0x29),
  `test_flags` (focused + right only → 0b1001 = 9).
- [ ] **Step 2:** FAIL. **Step 3:** Implement and wire into `main.tscn`. **Step 4:** PASS; on the headset with
  `teleopd serve --sim` running on the Mac and `pair.cfg` pushed (`adb push pair.cfg /sdcard/Android/data/org.gerdoo.teleop/files/pair.cfg`):
  the `teleopd` log shows accepted packets at ~72–90 Hz and button edges. **Step 5:** Checkpoint.

### Task 12: Head video, the simulated cameras, and the pinned-picture reprojection

**Files:** Create `teleop/quest-app/net/video_receiver.gd`, `teleop/quest-app/xr/head_patch.gd`, `teleop/quest-app/xr/head_patch.gdshader`,
`teleop/quest-app/sim/sim_room.gd`, `teleop/quest-app/sim/sim_cameras.gd`, `teleop/quest-app/tests/test_video.gd`
(copy `teleop/sim_room.json` to `teleop/quest-app/assets/sim_room.json` in the asset tool)

**Interfaces:**
- Consumes: `GProto.parse_fragment` (Task 10); state `op_rest_yaw` (Task 4).
- Produces: `class_name FrameAssembler extends RefCounted`: `add(f: Dictionary) -> Dictionary` returns
  `{cam, frame_id, t_capture_us, pan, tilt, jpeg: PackedByteArray}` when a frame completes, else `{}`; a newer
  `frame_id` for the same cam discards older partial frames; completed frames older than the last shown are dropped.
  `class_name VideoReceiver extends Node`: binds UDP 47111, decodes JPEG with `Image.load_jpg_from_buffer` on
  `WorkerThreadPool`, emits `frame_ready(cam: int, tex: ImageTexture, meta: Dictionary)`.
  `class_name HeadPatch extends MeshInstance3D`: sphere-segment mesh radius 2.0 m, `hfov_deg = 62.0`, 16:9;
  `static func patch_basis(pan: float, tilt: float, rest_yaw: float) -> Basis` = `Basis(Vector3.UP, rest_yaw + pan) * Basis(Vector3.RIGHT, tilt)`;
  each frame: position = current `XRCamera3D` global position, basis = `patch_basis` of the **displayed frame's**
  pan/tilt; `scale_factor: float` (1.0 look mode, 0.72 arms mode) and `elevation_offset_deg` (0, +7 in arms mode).
  Shader: unshaded, texture, alpha fades to 0 over the outer 6% of UV.
  `class_name SimRoom extends Node3D`: builds boxes/cylinders from `sim_room.json` (ROS→Godot axes), placed in a
  separate `World3D` (not drawn in the operator's view) together with a full-size `RobotTwin` posed from state
  (`base_x/y/yaw`, joints). `class_name SimCameras extends Node`: three `SubViewport` cameras in that world — head
  (at the rig's head camera pose for the **current measured** neck angles, hfov 62°, 1280×720), left and right
  wrist (at each gripper's camera, 640×400, greyscale post-process); renders head at 25 fps and wrists at 15 fps;
  each frame goes through a 60 ms delay line and is emitted as `frame_ready(cam, tex, meta)` with the pan/tilt
  **at render time**, the same signal `VideoReceiver` emits. Used when the state's `sim` flag is set and no UDP
  video arrives.
- [ ] **Step 1: Write failing tests:** `test_assembler_completes_in_any_order`, `test_assembler_newer_drops_older`,
  `test_patch_basis_forward` (pan 0, tilt 0, yaw 0 → basis.z = (0,0,1), i.e. looking −Z), `test_patch_basis_pan_left`
  (pan +90° → forward −Z rotated to −X), `test_patch_basis_tilt_up` (tilt +20° → forward y > 0).
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS; headless smoke: `SimCameras` renders a non-black
  head frame of the room in the test runner (`--rendering-driver opengl3` if headless rendering needs it, else
  skip with a note). On the headset (when available): neck-follow on (A), turn the head fast: the view turns at
  once, the picture slides and settles as the sim neck catches up. **Step 5:** Checkpoint.

### Task 13: Robot twin from `rig.json`

**Files:** Create `teleop/quest-app/robot/robot_twin.gd`, `teleop/quest-app/tests/test_twin.gd`; Python adds `fk.json` to the fixtures

**Interfaces:**
- Consumes: `rig.json` + `.glb` (Task 1); state joints (Task 4). Python fixture `teleop/fixtures/fk.json`:
  `[{side, q[7], tcp[3]}]` × 10 seeded poses (written by `python -m teleopd fixtures`).
- Produces: `class_name RobotTwin extends Node3D`: `build(rig: Dictionary) -> void` (node per link, `.glb` visuals,
  ROS→Godot axes at the root), `set_joints(q: PackedFloat32Array) -> void` (the 18-value order of Task 4; grip 0–1 →
  gripper joint via open/closed 1.7/0.6), `tcp_position(side: String) -> Vector3` (ROS axes, base frame, for tests).
  Placed in the right panel at 0.35 scale, turning to face the operator.
- [ ] **Step 1: Write failing test** `test_fk_matches_python` (each `fk.json` pose: `tcp_position` within 1 mm).
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS. **Step 5:** Checkpoint.

### Task 14: HUD for look mode

**Files:** Create `teleop/quest-app/hud/hud_model.gd`, `teleop/quest-app/hud/hud.tscn`, `teleop/quest-app/hud/hud.gd`, `teleop/quest-app/tests/test_hud_model.gd`

**Interfaces:**
- Consumes: state, lidar, notes (Task 10), `rtt_ms`.
- Produces: `class_name HudModel` with static functions:
  `pills(s: Dictionary, rtt_ms: float) -> Array` of `{text, tone}` (tone ∈ `live`, `arms`, `rec`, `plain`, `muted`), texts exactly:
  neck: "Neck follows head" / "Neck holding"; arms by mode: LIMP "Arms resting · limp", UNFOLDING "Arms unfolding",
  MATCHING "Arms: waiting for your hands", RAMPING "Arms waking up", FOLLOWING "Arms follow hands", FOLDING "Arms folding",
  HOLD "Arms holding", LOCKED "Arms locked (battery)"; battery "94%" or "battery ?"; link "18 ms" / "no link";
  `lidar_bars(ranges_mm: PackedInt32Array, n := 72) -> Array` of `{h01, tone}` (front centred, left on the left; tone
  `near` < 0.6 m, `mid` < 1.2 m, else `far`; height 01 = clamp((3.4 − d)/3.0));
  `neck_dot(pan: float, tilt: float) -> Vector2` (0..1 inside the limits box);
  `closest(ranges_mm) -> Dictionary {m, bearing_deg, text}` ("Closest 0.42 m · front-left").
  Panels (SubViewport → quad, body-locked to the operator rest frame, 2.0 m): pills at elevation +24°; left panel
  (notifications, newest 3, + menu list) at yaw +42°, elev +5°, 0.55 × 0.9 m; right panel (neck box, drive, arms
  cards, twin) at yaw −42°; LiDAR strip elev −26°, 1.4 × 0.18 m; hints elev −34°. Colours from the mockup:
  ground `#05070B`, glass `rgba(16,20,28,0.86)`, text `#E8EAEE`, muted `#A4ADBC`, amber `#E0A458`, cyan `#38D9FF`, red `#FF5A5A`.
  Default font for phase 1. Pressing B adds a local notification "Recording comes in a later step" (phase 5).
- [ ] **Step 1: Write failing tests:** `test_pills_following`, `test_pills_no_link`, `test_lidar_bar_order`
  (an obstacle at +90° (left) lands at bar 18 of 72), `test_lidar_tones`, `test_neck_dot_limits` (pan +90°, tilt +30° → (0, 0)
  top-left corner; pan 0, tilt 0 → (0.5, 0.667)), `test_closest_text`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement model and panels. **Step 4:** PASS; on the headset the look-mode
  board's layout is recognisable. **Step 5:** Checkpoint.

### Task 15: Arms mode UI (rings, stepper, wrist panels, grip meters)

**Files:** Create `teleop/quest-app/hud/rings.gd`, `teleop/quest-app/hud/arms_layout.gd`, `teleop/quest-app/tests/test_rings.gd`

**Interfaces:**
- Consumes: state `ring_L/R`, `match_bits`, `progress`, `op_rest_pos/yaw`, mode; `HeadPatch.scale_factor`;
  `VideoReceiver.frame_ready` for cams 1/2.
- Produces: `class_name Rings extends Node3D`: `static func ring_world(ring_pos_ros: Vector3, rest_pos: Vector3, rest_yaw: float) -> Vector3`
  (= `rest_pos + Basis(Vector3.UP, rest_yaw) * ros_to_godot(ring_pos_ros)`, `ros_to_godot(v) = Vector3(-v.y, v.z, -v.x)`);
  ring colour cyan when matched, amber dashed otherwise; label "Left hand matched" / "Right hand: 4 cm too high"
  style text from the controller-to-ring offset (largest axis, rounded cm, words "too high/low/far left/far right/far forward/close");
  stepper (1 Arms unfold slowly to ready · 2 Match both rings · 3 Hold still 1 s · 4 Follow ramps up over 3 s) highlighting by mode.
  `class_name ArmsLayout extends Node`: in UNFOLDING…FOLLOWING and HOLD sets head patch `scale_factor` 0.72 and
  elevation +7°, shows wrist panels at elevation −16°, yaw ±16°, 0.62 × 0.39 m each, with a grip meter (0–100%) from
  the state grip values; otherwise hides them.
- [ ] **Step 1: Write failing tests:** `test_ring_world_forward` (ring 0.3 m ahead, 0.18 m below, rest at (0, 1.2, 0)
  yaw 0 → (0, 1.02, −0.3)), `test_ring_world_yawed` (rest yaw +90° → ring lands at x = −0.3), `test_offset_words`
  (controller 4 cm above ring → "4 cm too high").
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS; on the headset the full engage works:
  X → rings → match → hold → ramp → arms follow; squeeze closes the sim gripper proportionally; X folds.
  **Step 5:** Checkpoint.

### Task 16: Driving UI (warnings, top-down view, beeps, haptics)

**Files:** Create `teleop/quest-app/hud/drive_warn.gd`, `teleop/quest-app/tests/test_drive_warn.gd`

**Interfaces:**
- Consumes: state `assist_level`, `assist_side`, `sonar_cm`, `drive_v/w/cap`, lidar; `InputReader.pulse`.
- Produces: `class_name DriveWarn extends Node3D` with static functions:
  `beep_interval(level: int) -> float` (CLEAR → 0 (silent), AMBER → 0.5 s, RED → 0.15 s, STOP → −1 (continuous tone));
  `haptic(level: int, side: int) -> Dictionary {hand: "left"|"right"|"", amp: float}` (RED 0.6, STOP 1.0; FL/BL → left,
  FR/BR → right, lidar → both via "left" and "right" calls; else none);
  `glow_edge(side: int) -> String` ("left" for FL/BL, "right" for FR/BR, "" otherwise);
  `banner(level, side, nearest_cm, lidar_sees: bool) -> String` ("Low obstacle front-left · 18 cm · ultrasonic only").
  Visuals active only while |v| or |w| > 0: edge glow quad on the head patch side, red banner, top-down view in the
  bottom strip (robot circle, 4 sonar cones coloured by distance, LiDAR dots), the drive card "slowed to 0.10 m/s".
  Beep = `AudioStreamGenerator` sine 1.2 kHz, 60 ms.
- [ ] **Step 1: Write failing tests:** `test_beep_intervals`, `test_haptic_sides`, `test_glow_edge`, `test_banner_text`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS; on the headset driving at the sim's low box beeps,
  buzzes, glows and stops at 15 cm; backing away works. **Step 5:** Checkpoint.

### Task 17: Menu, pointer and settings

**Files:** Create `teleop/quest-app/hud/menu.gd`, `teleop/quest-app/xr/pointer.gd`, `teleop/quest-app/net/settings.gd`, `teleop/quest-app/tests/test_settings.gd`

**Interfaces:**
- Consumes: `GProto.pack_settings`, state `settings_rev` (Tasks 4, 10).
- Produces: `class_name Settings extends RefCounted`: fields `arm_scale=1.0, max_joint_speed_dps=90.0, grip_force_cap=0.40,
  strength=0.60, drive_assist=2, max_drive_speed=0.30`; `set_value(key: int, v: float) -> void` (clamps to Task 4 ranges, bumps `rev`);
  `packet_fields() -> Dictionary`; `acked(rev_from_state: int) -> bool`. The app sends settings on change and every 1 s
  until acked.
  `class_name Pointer extends Node3D`: ray from the right controller (`aim`); on hitting a menu quad forwards
  `InputEventMouseMotion` / `InputEventMouseButton` (trigger) to its SubViewport at the hit UV.
  `class_name Menu extends Node`: Y toggles; sections Arms, Neck & camera, Drive, Recording, Face & mood, Lights,
  Reactor screen, Voice, Audio, Battery; Arms (Strength, Max joint speed, Hand-to-gripper scale, Grip force cap,
  Fold now), Neck & camera (neck-follow switch, Recentre), Drive (Drive assist Off / Warn / Warn + slow, Max speed) are live;
  the rest show "Coming in a later step". "Fold now" acts as X-off.
- [ ] **Step 1: Write failing tests:** `test_clamps` (scale 3.0 → 1.5), `test_rev_bumps`, `test_ack`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement (Python side already applies settings, Task 8). **Step 4:** PASS; on
  the headset changing scale mid-follow does not jump the arm. **Step 5:** Checkpoint.

### Task 18: End-to-end session, latency readout, docs and log

**Files:** Create `teleop/README.md`, `docs/logs/0NN-2026-12-DD-vr-teleop-phase1-sim.md` (next free number); modify `docs/logs/README.md`

- [ ] **Step 1:** Full run on the Mac + Quest, the person in the headset, against this checklist (each line
  pass/fail in the log): nothing moves before a button; A → neck follows, head turns feel instant; X → rings → match →
  ramp → follow; squeeze proportional; recentre mid-follow (no jump); scale change mid-follow (no jump); left stick
  press → emergency hold; headset off → hold, back within 2 min → X → rings again; wait 2 min → folds; driving with
  assist: amber/red/stop, reverse works; menu settings apply; RTT shown in the pills (target ≤ 30 ms on 5 GHz).
- [ ] **Step 2:** Write `teleop/README.md`: setup (venv, Godot versions, keystore), `teleopd serve --sim`, `pair`,
  `adb push pair.cfg …`, build/install commands, the controller map, known limits of phase 1.
- [ ] **Step 3:** Write the daily log entry (evidence, wrong turns, numbers measured) and its index row.
- [ ] **Step 4:** Privacy scan of the whole diff (`git diff --cached` for IPs, keys, names); checkpoint for the person.

---

## Later phases (their own plans, after this one ships)

- **Phase 2:** Teensy realtime mode (dedicated USB serial, SYNC_WRITE/SYNC_READ at 100 Hz, watchdog hold, clamps),
  STS3215 neck, `RealRobot` backend, real head video (MJPEG pass-through from the Brio, frames tagged with the neck
  angle at capture), camera handover from Flask. First real motion: neck only, on the person's go-ahead.
- **Phase 3:** joint zero/sign calibration session, left arm + grippers calibration, real arms (right first, slow).
- **Phase 4:** wheels (speed command with ramps, encoders, sonar pair scheduling, 15 cm stop on the Teensy), on blocks first.
- **Phase 5:** recording (LeRobot v3.0) and Save/Discard.
- **Phase 6:** menu proxies to the Flask backend, pairing code on the robot's touchscreen + in-headset code entry,
  bystander stop on the touchscreen, latency measurements, H.264 option, calibration into the headset.
