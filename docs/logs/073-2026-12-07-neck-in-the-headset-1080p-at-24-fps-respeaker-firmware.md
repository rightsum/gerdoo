# 073 — The neck follows the headset, head video from 6 to 24 fps on the Jetson's JPEG hardware, and the reSpeaker's USB flood was a firmware bug

| | |
|---|---|
| **Date** | 2026-12-07 → 12-08 |
| **Type** | Bring-up + problem |
| **Status** | ✅ Neck follows the headset (neck only) · ✅ Head video 1080p at 24 fps (was 6) · ✅ App crash after 4 min fixed · ✅ USB flood: cause found, logs cleaned, console quiet · ✅ reSpeaker firmware 1.0.0 → 1.0.4 · ✅ Mic ring, mics, echo cancellation, speaker tested · ⏳ Replug test on the new firmware · ⚠️ 12 V loads stay on with BMS discharge off |
| **Severity** | Medium (the flood cost a CPU core and 52 GB of logs; the power-path question is a safety item) |

---

Follows [072](072-2026-12-04-first-headset-session-health-check-overnight-drain.md).

## 1. The neck in the headset (12-07 evening)

The user wanted only the neck working: arms and wheels off (`--arms-robot none`), `face-track` stopped so it can't
fight the headset for the neck.

- **Installed:** realtime Teensy firmware (Triple Serial), robot-face with the pairing code and hold-to-stop, teleopd,
  the app on the Quest. Two install bugs on the way (commit `a072eb6`): `make upload` looked for `rt_link.ino.hex`
  (the sketch is the `.ino` named after its folder), and `run-agent.sh` had the Dual Serial name hard-coded, so the
  micro-ROS agent would have lost the Teensy after the flash. teleopd's venv needed `python3.10-venv` (sudo, the user).
- **The pan servo read 4047 at straight ahead**, next to the 4095 → 0 wrap. `NECK RANGE` needs lo ≤ hi, so a sweep
  across the wrap can't be stored. New console command **`NECK CENTER <pan|tilt>`** (commit `a72dd9c`): torque off,
  refused during realtime, rewrites the servo's offset so the held pose reads 2048, checks it landed and restores
  the old offset if not. On the robot: offset 85 → −2012, reading 4047 → 2049.
- **Wrong turn: the first hand sweep was done in the headset.** It was still paired with the Mac simulator, left
  running since 12-04, so nothing reached the robot. My instructions didn't say "move the real neck by hand". The
  simulator was stopped and the sweep redone by hand: about 82° left and 75° right, tilt about 34° and 23°.
  Stored limits: about 75° left, 70° right, 30° up, 20° down (tilt: center 985, 759–1333).
- **"No link":** the app reads `user://pair.cfg` from its internal storage, which still pointed at the Mac from the
  12-03 session. The README's `adb push` to `/sdcard/Android/data/…/files` lands where the app never looks. Copied in
  with `run-as` and the README corrected (this commit). Temporary key copies deleted.
- **Directions:** pan was reversed (my sign test said "turn it left" without saying whose left). Final signs: pan −1,
  tilt +1, after one wrong flip of tilt while messages crossed.
- **First run: the neck moved, no picture, "stiff going up".** A 1080p frame is ~175 UDP fragments. Sent from the
  100 Hz control loop they stalled it, and the Quest, reading the socket once per rendered frame, dropped more than
  it received. Video now leaves on its own paced thread and socket, and the app drains the socket on its own thread
  (commit `ff73561`). Next session: in 8 s the Quest got ~35,000 video packets and dropped ~330 (~1 %); 95 % of
  teleopd's loop passes started within 1.5 ms of schedule. **The stiffness going up was not looked at.**
- **The app froze after about 4 minutes: a crash.** A new `Crypto` object per signed or checked packet opened a
  `/dev/urandom` handle each time (~80 a second) and never closed it, until "Too many open files". Earlier sessions
  were shorter than 4 minutes. One shared `Crypto` now; the app then ran 10 minutes without hanging.

## 2. Head video: 6 → 24 fps (12-07 night)

"It's lagging a bit." The app now logs, every 5 s per camera, fragments/s, whole frames/s and their size, frames
shown and decode time (`adb logcat -s godot`), to tell a slow network from a slow decode.

- **The network wasn't losing anything:** ~4,800 packets/s received, zero dropped. **The frames were huge:** in dim
  light the Brio's own 1080p JPEGs were ~710 KB (sensor noise), ~600 fragments each. The paced sender tops out at
  ~4,800 fragments/s, so ~6 frames a second got through.
- **Fix (the user's idea: use the GPU side):** teleopd re-encodes on the Jetson's JPEG hardware:
  `v4l2src ! image/jpeg ! jpegparse ! nvv4l2decoder mjpeg=1 ! nvvidconv ! video/x-raw(memory:NVMM),format=I420 !
  nvjpegenc quality=75 ! appsink`, through OpenCV's GStreamer backend. `nvvidconv` is needed because `nvjpegenc`
  refuses the 4:2:2 the decoder hands out. About a quarter of one core; software re-encoding took 46 ms a frame.
  If the pipeline won't open, frames go out as the camera made them. `serve --head-size` defaults to 1920x1080,
  `--head-quality` to 75 (0 = passthrough).

| | Before | After |
|---|---|---|
| Frames reaching the Quest | 6 fps | 24–25 fps |
| Frame size | 710 KB | 98 KB |
| Quest decode | 32 ms | 18 ms |

- **Quality 75 was my default, not a measurement**, and I kept repeating it like a spec. Tested 85: frames 2.2×
  bigger (I'd estimated 1.5×), fps down. The user saw little difference, so 75 stays, now as a tested value.

| Quality | Frame size | fps on the Quest | Decode |
|---|---|---|---|
| 75 | ~98 KB | 24–25 | 18 ms |
| 85 | 212–222 KB | 18–21 | 22 ms |

- **24, not 30:** the Brio itself delivers ~24 fps at 1080p in dim light.
- Tests: teleopd 278 passed, 2 skipped on the Mac (recording tests need pyarrow); Quest app 74 passed.

## 3. The USB overrun flood was the reSpeaker, not the Brio

The kernel logged `tegra-xusb 3610000.usb: WARN: buffer overrun event for slot 7 ep 2 on endpoint` about 7,700
times a second. The console printing thread (`pr/ttyTCU0`) burned a whole core, and `kern.log` and `syslog` had
grown to about 26 GB each.

- **Wrong turn: I blamed the Brio's 1080p**, because it started near that change. The plug events in `kern.log` put
  the start at **12-07 18:31:07, right after the hub was replugged**. The test: USB interrupts on `xhci-hcd:usb1`
  were 8,298/s; `pactl suspend-source` on the reSpeaker dropped them to 551/s; resuming brought 8,282/s back. The
  board was sending 23,472 frames/s on a 16 kHz endpoint (1.47×). **It is the same fault as log 037** (2026-10-19),
  which I should have found by grepping the logs before naming a cause.
- **Mitigation (the user, sudo):** console log level 4 (`/etc/sysctl.d/90-quiet-console.conf`,
  `kernel.printk = 4 4 1 7`) and an rsyslog rule that drops the line
  (`/etc/rsyslog.d/10-drop-xusb-overrun.conf`). That closes log 037's "this can fill the disk again". Both log files
  were filtered of the overrun lines only: `kern.log` 2.8 MB, `syslog` 243 MB, disk at 4 %.
- **Two power cycles that weren't:** the first didn't touch the board (same USB device number). The second was a
  USB unplug: it re-enumerated, still broken. **The board runs on the 12 V terminal; its USB-C carries data only**
  (inventory), so the chip never lost power. Log 037 had hit the same trap.
- **12-08, the 12 V lead off for 10 s:** 15,926 frames/s (16,000 expected) and 1,475 interrupts/s, the same as with
  the board unplugged.

## 4. The 12 V loads stayed on with the BMS discharge off (12-07 23:52, open)

To cut the board's power the user unplugged USB and the charger and turned discharging off in the BMS app. **The
servo adapter's LED and the reSpeaker's LED stayed on.** Discharging was turned back on straight away.

The Daly switches only the negative side (P− to the fuse box − stud). If loads keep running with it open, their
return finds another way to the pack:

1. **A ground path around the BMS** (inventory's rule: "A second wire to B− … bypasses that switch"). The signal
   grounds that join the pack side to the main ground (voltage sensor `−`, servo adapter UART GND, the Teensy) would
   then carry the whole small-loads current. That's the dangerous case.
2. **The Jetson's UPS feeding the 12 V bus backwards** from its own cells.

To check with a meter, discharging off and charger out: B− to the − stud (≈0 V means something ties them, path 1);
fuse box + to − (12 V without that tie means path 2). **Until then, "discharge off" is not an off switch**, and log
072's "BMS discharge off when parked" may not have cut the servo idle current.

## 5. reSpeaker firmware 1.0.0 → 1.0.4 (12-08)

The user: "maybe it's just a faulty firmware?" It was.

- **Known problem:** a Seeed forum thread (board hangs after a host reboot; host-side USB resets don't help; reset
  button, full power removal or `xvf_host.py REBOOT --values 1` do) and a Core Electronics thread (corrupt stream
  after a cold boot). The Flex repo's **v1.0.1 (2026-06-29): "restore audio descriptors and buffers on bus reset"**.
  The 4-Mic Array's changelog describes the same fix (v2.0.10): a Linux capture failure with isochronous
  `EOVERFLOW` after the device changed speed. Our board reported **1.0.0**.
- **Flashed** `respeaker_flex_usb_c16k6ch_v1.0.4.bin` (Circular-4, 16 kHz, 6 ch; 933,888 bytes, git blob hash
  matched GitHub) from `respeaker/reSpeaker_Flex`, over USB while it ran (the firmware exposes a DFU interface; the
  factory image stays as a fallback): `dfu-util -d 2886:001e -R -e -a 1 -D <file>`. dfu-util 0.9's "Invalid DFU
  suffix signature" warning is harmless. Back as 1.0.4 (`bcdDevice 0104`), build `ua-io16-6ch-sqr`, array type 2
  with the mics at (±22, ±22) mm, the 44 mm square of the Circular-4.
- After: 1,473 interrupts/s, 16,183 frames/s. **Not proven yet:** that a USB reset with the 12 V on no longer breaks
  it (the replug test).

## 6. Mic ring connected: end-to-end audio (12-08)

- **Speaker:** a chime played on the board; the user heard it clearly.
- **Beep, record 10 s, beep, play back, three times** (main channel, the one `gerdoo_mic` uses):

| Round | Level | Peak |
|---|---|---|
| 1 | −22.6 dBFS | 18,331 |
| 2 | −27.7 dBFS | 14,908 |
| 3 | −23.3 dBFS | 29,089 |

  10.0 s each, no dropouts; the user: playback OK. Before the ring was connected this channel was zeros.
- **"Odd channels" were my recording:** ch2 came back identical to ch5 and ch1 at exactly half of ch0. The source's
  channel map is 5.1 (`front-left,…,lfe`); `parec --channels=6` without `--channel-map` asks for another 6-channel
  layout and PulseAudio remixes. With the source's map:

| dBFS | 0 (processed) | 1 (ASR) | 2 (mic 0) | 3 (mic 1) | 4 (mic 2) | 5 (mic 3) |
|---|---|---|---|---|---|---|
| Quiet room | −64 | −79 | −93 | −93 | −93 | −93 |
| Speaker playing noise | −66 | −47 | −52 | −60 | −63 | −52 |

  All four mics answer, none a copy of another; mics 0 and 3 are on the speaker's side. The processed channel
  didn't rise while the speaker played: the echo cancellation works. Routing read back as documented:
  `AUDIO_MGR_OP_L` 8,0, `AUDIO_MGR_OP_R` 7,3, `AUDIO_MGR_OP_CH3..6` 1,0..3. `gerdoo_mic` takes `front-left`
  with `remix=no`, so the voice assistant never had the problem. The earlier "silent" readings before the ring
  were taken the same wrong way; the frame counts and interrupt rates were not affected.

## 7. Light

Set to manual 100 % on request (`POST /api/light {"level": 100}` on the robot's localhost); it ramped to 4,091 of
4,095 in about 2 s. It returns to auto at the next reboot.

## Lessons

- **Grep `docs/logs/` before naming a cause.** Log 037 had the whole story of this flood.
- **Before asking for a power cycle, check what powers the board.** A USB replug doesn't reset a board with its own
  supply.
- **Name the channel map when recording several channels through PulseAudio,** or read the card directly.
- **Say a guess is a guess.** Quality 75 and the 1.5× size estimate were both unmeasured.
- **Say "with your hand, on the robot"** when a step is physical, and check which host the headset is paired with.

## Next

- Replug test: the reSpeaker's USB out and in 3 times with the 12 V on; the flood must stay gone.
- Meter checks for section 4 before trusting "discharge off" again.
- The neck felt stiff tilting up: check the tilt limits and speed.
- `face-track` is stopped for the neck test but starts at boot and would fight teleopd for the neck.
- Robot-side teleopd tests: 5 failures to look at. Back-left sonar still blocked. The touchscreen's touch
  controller re-enumerated several times on 12-07.
- Log 037's other follow-ups: a stream-health watchdog (now with the board's `REBOOT` command as the first fix),
  and `logrotate` didn't rotate `kern.log` while it grew to 26 GB.
- The light back to auto, `ups_display` OLED, left arm limits.
