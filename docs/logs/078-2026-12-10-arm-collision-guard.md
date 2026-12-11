# 078 — A collision guard for the arms, from the robot's own meshes

| | |
|---|---|
| **Date** | 2026-12-10 |
| **Type** | Safety feature |
| **Status** | ✅ Every moving arm command checked against the body, the head, the other arm, its own arm and the floor, wrist cameras included · ✅ 360 teleopd tests pass · ✅ Synced to the robot, teleopd not restarted · ✅ Right arm's signs measured with the wrist camera (section 5): j4 and j5 had been wrong · ✅ Wrist cameras found swapped · ⚠️ From the real rest pose the guard stops the straight unfold at the elbow: a planned path does it, [079](079-2026-12-10-planned-unfold-and-fold.md) |
| **Severity** | Safety |

---

Follows [077](077-2026-12-10-trigger-grip-drive-gears-and-arm-setup-tools.md).

The right arm's signs were written with `cal-signs` (the user moved each joint by hand). Before the first powered
test the user asked whether the 3D model keeps the arm from hitting the robot. It did not: only the gripper's target
was kept out of a 17 cm cylinder around the body, so the elbow or forearm could swing into the head, the screen or
the other arm at 60 % torque. "I really don't want to hit gerdoo herself while testing."

## 1. Why not MoveIt or FCL

The user asked about MoveIt. It is a ROS 2 planning stack; ROS 2 Humble is on the Jetson but MoveIt is not, and
teleopd talks to the Teensy directly at 100 Hz, so MoveIt would mean rebuilding the arm pipeline on ROS. The part
that was needed is MoveIt's collision checker, FCL. `python-fcl` has a wheel for the Jetson, but on the real meshes
one check (17 arm links against the body, folded) took 7–10 ms on the Mac, and the Jetson is about 5× slower for
this kind of work. The tick is 10 ms.

## 2. What was built instead: distance maps, the way MoveIt's CHOMP planner does it

- **`teleop/tools/build_collision_model.py`** reads `rig.json` and the same `.glb` meshes the headset draws. For each
  rigid part it writes surface points (one per 7 mm cube) and a 5 mm grid of the distance to that part's surface, in
  the part's own frame: `teleopd/collision_model.npz`, 519 KB.
  - **Parts:** the body (deck, covers, posts, wheels, lidar, both arm bases and first servos), the head (pan and
    tilt links), and seven groups per arm, k = everything after joint k up to joint k+1. The gripper group holds the
    jaws both open and closed.
  - **Always-close pairs** (MoveIt's setup assistant does this): 3000 random poses of both arms and the neck. Only
    each shoulder against the body is inside its margin in 100 % of them; those two pairs are not checked.
- **`teleopd/collision.py`:**
  - A part's clearance to another is its points looked up in the other's map (trilinear). Bounding spheres first,
    then cluster spheres (about 40 points each), then only the points of the near clusters.
  - **Checked for each arm:** the body, the head (posed by the measured neck), the other arm (its measured pose and
    its command), the floor, and its own groups two or more joints apart.
  - **Margins:** 2 cm to the body, head and other arm; 1 cm within one arm (the fold itself has the wrist 1.6 cm off
    the forearm); 1 cm above the floor.
  - **`CollisionGuard.limit`:**
    - Each joint's command is kept within 0.3 rad (17°) of the measured joint.
    - The path the servos really take (each joint at the same speed, so the short moves finish first) is checked
      every 0.05 rad.
    - The command stops at the last pose where every pair keeps its margin. A pair already inside its margin, for
      example after a hand fold, may only get farther apart. (The code first let it lose 1 mm on every check, which
      a slow push could ratchet all the way to contact; fixed in [079](079-2026-12-10-planned-unfold-and-fold.md).)
  - All poses of a move are checked in one batch with one lookup across every map. On the Jetson each numpy call
    costs tens of microseconds, so a first version that looped over pairs took 13–23 ms there. The batched one takes
    3–5 ms (0.5–1 ms on the Mac).
- **In the server:** FOLLOW, GOTO_READY and GOTO_FOLD go through the guard. HOLD and LIMP don't, since they don't
  move anything.
  - Each arm is checked on alternate ticks (50 Hz each) and keeps its last checked command in between.
  - A stop sets the arm's clamped flag (the HUD shows it) and a note: `Arm stopped: right forearm / body 1.9 cm`.
  - `ServerConfig.collision_guard` turns it off, for tests only.
- **Cost on the Jetson** (sim, right arm following): +1.7 ms a tick on average.

- **The wrist cameras** (asked by the user; not in the ElRobot CAD) are a 40 × 45 × 45 mm box on each gripper at
  the rig's camera point (above and behind the jaws, as the wrist image shows), reaching 15 mm in front of it and
  the rest behind for the USB plug. With them the teaser's fold has the camera 5–7 mm from its own wrist and forearm,
  inside the 1 cm margin, so a fold may stop short of it.
- **Stopped and settled counts as arrived:** unfold and fold finish when every arm is at its goal or held short by the
  guard and settled there, so a blocked fold does not hang in FOLDING with the motors on.

## 3. Checked

- **Tests:**
  - The fold keeps every margin.
  - A shoulder swing from READY that the model sees reaching the body is stopped at least 1.8 cm short of it, after
    moving part of the way.
  - Moving away from a pose already inside a margin is allowed.
  - The other arm's pose and the neck change the distances.
  - A command never runs more than 0.3 rad ahead of the arm.
  - The batched FK matches the rig's FK.
  - A check takes under 3 ms on the Mac.
  - In the server, an unfold aimed into the body stops at least 1.7 cm short, sets the clamped flag and counts a stop.
  - A normal unfold isn't blocked.
- **Mutation:** with `limit` returning the goal unchecked, the server test fails: the arm ended 0.0 cm from the body.
- **The whole suite:** 360 passed, 1 skipped (Mac).

## 4. Before the first powered test

The model is the CAD. Cables, the wrist cameras and the charging lead are not in it. With the arm limp:

```
cd ~/teleop/teleopd && .venv/bin/python -m teleopd collision-check --side R
```

It prints the three closest pairs twice a second as the model sees them (`<` = inside the margin). Move the elbow,
forearm and gripper toward the body and the head by hand: where the real gap is about 2 cm the readout should say
about 2 cm. Then turn the right arm on (below). The arm still moves only after X and the rings.

**Turning the arms on:** `TELEOP_ARMS=right systemctl ...` on the command line does nothing: a systemd service
doesn't see the shell's variables. It goes in a drop-in:

```
printf '[Service]\nEnvironment=TELEOP_ARMS=right\n' > ~/.config/systemd/user/teleopd.service.d/arms.conf
systemctl --user daemon-reload && systemctl --user restart teleopd
```

## 5. The right arm's signs, measured with its wrist camera

Running the guard on the arm's real resting pose (motors off) gave angles far from the model's fold. `cal-signs`
words each hint ("move the gripper down") at the model's fold, and the user's natural rest is a different pose: the
arm lies along the robot's right side, back to front, gripper at the front pointing forward (Sony view). From there
"down" was ambiguous for j2–j6, and no sign set fitted both the hints and the counts. A phone photo, a Sony still
and the wrist camera each fitted a different sign set: a still image cannot settle it.

**What settled it: jog each joint and read which way the wrist camera's view turns.**

- With the user's go-ahead and the user watching: teleopd stopped (its realtime link refuses panel moves, 409), the
  arm torqued at 30 % force, 150 steps/s, each joint 80 steps (7°) one way and back, J7 first, torque off at the end.
- For each jog, the camera's rotation between the before and after frames comes from SIFT matches on
  contrast-boosted frames, jaws masked, as a homography `K R K⁻¹`. ORB failed on the plain floor; dense flow gave zero.
- The model predicts the joint's axis in the camera's frame. That depends only on the joints between it and the
  camera, so the joints are solved wrist first. `Δq = −(rotation · axis)`; the sign is `sign(Δcounts) · sign(Δq)`.
- Checked on synthetic rotations (exact) and on the model itself: a +0.12 rad move reads back +0.12 for all 7 joints.

| Joint | Counts | Camera turned | About the joint's axis | Sign | Saved by `cal-signs` |
|---|---|---|---|---|---|
| J7 | +77 (6.8°) | 6.1° | 0.78 | +1 | +1 |
| J6 | +79 (6.9°) | 6.0° | 0.99 | +1 | +1 |
| J5 | +77 (6.8°) | 5.9° | 0.83 | +1 | **−1** |
| J4 | −62 (5.4°) | 4.6° | 0.94 | +1 | **−1** |
| J3 | −63 (5.5°) | 3.8° | 0.96 | +1 | +1 |
| J2 | +79 (6.9°) | 5.6° | 0.93 | +1 | +1 |
| J1 | −78 (6.9°) | 6.8° | 0.87 | +1 | +1 |

- J3 and J4 barely moved toward + at 30 % (28 and 39 steps, each pushing the other: the folded arm rests on itself),
  so they were jogged the other way in a second run.
- J2's reading holds for every J3/J4 choice. J1's best fit (0.87) is with J3 and J4 at +1, which agrees.
- Written with `arm_calibration` (J5's centre moves 1888 → 2208). The old file is
  `~/.config/gerdoo/joint_cal.json.bak-2026-12-10-cal-signs`.
- **Check:** the model at the arm's current angles, from the front, matches the Sony view: the arm along the right
  side, gripper at the front pointing forward. The closest gaps at rest are inside the arm (wrist to shoulder 1 mm,
  folded tight); nothing in the body or the floor.
- **The wrist cameras are swapped.** The feed called `arm_left` (hub port 1) turned with every right-arm jog; the one
  called `arm_right` (hub port 4) never moved. The user had noticed it too. `robot-face/camera.py` needs the two ports
  swapped.
- Video of both runs (Sony): `~/Movies/gerdoo-teleop/2026-12-10-arm-signs/`, not in the repo.

**The guard, from the real rest pose (computation only):** the straight joint path to READY stops at "right elbow /
body 1.7 cm" with 2.2 rad to go, and the way to the model's fold stops at "right gripper / head 2.0 cm". The guard is
right to stop there. The unfold needs a path around the body, and the fold's target should be the real rest pose.

## 6. Open

- The guard knows only what is in the model. The bed, boxes and people are not in it, and the floor is assumed flat
  at the wheels' contact.
- Both arms at once: each arm checks against the other's measured pose and its current command, but not where it
  will be next tick. 2 cm and the 50 Hz check cover slow moves; it is untested with both arms.
- If the guard blocks the way to READY or the fold, the mode stays in UNFOLDING or FOLDING. Limp (or fold again)
  gets out of it.

## Takeaways

- **Words a guided step gives must be worked out at the pose the person is really in.** `cal-signs` worded its hints
  at the model's fold; the real arm rested elsewhere, and "down" there was mostly "forward". Two of its seven signs
  were wrong.
- **Measure a direction with a sensor that moves with the joint, not with words or still pictures.** The wrist camera's
  turn during a 7° jog gave every sign with no wording at all, and its size (4–7°) checked itself against the counts.
- **On the Jetson, count numpy calls, not points.** A call costs tens of microseconds there, so the guard went from
  13–23 ms to 3–5 ms by batching every pose and every map into a few large calls, with the same maths.
- **Set a pair's margin from the tightest pose the robot is meant to reach.** A single 2 cm margin would have stopped
  the arm from ever folding again: the fold has the wrist 1.6 cm from its own forearm.
- **A shell variable on `systemctl` never reaches the service.** Use a drop-in.
