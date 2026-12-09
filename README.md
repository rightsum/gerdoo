# Gerdoo

> ⚠️ **Work in progress.** Gerdoo does some basic chores around my house. There's still a long way to go.

*Gerdoo* (گردو) means walnut in Persian. Small thing, hard shell, a lot inside. The name felt right.

<p>
  <img src="docs/images/gerdoo-wip.jpg" alt="Gerdoo, mid-build" width="24%">
  <img src="docs/images/gerdoo-wip-2.jpg" alt="Gerdoo with the front cover, both arms and the head on, November 2026" width="24%">
  <img src="docs/images/gerdoo-wip-wiring.jpg" alt="Gerdoo with the front cover off, December 2026: the three floors of wiring, the wrist cameras, the head camera and the LiDAR on top" width="24%">
  <img src="docs/images/gerdoo-wip-3.jpg" alt="Gerdoo in December 2026: wrist cameras on both arms, the head camera on top of the face screen, the chest light and the LED smile lit" width="24%">
</p>

*Gerdoo, mid-build. A work in progress, like this README.*

<p>
  <a href="https://youtube.com/shorts/qbDC64a7wCU"><img src="docs/images/gerdoo-day-one-video.jpg" alt="Play the Day one video: the first drive as Gerdoo's head camera saw it, with a heads-up display marking the ceiling" width="36%"></a>
  <img src="docs/images/gerdoo-first-drive.jpg" alt="Gerdoo on the floor after its first drive from the VR headset, December 2026, face screen lit" width="36%">
</p>

*Day one, 9 December 2026: the first drive from the VR headset. [▶ Watch the 35-second video](https://youtube.com/shorts/qbDC64a7wCU) of what Gerdoo's camera saw.*

**Follow along:** YouTube [@gerdoo_bot](https://www.youtube.com/@gerdoo_bot) · Instagram [@gerdoo_bot](https://www.instagram.com/gerdoo_bot/) and, in Persian, [@gerdoo_bot_fa](https://www.instagram.com/gerdoo_bot_fa/) · TikTok [@gerdoo_bot](https://www.tiktok.com/@gerdoo_bot) · X [@Gerdoo_bot](https://x.com/Gerdoo_bot)

## Why I'm building this

I've been building things since my teenage years, when I sold my first piece of software over a dial-up connection, and that itch eventually took me to building and leading technology organizations at different sizes. Somewhere along the way I realized the software I'd spent my career building lived inside glass rectangles, while the physical world stayed stubbornly manual. Gerdoo is my attempt to learn this world as I just learn by doing.

## What Gerdoo can do so far

- **Talks back.** A wake-word listener wakes it, a LiveKit voice agent answers. It picks up mid-sentence when you barge in, does web searches, tells the time, and says goodbye before hanging up.
- **Looks at you.** The neck tracks your face during a call.
- **Has a face.** Kiosk face on the 5.5" AMOLED screen, with moods, plus a control panel on the LAN with a live camera stream.
- **Senses the room.** RPLIDAR C1 publishes `/scan` at 10 Hz, and the control panel shows a live LiDAR view.
- **Sets the mood.** Ambient LED strip lighting, dimmable from the Teensy.
- **Has a split brain.** Jetson Orin Nano runs ROS 2, planning, vision and AI. Teensy 4.1 on micro-ROS handles the motors, servos and encoders in real time.
- **Plays video.** Say a title or paste a link and it plays on the kiosk screen, `mpv` driven over its own IPC socket; a call in progress takes priority and the video picks back up where it left off.
- **Has a heart.** A 1.69" LCD in the chest, driven from the Jetson's SPI, glows like an arc reactor and follows the voice state and the battery.
- **Has two arms.** Two ElRobot arms (16 STS3215 servos) and the neck (2 more) share one serial bus, and each arm has its own camera. All 18 servos answer on the bus and the arms move from the control panel; calibration is still in progress.
- **Has wheels and sonar.** Two geared motors with hardware-decoded encoders and 4 ultrasonic sensors, run and read from a control-panel card. Driven from the VR headset since 9 December; no driving on its own yet.
- **Looks through a VR headset.** A native Meta Quest 3S app ([`teleop/`](teleop/)): the neck follows your head and the head camera streams 1080p at about 24 fps, re-encoded on the Jetson's JPEG hardware. The wheels drove from the headset for the first time on 9 December; the arms, recording and the menus are tested in the simulator, not yet on the robot.
- **Has a twin.** A [browser simulator](https://rightsum.github.io/gerdoo/) of the whole robot, with physics, used to check reach, clearances and tipping before printing.
- **Keeps a lab notebook.** 75 logged write-ups of problems, wrong turns, root causes and fixes in [`docs/logs/`](docs/logs/), now one per working day

Everything below is working documentation, written for me and for the agents helping me build this as much as for you.

## Where things are

| Path | |
|---|---|
| [`inventory.md`](inventory.md) | **The wiring reference.** Every part, datasheet-backed, with voltage/logic compatibility and the power architecture. Start here |
| [`docs/logs/`](docs/logs/) | One write-up per problem or design decision: evidence, wrong turns, root cause, fix, verification |
| [`print/`](print/) | **Every printed part**: Bambu A1 plates (3MF) and per-part STLs, with a print guide (materials, supports, inserts, times) |
| [`teensy_bringup/`](teensy_bringup/) | Minimal health-check firmware + `health_check.py` |
| [`teensy_microros/`](teensy_microros/) | micro-ROS node. Dual Serial, console preserved |
| [`robot-face/`](robot-face/) | Kiosk face on the robot's screen + LAN control panel (mood, camera stream, live LiDAR view, video playback) |
| [`voice-agent/`](voice-agent/) | LiveKit voice agent. Runs on the Mac, the Jetson joins the room |
| [`wake-word/`](wake-word/) | Persian wake word, offline Vosk |
| [`sim/web/`](sim/web/) | Browser simulator (URDF, meshes, physics) and the print tools: plate builder, STL export, stabilizer fins |
| [`dock/`](dock/) | Charging dock: the sign's light (Arduino Nano, green when Gerdoo is home) |

## Architecture

```
Jetson Orin Nano ── ROS 2 Humble ── SLAM, navigation, vision, AI
   │
   ├── USB ── RPLIDAR C1          (own MCU, no co-processor needed)
   ├── USB ── Logitech Brio 500   (camera: control-panel stream, face tracking)
   ├── USB ── reSpeaker XVF3800   (mic + speaker, hardware echo cancellation)
   ├── HDMI ─ 5.5" AMOLED panel   (kiosk face)
   └── USB ── Teensy 4.1  ── micro-ROS `/teensy_node`
                  │
                  ├── motors via BTS7960, 20 kHz PWM
                  ├── wheel encoders (hardware quadrature)
                  ├── 18 STS3215 bus servos (2 arms + neck), Waveshare bus adapter on UART
                  └── ultrasonics, lights, weather
```

**Power.** Two packs, so a stalled arm can never brown out the Jetson.

```
Motor pack: 3S2P 21700-40T ── Daly 3S 60 A smart BMS ── 30 A fuse ── 6-way blade fuse box
                                                                       ├── drive left      20 A
                                                                       ├── drive right     20 A
                                                                       ├── arms            15 A
                                                                       ├── LED strip        3 A
                                                                       ├── XVF3800 audio    3 A
                                                                       └── hub + neck buck  5 A
Jetson ── Waveshare UPS (its own cells)
19 V jack / dock ── Jetson UPS input, and the IP2365 3 A charger for the motor pack
```

**The split rule.** The MCU is there for timing determinism, not to offload CPU. Linux
can pause a process for tens of milliseconds with no warning. That is fine for
planning and fatal for a 20 kHz PWM waveform or an encoder edge. Anything that must
happen at an exact microsecond lives on the Teensy; everything else lives on the
Jetson. A USB peripheral with its own microcontroller, like the lidar, has already
delegated, so putting the Teensy in front of it only adds a middleman.

## Conventions

- **Never hardcode `/dev/ttyACM<N>`, `/dev/ttyUSB<N>` or `/dev/video<N>`.** They move on
  re-enumeration. Use the `/dev/serial/by-id/` and `/dev/v4l/by-id/` paths listed in
  `inventory.md`. They're keyed on each device's serial number.
- **Measure before connecting.** The Teensy 4.1 is not 5 V tolerant; its ESD clamp is
  3.6 V. Every pin that reaches it gets a meter on it first.
- **Log every problem**, including the wrong turns. A wrong guess documented once is a
  wrong guess not repeated.
- Runtime config (`robot-face/config.json`, `state.json`) is device-specific, holds
  secrets, and is **never committed**.

## Status

Teensy healthy on micro-ROS · lidar publishing `/scan` at 10 Hz · control panel live ·
voice agent with wake word, barge-in, web search and face tracking · ambient LED strip ·
arms and neck on one servo bus · wheels, encoders and ultrasonics brought up.

**Now (November 2026):** the motor pack was rebuilt after the old one drained itself
to 0.4 V per cell: six 40T cells soldered as 3S2P, a Daly smart BMS and a 6-way fuse box
on printed trays. The fuses stood too tall, so the 2nd floor goes up 20 mm and the
separators and both covers are being reprinted.

**Next:** arm calibration and limits, the Teensy reading the BMS over UART, a main
switch, and driving.

## License

[MIT](LICENSE). Hardware docs, firmware and software all under it.