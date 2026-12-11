# Arm and neck calibration, and how the arms keep off the robot

The tools here are the ones used to calibrate both arms and the neck on 2026-12-11 (log 080). They are written for
the next person who has to do it: a rebuilt arm, a replaced servo, a new robot.

| File | Runs on | What it does |
|---|---|---|
| `poses.txt` | — | The eight calibration poses per arm, plus each arm's folded rest |
| `render_poses.py` | Mac | Draws the robot model in each pose: the pictures the real arm is compared with |
| `pose_go.py` | robot | Moves an arm to a pose along a planned, collision-checked path, holds it, goes limp on request |
| `rt_pause.sh` / `rt_resume.sh` | robot | Stops teleopd and ends realtime (everything limp), and back |
| `teensy_cmd.py` | robot | Sends one Teensy console command (`NECK RANGE`, `RT STATUS`, …) through robot-face |
| `wrist_frame.sh` | robot | Saves one frame from a wrist camera |
| `teleopd neck-range` | robot | Neck limp, the head moved by hand: its real range and the lines that store it |

On the robot the tools live next to teleopd, at `~/teleop/tools/calibration`. Copy them the way teleopd is
deployed (macOS `rsync` silently copies nothing here, so use tar):

```bash
source robot-face/deploy/deploy.env
COPYFILE_DISABLE=1 tar -C teleop --exclude __pycache__ -cf - tools/calibration | ssh "$ROBOT" 'tar -C ~/teleop -xf -'
```

## Before anything moves

- The arm's joint ranges come first: the control panel's **Calibrate** per joint, then `teleopd cal-arm` with the
  arm folded (see `teleop/README.md`, "Arms on the robot"). Calibration by picture then checks and fixes each
  joint's **sign** and **centre**, the two things a range sweep cannot see.
- Panel moves and servo-reconfiguring console commands are refused while realtime runs. Stopping teleopd is not
  enough (realtime stays active, the panel answers 409): `rt_pause.sh` stops teleopd **and** sends `RT STOP`.
- `RT STOP` makes every servo limp. An arm held in the air drops, so `rt_pause.sh` refuses while an arm has torque.
  Fold the arms onto their rests first.
- Someone watches the arm, a hand near it. Every move here is slow: 150 steps/s, 50 % strength.

## Calibration by picture (one arm)

1. Draw the pictures on the Mac (they need matplotlib, trimesh and fast-simplification in a venv of their own):
   `python teleop/tools/calibration/render_poses.py --side R --out /tmp/poses-R`. Pose 1 is READY. Each of poses
   2–8 moves one joint away from READY, so a wrong sign or centre shows on that joint alone.
2. On the robot: `~/teleop/tools/calibration/rt_pause.sh`.
3. For each pose N = 1..8:
   - `cd ~/teleop/teleopd && .venv/bin/python ../tools/calibration/pose_go.py --side R --pose N`. It plans a path
     (about 2 s), moves, and prints `ARRIVED ... holding until /tmp/gerdoo-cal/limp`.
   - Compare the arm with `poseN.png`. If it matches, go on.
   - If it doesn't: `touch /tmp/gerdoo-cal/limp` makes the arm limp. Move the arm by hand to match the picture and
     hold it there, then read the joints (`curl -s localhost:8080/api/arm/right`).
     - A joint that went the **wrong way** has the wrong sign.
     - A joint that went the right way but **not far enough** has its centre off by the difference.
     - Store the fix with `teleopd cal-set` (sign, centre; keep lo/hi) and run the pose again.
4. Back onto the rest, then limp: `pose_go.py --side R --pose REST --rest`.
5. `~/teleop/tools/calibration/rt_resume.sh`.

`pose_go.py` stops and holds the arm where it is:
- if any pair of parts comes inside its collision floor (`STOP: too close [...]`);
- if a joint stops moving for 3 s (`STOP: stalled`);
- on Ctrl-C.

### Wrist roll (j5, j7): read the floor through the wrist camera

At READY a wrist roll looks almost the same from outside. The wrist camera tells it apart.

1. Turn j7 alone (pose 1 → pose 8) and take a wrist frame before and after:
   `wrist_frame.sh left /tmp/before.jpg`. teleopd must be stopped, because it holds the wrist cameras.
   - Until robot-face's `camera.py` from this repo is deployed, the panel's `arm_right` is the **left** wrist
     camera; set `WRIST_SWAPPED=1`.
2. The floor's plank seams are straight lines. Measure their angle in both frames: a structure tensor per image
   patch does it, or a protractor on the screen.
3. Predict the same turn from the model: the camera's forward and up vectors through `Rig` and the arm's
   frames.
4. If the floor turns the **other way** from the model's prediction, the sign is wrong. On 2026-12-11 the model said
   +59° to +66° and the floor turned −52°: the left arm's j5 and j7 signs were both wrong.
5. Cross-check with the other arm. A mirrored move (MIRROR = [-1,1,1,1,-1,1,-1]) must turn its image the opposite way.

### Gripper

`teleopd cal-gripper` sweeps the jaws at low force and stores the range.

- If the stored range is already narrower than the jaws, the Teensy refuses to move past it. Widen it first with
  the panel's Calibrate: joint 8, mid 2048, half span 2047.
- The trigger opens the jaws to `GripConfig.open` (2.05 rad) and closes them to 0.6 rad.

## Neck range

1. `rt_pause.sh`.
2. `cd ~/teleop/teleopd && .venv/bin/python -m teleopd neck-range --teensy /dev/serial/by-id/usb-Teensyduino_Triple_Serial_*-if04`.
   - The neck goes limp; the state frames confirm it (`neck torque off`).
   - Move the head by hand to each end and hold it there a moment.
3. It prints the range in degrees and the lines that store it, 1° inside what the hand reached:
   - `NECK RANGE ...`, sent with `teensy_cmd.py`;
   - `cal-set ...`, run as `teleopd cal-set ...`.
4. The sides are limited by the head's cable, not by the hard stops (log 074). Store what the cable allows, not
   what the sweep reached.
5. The headset's own limit is `NeckConfig` in teleopd: tilt −21°..+30°, pan ±90°. The tighter of it and the stored
   range wins.
6. `rt_resume.sh`.

## How the arms keep off the robot (the collision guard)

Every arm command teleopd sends, from the headset or a planned unfold or fold, goes through one guard. `pose_go.py`
uses the same model. The code: `teleopd/collision.py` (the guard), `teleopd/arm_path.py` (the planner),
`teleop/tools/build_collision_model.py` (the model). Logs 078 and 079 have the design and the measurements.

- **The model.** The robot is split into rigid parts:
  - the body;
  - the two head links;
  - per arm, seven groups (everything after joint k, up to joint k+1).

  For each part, `build_collision_model.py` takes the same meshes the headset draws and stores:
  - surface points about 7 mm apart;
  - a 5 mm voxel grid of the distance to its surface, in the part's own frame.

  This is the distance-field approach of MoveIt's CHOMP, precomputed. Checking the meshes with FCL took 7–10 ms per
  check, too slow for the 100 Hz loop.
- **A check.** The distance between two parts is one part's points looked up in the other's grid, after both
  are posed by forward kinematics. Bounding spheres go first, so only the clusters that are near get looked up.
  - Pairs that are always close (each shoulder at its mount) are left out, found over random poses when the model
    is built, the way MoveIt's setup assistant does it.
- **The margins.**
  - 2 cm from the body, the head and the other arm: cables and covers are not in the model.
  - 1 cm between parts of one arm: the fold itself has the wrist 1.6 cm off the forearm.
  - 1 cm above the floor.
- **The guard.** It walks a command from the measured joints toward the goal, every 0.05 rad. It stops at the last
  pose where every pair keeps its margin, or, for a pair already inside it, does not get closer. A command may run
  at most 0.3 rad ahead of the measured joints, which bounds how much the servos can cut a corner. A stop shows in
  the headset as a note, `Arm stopped: ...`.
- **The planner.** From the folded rest a straight move to READY takes the elbow into the body's margin, so unfold
  and fold use a planned path: RRT-Connect, then shortcuts, the way MoveIt's default planner works.
  - Checked against the same model and rule, segment by segment, the way the servos move (every joint at the same
    speed).
  - Kept only if a tick-by-tick walk through the guard reaches the end.
  - Near the start and goal, a pair already inside its margin may stay as close as it is (less 1 mm, never below
    half the margin), so the arm can leave its rest and fold back onto it. Nowhere else is a margin relaxed.
- **Checking the model against the real arm.** `teleopd collision-check --side R`, motors off, prints the closest
  parts twice a second. Move the elbow and the gripper toward the body by hand: where the real gap is about 2 cm,
  it should say about 2 cm.
- **After changing the robot's shape** (a new part, a moved mount):
  1. Rebuild the meshes (`build_robot_assets.py`).
  2. Rebuild the model: `teleop/teleopd/.venv/bin/python teleop/tools/build_collision_model.py`.
  3. Run `collision-check` again.

The model only has the robot in it. Things on the floor, the table and people are not in it.
