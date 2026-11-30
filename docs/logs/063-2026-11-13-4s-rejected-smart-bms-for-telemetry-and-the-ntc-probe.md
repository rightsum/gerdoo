# 063 — 4S rejected, the smart BMS chosen for telemetry, and what its temperature probe really measures

| | |
|---|---|
| **Date** | 2026-11-13 |
| **Type** | Design decisions |
| **Status** | ✅ Stay at 3S · ✅ Smart BMS chosen for telemetry (the plain Daly 60 A, already in hand, protects the cells either way) · ✅ One NTC probe, placed between the middle cells |
| **Severity** | Low |

---

Follows [062](062-2026-11-11-pack-v1-v2-a-3a-charger-and-the-bms-as-the-switch.md).

## 1. Why not 4S?

The user could get a 4S smart BMS sooner. The robot runs on 12 V throughout, and a 4S pack charges to 16.8 V and sits around 14.4 V.

| Part | Rating | On 4S |
|---|---|---|
| STS3215 servos, arms and neck (18) | listing says 6–16 V | **over the limit when full** |
| Waveshare servo adapter | 9–12.6 V | **over the limit** |
| XVF3800 12 V amp, YAHBOOM hub 12 V in | max unknown | would need checking |
| 36GP-555 motors, IBT-2 | 12–24 V, 6–27 V | fine; firmware caps the PWM |
| MINI560, LM2596S, fuse box, XT60, voltage sensor | | fine |
| IP2365 charger | has a 4S setting | fine, but 40 W means about 2.4 A |

- **The servos decide it.** They'd need their own 12 V step-down rated 20 A or more, about 9 W of heat at 15 A, on a floor that's already full.
- **Cells:** 4S1P is 58 Wh against 86 Wh for the planned 3S2P. 4S2P (8 cells, 115 Wh) doesn't fit the floor.
- **Gain:** only lower current in the drive motors.
- **Never put a 4S BMS on 3 cells:** the empty input reads 0 V, so it sees a dead cell and cuts the output.

## 2. Plain or smart?

The user already had a plain **Daly 3S 60 A**.

**A working BMS saves the cells; "smart" doesn't.** The plain Daly cuts the output at its low-voltage limit (about 2.7–3.0 V per cell), and it's one board for the whole pack, so the Heltec's two-boards-in-parallel weak spot is gone.

| | Plain Daly | Smart |
|---|---|---|
| Robot unplugged and idle | drains about 300 mA, reaches the cut-off in about a day | the Teensy parks it after N minutes |
| Depth of each idle drain | a full cycle to the bottom | parks around 11.0 V |
| Remote on/off | none | software main switch |
| Telemetry | pack voltage from the Teensy's sensor | every cell, current, charge level, temperatures, alarms |

**My recommendation was the plain board plus a bench test, and keeping the robot on the dock.** The user: telemetry matters for future monitoring. So the smart board it is: the Daly Smart 3S 40 A (Amazon.de B0B52YZ7KQ, €53.40, arriving 26 Nov). The user ordered it on 11-15 and kept the plain Daly to start with.

- **Cheaper alternative considered:** an INA226 current monitor on the Teensy (about €5). It can't give per-cell voltages, and per-cell readings are what would have caught the Heltec failure early.
- **What the history would show:** a cell drifting from the others months before it fails; capacity fading against the 8 Ah new; internal resistance from the voltage step at each current step; any drain while parked, which is exactly how the old pack died.
- **Published as** a standard ROS `sensor_msgs/BatteryState`.

**Bench test for whichever BMS goes in** (adjustable supply on its balance and B− inputs):
1. Lower the voltage below the cut-off. The output (P−) must switch off.
2. Raise it a little, the way a resting cell rebounds. The output must **stay off** until a charger is connected. This is the check that would have caught the Heltec.
3. Overnight, measure the drain with the output off.

## 3. The temperature probe

**I'd said the Teensy would publish each cell's temperature. That was wrong.**
- The Daly comes with an **NTC thermistor**: a bead at the end of a thin wire. **Only the bead senses**; the wire senses nothing, wherever it touches.
- One probe is enough for 6 cells if it's in the right place: **the middle cells run hottest.** Put the bead in the valley where two middle cells meet, touching both cans, with one layer of Kapton between it and the cans (the cans are at different voltages).
- It catches pack-level heating: charging too fast, sustained high current, a failing cell heating its neighbours. It won't catch one hot edge cell early, which is acceptable at this size.
- **The plain Daly has an NTC too,** but only uses it to cut charging or discharging. The smart board reports the value.
- In `BatteryState`, the probe goes in `temperature`; the per-cell temperature fields stay empty.
- More points later: 1–2 extra NTCs read by the Teensy, also on Kapton. A bare probe touching a can would make the same kind of bypass as a direct UART wire.

## Takeaways

- **Telemetry, not protection, is the reason for a smart BMS.** Protection comes from any BMS that actually cuts off; test that on the bench first.
- **Don't promise per-cell temperatures from one bead.**
