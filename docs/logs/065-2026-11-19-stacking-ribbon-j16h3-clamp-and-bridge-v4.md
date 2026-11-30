# 065 — The stacking ribbon, a clamp for the J16H3, and bridge v4 with the boards on its wings

| | |
|---|---|
| **Date** | 2026-11-17 → 2026-11-19 |
| **Type** | Problem follow-up + design |
| **Status** | ❓ Ribbon meter test given, result not reported · ✅ Bridge v4: BMS clamped, every board placed (draft, unsaved) · ✅ Printed tray and plate v3 still fit it · ⚠️ The J16H3 size came from shop listings and turned out wrong for the board that arrived (log 066) |
| **Severity** | Medium |

---

Follows [064](064-2026-11-15-pack-v3-tray-coupon-flat-bms-plate-and-the-forgotten-boards.md).

## 1. Was the stacking ribbon the bypass? (11-17)

The user had joined the two old Heltec boards with the ribbon that came in the box, to make 3S2P, and asked whether that killed the cells.

**Probably not:**
- The ribbon only joins matching points (0 V, +1 cell, +2 cells, 12.6 V) of the two boards. That's how 3S2P works.
- It carries no load. Current only flows between cells at the same level, so it can't empty the pack. Draining to 0.4 V needs a path from + to − through something that uses power.
- With the ribbon, both boards measure the same cells, so both should cut off together. It makes protection better.

**The one way it could be the cause:** if its pins tie one board's unswitched 0 V to the other board's switched ⊖, the loads on that output skip its BMS.

**Meter test** (cells out, ribbon plugged into both boards, beep mode):

| Probe | Expected | If it beeps |
|---|---|---|
| A 0V ↔ B 0V, A 12.6V ↔ B 12.6V | beep | normal |
| A ⊖ ↔ B 0V, B ⊖ ↔ A 0V | **silent** | the ribbon bypasses a BMS |
| A ⊖ ↔ A 0V, both directions (and the same for B) | silent | that board's cut-off switch failed short |

With no cells the BMS is unpowered and its switch is off, so any beep from ⊖ to 0V is a fault. **No result was reported.** For the claim: the ribbon is the seller's own part, used as described ("parallel expansion"), so their "two independent BMS" argument doesn't apply.

## 2. Gripping the J16H3 (11-18)

The user got a Daly **J16H3** from AliExpress and asked whether the plate grips it.

**Not yet:** the BMS was held only by the bridge pressing through foam, the clamp gap was 13 mm from a listing picture, and the bridge was still a draft.

**Its size:** Daly lists J16H3 as its "H" case, 3–16S, 40/60 A. Three Ecobrain listings gave **75 × 48 × 14 mm**; photos from a Czech shop showed P−/B− at one short end and the balance and NTC plugs at the other, with no mounting holes. The smart version has a 6-pin "UART1" socket; without it, the board is a hardware-only BMS with no data.

> **Correction (log 066):** the board that arrived on 11-25 measured 99.6 × 64.9 mm with 4 screw holes and a UART-1 socket. The shop-listing size was wrong for it.

The Fusion connection had dropped and Fusion restarted with no documents open, so the unsaved Pack v3 work was gone. It was rebuilt from the scripts on disk.

## 3. Bridge v4 (layer 3)

- **BMS:** flat on the top plate, cables toward robot-left. The bridge clamps it from above through 2 mm EVA, which takes up thickness differences. Skirts hang down on both long sides near each end (0.5 mm clearance), with corner stops at the cable end. The plug end stays open.
- **Moved 3 mm toward the cable end:** the balance-plug zone grazed the rear-right hex post (7.8 mm³).
- **Boards on the bridge wings, which solves log 064's miss:**
  - **Left:** the GND board along the outer edge on 2 M3 inserts, on a 30 mm forward tongue with 2 ribs (the board is 95 mm long); the D4184 at the front, PWM end toward the Teensy (2 M2 inserts plus an M2 standoff as a rest); the MINI560 behind it.
  - **Right:** the IP2365 (36 × 17 mm from listings) and the voltage sensor, plus 2 spare M3 points.
- **Thick cables** use the open back-left corner: B− down to B0, P− up to the fuse box and GND board.
- **Legs:** the two outer legs share the tray's side-post screws (M3×25 countersunk, flush).
- The bridge prints top face down with no supports (everything hangs under the deck); about 51 cm³.
- **Top plate v3 doesn't change,** so the tray + plate v3 file was valid again.
- **Still needed:** carriers for the hole-less boards (MINI560, IP2365, voltage sensor).

## 4. Do the printed layers still fit? (11-19)

The user had already printed tray v3 and plate v3.

- **Same parts:** the printed STLs match the Fusion bodies the bridge was checked against (tray 60.80 vs 60.66 cm³, plate 75.50 vs 75.36 cm³, same bounding boxes; the gap is mesh faceting).
- **Side-post screws:** bridge 17.7 + plate 3 = 20.7 mm, so an M3×25 countersunk screw reaches 4.3 mm into the tray post's insert.
- **Before the bridge goes on:** 4 M3 inserts in the plate's bridge-leg holes; the 2 side-post screws swapped for M3×25 countersunk.

**Draft bridge 3MF:** the user gave the box's holes as 70 × 70. Four inserts went on the corners of a 70 × 70 square, the box moved 3.5 mm forward so the front bosses miss the BMS, and the clash check was clear. `gerdoo_pack_bridge_v4_DRAFT_A1.3mf`: 2 h 25 min, 54.5 g, no supports. Marked **don't print** until the box height (Kohree's page says 36.6 mm, probably with the lid) and the BMS thickness were measured.

## Takeaways

- **Shop listings for a board family aren't a measurement.** The real board was a different size; ask for a caliper reading before drawing a clamp.
- **Keep Fusion scripts on disk.** A Fusion restart threw away the unsaved model, and the scripts rebuilt it in minutes.
