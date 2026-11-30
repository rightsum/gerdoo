# 067 — Bridge v5: a flat deck under the fuse box, the charger's real name, and how to solder the pack

| | |
|---|---|
| **Date** | 2026-11-26 |
| **Type** | Design + build guide |
| **Status** | ⚠️ Plate v4's screws reported not lining up: not investigated · ✅ Bridge v5 (flat deck, box unturned) sliced, 2 h 15 min · ✅ Charger confirmed: Youmile IP2365, 3 A · ✅ Solder guide drawn · ⏳ Waveshare servo adapter and LM2596S have no spot · ⏳ Board carriers not designed |
| **Severity** | Medium |

---

Follows [066](066-2026-11-25-the-bms-arrives-tray-v4-and-plate-v4.md).

## 1. Plate v4 didn't fit (not investigated)

In the morning the user reported that the printed plate v4's screws don't line up and it doesn't fit. **That report got no answer in the session,** and which holes were off was never recorded. The user later assembled the pack (log 068), so it was worked around by hand. **Open:** find out which holes didn't line up before anyone reprints plate v4 from `build/print/`.

## 2. Bridge v5

**The user: no arch is needed, since the BMS is screwed down.** Layer 3 became a flat deck on 4 screwed legs, with no skirts or foam, just air above the BMS. The user's photos showed the Daly's 10 cm cable that runs from the P− lug to the fuse box.

**Fuse box, measured:** the user gave "8.5 and 32 mm", taken as **32 mm tall without the lid** and **8.5 mm to the ring seat** on the − stud.

**How it sits:**
- **Deck:** flat, 0.5 mm above the BMS (deck top at y 44). The box top is at y 76, 1 mm under the 2nd floor, lid off as agreed in log 061.
- **Box screws:** of the box's 70 × 70 holes, 2 always land over the BMS, so there's no room for inserts there. Instead, 4 M3 countersunk screws come up from under the deck (heads flush), with nuts and washers in the box's corner wells (about M3×10).
- **P− cable:** the − stud faces robot-left. The ring on the P− lug points outward, away from the BMS, and the cable loops up to the stud: about 80 mm, so the 10 cm cable fits. Pointing the ring forward would hit the BMS tab screw.
- **+ side:** the + stud faces robot-right. B+ comes up through a notch at the front-right, between the plate edge and the round post.
- **Boards:** robot-left front: the GND board (stopping short of the IBT-2 terminals, so they stay reachable) and the D4184. Robot-right: voltage sensor, IP2365 and MINI560 (sensor and MINI560 turned crosswise).
- **Clashes found and fixed while building:** one with an IBT-2 driver, one with the B+ riser.
- **Assembly:** box onto the bridge on the bench; bridge onto the plate with 4 × M3×20 pan head at the legs; 2 × M3×25 countersunk at the outer wings into the tray posts; P− cable last.

![Bridge v5, top view, labelled](../images/2026-11-26-bridge-v5-top-labelled.png)

**Turning the box 90°, and back:**
- The user asked for the box turned 90°, with P− toward the back and B− toward the front and the Teensy.
- Turned: the − stud and busbars faced the back, the + stud the front, and the 6 fuse outputs faced robot-left and robot-right, toward the loads. The box also moved 6 mm left and 11.5 mm forward; P− path about 82 mm. Sliced at 2 h 16 min, 54.8 g.
- **On B−:** only P− ever goes to the fuse box. B− stays on the cells' negative. Anything grounded to B− bypasses the BMS cut-off, which is how the old pack drained.
- The user then preferred the unturned version. **Reverted:** − stud toward the P− lug, outputs front and back. 50.05 cm³, about 2 h 15 min, 54.1 g, no supports, no warnings. The turned variant is noted in `pack_v5_bridge.py`.

**Files** (`build/print/`): `pack_v5_bridge.py`, `pack_bridge_v5.stl`, `gerdoo_pack_bridge_v5_A1.3mf`.

## 3. The charger's name

- Labelling the top view, I renamed the charger spot from "IP2365" to the YWBL-WH 3S-1A board, thinking the old 1 A board was meant. **That was wrong.**
- The user sent the listing: the new charger **is** the IP2365 (Youmile, Amazon.de B0FB8DN2FP, 36 × 17 mm). Name restored in the script, in Fusion and on the labels. The bridge spot is 20.6 × 39.6 mm, so it fits with about 1.8 mm each side.
- **From the listing and its manual:**
  - it charges at **3 A**, with a 2.5 A input limit. That's 1.5 A per cell on the 3S2P pack, under the 40T's standard rate;
  - removing the "IB" resistor gives 1.5 A; exactly 2 A needs a 37.5 kΩ 0402 resistor;
  - **short only the 3S jumper** before connecting a battery;
  - its input and battery negatives are common, so BAT− goes to Daly P−, never B−;
  - it runs warm: heatsink up, with air around it;
  - the 4 corner pads are the solder points, so its carrier holds it by the edges with M2 screws;
  - the small USB-C PD board in the box isn't needed (19 V supply).

## 4. How to solder the pack (evening)

![Pack solder guide](../images/2026-11-26-pack-v4-solder-guide.png)

*The picture as it ended on 11-27, after the changes in log 068.*

- **Groups:** G1 = L + M1 (+ to the front), G2 = M2 + M3 (+ to the back), G3 = M4 + R (+ to the front), matching the + and − engraved in the tray v4 pockets.
- **Links:** B0 = M1 back to L back (pack −); B1 = the front ends of L, M1, M2, M3; B2 = the back ends of M2, M3, M4, R; B3 = M4 front to R front (pack +).
- **Leads:** B− from the L back tab up the back-left riser to the Daly's B− lug; B+ from the R front tab up the front-right riser to the main switch.
- **Balance taps:** B0 on M1 back and B2 on M3 back (up slot S2); B1 on M3 front and B3 on M4 front (up at the front-right, near the white plug).
- **Before any link:** all 6 cells within 0.05 V of each other.
- **After the links:** black probe on B0; B1 ≈ 3.6 V, B2 ≈ 7.2 V, B3 ≈ 10.8 V. Anything else means a reversed cell.
- **BMS order:** B− lead, then P− to the box, then the balance plug last.

**Wire size.**
- **The Daly's thin 3 red + 1 black wires are only the balance taps,** never cell links: each link carries the full pack current (20–30 A at peak).
- **The user has 12 AWG,** better than the 14 AWG I'd specified: about 40 A, against the 30 A main fuse. It's thicker (4.0–4.5 mm), so lay one piece in and check the plate still closes.
- **Solder:** an 80 W iron with its biggest chisel tip at about 400 °C, flux, tin the tab and the wire separately, then join in 3–4 s. The inventory lists "Low Temp Solder Wire": if it's Sn42Bi58 (138 °C) it's too brittle for a pack; use Sn60/40 or Sn63/37.
- **Crimp, don't solder,** the ring terminals at the BMS and switch end (yellow, 4–6 mm²).
- **Insulation:** I first said to keep it on and strip only the ends. Log 068 revisits this for the middle links.

**"How bad can this pack explode?"** It doesn't explode like a bomb; Li-ion fails as a fast, very hot fire, and the smoke is the most dangerous part.
- 6 cells × 4 Ah × 3.6 V ≈ 86 Wh ≈ 310 kJ; electrolyte and plastic add several times that, over tens of seconds to minutes.
- **Sequence:** a cell overheats, vents toxic, flammable smoke (HF, CO), the gas lights (a jet of flame tens of cm long, 600–900 °C), and neighbours 2 mm away follow.
- **Common triggers:** a short before the BMS (nothing protects that part), overheating a cell while soldering, charging over-discharged cells (never charge the old 0.4 V cells), crushing.
- **Protection:** the Daly cuts load-side shorts and over/under-voltage and over-temperature; the Kohree fuses protect each branch; the cradle and foam stop crushing.
- **Habits:** a smoke detector near the dock; watch the first charges on a non-flammable surface, not overnight; feel the joints under load.

**Open:** the Waveshare bus servo adapter and the LM2596S (neck 5 V) from the old layout aren't on the bridge, and their old spots overlap it. Are they still used?

## Takeaways

- **Answer a "this doesn't fit" report before moving on.** The plate v4 report was skipped, and its cause is now unknown.
- **Check a part's name against the order before relabelling it.** I changed a correct label to a wrong one.
- **The user's wire is often better than the spec.** Ask what's on hand before specifying.
