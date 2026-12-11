"""UDP wire formats between the Quest app and teleopd (little-endian). See the phase 1 plan, Task 4.

Control, state, lidar and settings packets end with hmac16 = HMAC-SHA256(key, preceding bytes)[:16].
Video fragments carry no HMAC.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import secrets
import struct
from dataclasses import dataclass, field

MAX_NOTE = 160
FRAG_PAYLOAD = 1200


class AuthError(Exception):
    pass


class FormatError(Exception):
    pass


def _mac(key: bytes, body: bytes) -> bytes:
    return hmac.new(key, body, hashlib.sha256).digest()[:16]


def _check(b: bytes, key: bytes, magic: bytes, min_len: int) -> bytes:
    if len(b) < min_len + 16 or b[:4] != magic:
        raise FormatError(f"bad {magic!r} packet ({len(b)} B)")
    body, tag = b[:-16], b[-16:]
    if not hmac.compare_digest(_mac(key, body), tag):
        raise AuthError(magic.decode())
    return body


# ---------- control (Quest -> teleopd), 160 B ----------
_CTRL = struct.Struct("<4sIIIQHH" + "3f4f" * 3 + "4f" + "4f")


@dataclass
class ControlPacket:
    session: int = 0
    seq: int = 0
    nonce: int = 0
    t_quest_us: int = 0
    flags: int = 0
    buttons: int = 0
    head_pos: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    head_quat: list = field(default_factory=lambda: [0.0, 0.0, 0.0, 1.0])
    left_pos: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    left_quat: list = field(default_factory=lambda: [0.0, 0.0, 0.0, 1.0])
    right_pos: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    right_quat: list = field(default_factory=lambda: [0.0, 0.0, 0.0, 1.0])
    l_squeeze: float = 0.0
    r_squeeze: float = 0.0
    l_trigger: float = 0.0
    r_trigger: float = 0.0
    l_stick: list = field(default_factory=lambda: [0.0, 0.0])
    r_stick: list = field(default_factory=lambda: [0.0, 0.0])


# flag and button bits
F_FOCUSED, F_HEAD, F_LEFT, F_RIGHT = 1, 2, 4, 8
F_POINTING = 16  # the right controller points at a menu panel: its trigger clicks there, not the gripper
B_X, B_Y, B_A, B_B, B_LCLICK, B_RCLICK, B_LTRIG, B_RTRIG = 1, 2, 4, 8, 16, 32, 64, 128
B_FOLD = 256  # not a physical button: the menu's "Fold now"
B_SAVE, B_DISCARD = 512, 1024  # not physical either: the pending episode's Save / Discard buttons
B_GEAR1, B_GEAR2, B_GEAR3 = 2048, 4096, 8192  # not physical: the menu's gear buttons (the squeeze cycles them)


def pack_control(c: ControlPacket, key: bytes) -> bytes:
    body = _CTRL.pack(b"GDC1", c.session, c.seq, c.nonce, c.t_quest_us, c.flags, c.buttons,
                      *c.head_pos, *c.head_quat, *c.left_pos, *c.left_quat, *c.right_pos, *c.right_quat,
                      c.l_squeeze, c.r_squeeze, c.l_trigger, c.r_trigger, *c.l_stick, *c.r_stick)
    return body + _mac(key, body)


def unpack_control(b: bytes, key: bytes) -> ControlPacket:
    if len(b) != _CTRL.size + 16:
        raise FormatError(f"control packet is {len(b)} B")
    body = _check(b, key, b"GDC1", _CTRL.size)
    v = _CTRL.unpack(body)
    floats = v[7:]
    if not all(math.isfinite(x) for x in floats):
        raise FormatError("non-finite value in control packet")
    f = list(floats)
    return ControlPacket(v[1], v[2], v[3], v[4], v[5], v[6], f[0:3], f[3:7], f[7:10], f[10:14], f[14:17], f[17:21],
                         f[21], f[22], f[23], f[24], f[25:27], f[27:29])


# ---------- state (teleopd -> Quest), 239 B + note + 16 ----------
_STATE = struct.Struct("<4sIQIIQBBHHBBf" + "18f" + "7f7f" + "3ff" + "3f" + "4H" + "Hh" + "BBBB" + "3f" + "H"
                       + "BBHfB")
assert _STATE.size == 239


@dataclass
class StatePacket:
    seq: int = 0
    t_robot_us: int = 0
    nonce: int = 0
    echo_seq: int = 0
    echo_t_quest_us: int = 0
    mode: int = 0
    neck_follow: int = 0
    flags: int = 0
    settings_rev: int = 0
    match_bits: int = 0
    battery_pct: int = 255
    progress: float = 0.0
    joints: list = field(default_factory=lambda: [0.0] * 18)
    ring_L: list = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0])
    ring_R: list = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0])
    op_rest_pos: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    op_rest_yaw: float = 0.0
    drive_v: float = 0.0
    drive_w: float = 0.0
    drive_cap: float = 0.0
    sonar_cm: list = field(default_factory=lambda: [0xFFFF] * 4)
    lidar_min_cm: int = 0xFFFF
    lidar_min_bearing_deg: int = 0
    assist_level: int = 0
    assist_side: int = 0
    battery_mode: int = 0
    base_x: float = 0.0
    base_y: float = 0.0
    base_yaw: float = 0.0
    note_id: int = 0
    note: str = ""
    rec_state: int = 0       # 0 idle, 1 recording, 2 waiting for Save / Discard
    rec_task: int = 0        # index into the task list (GDT1)
    rec_saved: int = 0       # episodes in the dataset
    rec_seconds: float = 0.0
    rec_saving: int = 0      # episodes still encoding


S_LEFT_AVAIL, S_RIGHT_AVAIL, S_SIM, S_X_BLOCKED, S_DRIVE_BLOCKED, S_CLAMPED_L, S_CLAMPED_R = 1, 2, 4, 8, 16, 32, 64
S_STOPPED = 128   # stopped on the robot's touchscreen (phase 6)
S_GEAR_SHIFT, S_GEAR_MASK = 8, 0x300   # state flags bits 8-9: the drive gear 1-3 (0: a teleopd without gears)


def gear_flags(gear: int) -> int:
    return (gear << S_GEAR_SHIFT) & S_GEAR_MASK


def state_gear(flags: int) -> int:
    return (flags & S_GEAR_MASK) >> S_GEAR_SHIFT


def _note_bytes(note: str) -> bytes:
    raw = note.encode()
    while len(raw) > MAX_NOTE:
        note = note[:-1]
        raw = note.encode()
    return raw


def pack_state(s: StatePacket, key: bytes) -> bytes:
    note = _note_bytes(s.note)
    body = _STATE.pack(b"GDS1", s.seq, s.t_robot_us, s.nonce, s.echo_seq, s.echo_t_quest_us, s.mode, s.neck_follow,
                       s.flags, s.settings_rev, s.match_bits, s.battery_pct, s.progress, *s.joints, *s.ring_L,
                       *s.ring_R, *s.op_rest_pos, s.op_rest_yaw, s.drive_v, s.drive_w, s.drive_cap, *s.sonar_cm,
                       s.lidar_min_cm, s.lidar_min_bearing_deg, s.assist_level, s.assist_side, s.battery_mode,
                       len(note), s.base_x, s.base_y, s.base_yaw, s.note_id, s.rec_state, s.rec_task,
                       min(s.rec_saved, 0xFFFF), s.rec_seconds, min(s.rec_saving, 255)) + note
    return body + _mac(key, body)


def unpack_state(b: bytes, key: bytes) -> StatePacket:
    body = _check(b, key, b"GDS1", _STATE.size)
    v = list(_STATE.unpack_from(body))
    note_len = v[61]
    if len(body) != _STATE.size + note_len:
        raise FormatError("state note length mismatch")
    s = StatePacket(*v[1:13])
    s.joints, s.ring_L, s.ring_R = v[13:31], v[31:38], v[38:45]
    s.op_rest_pos, s.op_rest_yaw = v[45:48], v[48]
    s.drive_v, s.drive_w, s.drive_cap = v[49:52]
    s.sonar_cm = v[52:56]
    s.lidar_min_cm, s.lidar_min_bearing_deg = v[56], v[57]
    s.assist_level, s.assist_side, s.battery_mode = v[58], v[59], v[60]
    s.base_x, s.base_y, s.base_yaw, s.note_id = v[62], v[63], v[64], v[65]
    s.rec_state, s.rec_task, s.rec_saved, s.rec_seconds, s.rec_saving = v[66:71]
    s.note = body[_STATE.size:].decode(errors="replace")
    return s


# ---------- lidar ----------
_LIDAR = struct.Struct("<4sIQH")


@dataclass
class LidarPacket:
    seq: int = 0
    t_us: int = 0
    ranges_mm: list = field(default_factory=list)


def pack_lidar(p: LidarPacket, key: bytes) -> bytes:
    body = _LIDAR.pack(b"GDL1", p.seq, p.t_us, len(p.ranges_mm)) + struct.pack(f"<{len(p.ranges_mm)}H", *p.ranges_mm)
    return body + _mac(key, body)


def unpack_lidar(b: bytes, key: bytes) -> LidarPacket:
    body = _check(b, key, b"GDL1", _LIDAR.size)
    _, seq, t, n = _LIDAR.unpack_from(body)
    if len(body) != _LIDAR.size + 2 * n:
        raise FormatError("lidar length mismatch")
    return LidarPacket(seq, t, list(struct.unpack_from(f"<{n}H", body, _LIDAR.size)))


# ---------- settings (Quest -> teleopd) ----------
_SET = struct.Struct("<4sIIIHB")
# 6 was the max drive speed: the gear sets it now (an old app's 6 is ignored, like any unknown key)
SETTING_RANGES = {1: (0.5, 1.5), 2: (30.0, 270.0), 3: (0.1, 1.0), 4: (0.3, 1.0), 5: (0.0, 2.0),
                  7: (0.0, 31.0)}   # 7: recording task index


@dataclass
class SettingsPacket:
    session: int = 0
    seq: int = 0
    nonce: int = 0
    rev: int = 0
    values: dict = field(default_factory=dict)


def pack_settings(p: SettingsPacket, key: bytes) -> bytes:
    body = _SET.pack(b"GDP1", p.session, p.seq, p.nonce, p.rev, len(p.values))
    for k, v in sorted(p.values.items()):
        body += struct.pack("<Bf", k, v)
    return body + _mac(key, body)


def unpack_settings(b: bytes, key: bytes) -> SettingsPacket:
    body = _check(b, key, b"GDP1", _SET.size)
    _, session, seq, nonce, rev, n = _SET.unpack_from(body)
    if len(body) != _SET.size + 5 * n:
        raise FormatError("settings length mismatch")
    values = {}
    for i in range(n):
        k, v = struct.unpack_from("<Bf", body, _SET.size + 5 * i)
        if k in SETTING_RANGES and math.isfinite(v):
            lo, hi = SETTING_RANGES[k]
            values[k] = min(max(v, lo), hi)
    return SettingsPacket(session, seq, nonce, rev, values)


# ---------- recording task list (teleopd -> Quest), once a second ----------
_TASKS = struct.Struct("<4sIB")
MAX_TASKS, MAX_TASK_BYTES = 32, 80


@dataclass
class TasksPacket:
    seq: int = 0
    dataset: str = ""
    tasks: list = field(default_factory=list)


def _cut(text: str, limit: int) -> bytes:
    raw = text.encode()
    while len(raw) > limit:
        text = text[:-1]
        raw = text.encode()
    return raw


def pack_tasks(p: TasksPacket, key: bytes) -> bytes:
    tasks = [_cut(t, MAX_TASK_BYTES) for t in p.tasks[:MAX_TASKS]]
    name = _cut(p.dataset, MAX_TASK_BYTES)
    body = _TASKS.pack(b"GDT1", p.seq, len(tasks)) + bytes([len(name)]) + name
    for t in tasks:
        body += bytes([len(t)]) + t
    return body + _mac(key, body)


def unpack_tasks(b: bytes, key: bytes) -> TasksPacket:
    body = _check(b, key, b"GDT1", _TASKS.size + 1)
    _, seq, n = _TASKS.unpack_from(body)
    k, out = _TASKS.size, []
    try:
        for i in range(n + 1):
            ln = body[k]
            out.append(body[k + 1:k + 1 + ln].decode())
            k += 1 + ln
    except (IndexError, UnicodeDecodeError) as e:
        raise FormatError("bad task list") from e
    if k != len(body) or len(out) != n + 1:
        raise FormatError("task list length mismatch")
    return TasksPacket(seq, out[0], out[1:])


# ---------- menu pages (teleopd -> Quest) and menu actions (Quest -> teleopd): the web panel's slow controls ----------
_MENU = struct.Struct("<4sIBB")
_ACTION = struct.Struct("<4sIIIfBB")
MAX_MENU_JSON = 1200


@dataclass
class MenuPacket:
    seq: int = 0
    page: str = ""
    waiting: bool = False
    items: list = field(default_factory=list)


@dataclass
class ActionPacket:
    session: int = 0
    seq: int = 0
    nonce: int = 0
    page: str = ""
    item: int = 0
    value: float = 0.0


def pack_menu(m: MenuPacket, key: bytes) -> bytes:
    items = list(m.items)
    raw = json.dumps(items, separators=(",", ":"), ensure_ascii=False).encode()
    while len(raw) > MAX_MENU_JSON and items:
        items.pop()
        raw = json.dumps(items, separators=(",", ":"), ensure_ascii=False).encode()
    name = _cut(m.page, 64)
    body = _MENU.pack(b"GDM1", m.seq, 1 if m.waiting else 0, len(name)) + name + struct.pack("<H", len(raw)) + raw
    return body + _mac(key, body)


def unpack_menu(b: bytes, key: bytes) -> MenuPacket:
    body = _check(b, key, b"GDM1", _MENU.size + 2)
    _, seq, flags, n = _MENU.unpack_from(body)
    k = _MENU.size + n
    try:
        (ln,) = struct.unpack_from("<H", body, k)
        if k + 2 + ln != len(body):
            raise FormatError("menu length mismatch")
        items = json.loads(body[k + 2:].decode())
        page = body[_MENU.size:k].decode()
    except (struct.error, ValueError) as e:
        raise FormatError("bad menu page") from e
    if not isinstance(items, list):
        raise FormatError("menu items must be a list")
    return MenuPacket(seq, page, bool(flags & 1), items)


def pack_action(a: ActionPacket, key: bytes) -> bytes:
    name = _cut(a.page, 64)
    body = _ACTION.pack(b"GDA1", a.session, a.seq, a.nonce, a.value, a.item, len(name)) + name
    return body + _mac(key, body)


def unpack_action(b: bytes, key: bytes) -> ActionPacket:
    body = _check(b, key, b"GDA1", _ACTION.size)
    _, session, seq, nonce, value, item, n = _ACTION.unpack_from(body)
    if len(body) != _ACTION.size + n or not math.isfinite(value):
        raise FormatError("bad menu action")
    try:
        page = body[_ACTION.size:].decode()
    except UnicodeDecodeError as e:
        raise FormatError("bad menu action page") from e
    return ActionPacket(session, seq, nonce, page, item, value)


# ---------- pairing (spec 6.9): no long-term key yet; the one-time code on the robot's screen authenticates ----------
PAIR_OK, PAIR_WRONG, PAIR_NO_WINDOW = 0, 1, 2
_PAIRQ = struct.Struct("<4s16sH")
_PAIRR = struct.Struct("<4sBB16sH")


def _code_mac(code: str, data: bytes) -> bytes:
    return hmac.new(code.encode(), data, hashlib.sha256).digest()


def pack_discover(app_id: bytes) -> bytes:
    """GDD1, broadcast by an unpaired headset."""
    return b"GDD1" + app_id[:16].ljust(16, b"\0")


def unpack_discover(b: bytes) -> bytes:
    if len(b) != 20 or b[:4] != b"GDD1":
        raise FormatError("bad discovery")
    return b[4:]


def pack_robot_hello(name: str, port: int) -> bytes:
    raw = _cut(name, 32)
    return b"GDD2" + bytes([len(raw)]) + raw + struct.pack("<H", port)


def unpack_robot_hello(b: bytes) -> tuple[str, int]:
    if len(b) < 7 or b[:4] != b"GDD2" or len(b) != 4 + 1 + b[4] + 2:
        raise FormatError("bad robot hello")
    return b[5:5 + b[4]].decode(errors="replace"), struct.unpack_from("<H", b, 5 + b[4])[0]


def pack_pair_request(nonce_a: bytes, pem: bytes, code: str) -> bytes:
    """GDQ1: the headset's RSA public key, proven to come from someone who read the code."""
    body = _PAIRQ.pack(b"GDQ1", nonce_a, len(pem)) + pem
    return body + _code_mac(code, b"GDQ1" + nonce_a + pem)


def unpack_pair_request(b: bytes) -> tuple[bytes, bytes, bytes]:
    if len(b) < _PAIRQ.size + 32 or b[:4] != b"GDQ1":
        raise FormatError("bad pairing request")
    _, nonce, n = _PAIRQ.unpack_from(b)
    if len(b) != _PAIRQ.size + n + 32:
        raise FormatError("pairing request length mismatch")
    return nonce, b[_PAIRQ.size:_PAIRQ.size + n], b[-32:]


def pack_pair_reply(status: int, tries_left: int, nonce_a: bytes, ciphertext: bytes = b"", code: str | None = None) -> bytes:
    """GDR1: on success the long-term key, RSA-encrypted to the headset, with an HMAC under the code."""
    body = _PAIRR.pack(b"GDR1", status, tries_left, nonce_a, len(ciphertext)) + ciphertext
    mac = _code_mac(code, b"GDR1" + nonce_a + ciphertext) if code is not None else bytes(32)
    return body + mac


def unpack_pair_reply(b: bytes) -> dict:
    if len(b) < _PAIRR.size + 32 or b[:4] != b"GDR1":
        raise FormatError("bad pairing reply")
    _, status, tries, nonce, n = _PAIRR.unpack_from(b)
    if len(b) != _PAIRR.size + n + 32:
        raise FormatError("pairing reply length mismatch")
    return {"status": status, "tries_left": tries, "nonce": nonce,
            "ciphertext": b[_PAIRR.size:_PAIRR.size + n], "mac": b[-32:]}


def key_fingerprint(pem: bytes) -> str:
    """4 digits from the headset's public key, shown on the robot's screen and in the headset to compare."""
    d = hashlib.sha256(pem).digest()
    return f"{((d[0] << 8) | d[1]) % 10000:04d}"


def verify_pair_reply(r: dict, code: str, nonce_a: bytes) -> bool:
    return r["nonce"] == nonce_a and hmac.compare_digest(r["mac"], _code_mac(code, b"GDR1" + nonce_a + r["ciphertext"]))


# ---------- video fragments (teleopd -> Quest), no HMAC ----------
_FRAG = struct.Struct("<4sBBHHHIQff")
assert _FRAG.size == 32


@dataclass
class VideoFragment:
    cam: int
    frag_idx: int
    frag_count: int
    frame_id: int
    t_capture_us: int
    pan: float
    tilt: float
    payload: bytes


def fragment_jpeg(cam: int, frame_id: int, t_us: int, pan: float, tilt: float, jpeg: bytes) -> list[bytes]:
    chunks = [jpeg[i:i + FRAG_PAYLOAD] for i in range(0, len(jpeg), FRAG_PAYLOAD)] or [b""]
    return [_FRAG.pack(b"GDV1", cam, 0, i, len(chunks), len(c), frame_id, t_us, pan, tilt) + c
            for i, c in enumerate(chunks)]


def parse_fragment(b: bytes) -> VideoFragment:
    if len(b) < _FRAG.size or b[:4] != b"GDV1":
        raise FormatError("bad video fragment")
    _, cam, _, idx, count, n, fid, t, pan, tilt = _FRAG.unpack_from(b)
    if len(b) != _FRAG.size + n or idx >= count:
        raise FormatError("video fragment length mismatch")
    return VideoFragment(cam, idx, count, fid, t, pan, tilt, b[_FRAG.size:])


# ---------- replay protection ----------
class NonceBook:
    """Server-issued nonces: a new random one each second; control packets must echo one issued within window_s."""

    def __init__(self, window_s: float = 5.0, period_s: float = 1.0):
        self.window_s, self.period_s = window_s, period_s
        self.issued: list[tuple[int, float]] = []

    def issue(self, now: float) -> int:
        if not self.issued or now - self.issued[-1][1] >= self.period_s:
            n = 0
            while n == 0:
                n = secrets.randbits(32)
            self.issued.append((n, now))
            self.issued = [(x, t) for x, t in self.issued if now - t <= self.window_s]
        return self.issued[-1][0]

    def valid(self, nonce: int, now: float) -> bool:
        return nonce != 0 and any(x == nonce and now - t <= self.window_s for x, t in self.issued)


class SessionGate:
    """Accepts control packets of one session in strictly increasing seq order. Returns 'new', 'accept' or 'reject'."""

    def __init__(self, nonces: NonceBook):
        self.nonces = nonces
        self.session: int | None = None
        self.last_seq = -1
        self.retired: list[int] = []  # replaced sessions never come back (late or replayed packets)

    def accept(self, c: ControlPacket, now: float) -> str:
        if not self.nonces.valid(c.nonce, now) or c.session in self.retired:
            return "reject"
        if c.session != self.session:
            if self.session is not None:
                self.retired = (self.retired + [self.session])[-64:]
            self.session, self.last_seq = c.session, c.seq
            return "new"
        if c.seq <= self.last_seq:
            return "reject"
        self.last_seq = c.seq
        return "accept"
