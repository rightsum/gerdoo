# 079 — A planned way out of the rest and back: unfold and fold go around the body

| | |
|---|---|
| **Date** | 2026-12-10 |
| **Type** | Safety feature |
| **Status** | ✅ Unfold and fold follow a planned joint path that the collision guard lets through · ✅ An independent review found a hole in log 078's guard (a slow push could ratchet into the body): fixed, with eight smaller findings · ✅ First powered test on the right arm: unfolds in 2 waypoints, folds back onto the rest within 5 counts and goes limp · ✅ Three bugs from that test fixed: an unfold that gave up before it began, a fold that dropped the arm after a long hold, and a slow arm that left the hand's line · ✅ Wrist cameras on the right sides in the headset · ✅ Arm log and `arm-report` · ✅ 396 teleopd tests pass · ⏳ Following with the fix not tried yet |
| **Severity** | Safety |

---

Follows [078](078-2026-12-10-arm-collision-guard.md).

Log 078 ended with the right arm's signs measured and a problem. At its real rest the arm lies along the robot's
side, back to front, folded on itself: its own parts are 1–3 mm apart in the model and the elbow is about 2 cm from
the body. A straight move from there to READY takes the elbow into the body's 2 cm margin, so the guard stops it.
The guard did its job, but the arm could not get out.

## 1. The fold is now the real rest

`kinematics.py` had one fold, the teaser's CAD pose. The real arm never rests there. Now:

- `FOLD_R` is the rest measured on 2026-12-10, once the signs were right:
  `[1.1858, -1.5125, 1.0140, 0.8069, -0.4249, -0.2362, 0.1933]`. `FOLD_L` is its mirror until the left arm is calibrated.
- The teaser's pose stays as `TEASER_FOLD_L/R`, only to seed READY's IK. READY keeps the same elbow branch as before
  (`[0.9, 0.65, 0, -0.11, -1.2, 0.39, -0.92]` for the right arm).
- Unfolding starts from the rest and folding goes back to it. The sim starts there too.
- `cal-arm`'s "folded" column and `cal-signs`' hints are now worked out at the real rest, where the person really
  holds the arm. That was log 078's J4/J5 mistake. At the rest the wrist joints j5 and j7 sit near the middle of their
  range, so the fold cannot tell their signs; the camera jog (078) can.

## 2. The planner (`teleopd/arm_path.py`)

The same approach as MoveIt's default planner, checked with the guard's own model and rule:

- **RRT-Connect in joint space.** It grows one tree from the start and one from the goal, each step at most 0.3 rad,
  until they meet. Then it takes 60 random shortcuts.
- **A segment is checked the way the servos move.** Every joint moves at the same speed, so the short moves finish
  first. Poses are checked every 0.05 rad along that path.
- **Every pair keeps its full margin** (2 cm body, head and other arm; 1 cm own arm; 1 cm floor), except close to
  the move's two ends (`Ends`):
  - Within 0.35 rad of the **start**, a pair that is inside its margin there may come as close as it is there, less
    1 mm and never below half of it. That lets the arm leave its tight rest, or the place where the guard stopped it.
  - Within 0.35 rad of the **goal**, the same goes for the arm's **own** pairs only. That lets a fold land on the
    rest, where the arm lies on itself. A goal inside the body's, head's, other arm's or floor's margin is never
    reached, and no plan is made to it.
  - At the rest the wrist is 1 mm from the shoulder in the model, so its floor is 0.5 mm, not 0.
- **Every path is walked through the real guard, with the same floors, before it is used.** The walk runs tick by
  tick at the unfold speed, the way the server follows it. A path the guard would stop is thrown away and the next
  attempt runs (4 attempts, each with its own random draws).
- **A plan gives up after 12 s.** On the Jetson, plans take 1.5–6.5 s; a hopeless one would otherwise search for a
  minute.
- **Limits** are the URDF's, 0.05 rad inside, cut to the robot's calibrated ranges (`RealRobot.arm_limits`). The right
  J1 is about ±1.33 rad calibrated, narrower than the URDF.

Without the relaxed ends there is no path at all. With 2–4 mm added to every margin, no search found one either: the
arm has to pass about 2 cm from the body on its way out.

## 3. In the server

- **Planning runs in a worker process** (section 5 says why not a thread). It starts with teleopd in 0.4 s on the
  Jetson. The arm holds where it is until the plan arrives; the 100 Hz tick never waits for it. Tests plan inline, so
  they stay deterministic.
- **The arm follows the waypoints, and the guard checks every command with the move's floors.** It moves on to the
  next waypoint within 0.03 rad, or once it has stopped within 0.15 rad of it: the real servos may settle a few
  degrees short under the arm's weight.
- **If the guard stops it on the way, it plans again from where it stopped,** up to twice.
- **An unfold is done** at READY; or after 0.5 s still within 0.15 rad of it on the last stretch. It also ends where
  the arm is, held, in MATCHING, when it has no way on: no plan, both replans spent, or 20 s without moving. A note
  says which: `No clear way to READY for the right arm` or `Unfold stopped short: the right arm holds where it is`.
- **A fold is done** at the rest, or after 0.5 s still within 0.15 rad of it on the last stretch. Only then does the
  arm go limp, so it drops at most 0.15 rad onto its rest. A fold with no way back holds and plans again every 5 s,
  because the other arm or the neck may have moved. After 60 s stuck it lets go, with the note
  `Fold stuck for 60 s: letting the right arm go`. A fold can be started by a hot servo or by an operator who left,
  so nobody may be there to help, and hot servos must not be held for ever.
- **When a move is abandoned** (X again, a mode change), a plan still running in the worker is not waited for. The
  worker is stopped and a fresh one starts, so the next plan does not queue behind it.
- **A dead worker** gives the arm that asked it the note, and a new worker starts at once. Planner errors count as
  "no way", so the tick never crashes. `close()` stops the worker.

## 4. Folding onto the rest, not 17° above it

The first version folded back with the plain guard. It stopped where the arm's own parts reached their 1 cm margin,
0.28–0.30 rad short of the rest, and then went limp. That would drop the arm up to 17° onto itself. With the goal's
own-pair floors (section 2), the arm lands on the rest in the sim (right arm within 0.02 rad) and then goes limp.

## 5. On the Jetson

Planner alone, the right arm, with the robot's calibrated ranges:

| | Time | Waypoints |
|---|---|---|
| Unfold, rest to READY (5 seeds) | 1.5–4.9 s | 3 |
| Fold, READY to rest (3 seeds) | 2.0–6.4 s | 3–5 |
| Into the body (no way) | gives up at the budget | — |

The tick, timed alone (`core.tick`) in real time with the sim robot, X pressed at 1 s:

| Setup | Phase | p50 | p95 | Over 10 ms |
|---|---|---|---|---|
| Both arms, planner on a **thread** | planning (14.6 s) | 11.4 ms | 15.7 ms | 82 % |
| Both arms, planner in a **process** | planning (2.3 s) | 10.2 ms | 12.4 ms | 59 % |
| | moving | 10.8 ms | 12.4 ms | 81 % |
| Right arm only, process (final code, 3 runs) | planning (1 s) | 7.4–8.1 ms | 8.9–11.6 ms | 2–13 % |
| | moving | 7.1–7.5 ms | 10.3–10.8 ms | 8–13 % |
| | holding | 5.4 ms | 6.3 ms | 0 % |

- **On a thread, the planner starved the tick.** The planner is pure Python, so it holds the GIL whenever the tick
  wants it. The tick doubled, and the plan took 6× longer because the two fought for one core.
- **In a process,** a tick while planning costs the same as a tick while moving. That cost is the guard's (log 078),
  not the planner's. With both arms moving in the sim the guard runs on every tick, and most ticks pass 10 ms; that
  was so before this change too. With the right arm alone it runs on every other tick: 8–13 % of ticks pass 10 ms
  (at most 13.6 ms), the others take about 5 ms, so the loop keeps up on average.
- From X to MATCHING took 3.7 s with the right arm: about 1 s to plan, then the move.
- On the Jetson the suite has 7 failures that are not this change: an Adafruit egg there ships its own `tests`
  package, which shadows ours in four tests; the live teleopd holds a port `test_cli` wants; the Jetson's ffprobe
  output breaks the lerobot video test; and `test_a_check_is_fast` is a Mac budget (3 ms; the Jetson takes 4.8 ms).
  Every planner and server test passes there.

## 6. An independent review, and what it found

Before any powered test, a separate reviewer read the new code cold. It found:

1. **Log 078's guard let a slow push reach the body.** A pair inside its margin could lose 1 mm on every check,
   measured from where it was at that check. A hand easing the arm in at 1–3 cm/s ratcheted it to contact in 2–7 s,
   and the distance maps are unsigned, so a pair at 0 was never blocked again. **Fixed:** a pair inside its floor may
   not get any closer than it is now; the only allowance is the per-move floor of section 2, fixed when the move
   starts. Test: `test_a_slow_push_never_creeps_into_the_body` (0 mm before, held at the margin now).
2. **An unfold could hang just short of READY** (guard stop near the goal, no replan, never "arrived"). **Fixed:** the
   last-stretch arrival, the 20 s give-up, and goals inside a body margin are refused outright.
3. **The rest's floor was 0 for the wrist–shoulder pair, for the whole fold,** and the planner relaxed the same pairs
   along the whole path. **Fixed:** floors apply only within 0.35 rad of an end and never below half the distance.
   Test: away from both ends a planned path keeps every margin.
4. **A fold could go limp 0.3 rad from the rest**, on any guard stop and even on one left over from the previous
   mode. **Fixed:** the guard's state is cleared when a move starts, and limp only follows 0.5 s still on the last
   stretch within 0.15 rad.
5. **A failed fold held for ever.** **Fixed:** retries every 5 s, lets go after 60 s with a note.
6. **Abandoned plans queued in the one worker,** and a queued job cannot be cancelled. **Fixed:** the worker is
   restarted instead.
7. **No allowance for servo sag** at waypoints. **Fixed:** settled within 0.15 rad counts.
8. **Two arms at once:** each plans as if the other stood still. Open (below); the robot runs the right arm alone.
9. **Stopping the worker** sometimes outlived a 10 s join. **Fixed:** `close()` terminates it.

## 7. The first powered test (21:59–22:25)

The right arm alone, capped at 20°/s (`TELEOP_SPEED_CAP=20` in a `teleopd.service.d/arms.conf` drop-in), the Sony
filming from the front. The wheels were off for the test (`drive.conf` set aside): the right stick rests at +0.12 to
+0.13, right on the 0.12 deadzone, and the log showed it asking to drive.

**The touchscreen stop would not release.** teleopd started latched by it, and tap-and-hold did nothing on the
screen. It was released with `POST /api/vr/resume` on the Jetson, the same call the screen's button makes. That leaves
the headset's left stick and `RT STOP` as the stops until the screen is looked at.

**1. The unfold gave up before it began.** `Unfold stopped short` came exactly 20 s after teleopd started, with no
plan made: the "no progress for 20 s" clock counted from when the arm last moved, and it had lain still since the
start. The mode went on to MATCHING with the arm still folded, so it then followed from the rest, where its own parts
are millimetres apart: nine guard stops in a minute, and a gripper going nowhere near where the hand went. The same
clock ran the fold's 60 s give-up, so **a fold after a minute held still went limp at once**: at 22:05:15
`Fold stuck for 60 s: letting the right arm go` dropped the arm beside the body (the old code, a minute before the
fix went in). The headset-off timeout folds after 2 minutes, so this could have happened with nobody pressing
anything. **Fixed:** both clocks start when the move starts. `test_an_arm_resting_still_before_x_still_unfolds` and
`test_a_fold_after_a_long_hold_folds_instead_of_dropping_the_arm` failed on the old code (the second let the sim arm
fall from READY).

**2. The headset's wrist views were still swapped.** teleopd has its own copy of the wrist cameras' USB ports, and
only robot-face's copy had been swapped in log 078. **Fixed**, and `test_wrist_camera_ports_match_robot_face` keeps
the two copies equal.

After the fix (restart at 22:06): `R arm to READY: 2 waypoints` at 22:09, then folds and unfolds in 2–4 waypoints.
One fold met the floor margin (`right gripper / floor 1.0 cm`) and replanned. The last fold landed within 5 counts of
the rest on every joint and went limp.

**3. "The arm moved a different way from my hand."** The Teensy gives every arm servo one goal speed, and each
servo runs to its own target at that speed. At 20°/s the hand easily outruns the arm, so every joint sets off at
full speed in its own direction and the gripper goes along `J · sign(dq)`, not the hand's line. The sim models the
servos the same way: at this cap the gripper's way was 40–70° off the hand's (cosines 0.33–0.76, forward, left, up and
diagonal). **Fixed:** while following, teleopd steps the whole joint vector toward the IK solution at one scale, at
most the speed limit per tick, so the servos stay within a tick of their targets and the gripper keeps the hand's
direction. `test_a_slow_arm_still_goes_the_hands_way` (four directions) fails without the step and passes with it.

Two things the trace showed that are not bugs: on this small arm 10 cm of gripper travel takes about 1 rad on several
joints (so about 3 s at 20°/s), and forward from READY ends at about 6 cm, the reach with the gripper's angle kept.

**An arm log, to tell the layers apart.** While an arm follows, every tick goes to `~/gerdoo-data/arms/<day>.csv`:
the hand, the mapping's target, the gripper where the command puts it (after IK and the guard), the gripper where the
measured joints put it, the guard's verdict and both joint vectors. `teleopd arm-report --minutes N` cuts it into the
hand's moves and gives, for each, the cosine of the target, the command and the measured gripper with the hand. A bad
first cosine points at the frame or mapping, a bad second at IK or the guard, a bad third at the servos. The measured
gripper comes from the same model as the command, so good cosines while the real arm goes elsewhere point at the
model itself (a joint sign or zero): compare with the video.

**My mistake:** I restarted teleopd for the speed fix at 22:23, while a fold was running (it had started 30 s
earlier and I read the arm's state, not the log). teleopd came back in HOLD, as it does with torque on; the shoulder
sagged about 4° in the gap. Read the log, not just the arm, before a restart.

The recordings stay out of the repo (`~/Movies/gerdoo-teleop/2026-12-10-first-unfold/`).

## 8. Open

- **Following with the speed fix is not tried yet.** Next: unfold, move the hand slowly one way at a time (forward,
  left, up, about 10 cm), fold, then `arm-report` against the video.
- **The touchscreen's tap-and-hold release does nothing on the screen.** Released over HTTP this time.
- **The right stick rests at +0.12 to +0.13**, on the 0.12 deadzone: the wheels stay off (`drive.conf.off`) until the
  deadzone or the stick is looked at.
- **Both arms at once are untested on the robot.** Each arm plans with the other at its measured pose and does not
  know the other will move too. The guard still checks both live; in the sim the left arm had one guard stop and a
  replan on the way to the rest. The first powered test is the right arm alone (`TELEOP_ARMS=right`).
- **The left arm uses the mirror of the right rest** until it is calibrated and its signs are measured.
- **The J1 centre is uncertain by about ±0.17 rad** (log 078: its measured span is 0.35 rad short of the URDF). The
  path keeps 2 cm from the body, so an error that size moves the elbow about 2–3 cm sideways. Watch the first unfold.
- **The model has only the robot in it.** Things on the floor and people are not in it, and the maps cannot tell
  inside a part from outside it.

## Takeaways

- **A safety stop needs a way around, or it only turns a crash into a stuck arm.** The guard was right to stop the
  straight unfold. What was missing was a path that keeps the same rule.
- **Check a planned path with the same check that will enforce it.** Paths that looked clear to the planner's sampled
  check were still stopped by the guard's tick-by-tick check, so every path is walked through the guard first.
- **An allowance measured from "now" is a ratchet.** "May lose 1 mm" re-read every check adds up without limit. Fix
  any allowance to a moment (the start of a move), or allow none.
- **Keep pure-Python work off the realtime process.** A thread looks free, but it shares the GIL with the tick: the
  tick doubled and the plan took 6× longer. A worker process costs 0.4 s to start.
- **Have safety code read cold before it moves metal.** The author's tests all passed; a reviewer with only the code
  and a list of what to look for found the ratchet in about 20 minutes, with a model-only probe.
- **Where a move ends matters as much as how it gets there.** Going limp 17° above the rest is a drop. The fold had to
  be allowed into the arm's own tight rest pose, but only into it, and only near it.
- **A timer for "no progress" starts with the move.** Measured from the arm's last motion, it fires at once on an
  arm that rested before the command, and a fold's give-up became a drop.
- **A per-joint speed limit is not a slower arm, it is a different path.** Joints that each run at the same capped
  speed leave the hand's line; scale the whole step instead.
