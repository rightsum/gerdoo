"""The realtime USB link to the Teensy (SerialUSB2): COBS frames with CRC-16, TARGETS and STATE payloads.

Mirrors teensy_microros/rt/{cobs,crc16,frames}.h byte for byte (golden frames in teleop/fixtures/teensy_*.bin).
"""
from __future__ import annotations


class FrameError(Exception):
    pass


def crc16_ccitt(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def cobs_encode(data: bytes) -> bytes:
    out = bytearray([0])
    code_idx, code = 0, 1
    for i, byte in enumerate(data):
        if byte:
            out.append(byte)
            code += 1
        if not byte or code == 0xFF:
            out[code_idx] = code
            code = 1
            code_idx = len(out)
            if not byte or i + 1 < len(data):
                out.append(0)
    if code_idx < len(out):
        out[code_idx] = code
    else:
        out.append(code)
        out.pop()
    return bytes(out)


def cobs_decode(data: bytes) -> bytes:
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        code = data[i]
        i += 1
        if code == 0 or i + code - 1 > n:
            raise FrameError("malformed COBS")
        block = data[i:i + code - 1]
        if 0 in block:
            raise FrameError("zero inside a COBS block")
        out += block
        i += code - 1
        if code != 0xFF and i < n:
            out.append(0)
    return bytes(out)


def wrap(payload: bytes) -> bytes:
    crc = crc16_ccitt(payload)
    return cobs_encode(payload + bytes([crc & 0xFF, crc >> 8])) + b"\x00"


def unwrap(frame: bytes) -> bytes:
    raw = cobs_decode(frame)
    if len(raw) < 3:
        raise FrameError("frame too short")
    if crc16_ccitt(raw[:-2]) != raw[-2] | (raw[-1] << 8):
        raise FrameError("bad CRC")
    return raw[:-2]


class Deframer:
    """Feeds raw serial bytes, returns the payloads of complete, valid frames; counts bad ones in .errors."""

    def __init__(self, max_frame: int = 600):
        self.buf = bytearray()
        self.errors = 0
        self.max_frame = max_frame

    def feed(self, data: bytes) -> list[bytes]:
        out = []
        self.buf += data
        while True:
            k = self.buf.find(0)
            if k < 0:
                if len(self.buf) > self.max_frame:
                    self.buf.clear()
                    self.errors += 1
                return out
            frame = bytes(self.buf[:k])
            del self.buf[:k + 1]
            if not frame:
                continue
            try:
                out.append(unwrap(frame))
            except FrameError:
                self.errors += 1


# ---------- payloads (little-endian), same layout as teensy_microros/rt/frames.h ----------
import struct  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402

SERVO_IDS = [1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 13, 14, 15, 16, 17, 18, 21, 22]
NO_REPLY = 0x7FFF
TF_TORQUE_R, TF_TORQUE_L, TF_NECK, TF_DRIVE = 1, 2, 4, 8
TF_KEEP_R, TF_KEEP_L, TF_KEEP_N = 16, 32, 64   # change nothing in that group, hold its captured pose
SF_ACTIVE, SF_HOLDING, SF_BUS_ERROR, SF_STOP_FRONT, SF_STOP_BACK, SF_TORQUE_R, SF_TORQUE_L, SF_NECK_TORQUE = (
    1, 2, 4, 8, 16, 32, 64, 128)
DF_FAULT, DF_STOPPED = 1, 2   # STATE flags2: a wheel tripped / MOTOR STOP during realtime (both latched)

_TARGETS = struct.Struct("<BHB18hHHHHHhh")
_STATE = struct.Struct("<BHHB18h2i4H18b18BBB")
assert _TARGETS.size == 54 and _STATE.size == 96


@dataclass
class TargetsFrame:
    seq: int = 0
    flags: int = 0
    goals: list = field(default_factory=lambda: [0] * 18)   # display steps, SERVO_IDS order
    arm_speed: int = 0       # steps/s
    grip_speed: int = 0
    neck_speed: int = 0
    arm_torque: int = 0      # 0..1000
    grip_torque: int = 0
    drive_v: int = 0         # mm/s
    drive_w: int = 0         # mrad/s

    def pack(self) -> bytes:
        return _TARGETS.pack(0x01, self.seq & 0xFFFF, self.flags, *self.goals, self.arm_speed, self.grip_speed,
                             self.neck_speed, self.arm_torque, self.grip_torque, self.drive_v, self.drive_w)

    @classmethod
    def parse(cls, b: bytes) -> "TargetsFrame":
        if len(b) != _TARGETS.size or b[0] != 0x01:
            raise FrameError("not a TARGETS payload")
        v = _TARGETS.unpack(b)
        return cls(v[1], v[2], list(v[3:21]), *v[21:])


@dataclass
class StateFrame:
    seq: int = 0
    echo: int = 0
    flags: int = 0
    present: list = field(default_factory=lambda: [NO_REPLY] * 18)  # display steps, NO_REPLY = no answer
    enc: list = field(default_factory=lambda: [0, 0])
    sonar_cm: list = field(default_factory=lambda: [0xFFFF] * 4)     # FL, FR, BL, BR
    load: list = field(default_factory=lambda: [0] * 18)             # %
    temp: list = field(default_factory=lambda: [0] * 18)             # degrees C
    volt_dv: int = 0
    flags2: int = 0          # DF_*

    def pack(self) -> bytes:
        return _STATE.pack(0x81, self.seq & 0xFFFF, self.echo & 0xFFFF, self.flags, *self.present, *self.enc,
                           *self.sonar_cm, *self.load, *self.temp, self.volt_dv, self.flags2)

    @classmethod
    def parse(cls, b: bytes) -> "StateFrame":
        if len(b) != _STATE.size or b[0] != 0x81:
            raise FrameError("not a STATE payload")
        v = _STATE.unpack(b)
        return cls(v[1], v[2], v[3], list(v[4:22]), list(v[22:24]), list(v[24:28]), list(v[28:46]), list(v[46:64]),
                   v[64], v[65])
