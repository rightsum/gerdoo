# 060 — The new charger works; the motor pack was already dead: six cells drained to 0.4 V through the BMS

| | |
|---|---|
| **Date** | 2026-11-09 (Mon) |
| **Type** | Repair + problem |
| **Status** | ✅ 3S 1 A charger fitted and charging at 1 A · ✅ XL4015 and 30SQ050 removed · ⚠️ No fuse on the charge lead (skipped) · ✅ No dedicated ground link (decision; plan B kept) · ❌ All six motor-pack cells destroyed (0.4 V per cell) · ⚠️ BMS failed to cut off; the confirming meter test was never done |
| **Severity** | High: six cells lost; deeply discharged lithium was charged at 1 A for about 40 minutes |

---

Follows [058](058-2026-11-07-the-step-down-current-limit-is-bypassed-by-the-shared-ground.md), which ordered the charger and recorded the overnight drain. Times are local.

## 1. The new charger

**Part:** YWBL-WH "Li-Ion Charging Module Multicell 3S-1A" (Amazon B07SG1RB1Q, €10.67).

- **No-battery output: 11.7 V.** Expected: with nothing to charge, the chip starts and stops and the meter averages it. A low reading is also the safe direction (it can only under-charge).
- **Charge current is 1 A at 3S, and that is the board's limit.** The listing's "2 A" is for the 1S version only (1S: 1 or 2 A; 2S and 3S: 0.5 or 1 A). The 1S/2S pads pick the cell count, not the current: don't bridge them.
- **LED, from the listing:** on = charging, blinking = almost full, off = full. The assistant first said blinking meant "no battery"; that was wrong.
- **Wired:** brick → UIN/GND, B+/B− → pack P+/P− through an XT30. The **XL4015 and the 30SQ050 diode were removed.**
- **Fuse on the charge lead: skipped** ("i don't have that space"). Suggested: a 5 A blade soldered inline in B+ near the pack and heat-shrunk. Add it next time the floor is open.
- **Result, 19:25:** 1 A with the meter in series, LED solid. The charger works.

## 2. Ground link: not built (decision)

- The new charger's GND and B− are one connection, so the Jetson's ground now reaches the motor pack's P− through: UPS input − → Jetson cable → robot DC port − → charger → P−. That cable stays plugged in inside the robot.
- That path is far lower resistance than the USB grounds (about 30–60 mΩ against 100–200 mΩ), and it only carries what crosses between the two sides (well under 0.5 A).
- **The user skipped the dedicated barrel-plug link** (the plugs are lost). **Plan B:** add it if USB drops, Teensy resets or Jetson restarts show up under motor load, or if the Jetson's cable ever leaves the DC port.
- **Still to do:** one beep check, brick unplugged, between a USB port's metal shell and pack P−.

## 3. The bus read 4.6 V, and it was the pack

| Time | Reading | What the assistant said |
|---|---|---|
| 19:28 | Teensy `main_v=4.678`, servo ID 1 `pack_v=4.9` | "BMS has switched its output off; the 4.8 V is the Jetson's USB 5 V leaking back through the hub's converter" — **wrong** |
| ~19:33 | charger at a full 1 A | "1 A means the pack is above 8.4 V; this chip would pre-charge at ~0.18 A below that" — **wrong**: an assumed chip, never checked |
| 19:41 | bus 4.6 V, cells cold | "normal, wait for the BMS to release; up to an hour" — **wrong**, and it kept the charge going |
| 20:01 | bus 4.6 V after 35 min | "something between the pack and the bus is open" — **wrong** |
| 20:08 | LED blinking | "almost full, so the pack was never flat" — **wrong** |
| 20:10 | **user: pack 4.6 V, each cell about 1.5 V** | stop charging |
| 20:21 | **0.7 V per cell** with the charger off | the cells are finished |
| 21:47 | **0.4 V per cell** | — |

**Two sensors agreed on 4.6–4.9 V from the start.** That was the pack's real voltage. Reading it as backfeed kept 1 A flowing into cells at ~1.5 V for about 40 minutes, the worst thing to do to them. The cells stayed cold throughout.

**Also wrong:** the assistant assumed the pack was 3 cells (the inventory said so) and called the loss "three cells, about €15–25". **It is 3S2P: two stacked Heltec "3S1P BMS 40A (short)" holders, six Samsung 40T, about 8 Ah.** All six are dead.

**Missed earlier:** on 11-07 the pack lost 12.18 → 11.05 V overnight (log 058). The assistant filed the main switch as a reminder instead of saying plainly: unplug the pack before the weekend.

## 4. The cells: unplug, tape, recycle

- Charger unplugged, cells taken out of the holders, both ends taped, kept on something non-flammable.
- **Not to be recharged with any charger.** Below about 2 V the copper foil inside a Li-ion cell starts to dissolve; recharging plates it back as bridges that can short the cell from the inside, sometimes much later.
- Recycling: any shop's battery collection box.

**The Jetson was unaffected:** its pack read 10.22 V (3.4 V per cell) when charging started. With the brick out it ran on the UPS, which shut it down at its own cut-off around 20:50. The UPS protection worked as designed; it came back on the brick.

## 5. Why the cells got to 0.4 V

**The drain:**
- Everything on the motor pack stays powered when the robot is "off": the servos at idle, the hub, the audio board, the MINI560.
- Log 058 estimated 130–170 mA from 12.18 → 11.05 V in 12 h, assuming a 4 Ah pack. **With the real 8 Ah, the same drop is roughly twice that.**
- The pack was charged on Sat 11-07, then unplugged. By Monday evening it was empty.

**Where the BMS should have stopped it:**
- The holder's listing (AliExpress 1005005254270294) gives the 3S "after discharge" voltage as **8.7 V (2.9 V per cell)** and says the BMS protects against over-discharge.
- **All loads and the voltage sensor were on the output side, not on the 0V/B− pad** (the user: "they were on the side that motors connected, consuming side vs charging side"). That rules out the first theory, a wire bypassing the BMS on B−.
- **Conclusion: the BMS did not cut off, or it kept switching back on.** Some boards release their over-discharge cut-off as soon as the voltage recovers a little; with the load still attached, that cycles the pack all the way down.
- **Two boards in parallel is a weak design:** each protects only its own three cells, and both must work.
- **Not proven:** the meter test, cells out: continuity from each holder's output − to its cell-negative contact, both directions. Beeping both ways would mean the cut-off switch failed short.

**Other limits found in the listing:**
- each layer is rated **20 A instantaneous, under 10 A continuous** (the inventory's "35 A available" was the cells' rating, not the holder's);
- **each layer takes at most 1 A of charge.**

## 6. Next

- A claim with the seller (log 061).
- Replacement cells and a single BMS for the whole pack (log 061).
- **Protection before new cells go in:**
  1. a main switch, off when parked;
  2. a low-pack alarm on the panel and the phone below about 11.0 V (Teensy firmware);
  3. optionally a low-voltage disconnect module at about 10.5 V.

## Files on the robot

- `~/charge_log_20261109.csv` (by `~/charge_log_new.sh`, every 30 s): the 4.6 V bus and the UPS charging.
- `~/charge_log_20261107.csv` kept.

## Takeaways

- **When two independent sensors agree, believe them.** 4.6 V on both the voltage sensor and a servo was the pack, not backfeed.
- **Never keep charging a pack whose voltage you can't explain.** Measure the cells first; it takes a minute.
- **A standing drain plus a BMS you've never tested is a countdown.** Check the cut-off on the bench, and give the robot a main switch.
- **Check the pack's configuration before quoting a loss or a capacity.** The inventory said 3 cells; it was 6.
