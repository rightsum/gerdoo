# 070 — The BMS over Bluetooth instead of the Teensy, the battery rules, the fuse box wired, and the first charge

| | |
|---|---|
| **Date** | 2026-11-30 → 2026-12-02 |
| **Type** | Bring-up + design decision |
| **Status** | ✅ Logs 060–069 and the README pushed (PRs #5, #6) · ✅ BMS read over Bluetooth, register map verified · ✅ B+ and P− on the fuse box, 10.24 V at the box · ✅ First charge at 3.1–3.3 A, current sign confirmed · 📝 Battery rules design written, waiting for approval · ⚠️ Cell 3 reads ~11 mΩ high under current · ⏳ B− screw vs bridge v5 · ⏳ Capacity still set to 30 Ah |
| **Severity** | Medium |

---

Follows [069](069-2026-11-28-fuses-too-tall-the-2nd-floor-goes-up-20-mm.md).

## 1. Docs pushed (11-30)

Logs 060–069, their images, the separator STLs and plate, and the inventory went out as PR #5. The README got the arms, wheels, heart, simulator, the power chain and a November status as PR #6. Both were privacy-scanned first and merged on the user's word.

## 2. Pack to BMS, and two readings that looked wrong

- **Order:** Daly's is B− first, then the balance plug, then P−; removal is the reverse. The user plugged the balance lead first (the BMS LED started flashing), then unplugged it to redo it in Daly's order. Log 067 had given "B−, P−, balance last", which disagreed with log 068 and Daly; Daly's order is the one to follow.
- **"P− to + reads 8 V but B− to + reads 10.26 V."** 10.26 V is 3.42 V per cell: healthy, about a quarter full. The 8 V was P− floating: before the BMS switches its output on, or with nothing connected, a meter on P− reads leakage, not a voltage. The app later showed both switches ON and the box read 10.24 V.
- **The + stud question:** a common-port Daly switches only the negative side, so there is no P+. Pack + goes to the loads directly (through the main fuse).

## 3. The B− lug screw lifts bridge v5

The user: the B− lug's screw stands about 7 mm and pushes the 3rd layer up. In `pack_v5_bridge.py` the lug sits 1 mm under the thin rib at x 69 of the left wing; I'd modelled the lug, not the screw head and nut. **Open:** whether it hits the rib (cut the rib on the printed part) or the deck (spacers on the 6 legs and longer screws). Then the script follows.

## 4. The IP2365 charger wiring

![IP2365 on the 3S2P pack](../images/2026-12-02-ip2365-3s2p-wiring.png)

- From the user's photo: BAT+ and GND (battery side) at the top corners, VIN+ and GND (input side) at the bottom corners, the NTC/SDA/SCL column left empty.
- **The four jumper pads read 4, 3, 2, 1 from the top; 3S is the second from the top.** None was bridged when the photo was taken.
- **Bench test** (19 V in, no battery): the user measured **12.4 V**. Expected 12.55–12.65 V. It's in the 3S range (2S is 8.4, 4S 16.8), so the jumper is right; chips like this often read low with no battery because they pulse while looking for one. If it really stops at 12.4 V, the cells finish at about 4.13 V: gentler, slightly short of full.

## 5. Reading the BMS: Bluetooth, not the Teensy

The user asked how to wire the Daly's UART to the Teensy and had the Bluetooth module's cable (red, white, yellow, green, black) ready to cut.

**What research said** (ESPHome, `daly-bms-uart`, patagonaa's H/K/M/S component, community guides):
- the port's ground is the cells' B−, so a direct wire to the Teensy (on P−) bypasses the BMS switch, the same bypass that drained the old pack (log 062);
- one pin carries pack voltage (about 10–12.6 V) to power the Bluetooth module, which would kill a Teensy pin;
- the data lines are 3.3 V logic by community reports, never measured in a source;
- wire colours aren't standard between Daly models.

**Options:** an ADuM1201 isolator (not owned) with a pigtail, or the Jetson's own Bluetooth (5.0, in the inventory). **The user chose Bluetooth: "it's cleaner".** No isolator, no wire from B− to the logic ground.

## 6. What the app showed

- Board: hardware `H2.1_103E_30XF`, software `12_240601_K00T` (Daly's newer K series), Bluetooth `V6.1.0`. The user renamed the module **"Gerdoo Battery"**.
- Cells 3.442 / 3.445 / 3.443 V (3 mV apart), 10.3 V, 0.0 A, both switches ON, T1 25 °C, T2 24 °C, MOS 27 °C, battery type NCM (right for the 40T).
- **Capacity is wrong:** 15.0 Ah at 50 % means the BMS thinks the pack is 30 Ah; it's 8 Ah. The 50 % is a default; 3.44 V at rest is nearer 20–30 % on a 40T. The Battery Capacity tab only has the current level and the 0 % / 100 % calibration voltages (entered in mV, cell or pack not stated). The amp-hour setting is in another tab, still to find.
- I withdrew one tip: don't max out the sleep time yet; sleep is what keeps the BMS's own drain low while parked.

## 7. The BMS from the Mac, read-only

`bleak` on the Mac connected to "Gerdoo Battery" without the app's password (reading doesn't need one).

- Service `fff0`; notify `fff1`; write `fff2`. A text hello (`char1_ntf_data`) arrives on connect.
- **Only the new Daly format answers:** `D2 03 00 00 00 3E D7 B9` reads registers 0..61; the old `A5 80 …` frames got nothing.
- Every value in the reply matched the app. The full register map is in the design doc ("The BMS link"); the useful ones: cells (0–31, mV), temperatures (32–39, °C + 40), pack voltage (40, 0.1 V), current (41, (raw − 30000) × 0.1 A), charge level (42, 0.1 %), remaining (48, 0.1 Ah), cell and sensor counts (49, 50), probably the charge / discharge switches (53, 54), cell difference (56).
- **Register 57's low bits are not alarms.** They were 0 at rest, then 0x20 with 1–4 in the low bits cycling minute to minute while charging. At first I called the changes alarms and guessed LiFePO4 limits; the pattern (1, 2, 3, 4, back to 2) is a status field or counter. To confirm in the app.

## 8. The battery rules, and a design

The user wanted the Jetson to act on the pack, not only watch it. Their rules:
- never park;
- **at 20 %**, stop what it's doing, say it needs the charger, and head there (until it can drive itself, the user drives it from the panel);
- **on the dock**, no actions until 30 %, act in place from 30 %, leave only when full.

My additions, all in the design: a 25 % gap so nothing flickers; a "stranded" mode that cuts the BMS output over Bluetooth only when the robot is off the dock below 10 % or a cell is under 3.2 V, and only once it's idle; the BMS's own 3.0 V cut-off as the last line; "docked" read from the current's sign. **Approach:** a Jetson service, with the motion lock in `robot-face/teensy.py` (every motion goes through it today, the face tracker included); the Teensy-level lock comes later, with self-driving.

The design is [`docs/superpowers/specs/2026-12-02-motor-pack-bms-bluetooth-and-battery-rules-design.md`](../superpowers/specs/2026-12-02-motor-pack-bms-bluetooth-and-battery-rules-design.md). A reviewer agent found five gaps (no trusted mode, losing the dock, "Power on" in stranded, where "idle" comes from, the heart's priorities); I closed them as my calls and listed them for the user. **Waiting for approval.**

**On the dock with the output off:** the charger's + and − sit on the same points as the loads, so it feeds them directly; the BMS switch isn't between them. Small loads run from the charger; anything above its 3 A collapses the voltage. Hence "never park on the dock".

## 9. The fuse box, as built

**The box has one input stud and six fused outputs; no input fuse.** I'd been writing "30 A fuse → + stud" meaning a separate inline holder on the wire, and calling the holders by their brand name. The user, rightly: "you keep saying they have fuse but they don't" and "what is jorest?". Then I'd also mentioned that a fuse passes current both ways, and the user did exactly that:

- **B+ from the cells enters through an output slot with a 30 A (green) blade.** That slot is the main fuse and the off switch. The box allows 30 A per circuit, 100 A total.
- **The + stud is unused.** It's live with the green blade in: cover it.
- **The charger's BAT+ is on its own slot with a 5 A blade**; its BAT− on a − bus screw. Pulling the green blade also cuts the charger from the cells (it hangs off the bus).
- **Daly P− on the − stud** with its ring.
- **The remaining four slots:** drive left 20 A, drive right 20 A, arms 15 A, and the small loads together on 10 A (LED buck, XVF3800, hub + neck buck).
- Measured: **10.24 V** stud to stud. Polarity at the charger's own pads checked before the 19 V went in.
- **To fix before hard driving:** B+ is a solder-tinned wire end looped under the screw. Solder creeps under a screw; crimp a ring.

This supersedes the plus side of log 068's wiring picture (inline 30 A fuse to the + stud).

**Smaller corrections on the way:**
- The box's red LEDs: I said "lit, so the box is live" from a photo. Unlit red domes look the same. The meter decides.
- Fuse colours: 25 A is clear, **30 A green**, 40 A orange. With no 30 A at first, 25 A was the stop-gap.
- Why 30 A and not 40 A: the robot's real peak is about 25–30 A, and a blade carries 1.35× its rating for minutes, so a 40 A blade lets about 50 A through the 12 AWG lead.

## 10. The first charge (22:48 → 23:19)

Monitored over Bluetooth from the Mac once a minute.

| | Start (22:50) | End, charging (23:18) | 1 min after unplugging |
|---|---|---|---|
| Current | +3.1 A | +3.1 A | 0.0 A |
| Pack | 10.4 V | 11.0 V | 10.9 V |
| Cells (mV) | 3479 / 3481 / 3517 | 3670 / 3675 / 3711 | 3643 / 3647 / 3647 |
| Difference | 38 mV | 41 mV | **4 mV** |
| Temperatures | 26 / 26 °C | 28 / 28 °C | 28 / 28 °C |

- **Positive current = charging.** That closes the sign question in the design.
- **About 1.6 Ah went in** (31 min at 3.2 A), about 20 % of 8 Ah. The BMS showed +5.2 %, because it divides by 30 Ah.
- **The charger board reached about 55 °C** in open air (about 2.5 W of loss at 35 W out). Fine for the board, but PLA softens at 55–60 °C: mount it on standoffs with an air gap, print its carrier in PETG, and consider the 2 A resistor change (also for the dock's 3 A input jack, which carries the Jetson's UPS too).
- **Lights:** the BMS LED flashes faster with current; the IP2365 flashes purple while charging.
- **Cell 3 read 30–50 mV high while charging and 4 mV off at rest a minute later,** so it's resistance, not a weaker pair. From the drop on unplugging: cells 1 and 2 about 8.5 mΩ apparent, cell 3 about 20 mΩ. Something in cell 3's path (the M4 + R pair, its links, or R not sharing current) adds about 11 mΩ. Harmless at 3 A; at 30 A it would be about 0.33 V of extra sag and, if it's one joint, about 10 W there. **Find it before hard driving:** feel the joints after a few minutes of load, or measure the mV across each link under current.
- **Time to full:** about 2.5 h from 20 % at 3.2 A alone. Docked with the robot on, the small loads take 1–2 A of the charger's 3.2, so 3.5–5 h.
- Stopped at about 50 % real for the night: first charges stay attended.

## Still open

- Approve the battery rules design, then the build plan.
- Set the BMS capacity to 8 Ah, then the 0 % / 100 % calibration voltages (find whether they mean a cell or the pack).
- Find cell 3's extra 11 mΩ.
- Crimp a ring on B+ at the green slot; cover the + stud.
- The B− screw against bridge v5: rib or deck?
- The charger carrier: standoffs, PETG; 2 A or not.
- What register 57's low bits mean (the app's alarm screen).
- From earlier: plate v4's hole mismatch, the failed back-cover spare, Fusion saves, sim floor heights.

## Takeaways

- **Name a part by what it does, not its brand.** "JOREST" meant nothing to the user; "an inline fuse holder on the wire" would have.
- **A gap between cells that only shows under current is resistance.** Read the gap again a minute after the current stops before deciding a cell is weak.
- **A BMS data port sits on B−; Bluetooth sidesteps it.** No isolator, no bypass, and the phone app and the robot read the same numbers.
- **Don't read LEDs from a photo.** Red plastic looks lit; measure.
- **A floating P− reads nonsense.** Check the BMS's switch state, or measure with something connected.
