# VR teleop: every ruling and deferred minor (phases 1–6)

Collected from the execution ledgers on 2026-12-03, before they were deleted. A **ruling** is a decision taken
on the person's behalf during autonomous execution (with what it costs if wrong); a **deferred minor** is a
review finding judged minor and left for later. Critical and Important review findings were all fixed (see the
`fix(teleop): phase N review` commits and log 071).

## Phase 1 — app and simulator

### Rulings

- Ruling: execute in place on branch feat/vr-teleop (not a worktree) — untracked spec/plan and unrelated battery files live in this tree; branch isolates commits — cost if wrong: unrelated files could be staged by mistake; mitigated by explicit `git add` paths.
- Task 1: Ruling: test_fk_mirror tolerance 1 mm → 1 cm — the two ElRobot arms are identical parts mounted mirrored, measured asymmetry 3–7 mm (L_Rigid_1 y offset, j1 axis tilt); a chain-assembly error would be cm-scale — cost if wrong: a few-mm mirror bug goes unnoticed.
- Task 1: Ruling: TCP 'up' axis from the jaw opening direction (approach × jaw axis), not the camera box — the URDF meshes have no wrist camera; wrist camera pose in rig.json is tip − 0.08·approach + 0.035·up — cost if wrong: sim wrist view and IK roll reference slightly off from the real camera.
- Task 2: Ruling: test_roundtrip seeds from the true q + 0.3 rad noise (not from FOLD) — analytic Jacobian matches finite differences to 1e-7, but random full poses from one far seed hit local minima/limits (53%); teleop always warm-starts (98% from near seeds); engage's ready pose still solved from FOLD (test_ready_pose_solvable) — cost if wrong: a far jump in target (e.g. after recentre bugs) could leave IK in a local minimum; mitigated by the 3 s ramp and per-step clamps.
- Task 3: Ruling: ArmMapper takes raw Godot controller poses plus the operator yaw snapshot at engage — engage(ctrl_p, ctrl_q, grip: Pose, scale, yaw), target(ctrl_p, ctrl_q), set_scale(scale, ctrl_p, ctrl_q, grip_now) — instead of pre-aligned Poses, so a recentre mid-follow cannot move the arm (Review Focus 4); server (Task 8) passes yaw=OperatorFrame.yaw at engage and grip_now=current target on scale change — cost if wrong: none expected; interface differs from the plan text.
- Task 4: Ruling: SessionGate(nonces).accept(pkt, now) returns 'new' | 'accept' | 'reject' (not bool) so the server can treat a new session as link loss (Review Focus 2); every motion packet needs a valid server nonce, not only new sessions — cost if wrong: none; stricter than the plan.
- Task 4: Ruling: settings values are clamped to their ranges on unpack (unknown keys and non-finite values dropped) — the app also clamps; defence in depth — cost if wrong: none.
- Task 5: Ruling: FOLDING keeps folding when the link drops (the person asked for it; holding mid-fold helps nobody); MATCHING ignores a controller's tracking loss (arms just wait at ready); only RAMPING/FOLLOWING go to HOLD on tracking loss — cost if wrong: a fold could finish with nobody watching (it is slow and was requested).
- Task 5: Ruling: X during FOLDING re-unfolds (changing your mind), X in HOLD goes straight to MATCHING with a recentre — cost if wrong: none.
- Task 6: Ruling: with assist OFF the result still reports level STOP when the 15 cm stop acts (plan said OFF reports CLEAR) — a silent stop would confuse the operator — cost if wrong: one warning shown with assist off.
- Task 7: Ruling: SimRobot gains start=(x,y,yaw); collision footprint 0.13 m (base plate 250 mm), not the 0.17 m arm workspace keep-out; crate test pose (1.38,-1.0) since the plan's '≈0.33 m at x=1.5' was arithmetic error (sensor 0.12 ahead of centre) — cost if wrong: sim lets the robot get a few cm closer to furniture than reality (arms out are not modelled).
- Task 8: Ruling: server split into pure TeleopCore(on_packet, tick(now)) + thin asyncio TeleopServer; the plan's real-time UDP tests run against the core in simulated time (fast, deterministic), plus one real-socket round trip — cost if wrong: asyncio timing issues only covered by one test.
- Task 8: Ruling: the 3 s follow ramp scales joint speed (max(0.15, gain) × max joint speed) instead of blending q toward the IK target — physically 'slow to full'; blend-per-tick would be near-instant at 100 Hz — cost if wrong: none expected.
- Task 8: Ruling: Targets gains neck_speed (default 4.7 rad/s) so slow unfold/fold speeds do not slow the neck; SimRobot.is_sim marks the sim flag; SimRobot caches the LiDAR scan at 10 Hz (the C1's rate) — cost if wrong: none.
- Task 8: Ruling: notes are queued and each shown in state packets for 0.5 s with note_id = (id<<8)|counter so repeats are distinct — cost if wrong: a burst of notes takes 0.5 s each to reach the app.
- Task 9: Ruling: Godot 4.7.2 stable + godot_openxr_vendors 5.2.0 (GDExtension, not an editor plugin); the vendor addon (49 MB of binaries) is git-ignored and installed by teleop/tools/install_godot_deps.sh — cost if wrong: a fresh clone needs one script run before building.
- Task 9: Ruling: the headset step (Allow USB debugging) is the person's; the Quest is attached but 'unauthorized', so APK install and in-headset checks wait; every task still runs its headless tests — cost if wrong: on-device issues surface later.
- Task 9: Ruling: Godot tests run with --xr-mode off via teleop/quest-app/run_tests.sh — without it the OpenXR loader stalls headless runs on the Mac — cost if wrong: none.
- Task 10: Ruling: run_tests.sh re-imports the project before running (class_name cache for new scripts) and the runner counts uncompilable test files as failures instead of hanging — cost if wrong: ~seconds per run.
- Task 11: Ruling: in-headset check (teleopd log shows ~72-90 Hz packets) deferred until USB debugging is allowed on the Quest; replaced by a headless main-scene smoke run (120 frames, no script errors) — cost if wrong: device-only input issues surface later.
- Task 12: Ruling: HeadPatch is a Node3D pivot at the head with a flat quad 2 m ahead (width 2·r·tan(hfov/2)) instead of a sphere segment — a flat quad is exactly perspective-correct for a pinhole camera under rotation-only reprojection — cost if wrong: none.
- Task 12: Ruling: in-app sim cameras render live SubViewport textures without the plan's extra 60 ms delay line (a delay would need GPU readbacks or a viewport ring on the Quest); latency in sim = neck speed + network; the delayed-video path is exercised by teleopd --video test — cost if wrong: sim feels slightly more responsive than the real robot.
- Task 12: Ruling: RigFK (robot/rig_fk.gd) introduced here (needed by sim cameras); its cross-language FK test lands in Task 13. Desktop preview: `-- --screenshot=PATH --after=S` saves a frame and quits, used to check visuals without the headset — cost if wrong: none.
- Task 14: Ruling: teleopd recentres the operator frame on a session's first accepted packet (HUD and rings start in front of the operator; before, the rest frame sat at the floor origin) — test_new_session_recenters_on_first_packet — cost if wrong: none.
- Task 14: Ruling: HUD panels use explicit pixel sizes (anchors picked up the Mac's HiDPI scale and laid out at 2×); wrapped text uses UI.para with a fixed width; the small twin is a 3D node beside the right panel, not inside a 2D panel; HUD refreshes at 10 Hz; panels render UPDATE_ALWAYS (perf check on device later) — cost if wrong: GPU cost on the Quest; switch to UPDATE_ONCE on change if needed.
- Task 15: Ruling: rings carry a comfort offset RING_OFFSET = (+0.15 forward, 0, −0.15 down) in teleopd (sent rings and the match test) — the robot's grippers at ready are only 18 cm ahead of its camera, which put the operator's hands at the chin; the mapping is relative so only the starting hand position moves — test_rings_carry_comfort_offset — cost if wrong: the hand-to-gripper spatial correspondence is offset by 21 cm (felt as 'my hands are lower than the robot's').
- Task 15: Ruling: DesktopDriver (desktop-only scripted presses, sticks, squeeze, hands-on-rings) added as dev tooling to verify flows without the headset; it removes itself when OpenXR runs — cost if wrong: none on the Quest.
- Task 16: Ruling: drive_assist reports CLEAR when no motion is commanded (spec 6.6 'only while the wheels are commanded') — test_idle_reports_clear — cost if wrong: none.
- Task 17: Ruling: menu actions that are buttons on the robot side ('Fold now' = X, neck follow = A, recentre = right stick press) are injected as button presses held for 3 packets (InputReader.inject) so teleopd's edge logic stays the single source of truth — cost if wrong: none.
- Task 18: Ruling: the in-headset end-to-end checklist could not run (Quest 'unauthorized' for USB debugging); it is in teleop/README.md for the person; the same flows were exercised on the desktop app against teleopd --sim (look mode, matching, following + squeeze, driving into a wall, menu) and by the server tests — cost if wrong: device-only issues (frame rate, comfort, controller axis signs) surface at the first headset session.
- Final: Ruling: RING_OFFSET (rings 15 cm further forward and lower) stays for now but needs the person's sign-off; spec 6.4.2 says the hands should feel where the robot's hands are — cost if wrong: the person may prefer exact correspondence; make it a setting then.
- Final: Ruling: the right arm keeps following while the menu is open (spec: arms always follow while X is on); flagged for the person — cost if wrong: pointing at the menu moves the right arm; X off first or a menu-pause later.

### Deferred minors

- #10 settings packets have no rev/seq ordering (a reordered packet reverts a value until the next 1 s resend)
- #12 DesktopDriver is removed only by an is_initialized() check at _ready; gate it on a --desktop flag or non-Android
- #13 FOLLOW's re-engage fallback when the mapper is not engaged is silent (rarely reachable: new sessions force HOLD first)

## Phase 2 — Teensy realtime link, neck, head video

### Rulings

- Ruling: the Mac toolchain needed micro_ros_arduino v2.0.8-humble plus its Teensy link patch (platform.local.txt / boards.local.txt in ~/Library/Arduino15, originals untouched) — cost if wrong: the Jetson may use another micro-ROS version; the compile check is a proxy.
- Task 3: Ruling: the step limit and display->multi-turn conversion use the shortest wrapped difference, so a goal never travels the long way and 'refuse beyond half a turn' cannot arise; the plan's example (present −10, goal 100 → 4) was miscomputed, the correct result is 100 — cost if wrong: none; ranges must keep lo <= hi (NECK RANGE refuses otherwise).
- Task 5: Ruling: STATE payload is 95 B (the plan's 147 was an arithmetic slip; the field list is unchanged) — cost if wrong: none.
- Task 6: Ruling: realtime headers live in teensy_microros/src/rt/ (Arduino compiles only the sketch's src/ subtree) and the wiring is a second sketch file rt_link.ino; main-file globals are reached through functions (rtIsActive, rtNoteLoop) because Arduino generates prototypes but not extern declarations — cost if wrong: none.
- Task 6: Ruling: holding captures each servo's goal once when the hold starts (re-commanding 'present' every tick lets an arm sag step by step); a speed of 0 is never sent (0 = full speed on the STS3215, replaced by 400 steps/s); neck torque limit fixed at 800; RT STOP latches (frames ignored until RT RESUME) so a bystander stop cannot be undone by the next frame — cost if wrong: RT RESUME needed at the console after a stop.
- Task 8: Ruling: RealRobot masks torque after a robot link loss until the operator re-arms (Targets.rearm on an X or A press) or that group is explicitly turned off — a rebooted Teensy reports torque off, and teleopd's HOLD would otherwise re-enable it at a pose captured before the arms dropped — cost if wrong: after a Teensy reboot the operator must press X or A once before anything gets torque.
- Task 9: Ruling: --arms-robot (default none) is a separate flag from the sim's --arms; --video real is accepted but falls back to none until Task 10 — cost if wrong: none.
- Task 10: Ruling: V4L2MjpegSource (OpenCV) cannot run on the Mac (no cv2, no Brio); it is exercised only on the robot; the tagging, dropping and pass-through logic is tested with FakeCameraSource. Capture times use time.monotonic, the same clock as asyncio's loop.time and RealRobot.neck_at — cost if wrong: a clock mismatch would mis-tag frames; check pan tags against the neck log on the first robot session.
- Final: Ruling: test_watch asserted every TARGETS flag byte == 0; keep frames (112) now precede the first STATE, so the test asserts no torque or drive flag ever — the test's intent ("torque never requested") is unchanged — cost if wrong: none.
- Final: Ruling: a group masked after a link loss stays kept even when teleopd later asks for it off (a masked fold must not end in a limp drop); only X/A with the link up releases the mask — cost if wrong: after a link loss, arms stay held where they were until the operator presses X (or RT STOP at the console).
- Final: Ruling (declined to judge): STS3215/Waveshare timing, speed units, echo — assumed from the existing firmware; verify on the first powered session with RT STATUS and the loop_max_us heartbeat — cost if wrong: loop overruns, found on the bench before any arm motion.
- Final: Ruling (declined to judge): OpenCV MJPEG pass-through and micro-ROS parity on the Jetson stand as Task 6/10 rulings — cost if wrong: an install-time fix on the robot.
- Final: Ruling (declined to judge): Quest-app GDScript was covered by its own 48 headless tests and the phase 1 review; not re-reviewed — cost if wrong: an app bug shows in the desktop preview or the headset.
- Final: Ruling (declined to judge): spec 6.10's touchscreen press-and-hold stop is phase 6 work (plan 6), not phase 2 — cost if wrong: none; RT STOP at the console is the stop until then.
- Final: Ruling (declined to judge): Teensy USB transmit blocking when nobody reads -if04 — STATE writes only after realtime starts (first TARGETS), and the loop's longest pass is in the heartbeat; checked on the first powered session — cost if wrong: a stalled loop with teleopd stopped, visible as loop_max_us.

### Deferred minors

- torque-on skips servos that did not answer but STATE still reports the group torqued.
- neck history stamped at poll time, camera frames at dequeue time (tags lag a little); the camera grabber busy-spins when the camera fails.
- SerialTransport lacks exclusive=True (two teleopd instances could both drive the Teensy).
- README gaps — micro-ROS agent by-id path changes Dual_Serial → Triple_Serial; a neck centred near the display seam cannot be stored (lo < hi).
- with --arms-robot none, cfg.arms falls back to ("R",), so X leaves teleopd in UNFOLDING.

## Phase 3 — arm calibration, real arms

### Rulings

- Final: Ruling (declined to judge): teleopd holds camera devices for its whole life, not only while a VR session is live — phase 2 pattern; spec 8 leaves the handover to the builder — cost if wrong: the panel's camera page cannot open the Brio while teleopd runs (the panel is retiring).
- Final: Ruling (declined to judge): strength and grip force are defaulted (60 % / 40 %), not capped — the plan asks for defaults and 60 % is the lowest strength that holds the arm — cost if wrong: an operator can raise them in the menu during the first sessions.
- Final: Ruling (declined to judge): cal-arm can produce a centre outside [lo, hi] (gripper) that cal-set would refuse — harmless to to_display/to_rad, which clamp — cost if wrong: none.
- Final: Ruling (declined to judge): ARM STATE on the console blocking the realtime tick while cal-arm runs — phase 2 firmware; cal-arm runs with teleopd stopped — cost if wrong: one late tick (the 200 ms watchdog holds).
- Final: Ruling (declined to judge): --arms-robot none still advertising the right arm — already deferred as a phase 2 minor — cost if wrong: X sticks in UNFOLDING with arms off.

### Deferred minors

- README `TELEOP_ARMS=right systemctl --user restart teleopd` does not reach the service (needs set-environment or a drop-in); fails safe.
- cal-arm with neither --state-line nor --console crashes with a serial traceback; serial errors not caught.
- watch never prints the gripper angle; stale rad values persist for a silent servo; "partly calibrated" shown for a non-answering joint.
- the watch CLI re-implements watch_lines (5 Hz print and no-STATE path untested); no --file.
- README nits — bare `teleopd` in a step, strength/grip are menu defaults not caps, realtime mode stays active after watch/serve exits (RT STOP/RT RESUME before the panel's Calibrate).
- release_from_panel frees only the head camera; a missing or busy wrist device is silent.
- hud_model.gd uses a magic 4 for the sim flag.
- the cap test covers neither the serve --robot wiring (45) nor RealRobot's steps conversion; the unplugged-wrist test does not check state packets keep flowing.
- the gripper's sign "by hand" is hard (1:345 gearbox): the guide needs a low-torque panel MOVE while reading ARM STATE; consider sending wrist frames only in arms mode (Jetson on 2.4 GHz).

## Phase 4 — wheels, sonar stop, LiDAR

### Rulings

- Task 2: Ruling: wheel and encoder directions are constants WHEEL_DIR = {+1, +1} to be checked on blocks (log 046 never confirmed them by eye); a silent or unanswered ultrasonic counts as stale (never as clear), a FAR reading (nothing in range) as clear; on a stop the ramped speed is reset so the robot does not keep pushing — cost if wrong: a reversed wheel spins the robot on its first test (on blocks by design).
- Task 3: Ruling: the odometry jump guard is 'faster than 1 m/s in one STATE interval' (≥ 2 cm per 10 ms), not the plan's 0.5 m — a reset to zero after a short run is only a few cm and would have counted as motion; FakeTeensy's encoder reset detection fixed (it was snapping its own fractional counts) — cost if wrong: none.
- Task 4: Ruling: scan_bridge sends the UDP copy for every scan (10 Hz), not at the panel's 5 Hz HTTP rate — the drive assist wants the freshest data and a localhost datagram costs nothing; teleopd drops a scan older than 0.5 s (unknown, never clear) — cost if wrong: none.
- Task 4: Ruling: the scan_bridge test stubs rclpy/sensor_msgs and runs with teleopd's venv (robot-face's own suite needs Flask, not installed on the Mac) — cost if wrong: the ROS-side wiring (on_scan) is only compile-checked here.
- Task 5: Ruling: WHEEL_DIR flips both the duty and the measured speed, so it only fixes a wheel whose motor AND encoder are reversed; a wheel with just one reversed must have its motor leads swapped (README step 2) — the alternative, a second constant, invites the positive-feedback case — cost if wrong: one lead swap on the bench.
- Task 5: Ruling: the LiDAR CLI flags (--lidar-port, --lidar-offset) went in Task 5 with the other serve flags; docs/logs/README.md staged through the index so the unrelated uncommitted 070 row stays out of this commit — cost if wrong: none.
- Final: Ruling: STATE gains a trailing flags2 byte (96 B) for DF_FAULT/DF_STOPPED, the SF byte being full — cost if wrong: none (both sides and the fixture changed together).
- Final: Ruling: supersedes the phase 2 fix-pass ruling "a masked group stays kept even when teleopd asks for it off": that blocked every fold after a USB gap; now only groups the Teensy reports off stay kept — cost if wrong: after a USB gap with no reboot, a requested limp happens (only after a fold, or by the operator).
- Final: Ruling: micro-ROS entities are not created while realtime runs (an agent appearing mid-session waits until it ends); an existing connection stays — cost if wrong: ROS topics from the Teensy are missing during a teleop session that started before the agent.
- Final: Ruling: the 200 ms / 20 mm/s wheel trip thresholds are first guesses, to be tuned on blocks — cost if wrong: a false trip on a hard start (RT STOP, RT RESUME) or a late one.
- Final: Ruling (declined to judge): FAR counts as clear; PI gains; RPLidar zero direction; neck torque at every start; real bus timing; scan_bridge ROS wiring; the app; touchscreen stop (phase 6); base pose recording (phase 5); panel timeout after ARM x TORQUE OFF — each is either hardware-bound (bench), an earlier ruling, or later-phase work; cost if wrong: found on the bench before any drive off blocks.

### Deferred minors

- the stop lands inside 15 cm at speed (echo up to 60 ms older than its stamp, no speed margin: ~11 cm at 0.3 m/s).
- stops started by teleopd (emergency hold, headset loss) ramp at 0.5 m/s² rather than stopping at once.
- serve --robot --drive without cal-drive silently leaves TF_DRIVE off; no "no DRIVE CAL" flag in STATE.
- a MOTOR test run started just before realtime keeps d.running (driveStop both wheels in rtStart).
- torque-on skips a servo that misses its reply on that tick while STATE says the group is torqued (phase 2 minor).
- wording — odometry comment says 1 m/s (2 cm/10 ms = 2 m/s); README test count; README step 2 re-check after swapping leads; drive_assist treats None sonar + None LiDAR as CLEAR.
- LidarListener parses every queued datagram; a bind failure on 47120 exits serve --robot after the Teensy is in realtime.
- EN low on hold lets the wheels coast; a brief brake (duty 0, EN high) first would hold on slopes.

## Phase 5 — recording (LeRobot v3.0)

### Rulings

- Ruling: own v3.0 writer instead of lerobot's (lerobot 0.7.0 needs Python >= 3.12 and torch; the Jetson is Ubuntu 22.04 / Python 3.10), verified once against lerobot's loader in Task 5 — cost if wrong: a format drift found by the loader test, fixed in the writer.
- Ruling: ee_pose and frame_repeat stay outside observation.* (lerobot's dataset_to_policy_features makes every observation.* key a STATE input) — cost if wrong: a policy wanting EE poses maps ee_pose itself.
- Ruling: h264 (libx264, g=2, no B-frames) instead of lerobot's default AV1: Ubuntu 22.04's ffmpeg has no libsvtav1, h264 decodes everywhere — cost if wrong: larger files than AV1.
- Task 1: Ruling: per-episode stats live in the episodes parquet (stats/<feature>/<stat>, as lerobot writes them) and stats.json is re-aggregated from them on every save (count-weighted mean, pooled std, quantile envelope) — cost if wrong: quantiles are envelopes, not exact dataset quantiles (lerobot does the same).
- Task 1: Ruling: test_chunk_rolls_after_1000 tests the path function rather than writing 1000 episodes; reopen-continues covers index continuity — cost if wrong: none.
- Task 2: Ruling: on a late tick the missed rows are catch-up repeats and the newest frame goes to the last due row (it is the frame closest to that timestamp); test expectations fixed to this (the head's last frame lands in row 15, an absent camera's column is never a repeat, raw files are checked during save since a saved episode's raw copy is deleted) — cost if wrong: none.
- Task 2: Ruling: start() refuses while the frame writer is more than half behind, so row 0 never blocks; an episode that crashed before stop() (no rows.npz) is not offered again — cost if wrong: a crash mid-episode loses that episode.
- Task 3: Ruling: the GDScript state/task parsing (net/protocol.gd + its fixture tests) moved into Task 3 so the golden fixtures and both languages stay green per task; Task 4 keeps the HUD, menu and buttons — cost if wrong: none.
- Task 3: Ruling: with no tasks.txt the task is 'Gerdoo teleoperation'; an arm with no target this tick records its measured joints as the action; the core offers camera frames only while a headset session exists (recording needs one) — cost if wrong: a policy sees 'stay' actions while an arm is limp.
- Task 4: Ruling: Save/Discard reuse InputReader.inject (held 3 packets, like Fold now) rather than the plan's 5 frames; the panel sits under the hints (-37°) after a desktop screenshot showed it covering the LiDAR strip — cost if wrong: none (teleopd needs one edge).
- Final: Ruling (declined to judge): action = the target sent this tick (not the speed-limited setpoint) stands as the spec's open choice; recording continues while the headset is unfocused but its packets flow (only session/link loss stop it); Jetson timings not measured (measure start/stop/discard there before the first real session) — cost if wrong: a later change of the action definition re-labels data, not re-records it.

### Deferred minors

- start()/failing-save race on ep_dir/state (narrow; start now sets them under the lock, the save thread no longer flips state).
- temp names *.tmp.parquet match lerobot's */*.parquet glob if teleopd is killed mid-save.
- no fsync of media/data before info.json is replaced (rows.npz and meta.json are fsynced now).
- _encode reads ffmpeg's stderr only after writing all frames (deadlock risk past ~64 KB of errors).
- a note per failed frame write (deduplicated now within one batch of notes).
- start() accepts a camera whose newest frame is old (a frozen camera).
- orphaned .raw directories (crash mid-episode, mismatched restores) are never cleaned.
- the pending panel names the menu's current task, not the episode's.
- a limp arm's gripper action is the last grip target, not the measured gripper.
- README rsync should --exclude .raw; tasks.txt edits need a teleopd restart.
- each save rewrites every episode row (46 ms of GIL at 1500 episodes); x264 should run niced with capped threads.

## Phase 6 — menu, pairing, stop, battery, latency

### Rulings

- Ruling: pairing uses RSA-2048 + HMAC under a one-time 6-digit code (Godot has RSA and HMAC, no ECDH; Python→Godot PKCS#1 v1.5 interop verified in a throwaway project) — cost if wrong: an active attacker on the LAN who blocks the headset's request and brute-forces the code from it could pair instead; the touchscreen shows "Headset paired", and the real headset reports the failure.
- Ruling: the stop goes through Flask's console client (RT STOP at the Teensy, latched) rather than through teleopd, so it works with teleopd hung or down — cost if wrong: resuming needs the touchscreen (or RT RESUME on the console).
- Ruling: H.264 is not built (spec: "if the numbers ask for it"); Task 5 measures the numbers — cost if wrong: a later phase if glass-to-glass exceeds 100 ms.
- Task 1: Ruling: robot-face route tests run on the Mac with Flask, OpenCV (headless) and PyJWT added to teleopd's dev venv; baseline there is 2 failures in test_reactor (a font present only on the robot), unchanged by this work — cost if wrong: none.
- Task 1: Ruling: the panel is on by default with --robot and off in --sim (no Flask on the Mac) unless --panel-url; the open page is not redrawn for 1.5 s after the operator touches it, so a dragged slider does not jump back — cost if wrong: a page can show a value up to ~2 s old.
- Task 2: Ruling: the mode comes from /tmp/battery_status.json policy.mode (the battery design's status file; its mode file is not built yet), age from its 'updated' field; the 'low mid-session' behaviour is the existing ModeMachine rule already covered by test_modes, so no new core test — cost if wrong: if the battery bridge writes another key, teleopd stays 'unknown' (motion allowed) until this reader follows.
- Task 3: Ruling: the Godot test runner swallowed script errors (a test that crashed counted as passed); found here because Task 1's test_proxied_page_renders_and_acts had been passing without running its second half. The runner now runs from _initialize and run_tests.sh fails on any SCRIPT ERROR; that test now emits the slider's signal directly (a Range only signals inside a running tree) — cost if wrong: none; earlier phases' runs showed no SCRIPT ERROR lines.
- Task 3: Ruling: the service clears the code on the screen with {"paired": true, "pair_code": null} (Flask merges keys); the test was aligned to that — cost if wrong: none.
- Task 3: Ruling: a test-only RSA key lives in teleop/fixtures/pair_test_key.pem for the cross-language tests (never used by the app or teleopd); the pairing reply fixture is made once (RSA padding is random) and reused so fixtures stay byte-stable — cost if wrong: none.
- Task 3: Ruling: the touchscreen overlay (face.html) and a desktop end-to-end pairing were not exercised (no browser test harness; the desktop driver cannot type on the keypad); Flask routes, the Python service, the wire formats in both languages and the app's state machine are tested — cost if wrong: an overlay or keypad layout fix on the first headset session.
- Task 3: Ruling: test_pages_from_flask raced the first poll (waited for one page, read all); it now waits for every page — test-only fix.
- Task 4: Ruling: the stop sends the datagram to teleopd first, then RT STOP on the console (a slow console must not delay VR ending; the datagram is instant); resume sends RT RESUME first, then the datagram — cost if wrong: none.
- Task 4: Ruling: while stopped the mode machine returns LIMP / neck hold / no drive / X blocked; after release the operator re-arms (X / A) as after any link loss; the touchscreen's button shows only while a headset session is live (teleopd posts {"live": ...}) or while stopped — cost if wrong: a bystander must find the button only when someone is driving.
- Task 5: Ruling: teleopd logs what it can see (control-packet gaps, its own tick lateness, the Teensy round trip from the STATE echo); the headset's round trip is the pill the app already shows; glass-to-glass and the neck catch-up are measured with the README procedures (phone at 240 fps; --latency-csv) — cost if wrong: none.
- Final: fixed I5 (the pairing ruling understated its cost: a LAN device answering the broadcast saw GDQ1 and could MITM the headset) — the headset pins the first robot that answers and shows its address; both the headset and the touchscreen show a 4-digit fingerprint of the headset's key, and the README tells the person to compare them — test_first_robot_is_pinned_and_the_fingerprint_shown, test_fingerprint_matches_python RED→GREEN. Ruling: a stranger who answers the broadcast first and relays can still sit in the middle; the fingerprint comparison on the robot's own screen is the check — cost if wrong: a person who skips the comparison can be fooled by an active attacker on the home network.
- Final: Ruling: without a touchscreen (--no-screen or the simulator) a discovery opens a code window itself and teleopd prints the code (dev and fallback only) — cost if wrong: on a robot run with --no-screen, the C2 guessing exposure returns; the README says so.
- Final: Ruling (declined to judge): unauthenticated POST /api/light, /api/reactor, /api/audio predate this branch; the spec's "video" slow setting is out of plan scope; no key rotation for a lost headset (re-key by hand, README); GDA1 replay within the nonce window copies the settings pattern and actions are idempotent; enforce:false of the battery design is not yet designed for teleopd — cost if wrong: separate follow-ups.

### Deferred minors

- B while stopped makes a zero-row episode (Save then fails until Discard); the note says "Link lost" for a touchscreen stop.
- BatteryReader trusts the file's shape outside its try (a non-dict policy, a NaN or >255 percent).
- RSA-2048 keygen runs on the headset's main thread (a short freeze when the robot answers).
- the open menu page is redrawn on every GDM1 copy (a slider held >1.5 s loses the drag); PROXIED unused.
- PanelProxy polls Flask (and the Teensy console via LIGHT) with no headset connected; the console lock is shared with RT STOP.
- the face page ignores the stop/resume HTTP status.
- a misplaced comment (max_joint_speed_cap_dps / local_port).
- test gaps — the Teensy round trip in the core latency test; a stale-nonce GDA1; the stop with no listener.
- GDM1 round-robins every page rather than the page the app asks for (plan deviation, harmless).
