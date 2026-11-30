# 061 — The seller claim, a replacement pack with one BMS, a fuse box with XT60 outputs, and a 1st floor redesigned around them

| | |
|---|---|
| **Date** | 2026-11-10 → 2026-11-11 |
| **Type** | Problem follow-up + design decisions |
| **Status** | ⏳ Refund requested from the seller · ✅ Replacement parts chosen (6 × 40T, one Daly 3S BMS) · ✅ 1 A charger kept · ✅ Fuse box chosen (Kohree 6-way) · ✅ 1st floor to be redesigned from scratch (layout agreed) · ⏳ Fusion MCP refused, design not started · ⏳ Main switch not chosen |
| **Severity** | High: the robot has no motor pack until this is done |

---

Follows [060](060-2026-11-09-new-charger-works-the-motor-pack-was-already-dead.md).

## 1. The dead cells "came back" to 1.5 V, then 2 V

- **11-10 morning:** out of the holders overnight, each cell read **1.5 V**. **Evening: about 2 V.**
- **That's rebound, not recovery.** With no load, a cell's resting voltage creeps up for days; almost no charge is behind it.
- **The damage happened at 0.4 V,** and the 1 A charge on top made it worse. The 40T's discharge floor is 2.5 V, so 2 V is still out of spec.
- **No home test can clear them.** The copper bridges form when the cell is charged again. The usual "revive" (a very slow charge, then weeks watching each cell's self-discharge) still ends with unattended overnight charging in a robot at home, next to the Jetson. Not worth about €38.
- **Decision:** photograph them for the claim, keep them taped in a metal tin, then recycle.

## 2. The claim with the seller

| Date | What happened |
|---|---|
| 11-09 | Message to the seller: stacked as 3S2P, all loads on the BMS output, the pack drained to 0.4 V per cell against the listing's 8.7 V cut-off. Replacement BMS boards or a refund asked |
| 11-10 | Seller: "Please provide a video that includes voltage measurements" |
| 11-11 | Seller: the two 3S1P boards are independent BMS boards in parallel, stacking is "only for parallel expansion", and parallel connection risks differences in voltage, protection threshold and internal resistance between the two |
| 11-11 | Reply: a refund requested |

**The video shot list given** (one continuous take, nothing connected but the meter):
1. both holders with their BMS boards and the six cells in view, the order and date on paper in frame;
2. each cell alone (DC V);
3. cells in one holder: 0V → 12.6V pad (the cells) and ⊖ → 12.6V pad (the BMS output). Output equal to the cells means the BMS is still on far below its 8.7 V cut-off;
4. the same for the other holder;
5. **cells out**, diode/beep mode, 0V pad ↔ ⊖ pad both ways: beeping both ways means the cut-off switch has failed short;
6. the wiring: robot leads on the output pads only.

**Why the seller's answer doesn't explain the failure:**
- The listing sells the holders for stacking and gives ratings **per layer**, so parallel use is the intended use.
- Each BMS must cut **its own** three cells at 2.9 V, whatever the other layer does. A difference in threshold or resistance only changes **which** layer cuts first.
- For all six cells to reach 0.4 V, **both** boards had to stay on far below the cut-off.
- The seller is right about one thing: two independent boards in parallel is a weak design. That's why the new pack has one BMS.

**Expectations:** the AliExpress dispute window (90 days) closed in August, and PayPal's (180 days from the 30 Apr payment) around late October. Only the seller's goodwill and the review are left.

**Advice given on the wording:** state that the review and social posts will carry the measurements and the video, but don't make it "refund or else": platforms can treat that as feedback extortion against the buyer.

## 3. The replacement pack

**Cells:** 6 × Samsung INR21700-40T **with U solder tabs**, from Akkuman (the user's preferred shop): art. no. 14139, €6.29 each, €37.74 for six. Never solder to bare cells; the tabs take the links.

**BMS: one board for the whole 3S2P.** A BMS only cares about the series count.
- **Chosen:** Daly "Li-ion 3S 12V 60A" from an eBay.de seller shipping from Germany, €25.80, 48 × 75 × 14 mm, NTC and cable included.
- **Alternative:** the Daly official AliExpress store, 3S 40A with NTC, €12.69, about two weeks.
- **Pick the 3.7 V (Li-ion) version, never 3.2 V (LiFePO4).** The 40T's 3.6 V nominal is the same Li-ion chemistry (10.8 V nominal for 3S).
- **Wiring:**
  - blue B− to the pack's 0 V;
  - balance B−/B1/B2/B+ to 0 / 4.2 / 8.4 / 12.6 V, **plugged in last**, after checking each wire with the meter;
  - black P− to the robot's −;
  - tape the NTC to a middle cell;
  - it may need a charger connected once to "activate" its output.
- **The Daly doesn't charge.** The YWBL charger stays: its B+ to pack +, its **B− to Daly P−, never to 0 V**.

**Rejected:**
- a ready-made "12.6 V 7800 mAh" pack: 5 A maximum output; the drive is fused at 20 A and the arms at 15 A;
- RC LiPo;
- two BMS boards again.

## 4. The charger: keep the 1 A board

- On 3S2P a full charge at 1 A takes about 9–10 h, overnight.
- **No 2 A 3S board is stocked in the EU.** Amazon.de's CN3722 boards are "3S 3A" and ship from China (late Nov–Dec); eBay.de's too, even with the "located in Germany" filter. The one fast listing (an unnamed-chip "MPPT 3A", 3.0★) wasn't trusted.
- **3 A would be acceptable on 2P** (1.5 A per cell, under the 40T's 2 A standard rate; the brick would carry about 33 W Jetson + 42 W charging = 75 W of 90 W), and would charge in about 3.5 h. Not urgent.
- If ever: the AliExpress CN3722 2 A board (€10.79, 4.9★).

## 5. Power distribution: a fuse box with XT60 outputs

The user wanted every branch on XT60s.

- **RC/drone XT60 distribution boards have no fuses,** so they break the fuse-every-branch rule.
- **Chosen:** a 6-way Standard (ATO) blade fuse box with a negative bus: **Kohree, Amazon.de B07XXTQPKL**, €12.74, 4.6★ (2.6K), each fuse with its own + and − screw, 30 A per circuit, 100 A total, 32 V DC, clear lid, about 87 × 87 × 36 mm. Its LEDs only light across a blown fuse, so they draw nothing in normal use.
- **Plan:**

```
pack + ──┬─[5 A]──► charger B+ ; voltage sensor +
         └─[30 A main]──► MAIN SWITCH ──► box + input
Daly P− ──┬──► charger B− ; voltage sensor −
          └──► box − input (negative bus)

box outputs, each a short lead to an XT60 FEMALE:
 1  drive IBT-2 left     20 A
 2  drive IBT-2 right    20 A
 3  arms (Waveshare)     15 A
 4  LED MINI560           3 A
 5  XVF3800 audio         3 A
 6  hub + neck buck       5 A   (or spare)
```

- **Rules:**
  - **source side female, load side male,** so open pins are never live;
  - **switch the + only.** With the − switched, return current finds the signal grounds (servo adapter, Teensy, USB);
  - **charger before the switch:** it charges with the switch off and no load on the pack;
  - **voltage sensor before the switch,** on the 5 A fused line: the Teensy still sees the pack when it's parked (about 32 µA);
  - 14 AWG for drive and arms; XT30 suits the small branches' thin wire better (the user's call);
  - ring or fork terminals on every lead under the box's screws.
- **Main switch:** rated at least 60 A (twice the main fuse). Cheap inline XT60 switches often overstate their rating; a small marine disconnect or an XT60 loop pulled to park are the candidates. Not chosen yet.

## 6. Where it all goes: the 1st floor from scratch

**The box doesn't fit the current layout** (model, listing sizes):

| Space | Room | Box |
|---|---|---|
| Above the battery | 77 − 48 = about 29 mm | 36 mm |
| Battery-to-wall gap | 12 mm | 87 mm |
| Right bay (battery to arm base × deck to 2nd floor × rear post to motor driver) | about 33 × 77 × 101 mm | needs 87 in two directions |

The other 6-way boxes with a negative bus have the same 88 × 88 shape; single-row 6-ways are 120 mm long.

**The user's idea: remove both side walls and redesign the 1st floor around the new pack.** Agreed layout:

- **Bottom layer: the cells.** All six lie flat in one layer, axes left-right: 3 rows of 2 cells end to end. About 152 wide (x ±76) × 70 deep (z −12…−82) × 28 mm tall.
  - Front limit: the Ø16 round posts at (±47.7, 0).
  - Back limit: the rear hex posts at about z −90, x +65 / −60.
  - Sides: the arm-base feet at about x ±79.5.
  - Front-to-back cells don't fit: they would hit the hex posts.
  - Needs a cutout for the rear ultrasonic-lead slot.
- **Top layer, a plate at about 28 mm** (49 mm left under the 2nd floor):

```
              FRONT (Teensy, motor drivers)
     ● round post                    ● round post
z −12 ┌──────┬────────────────────┬──────┐
      │ Daly │                    │ GND  │
      │ on   │    fuse box        │ board│
      │ edge │    87 × 87         │ bucks│
z −82 └──────┤    (centred)       ├──────┘
   ⬢ hex     │                    │     ⬢ hex
z −97        └────────────────────┘
     robot-left                robot-right
```

  - **Fuse box centred at the back:** the only place 87 × 87 fits, between the round posts and the hex posts. It hangs about 15 mm past the cell layer, between the hex posts.
  - **Daly on edge** in one side strip (about 32 mm wide; the Daly is 14 thick, 48 tall).
  - **The other strip:** the GND board, MINI560, D4184, voltage sensor and charger.
- **Fuse access:** the box ends about 9 mm under the 2nd floor, so its lid stays off and fuses are pulled with a fuse puller from the back, with the back cover off. **The user accepted that.**
- **Retired:** both side walls (log 044) and the +12 V PCB007 board (every output is now fused).
- **Constraints carried over:** everything screwed, M3/M2 only, PETG support interfaces, extension grid on mounting surfaces.

**Blocked:** the Fusion MCP connection is refused (ECONNREFUSED). Fusion has to be open with Preferences › General › API › Fusion MCP Server on. All positions above come from logs 029, 043 and 044 and still need a clash check in the model.

## Takeaways

- **A recovering voltage on a deeply discharged cell means nothing.** The damage is done at the bottom, not measured at rest.
- **One BMS per pack.** Parallel packs with their own boards double the ways protection can fail.
- **Fuse boxes are bigger than they look:** 87 × 87 is two dimensions this robot doesn't have spare. Check the envelope before ordering.
