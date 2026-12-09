# 074 — The face screen came back, and screen-board v2: a screwed, stronger bracket for the HDMI board

| | |
|---|---|
| **Date** | 2026-12-09 |
| **Type** | Problem + design |
| **Status** | ✅ Face screen working again · ✅ Screen-board v2 designed, 20/20 checks pass · ✅ Plate 17 sliced (1 h 27 min, 24.7 g) · ✅ Neck pan limited to ±43° (cable) · ⏳ Print and fit · ⏳ How the top board is held without glue · ⏳ Seller's reply about a spare screen |
| **Severity** | Medium (the face is the robot's main display; the old bracket had been glued after it broke) |

---

Follows [073](073-2026-12-07-neck-in-the-headset-1080p-at-24-fps-respeaker-firmware.md).

## 1. The face screen went dark, then came back

- **The 5.5" AM-OLED showed nothing.** The listing it came from is sold out. The closest in-stock replacement found
  was Waveshare's 5.5" 2K IPS at BerryBase (€69.90), an IPS panel rather than OLED. The seller of the original was
  asked by email for another unit (no reply yet; check any price or link before paying).
- **Suspects:** glue near the ribbon's pins, from the repair of the broken bracket, and possibly in the board's
  sockets. Advice given: test by reseating, clean the contacts with ethanol (acetone nail-polish remover dissolves
  CA glue but also attacks plastics, so only on the contacts), and a spare 20-pin HDMI FPC ribbon is about €6.
- **It came back.** Read back on the Jetson: the touch controller (USB `1a86:e5e3`) is on the bus, and `DP-1`
  reports connected.
- The user wants **no more glue** on this assembly, which is what the bracket below is for.

## 2. Why a new bracket

The user's `screen-board` part holds the screen's HDMI driver board behind the screen, on the neck's head yoke. It had
broken and been glued. In Fusion (`neck-v1`), with scripted checks (§4), the original showed:

- **The weak spot:** a 20 × 3 mm tab meets the shelf at a sharp corner. That's where it broke.
- **Plugs buried:** the plate runs 9.4 mm past the board's plug edge, so the HDMI and USB plugs are hard to reach.
- **Holes on 38 × 37.5;** the board's holes are on **39 × 39** (board 43 × 43, measured by the user).
- **Hard to screw:** the four tab screws are behind the plate, with no tool line at all.

## 3. Screen-board v2

Built by `sim/web/tools/fusion/build_screen_board_v2.py` as component `screen-board v2 (print)` in `neck-v1` (the
original is only hidden there; the user's own document is untouched). Same 45° layout and interface to the screen.

**The HDMI board lies on top of the plate**, on its outer face, exactly where it lay on the original: same face, same
place along the plate. The original's plate is flat with 4 holes, so it doesn't show which side the board is on. I
first hung the board under the plate on bosses, and kept patching around the user's comments ("holders with no hole",
"you have 2 holes") until the user said: "the board is connected on the top, not on the back".

- **Joint to the screen:** the tab is 36.6 mm wide (was 20), between the yoke arms. A front lip rests on top of the
  screen boss, and a solid knuckle 15 mm deep joins tab and shelf. Same 4 × Ø3.4 holes and 3.0 mm clamped thickness,
  so the original screws fit.
- **Shelf:** y 279–283, top where it was, with the original's **top-board pocket kept exactly**: 39 × 20 × 1 mm,
  same place. Flat underneath; the user asked to drop the fins that first sat there ("parts with no holes").
- **Plate:** 4.5 mm, 50 mm wide, its outer face where the original's was. Ribs 2.5 × 6 mm run down that face on
  either side of the board.
- **HDMI board (M2 holes on 39 × 39):** flat on the plate, 4 M2 screws from above, each with a straight 60 mm line in.
  - **Top two:** M2 inserts, pressed in from the top (Ø3.2 through the plate).
  - **Nothing goes past the board's plug edge** (the user's call: the USB socket sits right on it). Plate, ears and
    ribs end there. The middle of the plate stops 4 mm short, so the plugs have room under the board's edge. The
    cable between the two boards goes over that end too.
  - An insert 2 mm from an edge has no wall, so the **two at the plug end** are Ø2.4 holes into M2 nuts, held in hex
    pockets underneath. The user chose nuts over inserts sticking out 0.8 mm, or screws cut into the plastic. The
    nuts go in before the bracket goes on.
- **Easy screwing:** a 19 mm window in the plate, open at its end, lines up with the four tab screws. A screwdriver
  reaches them from behind, with the board off.
- **Cable dock**, on the robot's right, straight above the tilt axis: a lane 3.3 × 2.8 mm for the Brio's 3 mm cable
  and, beside it, a lane 4.7 × 3.6 mm for the servo lead that hung loose there (the user asked for both in one).
  A separate 2 mm cover on 2 × M2 inserts closes both; it squeezes the Brio cable by 0.2 mm, so that one can't slide.
  No zip tie.
- **Lidar post:** the board and its plugs set the distance, because they sit where they did on the original.
  - Board, 10 mm tall: 9.3 mm.
  - A plug and cable, allowed 12 mm past the edge: 4.4 mm.
  - The bracket stays further away: 12.3 mm (the original bracket alone: 13.0). The ribs' lower ends are trimmed to
    an arc about the tilt axis.
- 23.4 cm³ (the original: 9.6).

**On the way:**
- The board went under the plate first, as above.
- The first build used M3 inserts; the user pointed out the board's holes are M2.
- One round dropped the top screws and put the board's top edge in a slot under the shelf, still on the wrong side.
- A first version had full side walls (40 cm³). They were dropped because nobody knew where the board-to-board cable
  runs; the user then explained it goes over the bottom end.

## 4. Checks

`sim/web/tools/fusion/screen_board_checks.py`, run read-only in `neck-v1`. Collisions are boolean intersections of the
posed bodies: tilt −15 to +30°, pan ±90° in 10° steps. The board is its 1.6 mm PCB and a 10 mm parts envelope on the
plate's outer face, plus a 12 mm plug stub past its rear edge. The original's column was first run with the board under
the plate; rows that depended on that show "—".

| Check | Original | v2 |
|---|---|---|
| Top-board pocket, same place and depth | — | ✅ |
| Top floor flat (no openings but the pocket) | — | ✅ |
| Screen interface holes, tab 3.0 thick | ✅ | ✅ |
| Board holes on the real 39 × 39 | ❌ 38.0 × 37.5 | ✅ |
| Board holes M2: inserts on top, nuts at the plug end | — | ✅ |
| Board flat on the plate's outer face, where the original's was | ✅ | ✅ |
| Plug edge clear (≥ 3.5 mm) | ❌ plate 9.4 mm past | ✅ 4.0 mm short |
| Nothing past the plug edge, full width | ❌ | ✅ |
| Nut pockets: M2 nut fits, can't turn or slide out, goes in from underneath, M2×8 passes it | — | ✅ |
| No fins under the shelf | — | ✅ |
| Board clear of the bracket | — | ✅ |
| Overlap at rest (screen, yoke, Brio) | — | ✅ |
| Tilt sweep vs tilt servo, arm, pan horn | — | ✅ |
| Pan × tilt sweep vs base, clamp, pan servo, lidar | — | ✅ |
| Distance to the lidar post, bracket alone | 13.0 mm | ✅ 12.3 mm (board 9.3, plug 4.4 are nearer) |
| Tab screws: Ø6 tool line, 60 mm from behind | ❌ all 4 blocked | ✅ |
| Board screws: Ø5 tool line from above | — | ✅ all 4, 60 mm |
| Brio cable: free in its lane and below it, cover holds it | — | ✅ |
| Servo lead: 4.7 × 3.6 lane free, and below it | — | ✅ |

## 5. Printing (plate 17)

`print/3mf/gerdoo_screen_board_v2_A1.3mf`, STLs in `print/stl/17-screen-board-v2/`, spec
`sim/web/tools/plate_screen_board_v2.json`.

- **Upside down, shelf top on the bed, no supports.** The plate's outer face is a 45° overhang. The pocket floor is a
  20 mm bridge 1 mm up. That's the only unsupported area, apart from the tops of the small holes.
- PLA, 0.16 mm, 5 walls, 40 % infill, 3 mm brim. Bambu Studio: **1 h 27 min, 24.7 g**, with the cable cover.

## 6. Assembly order

1. **Inserts and nuts first:**
   - 2 × M2 inserts into the board's top two holes, from the top face.
   - 2 × M2 inserts into the cable dock.
   - 2 × M2 nuts pressed into the pockets under the plate's plug end.
2. **Bracket onto the head first, HDMI board off.** The tab drops between the yoke arms and the lip sits on the
   screen boss, so it finds its own place. Fit the 4 tab screws from behind, through the plate's window. The lidar
   post is behind the head, so do this on the bench or with the head panned 30° or more.
3. Top board into its pocket.
4. **HDMI board last, flat on the plate, all screws from above:**
   - 2 × M2 × 6 into the top inserts.
   - 2 × M2 × 8 into the nuts at the plug end.
5. Cable between the boards over the bottom end; HDMI and USB plug in there.
6. Brio cable into the narrow lane, servo lead into the wide one, cover on with 2 × M2 × 6.

## 7. Neck pan limited to ±43° (the cable)

The user turned the head to the robot's left until the cable was at its limit and asked to lock pan at that angle,
both ways. The 1562 reading was taken with the neck held there by the realtime link.

| | Center | Robot's left | Robot's right |
|---|---|---|---|
| Before (log 073) | 2049 | 1234 (~72°) | 2943 (~79°) |
| Now | 2049 | **1562** (42.8°) | **2536** (42.8°, mirrored) |

Sign −1: a lower reading is the robot's left. 487 steps × 360/4096 = 42.8°.

- **teleopd:** `cal-set neck_pan --id 21 --center 2049 --sign -1 --lo 1562 --hi 2536`. The old file is kept on the
  robot as `~/.config/gerdoo/joint_cal.before-pan-43.json`. teleopd reads the file only at start, so it was
  restarted.
- **Teensy:** `NECK RANGE pan 1562 2536`. It's refused while realtime runs and only loaded when realtime starts, so
  the order was:
  1. teleopd stopped.
  2. `RT STOP` (neck torque off, the user holding the head).
  3. `NECK RANGE`.
  4. `RT RESUME`.
  5. teleopd started.
- **After:** realtime active again, neck torque on, holding where it was (pan 2129, tilt 983). Nothing moved.
- The screen-board checks still sweep pan ±90°, a wider range than the neck now reaches.

## 8. A vibration, heard by the mic ring

The user noticed a vibration while the promo video played on the face screen. Recorded the reSpeaker's six
channels (source channel map named, see log 073), 15 s quiet, the 35 s video, then quiet again.

- **The raw mics (ch 2–5) are almost silent at rest:** −92 dBFS. Only one tone pair stands out, and it moves:
  327 + 727 Hz before the video and 354 + 787 Hz after it. Both rose by the same 8.6 %.
- **It is the Jetson fan.** With the fan's tach logged during a fresh 10 s recording (2261 rpm, steady),
  the tones sat at 9 × and 20 × the rotation speed exactly: 339.2 Hz and 753.6 Hz, against 339.2 and 753.9
  expected. The fan was at PWM 99/255. It speeds up when playback loads the CPU (yt-dlp plus the decode).
- During the video the peaks are the music's own notes (E4, A4, C♯5, D5, E5). Nothing in this data points at
  the speaker shaking the head, though a broadband rattle could hide under the music.
- Small 49–50 Hz and 100 Hz peaks are probably mains, from the charger.
- **The direction tool needs the Flex PID** (log 024): `python3 xvf_host.py --pid 0x001E AEC_AZIMUTH_VALUES`
  in `~/reSpeaker_XVF3800_USB_4MIC_ARRAY/python_control`. The compiled `jetson/xvf_host` never connects.

## 9. Open

- **How the top board stays in its pocket without glue.** If it has mounting holes, M2 inserts go in the shelf.
- The cables' route below the dock (straight down outside the right yoke arm) is checked against the
  head only, not against the neck arm while the head tilts.
- `neck-v1` saved with v2 (the original bracket hidden in it, the user's own document untouched). The simulator
  still uses the original bracket's mass (`physics.py`, 9.6 cm³).
