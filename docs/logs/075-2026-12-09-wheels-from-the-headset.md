# 075 — Wheels from the headset: per-wheel signs, calibration and the first drive

| | |
|---|---|
| **Date** | 2026-12-09 |
| **Type** | Bring-up |
| **Status** | ✅ Encoder and motor signs measured per wheel · ✅ 822 counts per wheel turn · ✅ First drive from the Quest · ⏳ The app's neck card still says pan ±90° · ⏳ Battery % disagrees between the BMS and the Teensy |
| **Severity** | Routine |

---

Follows [074](074-2026-12-09-face-screen-back-and-screen-board-v2.md).

## 1. Counts per wheel turn

Each wheel lifted and turned forward by hand, three turns:

| Wheel | Counts | Per turn | Direction |
|---|---|---|---|
| Left | −2481 | 827 | counts **down** going forward |
| Right | +2448 | 816 | counts **up** going forward |

822 (the mean) went into both places that keep it: `teleopd cal-drive 822 -1/+1`, and the Teensy's
`DRIVE CAL 822` (EEPROM). The Teensy refuses `DRIVE CAL` while realtime is active, so it took `RT STOP` first.

## 2. One sign per wheel was wrong

`WHEEL_DIR[2] = {1, 1}` gave each wheel one sign for both its motor and its encoder. Short pulses
(`MOTOR L 25 500`, `MOTOR R 25 500`: 25 % duty, 500 ms) showed the two are not the same:

- Left, + duty: encoder −62, which is forward, given the left encoder counts down going forward.
- Right, + duty: encoder −91, which is backward.

So **+ duty turns the left wheel forward and the right wheel backward**, and the encoders disagree the other way.
With one shared sign, each motor would push against its own encoder, and the drive loop would run to its duty
cap. The firmware now keeps them apart:

```cpp
const int8_t ENC_DIR[2]   = {-1, 1};   // turned forward by hand: left counts down, right up
const int8_t MOTOR_DIR[2] = {1, -1};   // + duty: left forward, right backward
```

`DriveConfig.dir` takes `ENC_DIR` (encoder counts to forward), and the duty written to each IBT-2 is multiplied by
`MOTOR_DIR`. Flashed at 15:47. The LED strip came back in auto after the flash, which is off in a bright room.

## 3. The first drive

teleopd only lets the wheels run with `--drive`. `run_teleopd.sh` passes it when `TELEOP_DRIVE=1` is set by a
systemd drop-in, so the wheels stay off unless that drop-in exists.

- 15:49: teleopd started with the drop-in. Realtime active, neck torque on, sonar 76 / 56 / 60 / 59 cm.
- 15:52–15:54: first drive from the Quest, recorded for 2 minutes. Net counts since the flash: left +4854
  (5.9 turns back), right −2182 (2.7 turns back).
- The recording has no sound: the Quest doesn't allow audio capture over scrcpy (`Cannot create AudioRecord`),
  so it ran with `--no-audio`.
- The recording became the first public video, "Day one", told as what the robot saw:
  <https://youtube.com/shorts/qbDC64a7wCU>.

## 4. Battery through the bring-up

Read from the BMS over Bluetooth on the Jetson, next to the Teensy's own reading:

| Time | Step | BMS | Cells (mV) | Teensy main |
|---|---|---|---|---|
| 15:32 | Idle: neck torque on, teleopd running, wheels off | 12.4 V, −0.7 A, 100 %, 8.0 Ah | 4166 / 4166 / 4146 | 12.18 V, 88 % |
| 15:37 | Hand turns | 12.4 V, −0.7 A, 100 % | 4145 / 4145 / 4130 | 12.13 V, 87 % |
| 15:45 | Motor pulses | 12.3 V, −0.7 A (one −0.8) | 4120 / 4120 / 4104 | — |
| 15:54 | After the drive | 12.3 V, −0.6 A, 100 %, 8.0 Ah | 4104 / 4105 / 4097 | 12.02 V, 84 % |

- The Jetson drew 6.4–7.1 W at idle (VDD_IN from its on-board INA3221).
- The motor pulses were too short for the BMS to see: it samples about once a second.
- **The two percentages disagree.** The BMS says 100 % all afternoon, while the Teensy's voltage-based estimate
  falls from 88 % to 84 %. The headset app's battery chip shows the Teensy's figure (82–85 %).

## 5. Open

- The app's neck card still says pan ±90°. The neck now stops at ±43° (log 074).
- Which battery figure the app should show: the BMS's state of charge, or the Teensy's voltage.
- The drive loop has only been run from the headset, by hand. There's no driving on its own yet.
