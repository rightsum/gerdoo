# 069 — The fuses stood 5 mm too tall: the 2nd floor goes up 20 mm (separators, back cover v12, a DC jack cap, front cover v14)

| | |
|---|---|
| **Date** | 2026-11-27 → 2026-11-28 |
| **Type** | Problem + design decision |
| **Status** | ✅ Separators 97 / 100 mm and round-post extenders (plate 3 h) · ✅ Back cover v12: +20 mm, three flat overhangs made 45°, 2 DC jack caps (plate 6 h 40 min) · ✅ Front cover v14: +20 mm, side wings trimmed to the old outline beside the arm (plate 11 h 25 min) · ⏳ None printed yet · ⏳ `back-cover-v1` and `front-cover-v1` unsaved in Fusion · ⏳ Sim URDF floor heights, cable slack |
| **Severity** | Medium: the 2nd floor couldn't go back on |

---

Follows [068](068-2026-11-27-wiring-the-pack-bare-middle-links-balance-taps-fuse-box.md).

## 1. The problem

After installing the pack, the user found the fuses hadn't been counted: the Kohree box was 32 mm without its lid, but the blade fuses stand above that. The stack was about **5 mm higher** than the room under the 2nd floor (box base at y 44, 2nd floor underside at y 77).

**Options I gave:**
- **Cut a slot through the 2nd floor over the fuses** (my first pick): the floor is 10 mm thick, so the fuse heads could sit inside it. It meant care around the hub's M2 inserts, and harder fuse swaps.
- Reprint the bridge with a window: gains only 3 mm.
- Raise the 2nd floor 6 mm with spacers: the covers, 3rd floor and cables would all shift, and the covers would gap.
- Low-profile fuses: none exist in the ATC/ATO size the box takes.

**The user: raise it 2 cm and reprint the front cover; that's cheaper.**

## 2. What a 20 mm rise touches

Checked against the arms in the preview:
- The 2nd floor plate goes to y 97–107. The shoulder (joint 2) starts at y 114.5, so 7.5 mm of air.
- The arm parts that move at floor height stay within about 33 mm of the J1 axis.
- The Jetson already sits inside the shoulder's sweep (94 mm from the J1 axis, sweep radius 108). That's unchanged.
- **Fuse box:** the fuse heads end around y 81, under a floor at 97: about 16 mm of air. A fuse puller fits, and the box's lid might too.

| Part | Was | Now |
|---|---|---|
| Hex separators (4), 1st → 2nd floor | 77 mm | 97 mm |
| Round posts Ø16 (2) | 80 mm | 100 mm (extenders on the installed ones) |
| 2nd floor | y 77–87 | y 97–107 |
| 3rd floor, neck, head, lidar | | all 20 mm higher; the 2nd → 3rd posts stay 74 mm |
| Back cover | y −10…86 | y −10…106 |
| Front cover | y −10…171 | y −10…191 |

**Still to update:** the sim URDF floor heights and `sim/web/meshes/gerdoo/posts.stl`; every cable between the 1st and 2nd floors needs 20 mm more slack (Teensy USB, servo bus to the neck, XVF3800 and hub power, sensors).

## 3. Separators and extenders

- **Hex 97** (×4): the 77 mm post stretched: 16 mm across flats, Ø4.4 through hole, M3 inserts at both ends.
- **Round 100** (×2) for the repo. **The user couldn't unscrew the installed round posts,** so instead:
- **Round-post extender** (×2): Ø16 × 20 mm, Ø3.4 through hole with a Ø6.5 × 6 mm counterbore from the top. One M3×20 goes down through it into the insert in the post's top (about 6 mm of thread grips). Its top drops into the 2nd floor's Ø17 recess like the post's did. If a post has no top insert, melt one in from above with the post in place.
- **"Really 5 hours?"** The first plate used the 0.16 mm high-quality settings (5 walls, 40 % infill, 60 mm/s outer wall): 6 h 1 min. For plain posts in compression that's overkill: 0.24 mm layers, 3 walls, 20 % infill, 150 mm/s outer wall gives **3 h 2 min, 58 g** (`build/print/gerdoo_separators_raise20_A1.3mf`). The travel between 6 parts on every layer costs about an hour by itself.
- **Repo:** `print/stl/02-arm-bases-separators/separator-hex-97.stl` and `separator-round-100.stl` added, the 77 / 80 mm STLs removed, and a new plate 02b `gerdoo_separators_v2_A1.3mf` (3 h 51 min, 78 g) in `print/README.md`.

## 4. Back cover v12

**Stretch:** a construction plane at y 72, where the cover's cross-section is plain shell (y 67–78). Split there, move the top up 20, extrude the cut face 20 mm, join. Now y −10…106 (+12.7 cm³). The pogo pins and DC jack stay at y 22, so the dock still lines up; the top screw holes moved to about y 101.5, in the new 2nd floor band.

**"Last time, just before the holes, the print got messed up. Something in the design tangles the print; fix that."** The cause can't be confirmed without the failed spare, but the band where the holes start had three flat overhangs, and a flat overhang curls up into the nozzle. All three now print at 45° (the cover prints standing on its bottom edge):
1. **Dock lip underside** (y 10, about 20 mm up the print): a flat 1.4 mm ledge, 40 mm wide. Filled with a revolved 45° wedge, r 127.8–129.0, ±8.9°.
2. **Dock floor top ledge** (y 31): flat, 2.2 mm. Wedge r 127.0–129.4, ±8.9°.
3. **Pogo sleeves on the inside** (centres x ±19.92, y 22, OD 9.6; about 27 mm up, right at the holes): each had only a 3 mm gusset, so its sides grew out over air. Now a 45° teardrop V under the full sleeve width (apex at y 15.21), along z −124.69…−116.13, with a 3 mm 45° gusset under the apex down to y 6.65.

**Wrong turns in Fusion:**
- Chamfering the concave lip edges failed (`ASM_BL_END_TOO_CMPLX`); the lip and floor are concentric cylinders, so revolved wedges replaced it.
- A symmetric revolve takes its angle **per side**: 17.8° gave ±17.8°. Fixed to 8.9° by rolling the timeline back to each revolve.
- The first stretch script got the units wrong (a split at 0.72 cm instead of 7.2 cm) and failed; Fusion rolled it back cleanly.

**Also on record:** log 042's back-cover failure (wing ends lifting off the bed on rounded corners) was fixed in v11, which was never printed. If the spare looks like that, the cause was older than these overhangs. I asked the user what the spare looked like (height, spaghetti or lifting); no answer yet.

**Fins** (`sim/web/tools/stabilizer_fins.py`): the end pair now reaches y 95 and the ±38° pair y 60. 0 of 462 fin samples are inside the cover; all 48 tabs are anchored.

## 5. A cap for the DC jack

**"Print a cap for the DC plug so it can't connect to any surface."** Taken to mean the robot's DC-022B jack in the back cover (5.5 × 2.5 mm, thread measured 7.2 mm, Ø7.5 panel hole, about 9 mm proud). Log 045 recorded its bare thread touching the dock's copper plates: a 19 V short.

- **Push-on cap,** OD 10.4 × 8.6 mm: a Ø5.4 peg goes into the socket (with a Ø2.9 hole for the centre pin), and the jack's spring holds it like a plug; a 6.5 mm skirt (Ø7.6 inside) covers the thread. Printed head down, no supports.
- **Docking with it on:** the capped jack sticks out 10.6 mm; the dock's pocket (Ø16 × 6 deep) has room up to 14.9 mm. Side play ±2.8 mm.
- Two copies on the back cover plate.

**Plate:** `build/print/gerdoo_back_cover_v12_A1.3mf`, cover + fins + 2 caps: **6 h 40 min, 98 g**, PLA only, no warnings. Settings as the earlier cover plates: 0.16 mm, 4 walls, 8 mm brim, 0.8 mm z-hop, gentle acceleration.

## 6. Front cover v14 (11-28)

**Stretch:** split at y 76.5, where the section is plain shell (y 75–78), between the mouth / LED-filament board holder below and the 2nd floor screws above. The cut face measures 658.6 mm², and the volume grew by exactly 20 × that. The display retainer, the 12 coil-pad inlays and the gold ring moved up 20 in the model too (they're printed separately and unchanged). The 2nd floor screw holes are now at y 102 (band 97–107), the 3rd floor ones at y 186.

**The side wings would hit the arm.** The wide wings (±62°, from log 042) stop at y 92 and slope back to y 110 because above about y 110 the arm's upper arm swings close to the robot. Measured from the arm mesh in the preview, against its J1 axis (x ±145.7, z 2.5):

| Height | Old cover: clearance to the shoulder's sweep | Stretched, untrimmed |
|---|---|---|
| y 110 | +13.0 mm | −26.3 mm |
| y 115 | +2.2 mm | −32.1 mm |
| y 120 | +2.3 mm | −22.1 mm |

**Fix:** cut the stretched cover back to the old side outline, fixed in space: above the old slope plane (through x 113.52, y 92) beyond the 44° radial edge, and beyond the old taper plane (through x 88.72, y 113.01) above y 109. Built as temporary-BRep tool bodies in a base feature, then a combine-cut.
- **Result:** the outline is identical to the old cover from y 92 to 130 (x 113 to y 92, sloping to 88.9 at y 110, then the taper). The shoulder clearance is unchanged (+2.2 mm at y 115).
- **Cost:** above y 113 the side edge is one straight taper to the top, so the top corners are 5–8 mm narrower than a plain stretch would make them. The 3rd floor screw holes keep at least 3.3 mm of edge.
- **Higher up,** the forearm sits outside the cover's width in the preview pose (x ≥ 95.7 against ≤ 81.5), so no static clash. When J1 swings the forearm inward it can reach the cover at those heights; that was already true of the old cover and is a motion-planning limit.

**Fins:** ±24° up to y 100, ±40° to 125 (the taper caps it: the tabs need shell there), ±56° to 85. 0 of 41 418 dense fin samples are inside the cover; all 86 tabs are anchored.

**Floating check:** Bambu warns "floating regions", as it did for the old cover. A mesh scan for local-minimum islands finds the same 14 on both, the upper ones shifted exactly +20. The old cover printed fine with them.

**Plate:** `build/print/gerdoo_front_cover_v14_A1.3mf`: **11 h 25 min, 155 g**, 201 mm tall (the A1 takes 256), same settings as the old cover plate.

## Still open

- Print the separators, then the back cover, then the front cover. After each prints well, copy its STL and 3MF into `print/` and update the guide (the cover rows still list v11 / v12 at the old height).
- Save `back-cover-v1` and `front-cover-v1` in Fusion: waiting for the user's go-ahead.
- Confirm the DC cap was for the robot's jack, not the supply's plug.
- What did the failed back-cover spare look like?
- Sim URDF floor heights; 20 mm more cable slack.

## Takeaways

- **Measure the tallest thing that will be there, not the box.** The fuses, not the lidless box, set the height.
- **A stretch moves everything above the cut, including what must stay where it is.** The arms didn't move up, so the wings beside them had to be trimmed back in fixed space.
- **When a print failed, ask what it looked like before redesigning** (log 050). Here the fixes went in first and the question came after; they're harmless, but the real cause is still unknown.
