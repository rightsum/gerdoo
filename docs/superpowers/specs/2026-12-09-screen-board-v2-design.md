# Screen-board v2 — design (short)

**Date:** 2026-12-09 · **Size:** small change (one printed part) · **Status:** approved by the user 2026-12-09, with the easy-screwing addition

## Why

The screen-board bracket (the user's part, 3 mm plates) broke at the neck and
was glued. Two weaknesses, found in the user's Fusion file and in `neck-v1`:

- **Weak corner:** the only fixing is a 20 × 3 mm tab clamped between the
  screen's 20 × 20 boss and the yoke pad. The shelf and the 45° plate hang about
  85 mm off that tab, with the HDMI board and its cables on the far end.
  Plugging a cable in pushes along the plate and levers that corner.
- **Plugs blocked:** the 45° plate runs about 9 mm past the board's rear edge,
  where the USB, HDMI and ribbon plugs are. The plugs hit that plastic.
- **Hole spacing is off:** the plate's holes are 38 × 37.5 mm, but the board's are 39 × 39.

## Goals

- Much stiffer and stronger in every direction a hand or cable can push. No glue.
- The board's plug edge (rear, toward the lidar) overhangs the plate end so
  every plug goes straight in.
- The board fixes properly: 43.5 × 43.5 board, holes on a 39 × 39 square.

**Non-goals:**
- The screen, yoke, servos and neck geometry stay unchanged.
- No new screws or parts outside this bracket.

**Anti-goals:**
- Anything that collides when the neck pans or tilts.
- Less margin to the lidar post than today.
- A print that needs supports.

## Approaches (picked: 1)

1. **Same shape (tab → shelf → 45° plate), made strong and shorter.** It keeps a
   layout already cleared in every pan and tilt pose (log 035). **Picked by the user.**
2. One straight sloped plate (one bend). Fewer corners, but the board moves
   toward the tilt servo and risks a hit when the face tilts up.
3. Board hanging vertically behind the servo, plugs facing down. Easiest to
   plug, but a new layout: every pose needs re-checking from scratch.

## Design

**Fixed interface (unchanged):**
- 4 × Ø3.4 on a 10 × 10 square, at the same place on the screen boss.
- Same M3 × ~16 screws through the yoke pad.
- The tab stays 3.0 mm thick where it's clamped (z 93.2–96.2 in `neck-v1`),
  so the yoke doesn't move.

**Tab:**
- Width 20 → **36.6** (x ±18.3) below y 278. The yoke arms sit at |x| ≥ 18.5.
- **Front lip** above the boss: the tab thickens forward over the boss top
  (y 272) towards the screen back, inside the free space there. It rests on the
  boss top, so a push on the plate bears on the boss instead of bending the tab.
- **Solid knuckle** above the yoke top (y 278): the tab-to-shelf corner is a
  thick block with a rounded inside corner, not a 3 mm L.

**Shelf and 45° plate:**
- 3 → **4–5 mm** thick.
- **Side ribs** on the top face at both edges (~6 mm tall, 3 mm thick), running
  across the bend, which turns the plates into a channel. They taper off over
  the last ~15 mm so they add nothing at the rear.

**Board mount:**
- 4 bosses (Ø8, 4 mm tall) on the plate's underside, on a **39 × 39** square,
  with **Ø4.4 M3 heat-set inserts**. The board fixes with 4 × M3 × 6.
- The board's plane stays close to today's, so the plugs end up where they are now.

**Plate end:** it stops so the board's rear edge **overhangs by about 4 mm**.
That's about 13 mm shorter than today, and only the bosses are under the plug edge.

**Easy to screw together** (user, at approval: "it was extremely hard to screw last time"):
- **Why it was hard:** the 4 tab screws are driven from behind, through the yoke
  pad, along z. The 45° plate sits right on that line, about 45 mm behind the
  heads, so no straight screwdriver could reach them.
- **Access holes:** Ø9 through the plate on each of the 4 screw axes, so a
  straight screwdriver reaches every tab screw. Do this before the board goes on.
  - At pan 0 the lidar post is about 77 mm behind the heads. Do it on the bench,
    or with the head panned about 30° or more.
- **Self-locating:** the front lip rests on the boss top, and the tab fits
  between the yoke arms. The 4 holes line up by themselves, with nothing to hold
  while starting a screw.
- **Board last:** M3 socket-head screws into the inserts, from the board side.
  - Check each screw's access line in Fusion. The top two may run into the yoke
    arms; if so, a 2.5 mm ball-end hex key, or move them.
- **Assembly order** goes in the log and the print README.

**Print:**
- **On its side** (the 44 mm width vertical), so every layer runs through the
  tab, both bends and the plate.
- The top rib gets a 45° inside chamfer so nothing overhangs.
- PLA black, 0.16 mm, 5 walls, 40 % infill, no supports.

## Checks before printing (in `neck-v1`, as in log 035)

- **Collisions:** none at rest, at tilt −15 / 0 / +15 / +30, and at pan ±90 in
  10° steps at those tilts.
  - Moving with the head: the bracket, plus a board envelope of 43.5 × 43.5 × 10 on the bosses.
  - Fixed: tilt servo and horns, arm, pan servo, base, clamp, lidar post, C1 and 3rd floor.
- **Lidar margin:** the rear corners' distance to the lidar post is ≥ today's.
- **Screwdriver lines:**
  - Each of the 4 tab-screw axes is clear of the new part from the head back
    to ≥ 60 mm, with the board off.
  - Each board-screw axis is clear for ≥ 40 mm from the board face, on the
    bench (head off the horns).

## Where things go

- **Fusion:** a new component `screen-board v2 (print)` in `neck-v1`, with the
  old body hidden. The user's own `screen-board` file is untouched. Nothing is
  saved without the user's OK.
- **Repo:**
  - Plate 17: `print/3mf/gerdoo_screen_board_v2_A1.3mf` and `print/stl/17-screen-board-v2/`.
  - A row in `print/README.md`.
  - Log 074 in `docs/logs/`.

## Left to the builder

- Exact rib, lip and knuckle sizes within the limits above.
- Fillet radii.
- Where the standoff sits along the plate, so the board's top edge clears the shelf underside.

## Changes during the build (2026-12-09)

From the user, mid-build:
- **Keep the top-board pocket** of the original exactly (39 × 20 × 1 mm, floor y 282, x −19.6…19.4, z 71.2…91.2):
  the board in it must stay where it was. The shelf goes back to y 280–283 (it had been raised to 282–288).
- **HDMI board is 43 × 43** (not 43.5), screws on 39 × 39. The original model's 38 × 37.5 was wrong.
- **The board-to-board cable runs over the bottom (plug) end**, so ribs on both sides are fine.
- **The HDMI board lies on top of the plate** (its outer face), not under it: "the board is connected on the top,
  not on the back". Flat on the face, where it lay on the original; all 4 screws from above, holes visible on top.
  (Earlier rounds hung it under the plate on bosses, then in a slot; both wrong side.)
- **No holes on the top floor** (the top board is flat).
- **The board's holes are M2, not M3:** top two M2 inserts pressed in from the top face.
- **The tail ends at the board's plug edge** (the USB socket is right on it): nothing of the bracket past that edge.
  With only 2 mm to the edge, the two plug-end holes are Ø2.4 into an M2 nut in a hex pocket underneath (the user
  picked this over inserts 0.8 mm past the edge, or self-cut threads).
- **No fins under the shelf** (the user: no parts without holes); the shelf is 4 mm thick instead (y 279–283).
- **Cable dock on the robot's right (−x), above the tilt axis:** a Brio lane 3.3 wide × 2.8 deep for the 3 mm cable,
  and (second request) a servo-lead lane beside it, 4.7 × 3.6. Cover 2 mm on 2 × M2 inserts (screwed, no zip tie).
  The block grew to 26 mm along z so the inserts clear the wider groove.

My calls:
- **Print upside down (shelf top on the bed)** instead of on its side. The ribs then need no 45° chamfer, and the dock
  grows straight from the bed. Cost: the pocket floor is a 20 mm bridge.
- **Ribs 2.5 × 6 mm** at |x| 22.5–25, on the plate back (first also under the shelf): 2.5 thick, not 3, so they clear the yoke
  arms (|x| 22). Full side walls were tried first and dropped (40 cm³, and they would have closed the board's sides).
- **Lower outer corners trimmed to an arc about the tilt axis** (R 65.7 for |x| > 21.75, 66.9 for 14.5–21.75),
  so the bracket is never the part nearest the lidar post: bracket 12.3 mm, board 9.3, a plug 4.4 (the 12.1 baseline
  was measured with the board on the wrong side and was dropped).
- **Screwdriver access as one 19 × 19 window** instead of four Ø9 holes: four holes 10 mm apart on a 45° plate merge
  into slots anyway.
