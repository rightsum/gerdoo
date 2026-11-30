# 068 — Wiring the pack: bare middle links, insulated + shoulders, balance taps, and the fuse-box hookup

| | |
|---|---|
| **Date** | 2026-11-27 (morning) |
| **Type** | Build guide + corrections |
| **Status** | ✅ Middle links bare tinned 12 AWG, silicone out to L/R and the leads · ✅ Fuse-box wiring diagram · ✅ Balance taps and the plug check · ✅ Pack installed by the user (then the fuses turned out too tall: log 069) |
| **Severity** | Medium |

---

Follows [067](067-2026-11-26-bridge-v5-the-chargers-name-and-how-to-solder-the-pack.md).

## 1. Bare links in the middle

**The user:** 14 AWG can't fit for the central links, because they pass under the pads. Use bare wire in the middle, where the plate covers it, and silicone wire for the connections out to L, R and outside.

**How it went:**
- **I agreed, with a correction:** the plate keeps tools and screws off the wire but doesn't stop a short, which would happen underneath, where bare wire touches a can.
- **The user: the steel tabs are welded to the cells, so they're bare and live anyway.** Correct. Bare wire on a tab adds no new kind of risk; packs are made safe by controlling where bare metal can touch.
- **Could the tabs bridge cells on their own?** Only M2–M3 works: a U tab points the same way at both ends of a cell, so turning M1 toward M2 at the front also turns it toward M2 at the back, and those are different nodes (B0 and B2). The same goes for M3–M4.
- **I claimed a tab only carries about 5 A.** The user pushed back, and was right: every amp a cell delivers goes through its own tab anyway. What a wire changes is how many millimetres of steel the current crosses. Estimate (tab about 0.15 × 5 mm, steel about 0.16 mΩ/mm, 12 A per cell at peak): 3 mm of steel ≈ 0.07 W; 20 mm tab to tab ≈ 0.5 W. The 5 A rule of thumb is for long steel strips across several cells, not short tabs.
- **The user: I was overstating bare wire.** Inside the pack, insulation on the links buys almost nothing.

**Final rules:**
- **Bare tinned 12 AWG** only between tabs of the same node, on the middle rows: front M1–M2–M3 (B1), cut flush at M3, never toward M4 (B3); back M2–M3–M4 (B2), cut flush at M2, never toward M1 (B0). Tin the whole bare piece on the bench first, so it's a stiff rod about 2.1 mm thick with no loose strands.
- **Silicone 12 AWG** out to L and R and for the B+/B− leads. The leads leave the pack, and nothing protects B+ before the main fuse.
- **Insulate the + shoulder of all 6 cells before soldering.** The ring around each + cap is the can, which is −; a tab or wire pressed onto it shorts the cell. Use Kapton (polyimide tape, takes soldering heat), 21700 fish-paper rings, or PVC tape checked again after soldering. None was in the inventory.
- **Heat shrink:** slide and shrink it on the bench before soldering, never with a heat gun on the pack. Bare 12 AWG in thin heat shrink is about 2.8–3 mm, against 4.3 mm for silicone.
- **After soldering:** clean the flux with isopropyl alcohol, wrap electrical tape over the bare joints, then the plate. Nothing metal may fall into slot S2, which sits over the bare back row.
- **Rosin flux, not acid.**

## 2. Balance taps

- **"Can all the balance wires go to the back of the centre cells?" No.** Each end row carries only 2 of the 4 nodes:

  | End | Node | Cells |
  |---|---|---|
  | back | B0 (pack −) | M1, L |
  | back | B2 | M2, M3, M4, R |
  | front | B1 | M1, M2, M3, L |
  | front | B3 (pack +) | M4, R |

  B1 on a back tab would put two pins on one node: the BMS sees one cell at 0 V and another at about 7.2 V.
- **Which wire is which:** counting from the black wire on the plug: B0 (black), then B1, B2, B3. Check the labels on the Daly's socket.
- **Check before plugging in** (plug out of the BMS, meter on DC 20 V, black probe on the black pin): about 3.6 / 7.2 / 10.8 V, rising in equal steps. Easiest is to solder one tap at a time and measure as you go. Never let a probe touch two pins: the thin wires have no fuse.
- **NTC:** if the cable has two beads, NTC 1 goes in the plate's pocket in the M2/M3 valley (wire up S2) and NTC 2 is taped to the front end face of M2, beside the M1–M2 joint, which carries the full pack current. Never on top of a cell under the plate: the plate sits 0.2 mm above the cells and would crush it.

## 3. The fuse-box hookup

![Pack, BMS, main switch and fuse box wiring](../images/2026-11-27-pack-fuse-box-wiring.png)

- **Plus:** pack B+ (12 AWG, from the R front tab), then the 30 A inline fuse, the main switch (still not chosen, ≥ 60 A), and the box's + stud. The charger's BAT+ and the voltage sensor's + tap in between the fuse and the switch, through their own 5 A fuse, so they work with the switch off.
- **Minus:** the cells' B− goes **only** to the Daly's B− lug. The Daly's P− lug goes to the box's − stud with its 10 cm cable; that's the only BMS-to-box wire. The charger's BAT−, the voltage sensor's − and the GND board (16 AWG) go on the box's − bus screws. All of these are P−.
- **Outputs** (log 061 plan, XT60 female on the box side):

  | # | Load | Fuse |
  |---|---|---|
  | 1 | drive left | 20 A |
  | 2 | drive right | 20 A |
  | 3 | arms | 15 A |
  | 4 | LED MINI560 | 3 A |
  | 5 | XVF3800 audio | 3 A |
  | 6 | hub + neck buck | 5 A |

- **Order:** all fuses out and the switch off; B− lead, then the balance plug; P− to the box; the B+ chain; measure stud to stud (switch off 0 V, on 10.8–12.6 V); then fuses and loads; charger and sensor last.

By the afternoon the user had installed the pack.

## Takeaways

- **The danger point in a cell pack is the + shoulder, not the bare wire.** Insulate the shoulders, keep bare runs inside one node, and the rest follows.
- **Retract a wrong number plainly.** "5 A per tab" didn't apply here, and the user was right to push back.
