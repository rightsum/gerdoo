# VR Teleop Phase 6 (Menu Proxies, Pairing on the Robot's Screen, Bystander Stop, Battery, Latency) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Finish the headset as the robot's control surface: the slow controls of the web panel (face and mood,
lights, reactor screen, voice, audio, battery) in the headset's menu through teleopd; pairing by typing a code shown
on the robot's own touchscreen; a press-and-hold stop on that screen for anyone standing by the robot; the battery
mode in teleopd; and the latency numbers measured and logged.

**Architecture:** teleopd proxies menu actions to the Flask backend over localhost on a worker thread and describes
each menu page to the app as data (the app renders pages generically). Pairing: the unpaired app broadcasts, teleopd
shows a one-time code on the touchscreen (Flask → SSE → face page), the app sends its RSA public key with an HMAC
under the code, teleopd returns the long-term key RSA-encrypted. The bystander stop goes touchscreen → Flask →
the Teensy console's `RT STOP` (the Teensy latches it) and tells teleopd over a localhost socket.

**Tech Stack:** teleopd (Python, `cryptography`), robot-face (Flask, face.html), the Godot app (Crypto RSA, JSON).

**Spec:** `docs/superpowers/specs/2026-12-03-vr-teleop-quest-native-design.md` (6.8, 6.9, 6.10, 6.12, 6.13 step 6);
battery modes from `docs/superpowers/specs/2026-12-02-motor-pack-bms-bluetooth-and-battery-rules-design.md`.

## Global Constraints

- Code and tests only: no deploys, no flashing; local commits on `feat/vr-teleop`; privacy scan first (no
  addresses, passwords or keys in the repo).
- Nothing the proxy does may block the 100 Hz loop (Flask calls can take seconds: audio, voice).
- The headset never holds the panel password. Flask routes teleopd needs accept localhost (as most already do).
- Pairing: a 6-digit code shown on the touchscreen for 120 s, at most 5 wrong tries per code (then a new code),
  one pairing per code; the key travels RSA-2048 (PKCS#1 v1.5) encrypted to a key the headset made for this pairing;
  both directions carry an HMAC-SHA256 under the code. `adb push pair.cfg` keeps working.
- Bystander stop: press and hold 1.5 s; arms limp (the Teensy's `RT STOP`, latched), wheels off, VR control ends,
  the headset shows "Stopped on the robot". Resume: press and hold again (`RT RESUME`); the operator then presses
  X / A as after any stop.
- Battery: `/tmp/battery_status.json` `policy.mode` (`normal`, `low`, `charging_locked`, `charging_in_place`,
  `stranded`) when present and under 60 s old; otherwise unknown (motion allowed, as the battery design says).
- H.264 video: not built in this phase; the JPEG path stays until the glass-to-glass number asks for it (spec 6.13).

## Review Focus

1. **Flask slow or down** (audio takes 20 s, the service restarts): menu actions queue on the worker, the loop never
   waits, the page shows the last known values and says it is waiting. Test in Task 1.
2. **Someone else on the network during pairing:** a wrong code (5 tries then a new code), a replayed request, a
   request after the code expired or was used — none get the key. Test in Task 3.
3. **The stop while teleopd is down or hung:** the Teensy still stops (Flask sends `RT STOP` itself); teleopd learns
   it at the next start. Test in Task 4.
4. **A stale or missing battery file:** unknown, motion allowed; `low` mid-session follows spec 6.10. Test in Task 2.
5. **Packets from an old app** (no menu support): unknown magic is ignored on both sides. Test in Tasks 1 and 3.

---

### Task 1: Panel proxy and menu pages

**Files:** Create `teleop/teleopd/teleopd/panel.py`, tests `test_panel.py`; modify `protocol.py` (GDM1/GDA1),
`server.py`, `__main__.py`, `fixtures.py`; `robot-face/app.py` (`POST /api/state` also accepts localhost; `GET /api/face/options`) with tests;
app `net/protocol.gd`, `net/link.gd`, `hud/menu.gd` (+ `hud/menu_page.gd`), tests.

**Interfaces:**
- `PanelProxy(base="http://127.0.0.1:8080", http=None)`: a worker thread polls `GET /api/state`, `/api/light`,
  `/api/reactor`, `/api/voice/status`, `/api/audio`, `/api/battery`, `/api/face/options` every 2 s and runs queued actions
  (`act(item_id, value)` returns at once). `pages() -> dict[str, list[dict]]` builds, from the cache, the pages
  "Face & mood" (mood and colour buttons: the lists from a new public `GET /api/face/options` returning
  `config.json`'s `moods` and `colors`, never the file itself, which also holds the password hash), "Lights" (auto
  toggle, level slider 0–100), "Reactor screen" (look buttons), "Voice" (enabled toggle, language buttons), "Audio"
  (volume slider), "Battery" (read-only lines). Item: `{id, kind: "buttons"|"slider"|"toggle"|"text", label,
  value, options?, min?, max?, step?}`; ids stable per page.
- Wire: `GDM1` (teleopd → app, HMAC): `seq`, page name, JSON items (one page per packet, ≤ 1200 B, sent when a page
  changes and every 2 s for the page the app asks for); `GDA1` (app → teleopd, HMAC + session nonce like settings):
  page, item id, value (float), option index. Unknown magics ignored (Focus 5).
- [ ] Failing tests: pages from recorded Flask JSON; `act` returns in < 1 ms with Flask answering after 2 s and the
  loop's ticks unaffected; Flask down → pages carry `"waiting": true` and the last values; GDM1/GDA1 roundtrips,
  tamper and stale-nonce rejection, fixtures shared with GDScript; robot-face `POST /api/state` from 127.0.0.1
  without a session works, from another address still 401; the app renders a page from the fixture and a press
  sends GDA1. RED → GREEN; commit.

### Task 2: Battery status into teleopd

**Files:** Create `teleop/teleopd/teleopd/battery.py`, `tests/test_battery.py`; modify `real_robot.py` (state uses
it), `__main__.py`.
- `BatteryReader(path="/tmp/battery_status.json", max_age_s=60, clock=time.time)`: `read() -> (pct | None, Battery)`;
  missing, unreadable or stale → `(None, Battery.UNKNOWN)`; `policy.mode` maps to the `Battery` enum.
- [ ] Failing tests: each mode; stale; garbage JSON; `RealRobot.state()` carries the percent and mode; a `low`
  appearing mid-session in the core gives the existing 60 s warning and fold (modes.py already implements it).
  RED → GREEN; commit.

### Task 3: Pairing on the robot's screen

**Files:** Create `teleop/teleopd/teleopd/pairing_service.py`, tests; modify `protocol.py` (GDD1/GDD2/GDQ1/GDR1),
`server.py`, `__main__.py`; `robot-face/app.py` (`POST /api/vr/screen`, localhost only, puts `vr` keys into the
broadcast state) and `templates/face.html` (overlay: the code, "Headset paired", "Stopped"), tests; app
`net/pairing.gd` (discovery, RSA, request, reply), `hud/keypad.gd` (pointer keypad), `main.gd`, tests.

**Interfaces:**
- `GDD1` (app broadcast to UDP 47100, no key): "a headset wants to pair". teleopd answers `GDD2` (robot name) and
  opens a pairing window: a fresh code from `secrets`, shown via `POST /api/vr/screen {"pair_code": "123456",
  "until": t}`.
- `GDQ1`: nonce_a (16 B), the headset's RSA public key (PEM), HMAC-SHA256(code, "GDQ1" ‖ nonce_a ‖ pem).
- `GDR1`: status (0 ok, 1 wrong code with tries left, 2 no window), on ok: RSA ciphertext of the 32-byte key and
  HMAC-SHA256(code, "GDR1" ‖ nonce_a ‖ ciphertext). The app checks the HMAC, decrypts, writes `user://pair.cfg`
  (host = the packet's source, port 47100) and connects; the touchscreen shows "Headset paired" for 10 s.
- `PairingService(key, show, clock, rng)`: windows, tries, expiry, one-use codes, replay (a nonce_a seen before is
  refused).
- [ ] Failing tests: the happy path end to end in Python with a test RSA key (fixture PEM, test-only); wrong code ×5
  → new code; expired; used code; replay; GDQ1 without a window; GDScript: request built from the fixture code and
  key matches Python's HMAC; reply from the fixture decrypts with the fixture private key; Flask `/api/vr/screen`
  localhost only and broadcast. RED → GREEN; commit.

### Task 4: Bystander stop

**Files:** modify `robot-face/app.py` (`POST /api/vr/stop`, `/api/vr/resume`, localhost only: console `RT STOP` /
`RT RESUME` through `teensy.send`, then a UDP datagram `GDX1 stop|resume` to 127.0.0.1:47121, and the `vr.stopped`
state key), `templates/face.html` (hold-to-stop control while a VR session is live, hold-to-resume while stopped),
tests; teleopd `server.py` (localhost listener, `stopped` state: mode LIMP, X/A/drive refused, flag `S_STOPPED =
128`, note "Stopped on the robot"; on start, `RT STATUS`-independent: the Teensy's latch is the authority), `modes.py`
if needed; app: a banner while `S_STOPPED`.
- [ ] Failing tests: Flask stop/resume send the console commands and the datagram, refuse non-localhost; stop works
  with teleopd absent (no listener: the datagram is dropped, the console still stops); core: stop → LIMP, wheels 0,
  X refused, flag and note; resume → X works again; the app shows the banner. RED → GREEN; commit.

### Task 5: Latency measurement

**Files:** Create `teleop/teleopd/teleopd/latency.py`, tests; modify `real_robot.py` (TARGETS seq → STATE echo
round trip), `server.py` (control packet gaps, a log line every 10 s, `--latency-csv` neck log), `__main__.py`;
README procedure for glass-to-glass (a ms clock filmed through the lens and directly, 240 fps phone).
- `Percentiles(maxlen=1000).add(x)`, `.summary() -> {"p50","p95","max","n"}`.
- [ ] Failing tests: percentiles; RealRobot measures the Teensy round trip on FakeTeensy (≈ one tick); the core's log
  line; the CSV has `t, head_pan_target, neck_pan_measured` rows. RED → GREEN; commit.

### Task 6: Docs and log

- [ ] README: menu pages, pairing on the robot's screen (and the adb fallback), the bystander stop, battery modes,
  latency procedure and targets; deploy notes (`pip install cryptography`); log. Commit.
