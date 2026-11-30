# 064 — Pack v3: tray and fit coupon, a top plate for a flat smart BMS, and the boards it forgot

| | |
|---|---|
| **Date** | 2026-11-15 |
| **Type** | Design + a miss caught by the user |
| **Status** | ✅ Tray v3 (a loose-post defect fixed) and a 30-min fit coupon · ✅ Top plate v3 for the smart BMS lying flat · ⏸ Plate held: the board wall was deleted and the boards had no home · ⏳ Fuse-box bridge drafted, waits for the box |
| **Severity** | Medium |

---

Follows [063](063-2026-11-13-4s-rejected-smart-bms-for-telemetry-and-the-ntc-probe.md).

The user ordered the smart BMS, kept the plain Daly to start with, and asked to start printing the pack. The Fusion connection was refused at first; once reconnected, Fusion hung once (still loading, or waiting on a dialog) and needed a click.

## 1. Tray v3 (layer 1)

- The saved preview (v46) still held the v2 pack, inside a component named "Pack v1".
- **Defect found in the v2 tray:** the two side posts that carry the plate's wings, at (±84.2, −36.6), weren't joined to anything. They sat 0.7 mm from the side cell cradles and would have printed as two loose cylinders. Each now has a web and a floor pad tying it to its cradle, below the cells and foam.
- **Clash check:** nothing that stays on the robot is hit (arm bases, posts, back cover, deck). The only overlaps are parts the new floor replaces: the old holder and posts, the side walls, some old placeholders.
- **Deck screws:** 4 × M3 from the top into the holes the old battery posts used.
- **Rear sonar leads:** the tray covers the deck's two rear wire slots (x ±25…37, z −88), so those leads go under the deck to the central opening. Asked; not answered.

| Plate | Time | PLA |
|---|---|---|
| `gerdoo_pack_tray_coupon_v3_A1.3mf` (16 mm slice across the 4 middle pockets) | 30 min | 6 g |
| `gerdoo_pack_tray_v3_A1.3mf` (floor down, no supports, 4 walls) | 3 h 23 min | 61 g |

## 2. Top plate v3 (layer 2) and the bridge draft (layer 3)

From the listing photos of the 40 A smart board (66 × 128 × 13 mm):
- **The BMS lies flat across the robot** on the plate: x −60…68, z −76…−10. P− and B− leave its left end, about 24 mm before the arm base. Its sockets face the back.
- **Changes from v2:** the on-edge Daly pocket and the board wall are gone; the two plate screws under the BMS are now countersunk M3 (DIN 7991), flush; 4 insert bosses for the bridge legs.
- **NTC:** a pocket for the bead in the valley between the two middle cells near their back ends, Kapton under it and EVA over it, and a groove to the back.
- **Wire exits:** a back slot (S2) for the B0/B2 balance wires and the NTC wire; B− and B1 at the open back-left corner; the pack + lead at the front-right corner.
- **Plate:** `gerdoo_pack_top_plate_v3_A1.3mf`, 3 h 14 min, 66 g, top face down, no supports.
- **Bridge (draft):** y 41.6–44.1, presses the BMS through EVA and carries the fuse box on 4 screwed legs. The box may be at most 31.9 mm tall without its lid (30.9 mm with the 14 mm plain Daly).
- **One plate for both** (the user asked): `gerdoo_pack_tray_and_plate_v3_A1.3mf`, 6 h 29 min, 127 g, no warnings.

## 3. The miss: the boards had nowhere to go

The user asked: *"haven't you missed left side boards? the power break boards for gnd of teensy?"*

**Yes.** When the BMS went flat, I deleted the v2 board wall, noted board placement as an open item, and then sent the plate as ready to print anyway.

**Boards without a home:**
- the GND board (PCB007, 95 × 18.7 mm), which takes the Teensy's ground and all the small returns (the +12 V PCB007 was retired in log 061);
- the MINI560 and D4184 (light), from the old left wall;
- the voltage sensor and the charger, from the old right wall.

**What I did:** held the plate (the tray was still fine to print). I proposed one board wall on the right side, or two walls as in log 044. Before choosing I needed the IP2365's size. Resolved in log 065, where the boards moved onto the bridge.

## Takeaways

- **Don't call a part ready while an open item lives on it.** Board placement was open, and the boards would have mounted on that plate.
- **Check every body is joined before exporting.** Two posts 0.7 mm from their cradle look attached in the viewport.
