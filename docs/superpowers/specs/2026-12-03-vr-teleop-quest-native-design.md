# Gerdoo VR teleoperation from a Meta Quest 3S (native app): design

**Date:** 2026-12-03 · **Status:** draft after a builder check, waiting for the person's approval
**Look and feel:** the Claude Design mockup "Gerdoo VR Cockpit", https://claude.ai/artifact/XquCnqCTik1iyg9r8Pr2Gf
(private to the person; 7 boards: look mode, start pose, arms mode, driving with obstacle warnings, menu,
controller map, head-turn trick). The person approved it to start. The controller map is copied in 6.0 below.
**Direction:** the web control panel is retired once this app covers it ("the web will sunset after this").

## 1. Why

- The person wants to **be in the robot**: see through its head camera, turn their head and have the neck turn,
  reach with their hands and have the arms follow, drive it around the house.
- Every teleoperated session should also become **training data** for VLA / VLM policies (record from day one).
- **Responsiveness is the first requirement.** The person rejected the browser (WebXR) route for that reason:
  "we really need to directly connect and control to reduce the latency as much as possible."

## 2. Goals

1. A **native, standalone Quest 3S app** that talks **directly** to the robot over the local network. No PC in the
   loop, no browser, no cloud relay.
2. **Look mode (default):** the head camera fills the view. Head yaw and pitch drive the neck, within the neck's
   limits. Head turns feel instant (section 6.2). The A button switches neck-follow on and off.
3. **Arms mode:** the left **X** button turns it on and off.
   - On: the arms unfold slowly to a ready pose. Rings show where the grippers are. The person matches both
     rings and holds still for 1 s. Following then ramps from slow to full over 3 s, so nothing jumps.
   - While on, **both arms always follow the hands** (no hold-to-move).
   - **Grip (squeeze) is proportional**: full squeeze = gripper fully closed, released = open, with a force cap.
   - Off: the arms move to a **folded rest pose, then torque off** (zero servo power).
   - In arms mode the head view shrinks and the two wrist cameras show side by side.
4. **Driving:** right stick up/down = forward/back, left stick left/right = turn. **Drive assist** with three
   settings, Off / Warn / Warn + slow (default), using the 4 ultrasonic sensors and the LiDAR. Details in 6.6.
5. **UI as in the mockup:** status pills on top; notifications and a menu on the left (the menu mirrors the web
   control panel's controls); LiDAR strip at the bottom; neck, drive and arm cards on the right; controller hints.
6. **Recording from day one:** B starts and stops an episode, then Save or Discard. LeRobot dataset format.
7. **Safety:** headset taken off, a controller losing tracking, or the link silent for 0.2 s makes the arms
   **hold still (powered)** and the wheels stop.

## 3. Non-goals (v1)

- Use from outside the home (internet, relays). Home network only.
- Stereo depth in the head view (the Brio is a single camera).
- Hand tracking (controllers only), passthrough / mixed reality.
- Running learned policies on the robot (training happens elsewhere).
- Moving calibration and joint-limit setup into the headset in v1. The web control panel keeps them until a later
  phase moves them; after that the control page is retired. (The Flask backend stays: it serves the robot's face
  kiosk and the slow settings the menu proxies.)
- Publishing to the Meta store. The app is sideloaded.

## 4. Anti-goals (a failure even if it works)

- Video glued to the face (head-locked). It makes people sick when the link lags.
- Arms that jump on engage, or go limp while holding something when the link drops.
- Hands raised overhead or driven into the robot's own body.
- Any motion that the person did not start: never engage arms, neck or wheels automatically.
- Video or control leaving the home network. No IPs, passwords or keys in the public repo.

## 5. What exists today (facts the design builds on)

From a read of the code on 2026-12-03 (file:line in the session notes; summarised here):

- **Control panel:** Flask dev server, plain HTTP on port 8080, one shared password and a cookie session.
  Localhost callers are trusted. All actuation goes as one HTTP request per command.
- **Teensy link:** `teensy.py` opens the console serial port per command, writes ASCII, waits for a reply
  (up to 1.5 s) and closes it, under one global lock. A state read or a move takes 8-10 ms.
- **Arms:** `ARM <L|R> MOVE j pos` moves one joint per command. Each move does about 4 bus transactions
  (position read, two multi-turn reads, write). No SYNC_WRITE, no SYNC_READ, no streaming command. Joint limits
  live in the Teensy's EEPROM; MOVE **refuses** (does not clamp) targets outside them. Strength = the torque-limit
  register; about 60% holds an arm against gravity. TORQUE OFF makes an arm limp.
  **Left arm (IDs 11-18) never calibrated; both grippers uncalibrated.** Right arm (IDs 1-8) has limits.
  No code maps URDF radians to servo steps.
- **Neck:** the STS3215 neck (IDs 21 pan, 22 tilt, on the arm bus) has **no firmware commands yet**; the `SERVO`
  command still drives the old SG90 pins. Planned limits: pan ±90°, tilt −15° to +30° (matches the URDF).
  The neck branch was unplugged on 2026-11-06.
- **Wheels:** only a bring-up test, `MOTOR <L|R> <±30%> <≤3000 ms>`. No velocity command, no host deadman,
  encoder counts per wheel turn not measured.
- **Ultrasonic:** 4 × HC-SR04P (FL, FR, BL, BR), fired one at a time in 60 ms slots, so each updates about every
  240 ms. Max echo about 4.3 m.
- **LiDAR:** RPLIDAR C1 via `rplidar_ros`, `/scan` at 10 Hz, mounted at about 0.39 m height. `scan_bridge.py`
  downsamples to 360 points at 5 Hz for the panel.
- **Cameras:** Flask's `camera.py` owns all three. Brio 500 head camera 1280×720 MJPEG at about 25 fps,
  about 21-25 Mbps. Two OV9281 wrist cameras 640×400 MJPEG 30 fps, 3-7 Mbps each, addressed by USB port path
  (same serial number). All three share one USB 2.0 bus. Each viewer gets its own full stream.
- **Jetson Orin Nano:** **no hardware video encoder** (H.264 is CPU only). On 2.4 GHz Wi-Fi today
  (ping 17 ms average, 85 ms peaks). Its card supports 5 GHz; the move was planned, never logged as done.
- **micro-ROS:** runs on the Teensy's second USB serial for 1 Hz telemetry only.
- **IK:** none on the robot. The teaser work has a proven damped-least-squares IK for the ElRobot URDF
  (7 joints, elbow-height constraint) in JavaScript.
- **Person's standing rules:** never move servos or motors without an explicit go-ahead (every first motion test
  is asked for); fasteners M3/M2 only; privacy scan before any commit; commit only when asked.

## 6. The design

### 6.0 Controller map (from the mockup)

| Input | Left hand | Right hand |
|---|---|---|
| X / A | **X:** arms mode on / off (on: unfold, match rings, follow; off: fold, then limp) | **A:** neck-follow on / off |
| Y / B | **Y:** menu open / close | **B:** record start / stop, then Save or Discard |
| Stick | left / right = turn on the spot | up / down = drive forward / back |
| Stick press | **emergency hold** (everything holds still, wheels stop, arms mode ends) | recentre the view |
| Squeeze (grip) | left gripper, proportional | right gripper, proportional |
| Trigger | select in menus | select in menus (the pointer comes from this hand) |

Neck-follow is **off when the app connects**; the app asks the person to press A. Nothing moves until the person
presses something.

### 6.1 Architecture

```
Quest 3S app (native)                      Jetson                                Teensy 4.1
─────────────────────                      ──────                                ──────────
XR loop 72-90 Hz                           teleopd (new, one process)            realtime mode (new)
  head + controller poses, buttons ──UDP──▶  mapping, IK, limits, ramps   ──USB──▶  SYNC_WRITE 18 servos
  ◀── state 50 Hz (joints, neck, drive,      drive assist, watchdog,      serial    SYNC_READ positions
      sonar, battery, notifications)          recording, menu proxy      ◀──────   wheels, sonar, watchdog
  ◀── video (head + 2 wrist) ────────UDP──  camera sender (new)                     100 Hz loop
                                            Flask panel (unchanged role: setup,
                                            calibration; menu settings via localhost)
```

- **One realtime owner per link.** `teleopd` holds the Teensy's realtime channel open the whole session. The
  Flask panel's console path stays for diagnostics and is refused by the Teensy while realtime mode is active,
  except STOP.
- **The Quest app is a thin client.** It sends raw poses and buttons and draws what it receives. Mapping, IK,
  limits and recording live on the Jetson, so the same robot-side code later serves learned policies and replay.

### 6.2 Head view and the neck

- The app sends head yaw and pitch every XR frame. `teleopd` subtracts the **recentred forward** (right stick
  press), clamps to pan ±90°, tilt −15° to +30°, applies a rate limit, and streams the neck target to the
  Teensy. **No roll** (other projects found roll worsens motion sickness).
- **Pinned-picture reprojection** (the NimbRo / ANA Avatar XPRIZE method):
  - The Jetson tags every head-camera frame with its capture time and the neck's measured pan/tilt at that time
    (interpolated from the Teensy's 100 Hz position reports).
  - The app draws each frame on a sphere patch (or curved quad) of about 2 m radius, **placed in the world at
    that pan/tilt**, and re-renders it every headset frame from the current head pose.
  - Head turns are therefore drawn locally at headset rate; the picture slides and the neck catches up. Outside
    the picture is a dim fade. Never head-locked.
- A = neck-follow off: the neck holds; the picture stays where it is in the world.

### 6.3 Video

- **Phase 1: MJPEG pass-through.** The Jetson sends each camera's own JPEG frames, untouched, over UDP
  (fragmented, newest-frame-wins, no retransmit, no queue). The app decodes JPEG on the Quest's CPU
  (libjpeg-turbo class decoder) into a texture. Zero encode time on the Jetson. About 35 Mbps for all three.
- **Phase 2 (only if measurement says so): H.264 for the head camera.** Software encoder on the Jetson with
  zero-latency settings (no B-frames, no lookahead) → RTP/UDP → Android MediaCodec on the Quest, ideally
  decoding straight into an OpenXR composition layer. Lower bandwidth and sharper text, at the cost of CPU on
  the Jetson and a few ms of encode.
- Wrist cameras are shown only in arms mode (and recorded whenever an episode runs). Camera ownership: while a
  VR session is live, the camera sender has the devices; the Flask panel shows "in use by VR".

### 6.4 Arms

- **Engage (X on):**
  1. Arms move slowly (low speed, powered) from the fold pose to the ready pose.
  2. The app shows rings at the grippers' **measured** poses (from joint readings and forward kinematics),
     placed **relative to the person's head** the way the grippers sit relative to the robot's head camera.
     So it works seated or standing, and the hands feel where the robot's hands are.
  3. When each controller is within about 3 cm and 15° of its ring and both are held still for 1 s, follow starts.
  4. The mapping's origin is taken at that instant: target = gripper pose at engage + (controller pose now −
     controller pose at engage) × scale (default 1.0, menu slider). Nothing jumps.
  5. Follow gain ramps from slow to full over 3 s.
- **While engaged:** both arms follow continuously. IK on the Jetson at the control rate, seeded from the last
  solution, with a pull toward a comfortable posture. Targets are clamped to a **workspace box** (no hands above
  a ceiling height, nothing into the robot's body) and to joint limits; the gripper stops at the edge of reach
  while the hand may go further (shown as a notification). Per-step joint speed limit on the Jetson and again
  on the Teensy.
- **Grippers:** squeeze value 0-1 maps to the gripper's position between its calibrated open and closed limits;
  its torque limit is the **grip force cap** (menu, default 40%).
- **Disengage (X off):** move slowly to the **fold pose**, then torque off. The fold pose is a pose that rests on
  itself / the body so that going limp drops nothing. It is chosen in the sim first and shown to the person on
  hardware before it is used.
- **Left arm:** until it is calibrated, arms mode drives the right arm only and says so.
- **Joint angles:** no radians-to-servo-steps mapping exists (log 028 centred each joint's end-stop range on
  2048, and several URDF ranges are not symmetric, so 2048 is not 0 rad). Measuring zero and sign per joint is
  part of step 0, with the person.
- **IK starting point:** the teaser's damped-least-squares solver with the elbow-height term,
  `build/teaser/assets/stage.js` (`ik()`, `solvePoses()`; the `build/` folder is git-ignored), ported to the
  Jetson. Pinocchio only if it falls short.

### 6.5 Teensy realtime mode (new firmware)

- A **dedicated USB serial channel** for realtime frames (so the console and micro-ROS never block it).
- Host → Teensy at up to 100 Hz: one frame with all servo goals (16 arm incl. grippers + 2 neck), per-servo
  speed and torque-limit fields where they change, wheel speed and turn rate, a sequence number.
- Teensy → host at 100 Hz: measured positions of all 18 servos (SYNC_READ), wheel encoders, sonar distances,
  status flags; loads and temperatures at a lower rate.
- Each cycle: one SYNC_WRITE for all servos, one SYNC_READ. (1 Mbaud bus: about 1.5 ms write + about 2-3 ms read.)
- **Limits on the Teensy:** EEPROM joint ranges are **clamped** in realtime mode (not refused), a maximum step
  per cycle, neck limits, multi-turn handling as today.
- **Watchdog:** no valid frame for 200 ms → hold every servo at its current position (torque stays on), stop the
  wheels. Never go limp on a timeout.
- **Sonar while driving:** fire only the pair facing the direction of travel (doubles their rate). The **15 cm
  stop in the direction of travel is enforced on the Teensy**; backing away is always allowed.
- **Wheels:** speed + turn-rate command with acceleration ramps; open-loop PWM first, encoder closed loop once
  counts per wheel turn are measured.
- **Neck:** IDs 21/22 join the same loop; the SG90 `SERVO` path is retired for the neck.

### 6.6 Drive assist

- Active only while the wheels are commanded. Uses the nearest of: the ultrasonic sensor(s) facing the
  direction of travel and the LiDAR sector the same way.
- Clear above 60 cm. Amber 30-60 cm: slow beeps, and the speed cap falls with distance. Red under 30 cm: fast
  beeps, the controller on that side vibrates, that edge of the view glows. Stop at 15 cm (Teensy).
- Settings: Off / Warn / Warn + slow (default). Top speed 0.30 m/s (the sim showed braking with loaded arms out
  tips the robot), with acceleration ramps.

### 6.7 Recording

- B starts an episode; B again stops it, then Save or Discard (point and trigger). The task text is set in
  Menu › Recording.
- **LeRobot dataset format v3.0**, 30 fps (my call):
  - `observation.state`: measured 14 arm joints in radians, 2 grippers 0-1, 2 neck joints in radians, measured
    wheel speed (m/s) and turn rate (rad/s).
  - `action`: the commanded values of the same joints after IK and limits, plus commanded base speed and turn
    rate (the Mobile ALOHA convention).
  - Extra: both grippers' poses (from forward kinematics), so end-effector policies can train on the same data.
  - images: head, left wrist, right wrist. The Brio gives about 25 fps, so some head frames repeat; the dataset
    marks the repeat.
  - Joint space works for the usual LeRobot policies (ACT, SmolVLA, pi0); the trainer is not fixed yet.
- During an episode the Jetson stores the cameras' JPEG frames as they arrive (no encoding in the loop) and
  encodes the episode's videos after it ends, in the background.

### 6.8 Menu and the web panel's controls

- Left-side menu sections, as in the mockup: Arms, Neck & camera, Drive, Recording, Face & mood, Lights,
  Reactor screen, Voice, Audio, Battery.
- Realtime settings (arms, neck, drive, recording) go to `teleopd`. Slow settings (face, lights, reactor, voice,
  audio, video) are **proxied by `teleopd` to the Flask backend over localhost**, so the headset never holds the
  panel password. Calibration and joint limits stay in the web panel in v1 and move into the headset later, after
  which the control page is retired.

### 6.9 Connection and pairing

- The app connects straight to the robot on the home network (5 GHz). No server or relay in between.
- **Pairing (my call):** the robot's own touchscreen shows a one-time code; the person types it once in the
  headset; after that every control packet is authenticated. Anyone else on the network cannot move the robot.
- When the headset is taken off (OpenXR session loses focus), the app sends "pause" and stops sending poses;
  `teleopd` and the Teensy watchdog hold everything (6.10).

### 6.10 When nobody is driving, stops, and the battery (the person's answers)

- **Link lost, headset off, tracking lost, or `teleopd` gone:** arms hold still, powered; wheels stop. If the
  person is not back within **2 minutes** (or sooner, if any arm servo reaches **60 °C**), the arms **fold slowly
  and go limp**. Folding may drop what a gripper holds; that is accepted. The Teensy enforces the hold; `teleopd`
  runs the 2-minute fold (if `teleopd` itself is gone, the Teensy folds nothing and goes limp only on its own
  overheat protection). Coming back always needs X and the rings again.
- **Emergency hold in the headset:** left stick press. Everything holds still, wheels stop, arms mode ends
  (then the same 2-minute rule).
- **Bystander stop (my call):** press and hold on the robot's touchscreen: arms go limp (today's Release),
  wheels stop, VR control ends, the headset shows "Stopped on the robot". The web panel's stop is not relied on,
  since the panel is being retired.
- **Battery modes** (from the 2026-12-02 battery-rules design; `teleopd` reads the same mode file and refuses
  what the mode forbids):
  - `low` starts mid-session: the headset warns, the person gets **60 s** to put things down, then the arms fold
    and go limp; X is blocked; the neck turns to face forward and holds; driving (to the dock) still works.
  - `charging_in_place`: arms and neck allowed, the sticks don't drive (the headset says why).
  - `charging_locked`, `stranded`: nothing moves.
  - Mode unknown or stale: as the battery design says.

### 6.11 The native app's stack (my call)

- **Godot 4 with OpenXR** (Meta's OpenXR vendor plugin), exported to Android from the Mac (Android SDK already
  installed) and sideloaded with adb.
  - Why: no engine account or licence activation; scenes and scripts are plain text that can be written and built
    from the command line; small APKs; OpenXR composition layers (for sharp, low-latency video) are supported.
  - Not Unity: needs a Unity ID sign-in and the editor for scene work; heavier to drive. Not raw C++ OpenXR: menus
    and text become a large build of their own.
- A small Android plugin (Kotlin or C++) for UDP video receive and decode (JPEG now, MediaCodec later).

### 6.12 Latency targets and how they are measured

| Path | Target | Measured how |
|---|---|---|
| Head turn → view turns | headset native (≤ 20 ms) | it is local rendering |
| Controller → servo command at the Teensy | ≤ 30 ms | sequence numbers echoed back; round trip logged |
| Head camera glass-to-glass | ≤ 100 ms (Reachy 2: 135 ms; XRoboToolkit: 95 ms) | a millisecond clock filmed through the headset lens and directly, one 240 fps phone video |
| Neck catches a 30° head turn | ≈ 0.25 s | neck position log vs head pose log |

### 6.13 Build order (each step usable on its own)

0. **The person's setup:** Meta developer mode on the Quest (needs their Meta account), a USB-C cable for adb;
   Jetson on 5 GHz; neck servos plugged back in; left arm and grippers calibrated (with Claude, on the panel).
1. **App shell + simulated Gerdoo:** the app renders the robot from the URDF meshes; `teleopd` runs with a
   simulated Teensy that echoes targets as measured positions. The person feels look mode, arms mode and
   the UI before any real motion.
2. **Teensy realtime mode + neck + head video** with reprojection. First real motion = neck only, after the
   person's go-ahead.
3. **Arms**: right arm first, slow speed and low strength; then both. Each first move asked for.
4. **Driving + drive assist**, robot on blocks first.
5. **Recording.**
6. **Menu proxies, latency measurement, H.264 option** if the numbers ask for it.

## 7. Approaches considered

1. **Browser VR page (WebXR) + MJPEG pass-through.** Fastest to build, no install, reuses the web stack.
   Rejected by the person: the browser layer gives less control over latency.
2. **Browser VR page + WebRTC (H.264 on the Jetson's CPU).** Lower bandwidth, more CPU and encode delay.
   Rejected for the same reason.
3. **Native Quest app with a direct link to the robot.** **Chosen by the person.** Engine within it: Godot
   (my call, 6.11) over Unity or raw C++ OpenXR.

## 8. Left to the builder

- The wire formats (UDP packets, Teensy frames), framing and checksums.
- The IK library (port of the teaser's proven DLS solver, or Pinocchio), the posture term and workspace numbers,
  checked in the sim.
- The fold pose and ready pose (sim first, then shown to the person on hardware).
- Godot project layout, the Android plugin's language, the JPEG decoder.
- Where datasets live on the Jetson and how they move to the Mac.
- How the camera devices move between Flask and the camera sender.
