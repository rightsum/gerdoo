# 066 — The BMS arrives bigger, with four screw holes: tray v4 clears the pogo pins, plate v4 screws the Daly down

| | |
|---|---|
| **Date** | 2026-11-25 |
| **Type** | Problem + redesign |
| **Status** | ✅ Tray v4: back posts moved off the pogo tails · ✅ Plate v4: 4 M3 inserts for the Daly at the measured holes · ⏳ Bridge (layer 3) waits for the fuse box height · ❌ The user printed plate v4 overnight and its screws didn't line up (log 067) |
| **Severity** | High: everything in the pack gets reprinted |

---

Follows [065](065-2026-11-19-stacking-ribbon-j16h3-clamp-and-bridge-v4.md).

**The user, with four photos of the BMS:**
- the tray's back pillars touch the ends of the pogo pins, so the back cover can't go on: push them sideways;
- the Daly is bigger, and has 4 screw holes, so it can simply be screwed down;
- on the last layer, the side where the thick BMS-to-fuse-box cables run can't hold boards; put all the boards on the other side.

## 1. Tray v4

- **Back posts** were at x ±20, right on the pogo tails (the pogos are at x ±19.9). They're now at **x ±32**, 3.5 mm further back, each tied to the tray's back wall by a short wall.
- **Outward, not inward:** the DC jack sits between the pogos.
- **Room:** about 4.85 mm of air between each post and the pogo pin body (it was 0); the deck screw heads still have screwdriver room.
- **Checks:** no clashes with the back cover, the deck or the cells.
- `gerdoo_pack_tray_v4_A1.3mf`: 3 h 26 min, 61.3 g, no supports.

## 2. The real BMS

**From the photos:** the caliper was upside down in all four, so the readings are **99.6 / 45.6 / 25.3 / 64.9 mm**.
- **Body:** 99.6 × 64.9 mm.
- **Holes:** two ear holes at the plug end, 45.6 apart; two holes in the tab between the lugs, 25.3 apart (centre to centre).
- **It has a UART-1 socket,** so the Teensy can read it later.
- **No 3D model or hole drawing online.** Listings for this size give 123 × 65 × 14 mm overall, which matches it with the lugs and ears.

**From the user:** M3 passes through the holes; it's **13 mm** thick; ear hole to tab hole measures **108 mm** on the diagonal, so **107.5 mm** along the length (my photo estimate was 107).

## 3. Plate v4

- **4 M3 inserts** at the measured holes. BMS label up, lugs toward robot-left: B− lug at the front-left, P− lug at the back-left.
- **I'd said the sockets would face the back; they face the front.** That's fine: B1 and B3 come up at the front, and UART-1 points toward the Teensy.
- **Placement:** the cells sit just under the plate, so I searched for the spot where every insert misses them. My first spot broke one hole into a cell pocket. Final: ear holes at x −51.5, centre line z −51.5; insert holes 5 mm deep with at least 2.2 mm of plastic under each.
- **Cables:** B− (up from B0) and P− (going up) both use the back-left corner gap behind the BMS.
- **Also:** ears for the moved back posts at (±32, −114), and a 1 mm recess underneath over the pogo tails (the plate was 0.25 mm above them).
- **Checks:** clear against the robot, the hex posts, tray v4, the cells and the bridge legs.

| File | Time | PLA |
|---|---|---|
| `gerdoo_pack_tray_and_plate_v4_A1.3mf` | 6 h 36 min | 127.7 g |
| `gerdoo_pack_tray_v4_A1.3mf` | 3 h 26 min | 61.3 g |
| `gerdoo_pack_top_plate_v4_A1.3mf` | 3 h 19 min | 66.5 g |

**"The second layer doesn't give me the feeling we have screws":**
- Bambu prints the plate top face down, so every screw hole faces the bed in the slicer view.
- My screw map had also left out the 2 front plate-to-tray screws, because they're countersunk and my hole search missed them. Added back.
- **Map of the top face:** 4 BMS inserts (M3×6 pan head), 4 bridge-leg inserts, 6 plate-to-tray screws, plus the spare 20 mm grid.
- **Order:** inserts, then plate to tray (the 2 front countersunk screws sit at the BMS's front edge, so they go first), then the BMS.

**Assumption to check:** the ears and the tab sit flat with the BMS's underside. If they're raised, the screws need spacers.

## 4. Layer 3 plan

- The P− cable to the fuse box rises at the front-left, so **nothing goes on the left wing**.
- The right wing alone is too small for 5 boards. The space in front of it, x −90…−57, z −12…40, is clear, so the bridge gets a right front extension: the GND board along the outer edge, the charger and MINI560 inside, the D4184 and voltage sensor at the front.
- B+ comes up through a hole at the centre front.
- Still needed: **the Kohree box height without its lid** (≤ 31.5 mm with the 13 mm BMS).

## Takeaways

- **Read the caliper the right way up.** Upside down, 99.6 reads like nonsense; check the photo orientation before converting.
- **Screw maps built from hole features miss countersinks.** Check the count against the design, not against what the search found.
