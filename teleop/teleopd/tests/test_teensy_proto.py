import random

import pytest

from teleopd import teensy_proto as T

VECTORS = [
    (b"\x00", b"\x01\x01"),
    (b"\x00\x00", b"\x01\x01\x01"),
    (b"\x00\x11\x00", b"\x01\x02\x11\x01"),
    (b"\x11\x22\x00\x33", b"\x03\x11\x22\x02\x33"),
    (b"\x11\x22\x33\x44", b"\x05\x11\x22\x33\x44"),
    (b"\x11\x00\x00\x00", b"\x02\x11\x01\x01\x01"),
    (bytes(range(1, 255)), b"\xff" + bytes(range(1, 255))),
    (bytes(range(0, 255)), b"\x01\xff" + bytes(range(1, 255))),
    (bytes(range(1, 256)), b"\xff" + bytes(range(1, 255)) + b"\x02\xff"),
]


def test_crc16_ccitt_check_value():
    assert T.crc16_ccitt(b"123456789") == 0x29B1


@pytest.mark.parametrize("raw,enc", VECTORS)
def test_cobs_vectors(raw, enc):
    assert T.cobs_encode(raw) == enc
    assert T.cobs_decode(enc) == raw


def test_roundtrip_random():
    rng = random.Random(3)
    for n in range(1, 300):
        p = bytes(rng.randrange(256) for _ in range(n))
        f = T.wrap(p)
        assert f[-1] == 0 and 0 not in f[:-1]
        assert T.unwrap(f[:-1]) == p


def test_corrupt_rejected():
    f = bytearray(T.wrap(b"hello teensy"))
    f[3] ^= 0x40
    with pytest.raises(T.FrameError):
        T.unwrap(bytes(f[:-1]))


def test_deframer_splits_and_joins():
    a, b = T.wrap(b"first"), T.wrap(b"second")
    d = T.Deframer()
    assert d.feed(a + b[:4]) == [b"first"]
    assert d.feed(b[4:]) == [b"second"]
    assert d.feed(b"\x05\x01\x02\x00") == [] and d.errors == 1  # garbage frame counted, not delivered
