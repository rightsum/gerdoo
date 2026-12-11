# 076 — Temperature and humidity: the DHT22 read without blocking, kept for later, and why the Teensy's battery reading froze

| | |
|---|---|
| **Date** | 2026-12-10 |
| **Type** | Feature + finding |
| **Status** | ✅ DHT22 read on the Teensy, no blocking (firmware 0.6.0, flashed) · ✅ Latest reading, status file, one CSV row a minute, history API, all live · ✅ Realtime loop unchanged · ⚠️ The Teensy's battery value froze on 12-09 (micro-ROS can't connect during teleop) · ⏳ Nothing uses the data yet (by request) |
| **Severity** | Routine |

---

Follows [075](075-2026-12-09-wheels-from-the-headset.md).

## 1. What was asked

The DHT22 had been wired to pin 19 since 12-04 (log 072, inventory pin map), but nothing read it. The user: "just keep
the data to be accessible — and later we can use it". So: read it, keep a history, expose it; no features on top yet.

## 2. Reading it without stalling the realtime loop

The common DHT libraries busy-wait about 5 ms with interrupts off for each read. On this Teensy that would stall the
10 ms arm / neck / wheel tick (`rt_link.ino`) every 2 s, against the rule that the MCU is there for timing.
`teensy_microros/climate.ino` reads it with nothing waiting:

1. every 2.5 s the loop pulls pin 19 low (the start signal);
2. a one-shot `IntervalTimer` lets the line go 1.1 ms later (it holds a PIT channel only for those 1.1 ms; Servo and
   the wheel watchdog `rtBeatTimer` keep theirs);
3. a `CHANGE` interrupt timestamps the reply's ~84 edges and the level after each;
4. 8 ms later the loop decodes them with `src/dht22.h`: the last 40 complete high pulses are the bits (above 48 µs
   is a 1), then the checksum and the sensor's ranges.

The decoder is pure and host-tested (`make host-test`, 11 new tests: a reading, below zero, with and without the
release edge, ±12 µs of interrupt lateness, bad checksum, no reply, a cut-off reply, a stretched pulse, 100.1 %).
A mutation check (threshold 48 → 20 µs) fails 5 of them.

Console: `CLIMATE` → `CLIMATE temp_c=25.2 rh=43.1 age_ms=546 ok=4 fail=0 last=ok` (`none` until the first good read;
`last` is `ok`, `no_reply`, `short`, `bad_pulse`, `bad_checksum`, `out_of_range` or `no_timer`).
ROS: `/teensy/air_temperature` and `/teensy/humidity` (Float32) with the heartbeat while a reading is under 10 s old.

## 3. Why the console and not micro-ROS, and the frozen battery value

On 12-10 the Teensy's battery figure had sat at exactly 11.87 V all morning while the BMS read 12.5 V.
`ros2 topic list` showed no `/teensy/heartbeat` or `/teensy/temperature`: the Teensy wasn't on ROS at all.

**Cause:** `loop()` skips creating the micro-ROS entities while the realtime link is active (`if (rtIsActive())
break;`, because entity creation blocks on agent round trips), and teleopd runs as a service, so the link is always
active. After the Teensy re-enumerated on 12-09 at 15:47 it never reconnected, and `battery_bridge` kept serving its
last value with a fresh `updated` time. The headset app's battery chip shows that frozen number.

So the climate data come over the console, which works in every state. robot-face owns the console (`teensy.py`,
with its lock), so the logger lives there. The ROS topics are still published for when micro-ROS is connected.
**The battery path is not fixed here** (see Open).

## 4. Keeping it: robot-face `climate.py`

A thread started with the app (`climate_log.start()` in `__main__`):

- every 10 s asks `CLIMATE` (60 s after a failure, so a missing Teensy or older firmware doesn't hold the console);
- keeps the latest in memory: **`GET /api/climate`** → `temp_c`, `humidity`, `age_s`, `measured_at`, `fresh`, `ok`,
  `fail`, `last`, `error`, `updated`;
- writes the same dict to **`/tmp/climate_status.json`** (atomic replace), the way `battery_bridge` writes
  `battery_status.json`, for teleopd or the voice agent later;
- once a minute, while the reading is fresh (≤ 10 s old), appends to **`~/gerdoo-data/climate/YYYY-MM-DD.csv`**
  (`time,epoch,temp_c,humidity`; about 60 kB a day; survives reboots);
- **`GET /api/climate/history?hours=24`** reads the CSVs back (up to 8,784 h; damaged lines skipped).

A Teensy error keeps the last values with `fresh: false` and the error text. 20 new tests (parser, logger,
history across midnight, routes); mutation checks on "only fresh readings are logged" and "one row a minute" each
fail a test. Whole suite on the Jetson: 260 passed.

## 5. On the robot

- Firmware `microros-0.6.0` flashed at 13:35 (`make upload` from a scratch copy; the micro-ROS agent restarted by
  hand afterwards, as `make upload` stops it and doesn't start it again). teleopd reconnected on its own
  (`RT active=1`, no servo torque on during the flash).
- First reads: **25.2 °C, 43.1 %**, 4 good, 0 failed. After about 4.5 minutes: 105 good, 1 failed (~1 %), which is
  normal for a DHT22.
- robot-face deployed: `/api/climate`, the status file and the CSV (a row at 13:36:25, the next at 13:37:25) all
  answered; the history route returned both rows.

**The realtime loop:** `loop_max_us` (the longest loop in each heartbeat second) sat at about 3,374 µs with spikes to
about 5,300 µs. Over 35 windows, 11 spiked, in runs (seven seconds in a row, 259–265) and not on the sensor's 2.5 s
rhythm. 5,300 µs is the servo `SYNC_READ` timeout (`RT_READ_TIMEOUT_US`, 5 ms) plus the rest of the loop: a servo
answering late, not the sensor. The sensor's own work per read is a few microseconds in the loop plus ~84 short
interrupts.

## 6. Open

- **The Teensy's battery value over ROS** stays frozen while teleop runs. Options: send `BATTERY` over the console
  like the climate, carry it in the realtime STATE frame, or let micro-ROS build its entities in small steps
  during teleop. Also, `battery_bridge` should mark the value stale instead of stamping it fresh.
- **Late servo replies**: some 10 ms ticks wait the full 5 ms read timeout. Find which ID.
- Where the sensor sits matters for what it measures (inside the body it reads the electronics' heat). Nothing uses
  the data yet.

## Takeaways

- **A sensor next to a realtime loop needs a non-blocking read.** Timer for the start pulse, interrupt for the edges,
  decode later: same result as the library, none of the 5 ms stall.
- **A cached value needs its own age.** `battery_bridge` stamped a two-day-old voltage as new every 3 s. The climate
  status carries `age_s` and `fresh` from the Teensy's own clock.
