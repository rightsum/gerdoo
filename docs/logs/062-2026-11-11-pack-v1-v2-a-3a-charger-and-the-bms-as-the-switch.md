# 062 — Six cells in one layer (pack v1 and v2), a 3 A charger, and the BMS as the main switch

| | |
|---|---|
| **Date** | 2026-11-11 (after log 061 was written that morning) |
| **Type** | Design decisions |
| **Status** | ✅ Pack v1, then v2 (cells clamped through foam) modelled in the preview · ✅ IP2365 3 A charger and the Kohree box ordered · ✅ Ideal diodes skipped, a pin check instead · ✅ No physical main switch: a smart BMS will be the switch · ⏳ A smart BMS doesn't fit v2; it fits flat under a lidless fuse box if the box is ≤ 32 mm |
| **Severity** | Medium: design work, nothing built yet |

---

Follows [061](061-2026-11-11-heltec-claim-replacement-pack-fuse-box-and-a-new-1st-floor.md). The Fusion MCP connection came back after 061 was written, so its layout could finally be checked in the model.

## 1. Where six cells fit

**First answer: they don't, in one layer.**
- In the preview, a 40T is 70.4 mm long. I assumed about 4 mm of tab at each end, so two end to end make a row about 165 mm wide (x ±82).
- Full-width rows fit only in one band, z −22…−80, between the arm bases and the rear hex posts: 2 rows, 4 cells.
- I proposed two layers in the centre with the fuses in a side rack, or the Kohree box on the 2nd floor. The 2nd floor turned out to be full (Jetson and UPS in the centre, hub at the back, mic board at the front, 74 mm under the 3rd floor), so that option was out.

**The user's layout: 4 cells in the middle, one squeezed in at each side.**
- I said no twice. A search over every position and every tilt from −60° to +60°, in 1 mm steps, found no clear spot for the side cells.
- **The user insisted, and was right.** My search had assumed 4 mm of tab plus a 1.5 mm holder wall at each end, so each side cell needed 81.4 mm. With at most about 3.3 mm per end (a 77 mm envelope), it fits:
  - **Middle 4:** side by side, running front to back, x ±44, z −20…−101.
  - **Side cells:** each tilted **22.5°**, front end turned inward, centred at about (±69, −43). 1.4 mm to the round posts, 2.8 mm to the hex post, 5.7 mm to the back cover.
  - **Condition:** the U-tabs may stick out no more than about 2 mm past each cell end; bend them flat if they do.

## 2. Pack v1, then v2

**v1** (Fusion preview, two printed layers, the rest of the robot hidden):
- **Tray:** 188 × 112 × 25 mm, with polarity marks in each pocket: a cross at the + end, a bar at the − end.
- **Top plate:** 182 × 136 mm, with a board wall up to y 75.
- **Groups** (M1–M4 are the middle cells from robot-left to robot-right; L and R are the tilted side cells):

  | Group | Cells | + end |
  |---|---|---|
  | G1 | L + M1 | front |
  | G2 | M2 + M3 | back |
  | G3 | M4 + R | front |

- **Links:** pack − on the back ends of L and M1; B1 on the front ends of L, M1, M2, M3; B2 on the back ends of M2, M3, M4, R; pack + on the front ends of M4 and R. Every link is short.
- **A flaw caught in the build:** the back posts cut into the cells' back tab space. They moved behind the wall, and the back deck screws now go in from the top.
- **Clash check:** clear; tightest gaps 1.4 mm (tray to round posts) and 1.8 mm (plate to back cover).
- The user saved the preview with v1 in it (v46).

**The user: "batteries should literally stick to the chassis and don't move."** So v2:
- **The plate is the top half of every holder.** A saddle wraps each cell along 66 mm, above and below.
- **Foam squeezes each cell:** a 40 mm recessed band in each saddle for 1 mm EVA foam, squeezed by 0.3 mm. Elsewhere the plastic sits 0.2 mm off the cell to centre it.
- **Plastic never touches plastic:** tray and plate stay 9 mm apart, so all the force of the 6 plate screws goes into the cells.
- **End stops:** a block at the bottom of each cell end, 0.3 mm from the cell, below the tab.
- **Why foam and not a tight print:** pockets and cells both vary by about ±0.2 mm, and PLA creeps under constant load. Foam takes up the difference and keeps pressing.
- **Bought:** 1 mm self-adhesive EVA ("Moosgummi"), 300 × 210 mm sheets; 12 strips of 40 × 16 mm.
- **Open:** the tray covers the deck's rear sonar wire slots, so those leads would run under the deck to the centre hole.

## 3. Charging faster

**What limits the rate:**
- **Cells:** 2 A per cell standard, so 4 A for the 2P pack. Not the limit.
- **Supply:** 90 W, and the Jetson with its UPS takes about 33 W, which leaves about 3 A for the pack.
- **The robot's DC jack** is a DC-022B rated 3 A. It carries about 2.5 A today (Jetson about 1.75 A plus the 1 A charger).
- **Pogo pins:** RTLECS H214, 5 A each. At 3 A of charging they'd carry about 4 A, 80 % of their rating.
- **Current sensing must be on the + side** (log 058).

| Charger | Full charge from flat |
|---|---|
| 1 A (now) | about 9 h |
| 2 A | about 5 h |
| 3 A | about 3.5 h |
| 4 A | about 2.8 h, needs a bigger supply and a new dock jack |

**Rejected:**
- The "MPPT 12V 3A" boards sold for motorhomes: probably set for lead-acid (14.4 V), which is 4.8 V per cell on this pack.
- A CN3791 board the user found: it's a **1-cell** charger. The "12V" in its title is the solar input.
- IP2368 USB-C boards: power-bank chips that can also push power out of the pack.

**Chosen: an IP2365 board** (Youmile 2-pack, Amazon.de B0FB8DN2FP, €10.99). 4.5–26 V in, 1S–4S set by solder pads, up to 3 A (40 W limit), with pre-charge, constant current and constant voltage. The fallback is a CN3722 "3S 12.6 V" board from AliExpress.

**Arrival checks before it touches the pack:**
1. Bridge only the 3S pads.
2. Output 12.55–12.65 V with no battery.
3. Charge current measured with the meter in series.
4. With the supply off and the pack connected, the input must read about 0 V.
5. One charge with the Jetson on the same supply (the log 058 test).

**Wiring:** BAT+ through a 5 A fuse to pack +, before the main switch so it charges with the robot switched off. BAT− to the **Daly P−**, never to B− or a cell: the Daly must be able to cut off a charge.

**I first said it needed two chargers, one per input.** That was overcomplicated: one charger fed by both inputs is enough. The robot's jack can stay (it's rarely used); it runs warm for about the first hour if both packs are low. On the dock side, an 18 AWG barrel pigtail straight to the plates replaces the dock's 3 A jack, and the copper plates should be tinned.

**Ideal diodes skipped.** They would keep 19 V off the exposed pins when the supply is in the jack (log 030), but 19 V can't shock anyone and the supply survives a short. Instead, after wiring, measure the pins with no supply connected:
- **about 0 V:** fine;
- **about 10–12 V:** something feeds its battery back out (the UPS or the charger). Add a diode on that device's input.

## 4. The main switch becomes the BMS

- **A main switch** cuts pack + to everything. The old pack died of standby drain (0.15–0.3 A), so one was planned before the new cells go in. Candidates: a 25 A toggle in a Ø12.2 hole, a 30 A toggle, or a 30 A breaker with a trip button.
- **The user didn't want anything physical on the robot.** So the BMS's own switch becomes the main switch: a **Daly Smart BMS** lets software open it ("park") and close it ("drive"). The Jetson has its UPS and the Teensy runs from the Jetson's USB, so the robot can switch its own pack back on.
- **The plain Daly was already on its way.** Kept as the starter board.
- **The user found a 60 A smart board, 66 × 128 × 18 mm.** I suggested the 40 A one instead (Amazon.de B0B52YZ7KQ, 66 × 128 × 13 mm, €53.40, arriving 26 Nov).

**Does a smart board fit?**
- **Not in v2:** on edge it needs 65 mm of height and there's 49 mm; flat, there's no room beside the 87 × 87 fuse box; on top of the box, 13 mm is left for a 14 mm board.
- **The user: drop the fuse box lid.** Then it fits: the BMS lies flat across the robot on the top plate (x ±61.5, z −80…−15, y 28–42), and the box sits on a 2 mm printed bridge above it, from y 44. **The box must be ≤ 32 mm tall without its lid.** The listing only gives 36 mm with the lid.
- **The cost:** a fuse can only be pulled with the 2nd floor off. (Log 069 later raised the 2nd floor, which fixed that.)

## 5. Reading the BMS from the Teensy

- **Wire the Daly's UART to a free Teensy serial port through a digital isolator** (an ADuM1201 module: two channels, one each way). The Teensy stays on while the pack is parked, so it can watch the pack and park it without the Jetson.
- **Why the isolator:** the Daly's port ground is B−; the Teensy's ground is P− (servo adapter, voltage sensor, USB). A direct wire would join them and bypass the BMS switch, the same bypass that drains a pack.
- **Wiring:** Daly 3.3 V and GND to the isolator's Daly side; Teensy 3.3 V and GND to the other side; Daly TX through to a Teensy RX, Teensy TX through to Daly RX. Leave the port's 12 V pin unconnected.
- **Protocol:** 9600 baud request/reply frames; the `daly-bms-uart` Arduino library reads voltage, current, charge level, each cell's voltage, temperatures, MOSFET state and alarms, and can switch the discharge MOSFET.
- **Arrival checks:** beep the port GND against the B− wire (should beep, which confirms the isolator is needed); TX against GND should be about 3.3 V.

## 6. Could the Teensy have drained the old pack?

The user's question: the Teensy was connected to the servo boards, and so were the batteries.

- **Probably not.** A bypass needs a wire to a holder's **0V pad (B−)**. Everything the Teensy touches is on the output side, **⊖ (P−)**: the servo adapter's ground, the voltage sensor and USB. Those make ground loops on P− (log 058), not a path around the BMS.
- **What the logs can't rule out:** how the two holders were joined. A link from one holder's 0V to the other's ⊖ would bypass a BMS.
- **Test** (cells out, wiring as it was, meter in diode mode, each holder's 0V pad to robot ground, both directions):
  - about 0.5 V one way and OL the other: normal, through the BMS switch's diode;
  - about 0.00 V both ways: a direct path. Unplug that holder's ⊖ lead and measure again. Still 0.00: a robot wire reaches 0V, so it's a bypass. Now OL: the BMS switch failed short, which is a board fault.

## Takeaways

- **Before saying "it doesn't fit", check the margins I assumed.** 4 mm tabs and 1.5 mm walls turned a layout that fits into a "no", twice.
- **"12V" in a charger listing can be the input.** Check the output's cell count and voltage.
- **A BMS's data port sits on the cells' negative.** Any wire to it must go through an isolator, or it becomes the bypass.
- **If nothing physical is wanted, the BMS's own switch can be the main switch.**
