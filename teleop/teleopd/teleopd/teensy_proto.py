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
