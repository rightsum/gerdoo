# Motor pack over Bluetooth, and the battery rules — design

| | |
|---|---|
| **Date** | 2026-12-02 |
| **Status** | Draft, waiting for approval |
| **Supersedes** | log 062 §5 (Daly UART to the Teensy through an ADuM1201): dropped for Bluetooth |

## Purpose

The motor pack (3S2P 40T, 8 Ah) sits behind a Daly 3S 60 A smart BMS with a
Bluetooth module. The Jetson reads it over Bluetooth, shows it everywhere the
robot already shows battery state, and **enforces the user's battery rules**:
at 20 % Gerdoo stops what it's doing and says it needs the charger; on the dock
it stays still until 30 %, can act in place from 30 %, and only leaves when
full. The BMS output is cut by software only when the robot is stranded off the
dock, to stop the drain that killed the old pack (logs 060–061).

Why Bluetooth and not the wired UART: no isolator to buy, no wire from the
cells' B− to the robot's logic ground (log 062), and the radio is isolated by
nature. Decided by the user on 2026-12-02.

## The rules (as the user set them)

| Mode | Enters when | Motion allowed | Says / shows |
|---|---|---|---|
| `normal` | charge ≥ 20 % off the dock; full on the dock; or docked with ≥ 95 % | everything | — |
| `low` | charge < 20 % off the dock | **driving only** (the user drives it to the dock from the panel); arms and neck locked | "I need to go to the charger" once on entry, again every 10 min; heart `low` |
| `charging_locked` | on the dock, charge < 30 % | nothing | heart `charging` |
| `charging_in_place` | on the dock, 30 % ≤ charge < full | arms and neck; **no driving** | heart `charging` |
| `stranded` | off the dock and (charge < 10 % **or** lowest cell < 3.2 V for 10 s) | nothing | heart `low`; panel shows "power will be cut" |

- **Full** = the BMS reports ≥ 99 %, **or** on the dock with charge current
  < 0.15 A for 5 min and the highest cell ≥ 4.15 V. Full on the dock → `normal`.
- **How each mode ends** (designer's call; no mode ends on a timer):

  | Mode | Ends when | Goes to |
  |---|---|---|
  | `low` | docked | `charging_locked` / `charging_in_place` by charge |
  | `stranded` | docked | as above |
  | `charging_locked` | charge reaches 30 % | `charging_in_place` |
  | `charging_in_place` | full | `normal` |
  | either dock mode | a real departure (someone lifted it off or unplugged the dock: the robot never drives itself off in these modes) | by charge: `stranded` / `low` / `normal` |

  `low` and `stranded` don't clear when the voltage or the BMS's charge
  estimate recovers at rest; only docking clears them.
- **Dock modes start only if the charge is under 95 % when it docks.** The
  charger tops up after it finishes, and that must not lock the wheels again.
- **Last line, not software:** the BMS's own under-voltage cut-off at 3.0 V per
  cell, which works with the Jetson dead. It is set in the Daly app by the user,
  not by this code.

Where the user decided the numbers: 20 % halt, 30 % act in place, full to
leave, manual driving allowed in `low`. Everything else in the table (10 % /
3.2 V stranded, the 10 min repeat, which actions count as "in place") is the
designer's call and can be changed in config.

## The BMS link (verified 2026-12-02)

A read-only probe from the Mac (bleak 1.x) connected to the module, advertised
as **"Gerdoo Battery"** (the user renamed it; the factory name starts `DL-`).

- Service `0000fff0-…`; notify `fff1`; write `fff2` (write and
  write-without-response); `fff3` also writable, unused.
- On connect the module sends an ASCII hello on `fff1` (`char1_ntf_data`). Ignore it.
- **Only the new Daly format answers** (Modbus style); the old `A5 80 …` frames
  got no reply. Board: hardware `H2.1_103E_30XF`, software `12_240601_K00T`,
  Bluetooth `V6.1.0`.
- **Read request:** `D2 03 00 00 00 3E D7 B9` (address 0xD2, function 3,
  registers 0..61, CRC-16/Modbus little-endian).
- **Reply:** `D2 03 7C` + 62 big-endian 16-bit registers + CRC. No password was
  needed to read.

Register map, checked against the Daly phone app's screen at the same moment:

| Register | Raw | Meaning |
|---|---|---|
| 0–2 (up to 31) | 3440 3442 3442 | cell voltages, mV |
| 32–33 (up to 39) | 65 65 | temperatures, °C + 40; 255 = no sensor |
| 40 | 103 | pack voltage, 0.1 V |
| 41 | 30000 | current, (raw − 30000) × 0.1 A; **sign to confirm** on the first charge |
| 42 | 500 | charge level, 0.1 % |
| 43 / 44 | 3442 / 3440 | highest / lowest cell, mV |
| 45 / 46 | 65 / 65 | highest / lowest temperature, °C + 40 |
| 48 | 150 | remaining capacity, 0.1 Ah |
| 49 / 50 | 3 / 2 | cell count / temperature sensor count |
| 53 / 54 | 1 / 1 | **probably** charge / discharge switch on (to confirm by toggling in the app) |
| 56 | 2 | cell difference, mV |
| 57–60 | 0 | alarm bits |

The captured reply, for tests:

```
d2 03 7c 0d 70 0d 72 0d 72 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00
00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00
00 00 00 00 00 00 00 41 00 41 00 ff 00 ff 00 ff 00 ff 00 ff 00 ff 00 67 75 30 01 f4 0d 72 0d
70 00 41 00 41 00 00 00 96 00 03 00 02 00 00 00 00 00 01 00 01 0d 72 00 02 00 00 00 00 00 00
00 00 00 00 06 7f
```

CRC: CRC-16/Modbus (init 0xFFFF, reflected poly 0xA001), sent low byte first;
it reproduces the `D7 B9` above.

## Approaches considered

1. **Jetson service, motion lock in `robot-face/teensy.py`** — chosen.
   Every motion today goes through `teensy.py`: the panel's arm and drive cards
   and the neck (the face tracker calls `/api/servo` over HTTP). One gate there
   covers all of it. Cost: `console.py` by hand bypasses it (that is the user's
   override), and any future motion path must check the mode too.
2. **Same service, lock in the Teensy firmware** — the Teensy refuses motion
   itself, so every path is caught, including future navigation. Cost: a
   firmware change and a reflash, and a rule for when the Jetson goes silent.
   **Planned for later, when self-driving arrives.**
3. **Pure ROS** (a BMS node, a mode node, everything subscribes) — cleanest for
   autonomy, but nothing moves through ROS today. Rejected for now; the service
   still publishes ROS topics so navigation can use them later.

The wired UART to the Teensy (log 062) was dropped: Bluetooth needs no isolator
and keeps the cells' B− off the logic ground.

## Design

### Pieces

- **`robot-face/bms_ble.py`** (new): frame building, CRC, reply parsing into a
  plain dict, and a bleak client that finds the module by name, connects, polls
  registers 0..61 every 2 s, and reconnects with back-off. Parsing is pure and
  tested from the captured frame. Later: the discharge-switch write.
- **`robot-face/battery_policy.py`** (new): the mode state machine above, pure
  (inputs: the parsed BMS dict, the time; output: mode, reason, docked flag,
  actions to take such as "announce" or "cut output"). Fully unit-tested,
  including the hysteresis and the 10 s / 5 min timers.
- **`robot-face/battery_bridge.py`** (grows): runs the Bluetooth poller and the
  policy, keeps the UPS reading as it is, and writes `/tmp/battery_status.json`
  (schema below). Publishes ROS: `sensor_msgs/BatteryState` on
  `/battery/motor_pack` and `std_msgs/String` on `/battery/mode`. The Teensy's
  `/teensy/battery_main` (A0 voltage sensor) stays as the fallback voltage.
- **`robot-face/teensy.py`** (gate): before `motor_run`, `arm_move`,
  `arm_torque(on=True)` and `servo_set`, read the mode from the status file and
  raise `MotionLocked(TeensyError)` with the reason if the mode forbids it.
  Always allowed: `motor_stop`, `arm_torque(off)`, every read, and settings that
  don't move anything (speed, strength, calibrate's offset write).
- **`robot-face/app.py`**: locked motion returns **423** with the reason; the
  panel's battery card shows the BMS data (charge, V, A, cells, temperatures,
  switches, alarms, mode and reason) and two buttons, below.
- **`robot-face/reactor_screen.py`**: for the motor pack, the heart follows
  the mode (`low` in `low`/`stranded`, `charging` on the dock) instead of the
  15 % rule. The Jetson UPS keeps its 15 % rule. The voice looks (listening,
  thinking, speaking) still win during a call, as today.
- **Announcement:** one clip, "I need to go to the charger", generated once with
  the voice agent's ElevenLabs voice, stored as
  `robot-face/sounds/go-to-charger.wav`, played with `aplay` on the XVF3800
  (resolved by name, never by card index). Plays even during a call.

### Docked or not

The charger's output sits on B+ and P−, the same two points as every load, so
**on the dock the charger feeds the loads directly and the pack current is ≥ 0;
off the dock the idle loads (about 1–2 A) pull it negative.**

- **docked** when current > +0.1 A for 5 s;
- stays docked while current > −0.2 A;
- **off the dock** when current < −0.3 A for 10 s **with no arm, neck or
  wheel command in those 10 s.** The charger gives only 3 A, so arms moving
  in `charging_in_place` can pull the pack negative while it's still docked.

The sign of register 41 must be confirmed on the first charge before this goes
live. Also watch, once, what the current does when the charger finishes: if the
IP2365 stops feeding the loads at full, the pack goes negative on the dock and
reads as a departure. That is harmless (full → `normal` anyway) but worth
knowing.

### Status file

`/tmp/battery_status.json` keeps its current keys so the panel and the heart
keep working, and gains:

```json
{
  "main_battery": {
    "voltage": 10.3, "percent": 50,
    "source": "bms",
    "current": 0.0, "cells_mv": [3440, 3442, 3442], "temps_c": [25, 25],
    "min_cell_mv": 3440, "max_cell_mv": 3442, "delta_mv": 2,
    "remaining_ah": 15.0, "charge_fet": true, "discharge_fet": true,
    "alarms": [], "age_s": 1.2
  },
  "jetson_battery": { "voltage": 8.1, "percent": 70 },
  "policy": { "mode": "normal", "reason": "", "docked": false, "since": 1764700000 },
  "updated": 1764700001
}
```

`source` falls back to `"sensor"` (the A0 voltage, as today) when the BMS hasn't
answered for 30 s.

### When the mode can't be trusted (designer's call)

- **The BMS goes quiet** (no reply for 60 s while the bridge runs): keep the
  last mode, unlock nothing new, show "battery data stale" on the panel. Don't
  guess modes from the A0 voltage.
- **The last mode is saved to disk** (`~/.local/state/gerdoo/battery_mode.json`)
  on every change and restored when the bridge starts, until the first BMS
  reply re-evaluates it.
- **No mode at all** (the status file is missing or older than 60 s, so the
  bridge is down, or no mode was ever set): the gate **allows motion** and the
  panel shows "battery rules off: no data". Reason: a Bluetooth or service
  fault must not freeze the robot. The cells stay protected by the BMS's own
  3.0 V cut-off, and the 20 % behaviour simply pauses.
- **`enforce`** in `config.json`, default `false`: the policy runs and shows
  its mode, but the gate locks nothing until bench check 2 (the current's sign)
  passes and the user turns it on.

### Cutting the output (stranded only)

- In `stranded`, wait until idle (wheels stopped and arm torque off, both for
  60 s), then write the discharge switch off.
- **Where "idle" comes from:** the bridge asks `app.py`'s existing read
  endpoints on localhost (`/api/drive`, `/api/arm/L`, `/api/arm/R`), only while
  `stranded`. `app.py` stays the only owner of the Teensy console (`teensy.py`'s
  lock is per process). If the arm read lacks the torque state, add it there.
- If never idle, cut anyway when the lowest cell reaches 3.1 V. The BMS's own
  3.0 V cut-off is the backstop.
- Switch it back on automatically when charging is seen (on the dock), so the
  dock modes take over.
- Panel button **"Power on"**: re-enables the output in `stranded` so the user
  can drive it home (driving only). For the next **10 minutes** the idle cut is
  paused, because panel drive runs last at most 3 s each and would look idle
  between presses. The 3.1 V cut still applies. After 10 minutes without
  docking, the idle cut is back.

**Writes ship disabled** (`bms_writes: false` in `config.json`) until the bench
checks below pass with the user watching.

### Bluetooth ownership

The Jetson holds the only connection, so the phone app can't connect. Panel
button **"Free Bluetooth 5 min"** disconnects and pauses the poller for 5
minutes, keeping the last mode.

### Config (device-specific `robot-face/config.json`, never committed)

The module name to look for (default "Gerdoo Battery", then any name starting
`DL-`), the thresholds (20 / 30 / 10 %, 3.2 / 3.1 V), the timers, and
`bms_writes`. **Never** the module's Bluetooth address or the app password in
the repo.

## Before it goes live (bench checks, with the user)

1. In the Daly app: set the capacity to **8 Ah** (it reads 30 Ah today), the
   charge-level calibration points, and the under-voltage cut-off to 3.0 V per
   cell. The user does this; the code never writes protection settings.
2. One full charge, so the charge level calibrates. Confirm the current's sign.
3. Toggle the discharge switch in the app and watch registers 53/54 change.
4. **Find the discharge-switch write** (register and value) and test it on the
   bench with no fuses in, or only the LED fuse. Find out whether writes need
   the app password. If they do, the user types it into `config.json` on the
   Jetson; it never goes in the repo.
5. Confirm the pack **still charges with the discharge switch off**.
6. On the Jetson: Bluetooth on, `bleak` installed, the service can scan without
   root.

Until 3–5 pass, the service reads, enforces the motion rules and shows
everything, but never cuts the output.

## Goals, non-goals, anti-goals

**Goals:** the pack's real data on the panel, the heart and ROS; the user's 20 /
30 / full rules enforced on every motion path the panel has; the stranded cut
that protects the cells.

**Non-goals (later):** driving to the dock by itself (a separate project; the
`low` mode's "heads to the dock" step plugs in here); the Teensy-level lock;
reading the MOSFET temperature and balancing registers; changing BMS settings
from code.

**Anti-goals:**
- The robot moves on its own because of the battery. No automatic arm lowering;
  locking only.
- Cutting the output while the arms hold a pose, unless a cell reaches 3.1 V.
- The Bluetooth address or the app password in the public repo.

## Left to the builder

The poll interval within 1–5 s; reconnect back-off; how the panel card looks
(keep the existing battery panel's style); test layout (tests run on the Jetson,
`python3 -m pytest` in `robot-face/`); whether `bms_ble.py` runs in a thread or
an asyncio loop inside `battery_bridge.py`.
