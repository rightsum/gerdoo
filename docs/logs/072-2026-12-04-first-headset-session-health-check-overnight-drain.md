# 072 — First headset session, a read-only health check, the ground link stays as built, and an overnight drain to 3.08 V per cell

| | |
|---|---|
| **Date** | 2026-12-04 → 12-07 |
| **Type** | Bring-up + problem |
| **Status** | ✅ Quest joysticks drive (fixed) · ✅ Rings loosened, hands shown · ✅ Health check done, nothing moved · ✅ Ground link: no new wire · ⚠️ Motor pack drained to 3.08 V per cell overnight · ✅ Recharged · ✅ Cause: 16 arm servos idle at 0.35 A; BMS discharge off when parked · ⏳ Hub power, neck, UPS OLED |
| **Severity** | Medium (the pack came within about an hour or two of the BMS cutoff) |

---

Follows [071](071-2026-12-03-bms-settings-charge-stops-at-94-and-vr-teleop-phase-1.md).

## 1. First headset session (12-04)

The user installed the app on the Quest 3S. Two problems:

- **Neither joystick drove.** Cause: the desktop preview driver stayed alive on the headset. OpenXR wasn't initialized
  yet when the driver checked, so it kept running and wrote zero sticks over the real ones every frame (buttons were
  OR'ed in, so they still worked). Found with an on-headset logcat line (`desktop_driver=true`, raw stick 0.99).
  Fixed: the driver and its overrides never run on Android (commit `7ca2381`). After the fix the log showed full stick
  ranges and the robot side refused only once, correctly (the 15 cm stop while reversing).
- **"I can't put my hands in the ring, it's too precise."** The rings matched within 3 cm / 15°. Now 7 cm / 40°, held
  0.7 s, and each hand gets a marker with a line to its ring and a label like `11 cm · 30°` (commit `454dd43`). The
  drive card shows the raw sticks, and a pushed stick that doesn't drive says why.

## 2. Read-only health check (12-05)

The user turned the Jetson on and asked what was healthy, without moving anything. Nothing was moved.

- **Missing behind the USB hub:** Brio, both wrist cameras, XVF3800, LiDAR. Most likely the hub's 12 V isn't
  connected or its upstream cable is out.
- **Neck servos 21/22 absent.** `face-track.service` is running and will move the neck as soon as it's connected.
- **Front-right ultrasonic reads 4.9 cm** (blocked or loose).
- **`ups_display` failed** with an I2C error on the OLED. Log 058's cause was the OLED connector not seated.
- `audio-repair` stuck; the left arm has no limits stored yet.
- Pins confirmed for the user: voltage sensor `S` on **pin 14 (A0)**, LED strip D4184 `PWM` on **pin 4**. The light was
  then turned on at manual 100 % at the user's request (see section 4).

## 3. The ground link between the two packs: no new wire

The user asked whether the fuse box's − needs a wire to the Jetson pack's −, because of the worry that current could
run through the Teensy's thin wires. I first said yes (16 AWG, DC port − to the fuse box − bus) and drew it. That
contradicted log 060's decision, and the user ended up confused ("i simply don't know what to do").

**Decision, as in log 060:** no new wire. The grounds already meet through a thick path: UPS cable − → dock jack − →
the IP2365's GND → fuse box − bus. The user soldered all four charger connections.

**The only risk** is a thick − wire coming loose later: its current would then return through USB cable grounds and
the Teensy's wires (warm cables, resets, at worst a damaged port or board). The extra wire would only cover the
charger's − wire, not the arm adapters' or the hub's. **What prevents it:** crimped rings or proper connectors on every
− wire, and a tug test whenever the robot is open. **Revisit** if the Teensy resets, USB drops or the Jetson restarts
under motor load, or if the UPS cable leaves the dock jack.

## 4. The overnight drain (12-05 → 12-06)

The user stopped charging in the evening with the servo boards connected. In the morning the app said 29 %.

**Read over Bluetooth at 09:56 (read-only):** 9.2 V, cells **3076–3077 mV**, current **−0.2 to −0.3 A**, SOC 29.1 %.

- **3.08 V per cell is about 5 %, not 29 %.** The app's SOC is coulomb counting and had drifted high. The voltage is
  the number to trust.
- **Standby draw is 0.2–0.3 A (about 2.3 W)** with the Jetson off: the servos, two servo adapters and the small bucks
  (LED, hub, neck) sitting powered. Normal for that many boards, but it empties the 8 Ah pack in about a day and a half.
  The BMS cuts discharge at 2.70 V per cell; at this rate that was roughly an hour or two away.
- **About 7 Ah went out** (full at the charger's 94 % down to about 5 %). At the measured 0.25–0.3 A that takes 23–28 h,
  so standby alone explains it only if the brick came off about a day earlier. **Open:** when the brick came off.
  I first blamed the LED strip (left at manual 100 %); **the user: the strip was disconnected and the Jetson was off
  all night.** So the night ran in exactly the state measured at 09:56, and the draw was the same 0.25 A standby.
- **The brick came off at 21:00.** 13 h × 0.25 A is about 3.3 Ah (about 40 %), against about 6–7 Ah lost, so roughly
  half is unexplained: something drew more for part of the night and stopped by morning. Second clue: the Jetson's own
  pack read 12.56 V (99 %) on 12-05 and 10.15 V (32 %) at 09:59 on 12-06, with the Jetson off. No robot service
  enables servo torque (checked the running units). **Cause open.** Next: log the BMS every minute through one night,
  and meter the dock jack with the brick out (should be 0 V; about 11 V would mean the pack feeds back through the
  IP2365 into the jack the UPS shares).
- **The charger doesn't hold the pack at full.** Once it finishes it stops, and the loads draw from the cells until it
  restarts: the app showed −0.2 A on 12-05 with the charger plugged in. The drain can start before the brick comes off.
- The Jetson was off, then booted (`up 0 min`) at 09:59 once the brick was back. The journal is volatile, so last
  night's timeline is gone.
- **To find a hidden load:** brick unplugged, arms resting, read the BMS current live while pulling one fuse blade at a
  time (small loads 10 A, arms 15 A, the charger's 5 A). The charger's blade also tests whether the pack leaks back
  into the dock jack through the IP2365 with no input.

**Found (13:12, full pack, BMS read every 2 s):** brick out at 13:12:52 → **−0.35 A**; the user then unplugged the arm
servos at 13:13:10 → **0.00 A** for every reading after (43 in a row). **The arm servos are the standby drain.** 16 ×
STS3215 idle at about 22 mA each (Feetech: idle 30 mA): their electronics stay on whenever they have power, torque or
not, and there's no sleep mode. Everything else on the motor side is under the BMS's 0.1 A resolution. Their draw
falls with voltage (0.35 A full, 0.25 A near empty), so the night's total is about 4–5 Ah, which closes most of the
gap; the rest is within the unknown starting level. **No hidden load; case closed.**

**Decision:** the user switches the BMS's discharge off over Bluetooth (Daly app) when the robot is parked off the
dock, as log 062 planned (the smart BMS is the main switch). A robot-controlled high-side switch on the arms feed
(arms powered only while used) stays an option for later.

**Recovery:** the user plugged the brick in at about 09:58. Charging at **+2.8 A**, cells rising from 3.20 V. The
Jetson booted with its pack at 10.15 V (32 %). The light came back in **auto**: manual mode doesn't survive a reboot.
While charging, the Teensy's voltage sensor read 10.13 V against the BMS's 9.6 V.

**Rules from this:**

- **On the dock:** leave the charger plugged in; it restarts as the pack drops.
- **Parked off the dock:** pull the green 30 A blade, the motor side's off switch (log 070).
- **Unplugging the brick unplugs both packs.** The Jetson then runs down its UPS too.

## 5. "The Jetson isn't charging" (12-06 evening)

The user felt the Jetson wasn't charging with the brick connected. Read-only check at 22:04: the Jetson had just
booted (22:01); its previous session ended in a power cut, not a shutdown (`last -x`: `crash`), most likely the
UPS running empty while the brick was out for the servo test. The pack read **12.57 V (99 %)** and held it for
3 minutes with the Jetson running. On battery alone it would sag and fall, so the input is feeding the Jetson and
the pack is full; the UPS charger stops at 12.6 V, so there's nothing to charge. The UPS OLED, which would show
this, is still dark (connector not seated, section 2).

## 6. Health check before closing the first floor (12-07, read-only, nothing moved)

- **Healthy:** Teensy and micro-ROS up; all 16 arm servos answer (`BUS SCAN` 1–8, 11–18), torque off, no error
  bits, 34–37 °C, 12.0–12.3 V at the servos; motor pack 12.49 V on the Teensy sensor, Jetson pack 12.55 V; Jetson
  50 °C, disk 5 %; every robot service running. (The kernel log needs sudo, so USB errors weren't checked.)
- **Front-right ultrasonic fixed:** 87 cm (was 4.9 cm). FL 156 cm. **Back sensors short:** BL 7.8 cm, BR 16.4 cm.
- **The hub now enumerates** (VIA Labs USB 3.0/2.0 hub, absent on 12-04), but nothing behind it: no Brio, wrist
  cameras, XVF3800 or LiDAR. **Neck 21/22 still absent.** The hub and the neck buck share the fuse box's 10 A
  small-loads output (log 070), so check that lead before the floor closes.
- **USB re-check (same morning):** the XVF3800 now shows behind the hub (USB 2.0 side, hub port 2)
  and works as an audio device. The hub's USB 3.0 side has nothing on it. Still missing: Brio, both wrist cameras,
  LiDAR. The user confirmed the cameras are plugged in; still nothing, no over-current on any port. The Jetson's own
  ports 3 and 4 are empty, so the cameras are on the hub. **Likely cause:** the hub's ports have no 5 V. The
  XVF3800 shows because it has its own 12 V; the cameras live on the port's power. The neck, on the same 12 V lead,
  is missing too.
- **Third check:** both wrist cameras up on hub ports 1 and 4 (`usb-0:2.2.1` left, `2.2.4` right, the paths the
  code expects, log 057), the screen's touch controller (QinHeng `1a86:e5e3`) on port 3, the XVF3800 on port 2.
  The hub is full. Still missing: Brio and LiDAR, which go on the Jetson's two free ports (the LiDAR stays off the hub,
  inventory). Neck 21/22 still absent.
- **DHT22 pin:** `out` on **pin 19** (the user's choice, easier to reach than the 41 first suggested), `+` on
  3.3 V, `−` on a logic GND. 19 is SCL of the first I2C bus (`Wire`); nothing uses I2C on the Teensy, and `Wire1`
  (16/17) and `Wire2` (24/25) stay free for later sensors. 3.3 V, not 5 V: the module's pull-up ties data to `+`,
  and the Teensy 4.1 isn't 5 V tolerant. In the inventory pin map; the firmware doesn't read it yet.
- **All USB devices up (18:35):** Brio on its own Jetson port, LiDAR (CP2102N) on a Jetson port, both wrist
  cameras, XVF3800 and the screen's touch controller on the hub.
- **Then the Teensy started dropping off USB** (from about 18:35, right after the DHT22 was wired): it re-enumerates
  every few seconds and disappears for long stretches (USB device numbers 33 → 50 in ten minutes), no over-current on
  any port. Suspect: the DHT22 wiring loading the Teensy's 3.3 V. Asked the user to take the DHT22 off. **Open.**
- **18:58, after the user disconnected and reconnected:** Teensy back on Jetson port 4 and stable. Sonar FL 116,
  FR 95, BL 6.2, BR 29.6 cm; encoders answer; `BUS SCAN` finds **18 servos, neck 21/22 included**, no error bits;
  motor pack 12.52 V over micro-ROS.
- **It dropped again at about 19:00** (with the temperature sensor still connected). The user moved the Teensy from
  Jetson port 4 to **port 3** at 19:07: back, sensor still connected. So the suspect is port 4 or that plug's seating,
  not the sensor: 10-minute watch from 19:07, **no drops**, console answering at the end. Full check at 19:10: all 18 servos, no error bits, 34–38 °C;
  every USB device present; head camera set to 1080p; services up (`ups_display` aside); Jetson 54 °C; packs 12.51
  and 12.55 V. **Back-left sonar keeps falling: 7.8 → 6.2 → 3.9 cm**, so something sits right in front of it.
- Still open: `ups_display` (OLED connector), left arm has no limits stored.

## 7. The head camera goes to 1080p (12-07)

The user asked why the Brio runs at USB 2 ("it's a USB C") and to max it out.

- **The Brio 500 is a USB 2.0 device** (`bcdUSB 2.10`); the USB-C plug doesn't make it USB 3. Its best mode is
  1920×1080 MJPEG (YUYV goes to 2560×1440, raw, not usable over USB 2). I first called it a USB 3 camera; wrong.
- **The old 720p cap was wifi** (2.4 GHz, ~78 Mbit/s). The Jetson is now on 5 GHz, 80 MHz, 540 Mbit/s link.
- **Capture test on the robot (read-only, nothing moved), all MJPEG at 30 requested:**

| Head | Left wrist | Right wrist | Result |
|---|---|---|---|
| 1920×1080 | 1280×720 | 1280×720 | head 23.5 fps, left 26.8, **right fails** |
| — | 1280×720 | 1280×720 | both 27 fps |
| 1920×1080 | 640×400 | 1280×720 | all three run (23.5 / 27.5 / 27.0 fps) |
| 1920×1080 | 1280×720 | 640×400 | all three run |
| 1280×720 | 1280×720 | 1280×720 | **right fails** |

The Brio reserves the same USB bandwidth at 720p and 1080p, and the Jetson's USB 2.0 ports share one budget (the
Brio on its own port didn't free any). So the 1080p head is free, and both wrists at 720p don't fit beside it.

- **Change (commit `ea4ce38`):** the head camera defaults to 1920×1080 in robot-face and teleopd; the wrists stay
  640×400. Tests first (failed, then passed): robot-face 240 passed on the Jetson, teleopd 295 passed.
- **Deployed only `robot-face/camera.py`** (backup `camera.py.bak-20261207` on the robot), then restarted
  robot-face. The full `deploy.sh` would also have shipped the VR-phase `app.py`, `scan_bridge.py` and `face.html`
  changes, which aren't approved for the robot yet. Verified: frames decode at 1920×1080, about 24 fps,
  passthrough, ~210 KB each. teleopd isn't on the robot yet; its 1080p goes with its install.
- **Watch in the next headset session:** a 1080p JPEG is ~175 UDP fragments, so one lost fragment drops the frame,
  and the Quest decodes 1080p JPEGs on its CPU.

## Lessons

- **The BMS percentage drifts; read the cell voltage.** 29 % on the app was about 5 % in the cells.
- **Check the logs for an earlier decision before recommending wiring.** Log 060 had settled the ground link.
- **Don't name a cause before checking what was connected.** The LED strip I blamed was unplugged.

## Next

- Restore the hub's power/cable, reseat the UPS OLED connector, reconnect the neck (face tracking will move it).
- Find where the 0.5 V difference between the Teensy's sensor and the BMS comes from while charging (calibration,
  or wiring drop at 2.8 A).
- The battery-rules design (log 070) should include a standby rule: warn when the pack sits off the dock.
